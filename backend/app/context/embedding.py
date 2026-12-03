"""Embedding-Generierung fuer Kontextspeicher-Knoten.

Das Embedding-Modell ist nicht fest verdrahtet: Modellname, Vektorbreite und Input-Cap
kommen aus den Settings (``EMBEDDING_MODEL``, ``EMBEDDING_DIMENSIONS``,
``EMBEDDING_MAX_CHARS``). Angesprochen wird ausschliesslich der LiteLLM-Proxy, der den
Namen auf den tatsaechlichen Anbieter aufloest. Ein Modellwechsel ist damit reine
Konfiguration — erfordert aber Migration + Re-Embedding, wenn sich die Vektorbreite
aendert (siehe docs/runbooks/modellwechsel.md).
"""

import asyncio
import logging
from collections.abc import Iterable
from dataclasses import dataclass
from uuid import UUID

import httpx
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import ContextNode, ohne_aenderungsstempel
from app.litellm import systemkonto
from app.context.lookup import normalisiere_titel
from app.context.taxonomy import (
    EMBEDDING_CONTENT_TYPES,
    EMBEDDING_ENRICHMENT,
    EMBEDDING_INPUT,
)

logger = logging.getLogger(__name__)

# Vorübergehende Zustände: Rate-Limit bzw. Dienst gerade nicht verfügbar. Alles andere
# (400 falscher Parameter, 401 Schlüssel, 404 Modell) wiederholt sich sinnlos.
_RETRY_STATUS = frozenset({429, 503})

# Re-Export für Fremdimporte: from app.context.embedding import EMBEDDING_CONTENT_TYPES
__all__ = ["EMBEDDING_CONTENT_TYPES", "EMBEDDING_ENRICHMENT", "EMBEDDING_INPUT"]


def _build_signature_line(signatur: dict) -> str:
    """Rekonstruiert eine lesbare Signaturzeile aus dem signatur-Dict.

    Beispiel: 'digitalWrite(pin: int, value: int) -> void'
    Gibt leeren String zurueck wenn signatur leer oder unvollstaendig.
    """
    name = signatur.get("name", "")
    if not name:
        return ""
    params = signatur.get("parameter", [])
    rueckgabe = (signatur.get("rueckgabe") or {}).get("typ", "")
    param_str = ", ".join(
        f"{p.get('name', '?')}: {p.get('typ', '?')}" for p in params
    )
    arrow = f" -> {rueckgabe}" if rueckgabe else ""
    return f"{name}({param_str}){arrow}"


def _extract_metadata_field(metadata: dict, field_path: str) -> str:
    """Extrahiert einen Wert aus verschachteltem metadata anhand eines Punktpfades.

    Sonderfall: field_path == 'metadata.signatur' -> Signaturzeile rekonstruieren.
    """
    # Pfad ohne fuehrendes 'metadata.'
    path = field_path.removeprefix("metadata.")

    # Sonderfall: strukturierte Signaturzeile aus metadata.signatur
    if path == "signatur":
        return _build_signature_line(metadata.get("signatur", {}))

    # Generischer Punktpfad-Zugriff (z.B. 'schaltzeichen.beschreibung')
    parts = path.split(".")
    value = metadata
    for part in parts:
        if not isinstance(value, dict):
            return ""
        value = value.get(part, "")
    if isinstance(value, list):
        return " | ".join(str(v) for v in value) if value else ""
    return str(value) if value else ""


