"""Prüft, ob eine LiteLLM-Konfiguration die Anforderungen der Plattform erfüllt.

Hintergrund: Mehrere Dinge brechen **still**, wenn die Proxy-Config unvollständig ist — man
merkt es erst Wochen später an der Kostenstatistik oder an fehlenden Werkzeugen:

* **Fehlende Preise** → SpendLogs melden 0 → EUR-Budgets, 429-Enforcement, `/budget` und
  `/statistics/costs` laufen ins Leere. Betrifft jedes Modell, das LiteLLM nicht aus seiner
  eingebauten Preistabelle kennt — also alles, was als `openai/<id>` mit eigener `api_base`
  läuft (IONOS, OVH, lokale Server).
* **Fehlendes `supports_function_calling`** → der Tool-Loop hängt Werkzeuge entweder gar
  nicht an oder schickt sie an ein Modell, das sie nicht kann.
* **Fehlendes `mode`** → Bildmodelle tauchen in der Freigabe-Matrix nicht auf.
* **Modellnamen in der `.env`, die der Proxy nicht kennt** → 400er ohne erkennbare Ursache.

Die Prüflogik ist bewusst frei von I/O, damit sie ohne laufenden Proxy testbar ist;
`scripts/check_litellm_config.py` holt die Daten und ruft sie auf.
"""

from dataclasses import dataclass
from typing import Any, Iterable

ERROR = "error"
WARNING = "warning"
INFO = "info"


@dataclass(frozen=True)
class Finding:
    level: str
    message: str


def _entries_by_name(model_infos: Iterable[dict]) -> dict[str, dict]:
    """`/model/info`-Einträge nach `model_name`; bei Dubletten gewinnt der erste."""
    out: dict[str, dict] = {}
    for entry in model_infos:
        name = (entry or {}).get("model_name")
        if name and name not in out:
            out[name] = entry
    return out


def _info(entry: dict) -> dict:
    return (entry or {}).get("model_info") or {}


def _has_price(info: dict, *keys: str) -> bool:
    """Mindestens einer der Preis-Schlüssel ist gesetzt und > 0."""
    return any(isinstance(info.get(k), (int, float)) and info[k] > 0 for k in keys)


def _waehrung(settings: Any) -> str:
    """Die Einheit, in der die Preise der LiteLLM-Config stehen.

    Ein fest verdrahtetes „$" hat am 30.08.2026 eine Fehlersuche in die Irre geführt: Die
    Meldung behauptete Dollar, die Anlage lief auf Euro, und zwei abweichende Zahlen
    wirkten dadurch wie derselbe Betrag in zwei Währungen.
    """
    roh = str(getattr(settings, "litellm_price_currency", "USD")).strip().upper()
    return "€" if roh == "EUR" else "$"


def _waehrungsverdacht(a: float, b: float) -> str:
    """Zusatz, wenn zwei Preise sich ungefähr wie Euro und Dollar verhalten.

    Genau dieser Fall ist auf Produktion aufgetreten (0,0131 gegen 0,0152 — Verhältnis
    1,16). Ohne den Hinweis liegt die Deutung „ist doch dasselbe in zwei Währungen" nahe;
    sie ist aber falsch, weil beide Stellen dieselbe Einheit führen müssen.
    """
    if a <= 0 or b <= 0:
        return ""
    verhaeltnis = max(a, b) / min(a, b)
    if not 1.02 <= verhaeltnis <= 1.40:
        return ""
    return (
        f" ⚠️ Das Verhältnis der beiden Zahlen ({verhaeltnis:.2f}) liegt im Bereich eines "
        f"Wechselkurses — vermutlich steht eine der beiden in Euro und die andere in "
        f"Dollar. Beide müssen die Einheit aus LITELLM_PRICE_CURRENCY führen."
    )