def _titel_traegt_eigene_information(titel: str, text: str) -> bool:
    """Steht im Titel etwas, das der Text nicht ohnehin schon sagt?

    Der Bildungsplan verhaelt sich hier je Knotenart voellig unterschiedlich (gemessen am
    Gesamtbestand):

    * Bei ``ik_kompetenz``, ``pk_kompetenz`` und ``leitperspektive_aspekt`` ist der Titel
      **ausnahmslos** der Inhalt plus Gliederungsnummer (`3.6.1(13) … erlaeutern` gegen
      `(13) … erlaeutern`). Ihn voranzustellen wuerde den Text nur verdoppeln und den
      Vektor verzerren — ohne ein Byte neue Information.
    * Bei ``leitidee``, ``pk_gruppe`` und ``kapitel`` benennt der Titel dagegen das Thema
      (`3.1.2.2 Malerei`), das im beschreibenden Inhalt oft gar nicht vorkommt. Und wo der
      Inhalt fehlt, ist der Titel das Einzige, was der Knoten hat: Ohne ihn wurde er
      uebersprungen und war fuer die semantische Suche unsichtbar.

    Die Gliederungsnummer wird vor dem Vergleich entfernt, sonst schlaegt er bei genau den
    Kompetenzen fehl, um die es geht. Dieselbe Normalisierung nutzt das Nachschlagen
    (``app/context/lookup.py``) — was hier vom Titel uebrig bleibt, muss dort auffindbar
    sein.
    """
    if not titel:
        return False
    kern = normalisiere_titel(titel)
    return bool(kern) and kern not in " ".join((text or "").lower().split())


def _teil_aus_quelle(node: ContextNode, quelle: str, aliase: list[str]) -> str:
    """Einen Baustein des Embedding-Inputs aufloesen.

    ``title``, ``content`` oder ein Metadatenpfad (``metadata.aliase``). Fuer Listen von
    Objekten laesst sich ein Feld herausgreifen: ``metadata.refs[].titel`` ergibt die
    Titel aller Kompetenz-Verweise, ohne die uebrigen Felder mitzuschleppen.

    **Alternativen** trennt ein ``|``: ``metadata.ablauf|content`` nimmt den Ablaufsatz,
    und wo er fehlt, die Kurzbeschreibung. Ohne diese Ausweichmoeglichkeit haette das
    Nachruesten eines Suchfelds jeden Bestandsknoten stillschweigend entwertet — sein
    Vektor bestuende ploetzlich nur noch aus Titel und Aliasen. Der erste **nicht leere**
    Teil gewinnt; leere Alternativen sind kein Fehler, sondern der Normalfall.
    """
    if "|" in quelle:
        for alternative in quelle.split("|"):
            wert = _teil_aus_quelle(node, alternative.strip(), aliase)
            if wert.strip():
                return wert
        return ""

    if quelle == "title":
        return node.title or ""
    if quelle == "content":
        return node.content or ""
    # Seit Migration 0057 eine eigene Tabelle statt `metadata.aliase`.
    #
    # ⚠️ **`" | "`, nicht `", "`.** Der alte Weg lief ueber `_extract_metadata_field`,
    # und das verband eine Liste mit `" | "`. Ein anderes Trennzeichen ergaebe einen
    # anderen Eingabetext und damit Vektoren, die mit den bestehenden nicht mehr
    # vergleichbar sind — ohne Fehler, ohne Meldung, nur mit schlechteren Treffern.
    # `test_embedding_input.py` haelt die Zeichengleichheit fest.
    if quelle == "aliases":
        return " | ".join(a for a in aliase if a)

    pfad = quelle.removeprefix("metadata.")
    if "[]." in pfad:
        liste_pfad, feld = pfad.split("[].", 1)
        eintraege = (node.metadata_ or {}).get(liste_pfad) or []
        if not isinstance(eintraege, list):
            return ""
        werte = [
            str(e.get(feld)) for e in eintraege
            if isinstance(e, dict) and e.get(feld)
        ]
        return ", ".join(werte)
    return _extract_metadata_field(node.metadata_ or {}, quelle)


def braucht_aliase(node: ContextNode) -> bool:
    """Verwendet dieser Typ überhaupt Aliase im Embedding-Input?

    Nur `methode` (über `embedding_input: [… "aliases" …]`) und `operator` (Sonderweg
    unten) tun das. Für alle anderen wäre das Nachladen eine Abfrage je Knoten ohne
    jeden Effekt — und beim Backfill über Tausende Knoten die teuerste Zeile des Laufs.

    Abgeleitet aus der Taxonomie statt als Liste im Code: Ein Typ, der `aliases` in
    seinen `embedding_input` aufnimmt, ist damit sofort versorgt.
    """
    if node.content_type == "operator":
        return True
    quellen = EMBEDDING_INPUT.get((node.category, node.content_type)) or ()
    return any(
        teil.strip() == "aliases"
        for quelle in quellen
        for teil in quelle.split("|")
    )


def traegt_substanz(node: ContextNode, aliase: list[str]) -> bool:
    """Lohnt sich ein Vektor fuer diesen Knoten — oder waere es nur sein Titel?

    Ein Embedding, das allein aus dem Titel besteht, ist eine unscharfe Titelsuche im
    Vektorraum. Die gehoert in die Identifikation (Trigramm-Teilsuche, Migration 0054),
    nicht in die thematische Auswahl, wo sie nur verwaessert.

    ⚠️ **Die Regel gilt nur fuer Typen mit erklaertem ``embedding_input``.** Bei allen
    anderen ist der Titel als alleiniger Input **Absicht**: Bei ``leitidee``,
    ``pk_gruppe`` und ``kapitel`` benennt er das Thema, das im beschreibenden Inhalt oft
    gar nicht vorkommt — und wo der Inhalt fehlt, ist er das Einzige, was der Knoten hat
    (siehe ``_titel_traegt_eigene_information``). Wuerde die Regel dort greifen, verloeren
    Tausende Bildungsplan-Knoten ihr Embedding.

    Wo sie greift, ist sie kein Ausschluss auf Dauer, sondern eine Vertagung: Sobald die
    Methode ihre Beschreibung bekommt oder die Stunde ihre Kompetenzen, traegt der Knoten
    Substanz und wird beim naechsten Lauf eingebettet.
    """
    # Ein Stub aus dem Verknüpfen-Dialog hat noch keinen Inhalt (UI-Notiz A8): Der
    # Vektor bestuende aus seinem Titel und waere damit die unscharfe Titelsuche im
    # Vektorraum, die diese Funktion gerade verhindern soll. Ueber Name und Aufzaehlung
    # bleibt er erreichbar; sobald der Inhalt nachgetragen ist, faellt die Markierung weg
    # und der naechste Lauf bettet ihn ein.
    from app.context.metadata import ist_stub

    if ist_stub(node.metadata_):
        return False

    if (node.category, node.content_type) not in EMBEDDING_INPUT:
        return True
    eingabe = _build_embedding_input(node, aliase).strip()
    return bool(eingabe) and eingabe != (node.title or "").strip()


def einbettungstext(node: ContextNode, aliase: list[str]) -> str | None:
    """Der Text, aus dem der Vektor entsteht — oder ``None``, wenn der Knoten keinen bekommt.

    Keinen bekommt, wer nur seinen Titel trüge (:func:`traegt_substanz`) oder gar keinen
    Text hat. **Eine Regel für zwei Leser:** Der Backfill bettet genau diese Knoten ein,
    und :func:`fehlende_vektoren` zählt genau diese als fehlend. Zählte die Prüfung anders,
    meldete sie die absichtlich übersprungenen Knoten bei jedem Lauf als Lücke.
    """
    if not traegt_substanz(node, aliase):
        return None
    eingabe = _build_embedding_input(node, aliase)
    return eingabe if eingabe.strip() else None


async def fehlende_vektoren(
    db: AsyncSession, typen: Iterable[str] | None = None
) -> dict[str, int]:
    """Aktive Knoten ohne Vektor, die einen haben sollten — je ``content_type``.

    ⚠️ **Die Voraussetzung jeder Messung an der Suche** (0.14, Schritt 1). Am 06.10.2026
    hatten auf Dev 100 von 107 Begriffen keinen Vektor — seit einem Neuimport am 01.10.,
    und Dev hat keinen nächtlichen Backfill. `vorab_schwelle.py` zeigte daraufhin eine
    scheinbar zerbrochene Schwelle; „Was ist eine Oxidation?" fand den Begriff Oxidation
    gar nicht. Gemessen war der Zustand der Vektoren, nicht die Suche.

    ``typen`` grenzt auf die gemessenen Typen ein (``None`` = alle einbettbaren).
    """
    from sqlalchemy import select

    from app.context import aliase as aliase_modul

    gewaehlt = list(EMBEDDING_CONTENT_TYPES if typen is None else
                    [t for t in typen if t in EMBEDDING_CONTENT_TYPES])
    if not gewaehlt:
        return {}
    knoten = (
        await db.execute(
            select(ContextNode).where(
                ContextNode.embedding.is_(None),
                ContextNode.status == "active",
                ContextNode.content_type.in_(gewaehlt),
            )
        )
    ).scalars().all()
    aliase_je_knoten = await aliase_modul.lade_viele(
        db, [k.id for k in knoten if braucht_aliase(k)]
    )
    fehlend: dict[str, int] = {}
    for k in knoten:
        if einbettungstext(k, aliase_je_knoten.get(k.id, [])) is not None:
            fehlend[k.content_type] = fehlend.get(k.content_type, 0) + 1
    return fehlend