def _dokumentierter_bildpreis(info: dict) -> float | None:
    """Der in `model_info` **notierte** Bildpreis, oder None.

    ``input_cost_per_image`` ist der einzige Schlüssel, den LiteLLMs Bild-Kostenrechner
    kennt (neben ``input_cost_per_pixel``). Wirksam wird er dort ohnehin nicht — für Bilder
    zählt allein ``IMAGE_PRICES``. Er steht in der Config als Dokumentation und wird nur
    dagegen abgeglichen.
    """
    wert = info.get("input_cost_per_image")
    return float(wert) if isinstance(wert, (int, float)) and wert > 0 else None


def _anbieter_id(entry: dict) -> str:
    """`litellm_params.model` eines Eintrags, z. B. ``openai/black-forest-labs/FLUX.2-klein-4B``."""
    return str((entry or {}).get("litellm_params", {}).get("model", ""))


def _preis_aus_image_prices(entry: dict, image_prices: dict[str, Any]) -> float | None:
    """Der für dieses Bildmodell **wirksame** Preis aus ``IMAGE_PRICES``, oder None.

    Die Schlüssel dort sind Anbieter-IDs **ohne** Provider-Präfix
    (``black-forest-labs/FLUX.2-klein-4B``), in der Config steht aber
    ``openai/black-forest-labs/FLUX.2-klein-4B``. Statt eine Liste bekannter Provider zu
    pflegen, werden beide Schreibweisen probiert — die Anbieter-ID enthält selbst häufig
    einen Schrägstrich, eine Zerlegung nach dem ersten wäre also nicht eindeutig.
    """
    ziel = _anbieter_id(entry)
    if not ziel:
        return None
    for schluessel in (ziel, ziel.partition("/")[2]):
        if schluessel and schluessel in image_prices:
            wert = image_prices[schluessel]
            return float(wert) if isinstance(wert, (int, float)) else None
    return None