def vektor_luecken_meldung(fehlend: dict[str, int]) -> str | None:
    """Die Meldung für ein Messskript — ``None``, wenn nichts fehlt."""
    if not fehlend:
        return None
    teile = ", ".join(f"{typ} {anzahl}" for typ, anzahl in sorted(fehlend.items()))
    return (
        f"⚠️ {sum(fehlend.values())} Knoten ohne Vektor ({teile}). Eine Messung jetzt "
        "misst den Zustand der Vektoren, nicht die Suche.\n"
        "   Abhilfe: python scripts/embedding_backfill.py — "
        "oder bewusst messen mit --trotzdem."
    )


async def vor_einer_messung(
    typen: Iterable[str] | None = None, *, trotzdem: bool = False
) -> None:
    """Für Messskripte: Abbruch mit Exit-Code 2, wenn Vektoren fehlen.

    Aufgerufen von `vorab_schwelle.py`, `search_eval.py` und `chat_probe.py`. Mit
    ``trotzdem`` wird nur gewarnt — für den seltenen Fall, dass gerade der Zustand mit
    Lücken gemessen werden soll.
    """
    import sys

    from app.db.session import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        meldung = vektor_luecken_meldung(await fehlende_vektoren(db, typen))
    if meldung is None:
        return
    print(meldung, file=sys.stderr)
    if not trotzdem:
        raise SystemExit(2)
    print("   --trotzdem: Es wird trotzdem gemessen.", file=sys.stderr)


def _build_embedding_input(node: ContextNode, aliase: list[str]) -> str:
    """Erstellt den Embedding-Input fuer einen Knoten.

    Zwei Wege, und der erste hat Vorrang:

    1. **``embedding_input`` aus ``taxonomy.yaml``** — eine ausdrueckliche Liste von
       Quellen je Typ. Sie *ersetzt* den Standardaufbau und ist der einzige Weg, etwas
       gezielt **wegzulassen**: Ein Stundenentwurf soll ueber sein Thema gefunden werden,
       nicht ueber seinen Verlaufsplan. „Einstieg, Erarbeitung, Sicherung" steht in jeder
       Stunde und macht alle einander aehnlich statt ihrem Gegenstand — dieselbe Falle
       wie das dominierende Wort „Operator" bei den Operator-Knoten
       (ADR-017, Nachtrag 01.09.2026: *das Thema, nicht der Ablauf*).
    2. **Standardaufbau** — ``embedding_enrichment`` + ``content``, Titel davor, wo er
       eigene Information traegt (siehe ``_titel_traegt_eigene_information``).

    ⚠️ Wer den Input eines Typs **aendert**, entwertet dessen bestehende Vektoren: Sie
    wurden aus etwas anderem gebildet und sind mit neuen nicht mehr vergleichbar. Eine
    solche Aenderung verlangt einen Re-Embed dieses Typs, kein blosses Nachziehen.
    """
    base = node.content or ""

    quellen = EMBEDDING_INPUT.get((node.category, node.content_type))
    if quellen:
        teile = [t for t in (_teil_aus_quelle(node, q, aliase) for q in quellen) if t]
        return "\n".join(teile)

    # Operatoren: das Verb (Titel) trägt die zentrale Semantik und steht NICHT im
    # content (= Definition/Erwartungshorizont). Titel + Synonyme voranstellen, damit die
    # semantische Suche den Operator über sein Verb findet.
    if node.content_type == "operator":
        verbs = [node.title or ""] + list(aliase)
        prefix = ", ".join(v for v in verbs if v)
        return f"{prefix}\n{base}" if base else prefix

    enrichment_fields = EMBEDDING_ENRICHMENT.get((node.category, node.content_type), [])

    teile: list[str] = []
    for field_path in enrichment_fields:
        value = _extract_metadata_field(node.metadata_ or {}, field_path)
        if value:
            teile.append(value)
    if base:
        teile.append(base)

    # Gegen den bereits zusammengesetzten Text pruefen, nicht nur gegen `content`: Steht
    # der Titel schon in einer Anreicherung (Breadcrumb), waere er sonst doppelt drin.
    if _titel_traegt_eigene_information(node.title or "", "\n".join(teile)):
        teile.insert(0, node.title)

    return "\n".join(teile)


class EmbeddingDimensionError(RuntimeError):
    """Das Modell lieferte eine andere Vektorbreite als konfiguriert.

    Eigener Typ, damit Aufrufer den Konfigurationsfehler von einem Netz-/HTTP-Fehler
    unterscheiden koennen: Ein Retry hilft hier nicht, es braucht Migration + Settings.
    """


class EmbeddingResponseError(RuntimeError):
    """Die Antwort passt nicht zur Anfrage — falsche Anzahl oder Indizes.

    Betrifft nur den Stapelbetrieb. Eigener Typ, weil hier NICHTS uebernommen werden darf:
    Ohne verlaessliche 1:1-Zuordnung bekaemen Knoten fremde Vektoren, und das faellt
    danach nirgends mehr auf.
    """


def _wartezeit(response: httpx.Response, versuch: int, max_wait: float) -> float:
    """Wartezeit vor dem nächsten Versuch — ``Retry-After`` schlägt die Schätzung.

    Der Anbieter weiß besser als wir, wann sein Fenster wieder offen ist. Fehlt die
    Angabe (oder ist sie ein HTTP-Datum, das wir hier nicht auswerten), wird
    exponentiell gewartet: 1s, 2s, 4s … Beides wird auf ``max_wait`` gedeckelt, damit
    ein großzügiges ``Retry-After`` keinen laufenden Request blockiert.
    """
    kopf = response.headers.get("retry-after")
    if kopf:
        try:
            return min(float(kopf), max_wait)
        except ValueError:
            pass  # HTTP-Datum statt Sekunden → Schätzung verwenden
    return min(2.0 ** (versuch - 1), max_wait)


async def _post_mit_wiederholung(
    client: httpx.AsyncClient, payload: dict
) -> httpx.Response:
    """Sendet die Embedding-Anfrage und wiederholt sie bei 429/503.

    Ein Rate-Limit ist ein *vorübergehender* Zustand. Ohne Wiederholung wird daraus ein
    dauerhafter `embedding_error` am Knoten — genau der Fall, der nach einem großen
    Bildungsplan-Import auftritt, wenn der Backfill Tausende Knoten hintereinander
    einbettet.
    """
    from app.config import settings

    letzte: httpx.Response | None = None
    for versuch in range(1, settings.embedding_max_retries + 2):
        letzte = await client.post(
            f"{settings.litellm_proxy_url}/embeddings",
            headers={"Authorization": f"Bearer {systemkonto.schluessel()}"},
            json=payload,
        )
        if letzte.status_code == 401 and settings.litellm_system_key:
            # Ein falscher Systemschlüssel legt die semantische Suche still, ohne dass
            # es sonst jemand merkt — die Knoten tragen nur `embedding_error`.
            logger.error(
                "Der Proxy weist LITELLM_SYSTEM_KEY ab (401). Einbettungen für Suche und "
                "Import schlagen fehl, bis der Schlüssel stimmt oder die Variable leer ist."
            )
        if letzte.status_code not in _RETRY_STATUS:
            break
        if versuch > settings.embedding_max_retries:
            logger.warning(
                "Embedding: %d nach %d Versuchen — gebe auf",
                letzte.status_code, versuch,
            )
            break
        wartezeit = _wartezeit(letzte, versuch, settings.embedding_retry_max_wait_s)
        logger.info(
            "Embedding: %d (Versuch %d/%d), warte %.1fs",
            letzte.status_code, versuch, settings.embedding_max_retries + 1, wartezeit,
        )
        await asyncio.sleep(wartezeit)

    assert letzte is not None  # Schleife läuft mindestens einmal
    letzte.raise_for_status()
    return letzte