def check_config(
    model_infos: list[dict],
    settings: Any,
    bildarten: Iterable[Any] | None = None,
    image_prices: dict[str, Any] | None = None,
) -> list[Finding]:
    """Gleicht die Proxy-Konfiguration gegen die `.env` und die Anforderungen ab.

    `model_infos` sind die Roh-Einträge aus `GET /model/info`. Gibt eine Liste von Funden
    zurück — leer heißt: alles, was ohne Live-Aufruf prüfbar ist, stimmt.

    `bildarten` sind die konfigurierten Bildarten (aus ``config/image_models.yaml`` bzw. der
    Synthese). Ohne Angabe werden sie geladen; Tests reichen sie durch, um ohne Datei zu
    prüfen.

    `image_prices` ist der geparste Inhalt von ``IMAGE_PRICES``, oder **None = unbekannt**.
    Die Variable wird vom **Proxy** gelesen, nicht vom Backend — läuft er auf einem anderen
    Host, ist sie hier nicht sichtbar, und das ist kein Fehler, sondern eine Prüfung, die
    dort stattfinden muss.
    """
    entries = _entries_by_name(model_infos)
    findings: list[Finding] = []

    if not entries:
        return [Finding(ERROR, "Der Proxy meldet keine Modelle (`model_list` leer?).")]

    if bildarten is None:
        from app.chat.image_models import alle_bildarten  # lokal: kein Import-Zyklus
        bildarten = alle_bildarten()
    bildarten = list(bildarten)
    bildart_modelle = {b.modell for b in bildarten}

    # ── 1. Kennen wir die in der .env genannten Modelle überhaupt? ────────────────────
    # IMAGE_DEFAULT_MODEL steht hier nicht mehr: Bildmodelle kommen aus den Bildarten
    # (Prüfung 7) — ohne eigene Datei ist das genau eine Bildart aus ebendieser Variable.
    configured = [
        ("CHAT_DEFAULT_MODEL", settings.chat_default_model, True),
        ("TITLE_MODEL", settings.title_model, False),
        ("PLANUNG_MODEL", getattr(settings, "planung_model", ""), False),
        # `getattr`: optional und erst seit 0.18 — Aufrufer mit eigenem, verkürztem
        # Settings-Objekt (Tests, Werkzeuge) kennen es nicht.
        ("BEGRIFFE_MODEL", getattr(settings, "begriffe_model", ""), False),
        ("EMBEDDING_MODEL", settings.embedding_model, True),
    ]
    for var, name, required in configured:
        if not name:
            if required:
                findings.append(Finding(ERROR, f"{var} ist nicht gesetzt."))
            continue
        if name not in entries:
            findings.append(Finding(
                ERROR,
                f"{var}='{name}' kommt in der LiteLLM-Config nicht vor. "
                f"Verfügbar: {', '.join(sorted(entries))}",
            ))

    # ── 2. Preise — sonst Spend = 0 und die Budgets greifen nicht ─────────────────────
    # Die Modalität kommt aus `model_info.mode`; fehlt sie, leiten wir sie aus der Rolle in
    # der `.env` ab. Sonst würde ein Embedding-Modell ohne `mode` zusätzlich für einen
    # fehlenden `output_cost_per_token` gerügt — den es gar nicht gibt. Das fehlende `mode`
    # selbst meldet Prüfung 4.
    role_modes: dict[str, str] = {settings.embedding_model: "embedding"}
    for modell in bildart_modelle:
        role_modes[modell] = "image_generation"
    for name, entry in sorted(entries.items()):
        info = _info(entry)
        mode = info.get("mode") or role_modes.get(name)
        # Lokal betriebene Modelle kosten nichts — fehlende Preise sind dort kein Fund,
        # sondern der Normalfall. Erkannt am **Anbieter**, nicht am Modellnamen: Wie eine
        # Schule ihren lokalen Eintrag nennt, ist ihre Sache. (Die Plattform liefert seit
        # 08/2026 keinen lokalen Fallback mehr mit; wer einen betreibt, tut das selbst.)
        #
        # Bewusst eng gefasst: Ein OpenAI-**kompatibler** Anbieter ist nicht automatisch
        # kostenlos — IONOS und Mistral laufen genau so. Sie hier mit auszunehmen hieße,
        # ihre fehlenden Preise zu verschweigen; und das ist der Fehler, den diese
        # Prüfung überhaupt finden soll.
        if str(info.get("litellm_provider", "")) == "ollama":
            continue
        if mode == "image_generation":
            # Ob überhaupt bepreist wird, entscheidet allein IMAGE_PRICES (Prüfung 7):
            # LiteLLM löst Bildpreise über seine eingebaute Tabelle auf und liest das
            # `model_info` des Deployments dabei nicht (gemessen 28.08.2026). Hier wird
            # deshalb nur geprüft, dass beide Stellen dasselbe sagen — die Config-Vorlagen
            # verlangen das ausdrücklich, und ein Auseinanderlaufen führt dazu, dass man
            # den falschen Wert für bare Münze nimmt.
            if info.get("output_cost_per_image") is not None and not info.get(
                "input_cost_per_image"
            ):
                findings.append(Finding(
                    WARNING,
                    f"'{name}': `output_cost_per_image` kennt LiteLLMs Bild-Kostenrechner "
                    f"nicht — er liest `input_cost_per_image` (bzw. `input_cost_per_pixel`).",
                ))
            dokumentiert = _dokumentierter_bildpreis(info)
            if image_prices is not None and dokumentiert is not None:
                wirksam = _preis_aus_image_prices(entry, image_prices)
                if wirksam is not None and abs(wirksam - dokumentiert) > 1e-9:
                    einheit = _waehrung(settings)
                    findings.append(Finding(
                        WARNING,
                        f"'{name}': model_info nennt {dokumentiert} {einheit}/Bild, "
                        f"IMAGE_PRICES {wirksam} {einheit}/Bild. Gebucht wird "
                        f"IMAGE_PRICES — beide Stellen gleich halten, sonst führt die "
                        f"Config in die Irre."
                        + _waehrungsverdacht(dokumentiert, wirksam),
                    ))
            continue
        if mode == "embedding":
            if not _has_price(info, "input_cost_per_token"):
                findings.append(Finding(
                    WARNING,
                    f"'{name}': kein input_cost_per_token — Embedding-Kosten "
                    f"erscheinen als 0.",
                ))
            continue
        if not _has_price(info, "input_cost_per_token", "input_cost_per_second"):
            findings.append(Finding(
                ERROR,
                f"'{name}': kein input_cost_per_token. Der Spend bleibt 0, damit greifen "
                f"Budget-Tiers und das 429-Enforcement nicht. "
                f"Umrechnung: Preis pro Mio ÷ 1_000_000.",
            ))
        if not _has_price(info, "output_cost_per_token", "output_cost_per_second"):
            findings.append(Finding(
                ERROR, f"'{name}': kein output_cost_per_token (siehe oben)."
            ))

    # ── 3. Tool-Fähigkeit des Standard-Chatmodells ───────────────────────────────────
    chat_name = settings.chat_default_model
    if chat_name in entries:
        fc = _info(entries[chat_name]).get("supports_function_calling")
        if fc is None:
            findings.append(Finding(
                ERROR,
                f"'{chat_name}': supports_function_calling ist nicht gesetzt. Das Backend "
                f"kann die Tool-Fähigkeit dann nicht bestimmen — Wissensgraph-, Planungs- "
                f"und Bild-Werkzeuge verhalten sich unvorhersehbar.",
            ))
        elif fc is False:
            findings.append(Finding(
                WARNING,
                f"'{chat_name}' kann kein Function-Calling. Assistenten mit Werkzeugen "
                f"brauchen ein anderes Modell.",
            ))

    # ── 4. Modalitäten korrekt markiert ──────────────────────────────────────────────
    embed_name = settings.embedding_model
    if embed_name and embed_name in entries:
        if _info(entries[embed_name]).get("mode") != "embedding":
            findings.append(Finding(
                WARNING,
                f"'{embed_name}': model_info.mode ist nicht 'embedding'. Funktioniert, "
                f"erschwert aber die Trennung der Modalitäten.",
            ))

    # ── 5. Sichtbarkeit im Modellwähler ──────────────────────────────────────────────
    hidden_prefixes = tuple(settings.model_picker_hidden_prefixes)
    hidden = sorted(n for n in entries if hidden_prefixes and n.startswith(hidden_prefixes))
    pickable = sorted(n for n in entries if n not in hidden)
    findings.append(Finding(
        INFO, f"Im Modellwähler sichtbar: {', '.join(pickable) or '— keine —'}"
    ))
    if hidden:
        findings.append(Finding(INFO, f"Ausgeblendet: {', '.join(hidden)}"))

    for var, name, beispiel in (("TITLE_MODEL", settings.title_model, "system-titel"),
                                ("BEGRIFFE_MODEL", getattr(settings, "begriffe_model", ""), "system-begriffe")):
        if name and name in pickable:
            findings.append(Finding(
                WARNING,
                f"{var}='{name}' erscheint im Modellwähler. Es ist nicht "
                f"zur manuellen Auswahl gedacht — mit einem Präfix aus "
                f"MODEL_PICKER_HIDDEN_PREFIXES benennen (z. B. '{beispiel}'). "
                f"Achtung: freigeschaltet bleiben muss es trotzdem.",
            ))

    # ── 6. Platzhalter aus der Vorlage übrig? ────────────────────────────────────────
    for name, entry in sorted(entries.items()):
        target = _anbieter_id(entry)
        if "<" in name or "<" in target or "TODO" in target:
            findings.append(Finding(
                ERROR, f"'{name}': Platzhalter aus der Vorlage nicht ersetzt ({target!r})."
            ))

    # ── 6b. Wandernde Kennungen (`-latest`) ───────────────────────────────────────────
    # Ein `-latest` zeigt auf das jeweils neueste Modell des Anbieters. Er wechselt still —
    # Verhalten und Preis ändern sich, ohne dass sich hier etwas ändert, und die Preistabelle
    # von LiteLLM hinkt hinterher. Anlass (18.11.2026): `mistral-medium-latest` war Medium 3.5
    # (dreifacher Preis), `mistral-large-latest` war Large 4, abgerechnet zum Preis von Large 3.
    for name, entry in sorted(entries.items()):
        target = _anbieter_id(entry)
        if target.endswith("-latest") or "-latest@" in target:
            findings.append(Finding(
                WARNING,
                f"'{name}': '{target}' ist eine wandernde Kennung — Modell und Preis können "
                "ohne Ankündigung wechseln. Eine feste Version eintragen, mit Preisen.",
            ))

    # ── 7. Bildarten gegen die Proxy-Config ──────────────────────────────────────────
    # Die Bildarten stehen in einer eigenen Datei; sie kann von der Proxy-Config
    # abdriften, ohne dass es auffällt. Jeder Fund hier ist ein Fall, der erst im
    # Gespräch scheitern würde.
    bild_modelle_im_proxy = sorted(
        n for n, e in entries.items() if _info(e).get("mode") == "image_generation"
    )
    for b in bildarten:
        if b.modell not in entries:
            findings.append(Finding(
                ERROR,
                f"Bildart '{b.id}' verweist auf '{b.modell}', das die LiteLLM-Config nicht "
                f"kennt. Bildmodelle im Proxy: "
                f"{', '.join(bild_modelle_im_proxy) or '— keine —'}",
            ))
            continue
        eintrag = entries[b.modell]
        if _info(eintrag).get("mode") != "image_generation":
            findings.append(Finding(
                ERROR,
                f"Bildart '{b.id}': '{b.modell}' trägt kein model_info.mode = "
                f"'image_generation'. Das Modell taucht dadurch in der Bild-Freigabe-Matrix "
                f"nicht auf und lässt sich für kein Team freischalten.",
            ))
        if image_prices is None:
            continue
        if _preis_aus_image_prices(eintrag, image_prices) is None:
            findings.append(Finding(
                WARNING,
                f"Bildart '{b.id}': '{_anbieter_id(eintrag) or b.modell}' fehlt in "
                f"IMAGE_PRICES — jedes Bild dieser Bildart wird mit 0,00 $ gebucht und "
                f"läuft am EUR-Budget vorbei. Für Bilder greift **nur** IMAGE_PRICES; "
                f"ein Preis unter model_info bleibt wirkungslos.",
            ))

    if image_prices is None:
        findings.append(Finding(
            INFO,
            "IMAGE_PRICES ist hier nicht lesbar — die Bildpreise wurden nicht geprüft. "
            "Die Variable liest der LiteLLM-Proxy; läuft er auf einem anderen Host, dort "
            "nachsehen.",
        ))

    verwaist = [n for n in bild_modelle_im_proxy if n not in bildart_modelle]
    if verwaist:
        findings.append(Finding(
            INFO,
            f"Bildmodelle ohne Bildart: {', '.join(verwaist)}. Sie lassen sich freischalten, "
            f"werden aber von keinem Assistenten genutzt — Eintrag in "
            f"config/image_models.yaml fehlt.",
        ))

    findings.extend(_pruefe_mistral_region(entries, settings))
    findings.extend(_pruefe_waehrung(entries, settings))
    findings.extend(_pruefe_einheitenskala(entries, settings))
    return findings