def _batch_timeout(anzahl: int) -> float:
    """Zeitbudget fuer eine Anfrage mit ``anzahl`` Texten.

    Ein fester 30s-Wert passt zum Einzelaufruf, nicht zu einem Stapel: Der Anbieter
    rechnet laenger, und ein Timeout mitten im Stapel verwirft die Arbeit fuer ALLE
    darin enthaltenen Texte. Deshalb waechst das Budget mit der Stapelgroesse.
    """
    return min(300.0, 30.0 + 1.5 * max(0, anzahl - 1))


@dataclass(frozen=True)
class EmbeddingStapel:
    """Vektoren einer Stapelanfrage plus deren tatsaechlicher Tokenverbrauch.

    Der Verbrauch dient dem Aufrufer zum Takten (siehe
    ``EMBEDDING_TOKENS_PER_SECOND``). Er kommt aus ``usage.total_tokens`` der Antwort;
    liefert ein Anbieter das Feld nicht, wird aus der Zeichenzahl geschaetzt.
    """

    vektoren: list[list[float]]
    tokens: int


# Grobe Schaetzung, nur als Rueckfallebene. Bewusst niedrig angesetzt (deutscher Fachtext
# tokenisiert dichter als englischer): Sie ueberschaetzt damit den Verbrauch, und eine zu
# langsame Taktung ist harmloser als eine zu schnelle.
_ZEICHEN_JE_TOKEN = 3


async def generate_embeddings(texts: list[str], *, zweck: str = "einbettung") -> EmbeddingStapel:
    """Bettet mehrere Texte in EINER Anfrage ein — Rueckgabe in Eingabereihenfolge.

    Die OpenAI-kompatible API nimmt eine Liste entgegen. Ein Aufruf je Knoten macht aus
    einem Re-Embedding des Bildungsplans (~14.000 Knoten) einen mehrstuendigen Lauf; im
    Stapel sind es Minuten. Aufrufer, die genau einen Text haben, nutzen
    ``generate_embedding``.

    Sehr langer Input wird je Text auf ``EMBEDDING_MAX_CHARS`` gekuerzt — konservativer
    Zeichen-Cap (Zeichen != Token, sicher selbst bei dichter Tokenisierung) gegen 400er bei
    sehr langen Knoten; fuer die semantische Einbettung genuegt der Textanfang.

    Wirft ``httpx.HTTPError`` bei Transportfehlern und ``EmbeddingDimensionError``, wenn die
    gelieferte Vektorbreite nicht zu ``EMBEDDING_DIMENSIONS`` passt (Aufrufer behandeln).
    """
    if not texts:
        return EmbeddingStapel(vektoren=[], tokens=0)

    from app.config import settings
    gekuerzt = [t[: settings.embedding_max_chars] for t in texts]
    payload: dict = {"model": settings.embedding_model, "input": gekuerzt}
    # Nur fuer Modelle, die das Kuerzen unterstuetzen (OpenAI text-embedding-3-*);
    # andere Anbieter quittieren den unbekannten Parameter mit 400.
    if settings.embedding_send_dimensions:
        payload["dimensions"] = settings.embedding_dimensions

    async with httpx.AsyncClient(
        timeout=_batch_timeout(len(gekuerzt)), verify=settings.litellm_verify_ssl
    ) as client:
        response = await _post_mit_wiederholung(client, payload)
        data = response.json()

    # Vor jeder Prüfung der Antwort: Bezahlt ist die Anfrage auch, wenn sie unbrauchbar ist.
    await systemkonto.verbuche(response, zweck=zweck)

    eintraege = data.get("data") or []
    if len(eintraege) != len(gekuerzt):
        # Ein unvollstaendiger Stapel darf NICHT teilweise verarbeitet werden: Ohne
        # 1:1-Zuordnung waere unklar, welcher Vektor zu welchem Knoten gehoert.
        raise EmbeddingResponseError(
            f"Modell '{settings.embedding_model}' lieferte {len(eintraege)} Vektoren fuer "
            f"{len(gekuerzt)} Texte."
        )

    # NACH `index` sortieren, wo es ihn gibt — nicht auf die Listenreihenfolge vertrauen.
    # Ein vertauschter Vektor faellt nirgends auf: Er wirft keinen Fehler, er macht die
    # semantische Suche still schlechter.
    indizes = [e.get("index") for e in eintraege]
    if all(isinstance(i, int) for i in indizes):
        if sorted(indizes) != list(range(len(gekuerzt))):
            raise EmbeddingResponseError(
                f"Modell '{settings.embedding_model}' lieferte unerwartete Indizes: "
                f"{indizes!r} fuer {len(gekuerzt)} Texte."
            )
        eintraege = sorted(eintraege, key=lambda e: e["index"])
    elif any(isinstance(i, int) for i in indizes):
        # Teils mit, teils ohne — hier laesst sich nicht entscheiden, was gilt.
        raise EmbeddingResponseError(
            f"Modell '{settings.embedding_model}' lieferte teils indizierte, teils "
            f"unindizierte Eintraege: {indizes!r}"
        )
    elif len(eintraege) > 1:
        # Kein `index` vorhanden: Die Listenreihenfolge ist das einzig Verfuegbare.
        logger.warning(
            "Embedding-Antwort von '%s' ohne `index` — Zuordnung folgt der "
            "Listenreihenfolge.", settings.embedding_model,
        )

    expected = settings.embedding_dimensions
    vektoren = [e["embedding"] for e in eintraege]
    for vektor in vektoren:
        if len(vektor) != expected:
            # Frueh und mit klarer Ansage abbrechen. Ohne diese Pruefung scheitert erst der
            # DB-Insert mit einer pgvector-Fehlermeldung, die die Ursache nicht nennt.
            raise EmbeddingDimensionError(
                f"Modell '{settings.embedding_model}' liefert {len(vektor)} Dimensionen, "
                f"erwartet werden {expected}. EMBEDDING_DIMENSIONS und die Spaltenbreite von "
                f"context_nodes.embedding pruefen (Migration + Re-Embedding noetig)."
            )

    tokens = ((data.get("usage") or {}).get("total_tokens")) or 0
    if not tokens:
        tokens = sum(len(t) for t in gekuerzt) // _ZEICHEN_JE_TOKEN
    return EmbeddingStapel(vektoren=vektoren, tokens=int(tokens))