# Mistrals Adresse mit Zusage zur Verarbeitung in EU/EFTA (Päckchen BO, 29.11.2026).
MISTRAL_EU_HOST = "api.eu.mistral.ai"

# Anbieter, unter denen ein Eintrag mit eigener `api_base` ein fremdes, OpenAI-kompatibles
# Backend anspricht (IONOS, OVH, vLLM). LiteLLMs Preisliste kennt deren Modelle nicht, die
# Preise stehen also in der Config. Ein eigener Anbieter wie `mistral` bleibt dagegen auch
# mit eigener `api_base` in der Liste — dort kann ein Preis von LiteLLM stammen.
_OPENAI_KOMPATIBEL = {"openai", "hosted_vllm"}


def _anbieter(entry: dict) -> str:
    """Der LiteLLM-Anbieter eines Eintrags: aus `model_info`, sonst das Präfix des Modells."""
    anbieter = str(_info(entry).get("litellm_provider") or "")
    if anbieter:
        return anbieter
    modell = _anbieter_id(entry)
    return modell.split("/", 1)[0] if "/" in modell else ""


def _api_base(entry: dict) -> str:
    return str(((entry or {}).get("litellm_params") or {}).get("api_base") or "")


def _je_mio(wert: Any) -> str:
    if not isinstance(wert, (int, float)) or wert <= 0:
        return "–"
    return f"{wert * 1_000_000:.4g}".replace(".", ",")