async def generate_embedding(text: str, *, zweck: str = "einbettung") -> list[float]:
    """Ruft das konfigurierte Embedding-Modell ueber den LiteLLM-Proxy auf.

    Konsistent mit dem Chat-Pfad: Das Backend spricht den LiteLLM-Proxy ausschliesslich
    ueber HTTP an (kein litellm-SDK), OpenAI-kompatibel. Modellname, Input-Cap und
    erwartete Vektorbreite kommen aus den Settings; Proxy-URL/SSL ebenso, der
    Schluessel aus ``systemkonto.schluessel()``.

    Einzelaufruf — fuer mehrere Texte ``generate_embeddings`` verwenden.
    """
    return (await generate_embeddings([text], zweck=zweck)).vektoren[0]


async def enqueue_embedding_job(node_id: UUID, db: AsyncSession) -> None:
    """Generiert sofort ein Embedding fuer einen einzelnen neu angelegten Knoten.

    Wird nach dem INSERT eines neuen Knotens via API aufgerufen.
    Fehler werden geloggt aber nicht weitergeworfen (Embedding ist kein kritischer Pfad).
    """
    from app.config import settings
    if not settings.embeddings_enabled:
        return
    node = await db.get(ContextNode, node_id)
    if node is None:
        return
    if node.content_type not in EMBEDDING_CONTENT_TYPES:
        return
    from app.context import aliase as aliase_modul

    node_aliase = await aliase_modul.lade(db, node_id) if braucht_aliase(node) else []
    if not traegt_substanz(node, node_aliase):
        # Noch nichts einzubetten außer dem Titel — beim nächsten Backfill erneut prüfen.
        return
    try:
        text = _build_embedding_input(node, node_aliase)
        embedding = await generate_embedding(text)
        werte: dict = {"embedding": embedding}
        # Eine Fehlermarke aus einem früheren Versuch fällt mit dem Erfolg weg — wie im
        # Backfill (`embedding_backfill_service`). Bis 0.46 blieb sie hier stehen.
        if (node.metadata_ or {}).get("embedding_error") is not None:
            werte["metadata_"] = {k: v for k, v in node.metadata_.items() if k != "embedding_error"}
        await db.execute(
            update(ContextNode)
            .where(ContextNode.id == node_id)
            .values(**werte, **ohne_aenderungsstempel())
        )
        await db.commit()
    except Exception as exc:
        logger.error(f"Embedding-Fehler fuer Knoten {node_id}: {exc}")
        # Als Core-Update, nicht als Attributzuweisung: Die Fehlermarke ist abgeleitet,
        # und nur so lässt sich `onupdate` unterdrücken (bei der ORM-Zuweisung feuert es,
        # weil ein gleich gebliebener Wert die Spalte nicht in das SET aufnimmt).
        await db.execute(
            update(ContextNode)
            .where(ContextNode.id == node_id)
            .values(
                metadata_={**node.metadata_, "embedding_error": str(exc)},
                **ohne_aenderungsstempel(),
            )
        )
        await db.commit()