def _pruefe_mistral_region(entries: dict, settings: Any) -> list[Finding]:
    """Läuft Mistral über die EU-Adresse, und stehen die Preise mit Aufschlag da?

    Ohne EU-Adresse gibt es keine Zusage zum Ort der Verarbeitung. Mit ihr verlangt Mistral
    den 1,1-fachen Listenpreis, auch für gelesene Cache-Tokens; LiteLLMs Preisliste führt den
    Listenpreis. Ob ein Preis aus der Config oder aus der Liste stammt, verrät `/model/info`
    nicht — es führt beides zusammen. Deshalb nur ein Hinweis mit den wirksamen Preisen, den
    ein Mensch gegen die Preisliste hält.
    """
    findings: list[Finding] = []
    einheit = _waehrung(settings)
    for name, entry in sorted(entries.items()):
        if _anbieter(entry) != "mistral":
            continue
        if MISTRAL_EU_HOST not in _api_base(entry):
            findings.append(Finding(
                WARNING,
                f"'{name}': Mistral ohne EU-Adresse — Verarbeitung ohne Zusage zum Ort. "
                f"`api_base: https://{MISTRAL_EU_HOST}/v1` am Eintrag setzen und die Preise "
                f"×1,1 eintragen (`MISTRAL_API_BASE` wirkt nicht für Embeddings).",
            ))
            continue
        info = _info(entry)
        findings.append(Finding(
            INFO,
            f"'{name}' (Mistral EU): wirksame Preise je Mio. Tokens — Eingabe "
            f"{_je_mio(info.get('input_cost_per_token'))}, Ausgabe "
            f"{_je_mio(info.get('output_cost_per_token'))}, Cache "
            f"{_je_mio(info.get('cache_read_input_token_cost'))} {einheit}. Erwartet: "
            f"Listenpreis ×1,1, auch für den Cache. LiteLLMs Liste kennt den Aufschlag "
            f"nicht; ob ein Preis aus der Config stammt, ist hier nicht erkennbar.",
        ))
    return findings