def eingabe_ohne_aliase(node: ContextNode) -> str | None:
    """:func:`einbettungstext` für Typen, die keine Aliase einbetten — ohne Abfrage.

    Für den Vergleich vor und nach einer Änderung (:func:`vektor_veraltet`). Ein Typ mit
    Aliasen im Eingabetext bekäme hier den falschen Text; er wird abgewiesen statt still
    falsch verglichen.
    """
    if braucht_aliase(node):
        raise ValueError(f"{node.content_type} bettet Aliase ein — einbettungstext mit Aliasen rufen")
    return einbettungstext(node, [])


def _verwerfen_wenn_geaendert(node: ContextNode, vorher: str | None, jetzt: str | None) -> bool:
    if jetzt == vorher:
        return False
    node.embedding = None
    return True


def vektor_veraltet(node: ContextNode, vorher: str | None) -> bool:
    """Hat eine Änderung den Eingabetext verschoben? Dann wird der Vektor verworfen. → ob ja

    Bis 0.17 zog kein Planungsweg den Vektor nach: Eine Stunde behielt den Vektor ihres
    ersten Backfills, und was danach an Begriffen, Kompetenzen oder Reflexion dazukam, war
    für die Suche unsichtbar. Für Typen mit Aliasen im Eingabetext (die Wege über
    ``/context/nodes``): :func:`vektor_veraltet_mit_aliasen`.

    Aufruf: ``vorher = eingabe_ohne_aliase(node)`` vor der Änderung, diese Funktion vor dem
    Commit, :func:`enqueue_embedding_job` danach, wenn sie ``True`` lieferte. Gleicher Text,
    kein Modellaufruf: Eine geänderte Phase berührt den Vektor einer Stunde nicht.

    ⚠️ **Verworfen, nicht bloß neu gerechnet.** Scheitert das sofortige Einbetten, holt der
    nächtliche Backfill den Knoten nach — er nimmt nur Knoten ohne Vektor; ein alter bliebe
    für immer stehen. Und hat der Knoten keine Substanz mehr (alle Begriffe entfernt), steht
    er danach ohne Vektor da statt mit dem alten.
    """
    return _verwerfen_wenn_geaendert(node, vorher, eingabe_ohne_aliase(node))


async def eingabe_mit_aliasen(db: AsyncSession, node: ContextNode) -> str | None:
    """:func:`einbettungstext` samt Aliasen, wo der Typ sie einbettet (`methode`, `operator`).

    Liest die Aliase aus der Sitzung — nach ``aliase.setze`` also schon die neuen.
    """
    from app.context import aliase as aliase_modul

    aliase = await aliase_modul.lade(db, node.id) if braucht_aliase(node) else []
    return einbettungstext(node, aliase)


async def vektor_veraltet_mit_aliasen(db: AsyncSession, node: ContextNode, vorher: str | None) -> bool:
    """:func:`vektor_veraltet` für jeden Typ — ``vorher`` aus :func:`eingabe_mit_aliasen`."""
    return _verwerfen_wenn_geaendert(node, vorher, await eingabe_mit_aliasen(db, node))