# Die Referenznachricht steht in `app/litellm/modell_eigenschaften.py` — dieselbe Größe
# schätzt dort den Preis im Modellwähler. Zwei Referenzen hießen zwei Zahlen, die
# auseinanderlaufen; re-exportiert, damit Aufrufer sie hier weiterhin finden.
from app.litellm.modell_eigenschaften import REFERENZ_NACHRICHT  # noqa: E402


def _pruefe_einheitenskala(entries: dict, settings: Any) -> list[Finding]:
    """Trägt die Einheit (1/10 000 €) noch, oder sind die Modelle zu billig geworden?

    **Warum hier und nicht beim Start.** Die Skala driftet, wenn sich **Preise** ändern —
    also genau dann, wenn jemand die `model_list` anfasst und dieses Skript ohnehin läuft.
    Beim Start bräuchte die Prüfung einen Live-Aufruf zum Proxy; ist der langsam oder aus,
    bliebe sie stumm — ausgerechnet nach einer Konfigurationsänderung.

    Gemeldet wird, wenn eine mediane Nachricht beim **günstigsten** Chat-Modell unter eine
    Einheit fällt. Dann zeigt die Oberfläche dort Nachkommastellen; das ist kein Fehler,
    aber der Zeitpunkt, den Faktor in `budget_tiers.yaml` nachzuziehen.
    """
    from app.budget.tiers import einheiten_je_euro

    ein, aus = REFERENZ_NACHRICHT
    faktor = einheiten_je_euro()
    # Der tagesaktuelle Kurs steht in der Datenbank; für eine Größenordnungsprüfung
    # genügt der Fallback — ein paar Prozent Kursdifferenz entscheiden nicht darüber,
    # ob eine Nachricht unter eine Einheit fällt.
    kurs = float(getattr(settings, "exchange_rate_fallback", 1.10) or 1.10)

    # Nur Modelle, deren Kosten jemand **je Nachricht sieht** — also die im Modellwähler
    # sichtbaren. `system-titel` ist um Größenordnungen billiger und erzeugt nur
    # Konversationstitel; als „günstigstes Modell" löste er die Prüfung dauerhaft aus,
    # ohne dass an der Anzeige etwas dran wäre.
    versteckt = tuple(getattr(settings, "model_picker_hidden_prefixes", None) or ())
    guenstigste: tuple[float, str] | None = None
    for name, eintrag in entries.items():
        info = eintrag.get("model_info") or {}
        if (info.get("mode") or "") == "embedding" or "embed" in name:
            continue
        if versteckt and name.startswith(versteckt):
            continue
        preis_ein = info.get("input_cost_per_token")
        if not preis_ein:
            continue
        usd = ein * preis_ein + aus * (info.get("output_cost_per_token") or 0.0)
        if guenstigste is None or usd < guenstigste[0]:
            guenstigste = (usd, name)

    if guenstigste is None:
        return []
    usd, name = guenstigste
    einheiten = usd / kurs * faktor
    if einheiten >= 1:
        return []
    return [Finding(
        WARNING,
        f"Die Kosten-Einheit ist zu grob geworden: Eine mediane Nachricht kostet beim "
        f"günstigsten Modell '{name}' nur noch {einheiten:.2f} Einheiten "
        f"(Faktor {faktor} je Euro). Unter einer Einheit zeigt die Oberfläche "
        f"Nachkommastellen. Erwägen Sie, `einheiten_je_euro` in budget_tiers.yaml "
        f"anzuheben — gespeichert wird in USD, alte Angaben bleiben also richtig.",
    )]


def _pruefe_waehrung(entries: dict, settings: Any) -> list[Finding]:
    """Passen die Preise zur eingestellten Preiswährung?

    Zu prüfen ist das, weil eine Verwechslung **nichts** zum Absturz bringt: Budgets
    greifen weiter, Statistiken sehen plausibel aus — nur um den Kursfaktor daneben, und
    zwar dauerhaft.

    LiteLLMs Preisliste ist **durchgängig USD**. Steht die Plattform auf Euro-Preisen,
    rechnet jeder Eintrag, dessen Preis aus der Liste kommen kann, in der falschen Einheit.

    Selbst bepreist ist sicher nur ein Eintrag, der ein OpenAI-kompatibles Fremd-Backend
    anspricht (`openai/…` mit eigener `api_base`: IONOS, OVH, lokale Server) — die Liste
    kennt dessen Modelle nicht. Ein eigener Anbieter wie `mistral` bleibt auch mit eigener
    `api_base` (EU-Adresse) in der Liste. Bis 29.11.2026 galt jede `api_base` als „selbst
    bepreist"; damit fiel Mistral EU aus dieser Prüfung.
    """
    if str(getattr(settings, "litellm_price_currency", "USD")).strip().upper() != "EUR":
        return []

    fremdbepreist = sorted(
        name for name, entry in entries.items()
        if not (_api_base(entry) and _anbieter(entry) in _OPENAI_KOMPATIBEL)
        # Lokale Modelle kosten nichts — Währung ist dort gegenstandslos.
        and _anbieter(entry) != "ollama"
    )
    if not fremdbepreist:
        return []

    return [Finding(
        WARNING,
        f"LITELLM_PRICE_CURRENCY=EUR, aber diese Modelle können ihre Preise aus LiteLLMs "
        f"Preisliste beziehen, die in **USD** geführt wird: {', '.join(fremdbepreist)}. "
        f"Entweder `input_cost_per_token` / `output_cost_per_token` (und "
        f"`cache_read_input_token_cost`) dort ausdrücklich in Euro eintragen, oder die Plattform "
        f"auf USD-Preise stellen. Sonst weicht die Kostenrechnung dauerhaft um den "
        f"Wechselkurs ab, ohne dass etwas fehlschlägt.",
    )]
