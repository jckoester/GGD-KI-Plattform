"""Knoten-Taxonomie: valide category × content_type-Kombinationen und Lifecycle-Defaults.

Lädt aus `taxonomy.yaml` **neben dieser Datei** als Single Source of Truth.

⚠️ **`taxonomy.yaml` ist eine Systemdatei, keine Betreiber-Konfiguration** (ADR-018,
Nachtrag 02.09.2026). Sie lag bis dahin in `config/` — dort wird sie im Betrieb als
ganzes Verzeichnis in den Container gemountet, war also die Datei auf dem Host und
neben `auth.yaml` zum Bearbeiten eingeladen. Hier gehört sie zum Abbild und ist im
Betrieb nicht mehr erreichbar.

Ein Teil der Tabellen hier wird aus ihr abgeleitet und kann gar nicht abweichen; ein
anderer Teil (`VALID_UNTIL_DEFAULTS_DAYS`, die Rollenboni) wird **von Hand** gepflegt
und driftet lautlos, wenn ein Typ dazukommt oder verschwindet. Gegen genau diese Drift
läuft beim Start `taxonomy_check.py`.
"""

from datetime import date
from pathlib import Path
from typing import Final
import yaml
import os

# `TAXONOMY_PATH` bleibt als Override bestehen — Tests laden damit eine abgewandelte
# Fassung. In `docker-compose.yml` steht die Variable bewusst **nicht** mehr: Ein
# gemounteter Pfad wäre genau die Hintertür, die der Umzug schließt.
_taxonomy_path = Path(
    os.environ.get("TAXONOMY_PATH")
    or Path(__file__).resolve().parent / "taxonomy.yaml"
)


def _load() -> dict:
    with open(_taxonomy_path, encoding="utf-8") as f:
        return yaml.safe_load(f)


_data = _load()

# dict[category_key, list[content_type_key]]
VALID_CONTENT_TYPES: Final[dict[str, list[str]]] = {
    cat: [ct["key"] for ct in info["content_types"]]
    for cat, info in _data["categories"].items()
}

# frozenset[content_type_key] — identisch mit SCOPE_ANCHOR_CONTENT_TYPES in frontend
VALID_SCOPE_ANCHOR_TYPES: Final[frozenset[str]] = frozenset(
    ct["key"]
    for cat_info in _data["categories"].values()
    for ct in cat_info["content_types"]
    if ct.get("scope_anchor")
)

# dict[content_type_key, category_key] — für schnelle Rückwärtssuche
CONTENT_TYPE_TO_CATEGORY: Final[dict[str, str]] = {
    ct["key"]: cat
    for cat, info in _data["categories"].items()
    for ct in info["content_types"]
}

# dict[category, color_token] für Frontend-Icons
CATEGORY_COLORS: Final[dict[str, str]] = {
    cat: info["color"]
    for cat, info in _data["categories"].items()
}

# Importierte Bildungsplan-/Curriculum-Typen — aus der freien /knowledge-Liste
# ausgeschlossen (C2). Verwendet wird die Liste bislang nur im Frontend
# (`generate_taxonomy.py` → `BP_CURRICULUM_CONTENT_TYPES`); hier steht sie, damit die
# Startprüfung sie gegen die Typenliste halten kann.
BP_CURRICULUM_CONTENT_TYPES: Final[tuple[str, ...]] = tuple(
    _data.get("bp_curriculum_content_types") or ()
)

# Unterrichtsplanung (0.40): nicht in den Listen und der Suche der Bibliothek. Der Chat sucht
# sie weiter — den Ausschluss wünscht nur die Suchseite (Profil der Suche, `context/router.py`).
PLANUNG_CONTENT_TYPES: Final[tuple[str, ...]] = tuple(
    _data.get("planung_content_types") or ()
)

# Voreinstellung für valid_until-Offset in Tagen ab heute (None = permanent).
VALID_UNTIL_DEFAULTS_DAYS: Final[dict[str, int | None]] = {
    # document
    "formatierungsvorlage": None,
    "vokabelliste": None,
    "quelltext": None,
    "konvention": None,
    "methodenblatt": None,
    "operatorenblatt": None,
    "praesentation": None,
    # knowledge
    "fachplan": None,
    "leitidee": None,
    "ik_kompetenz": None,
    "pk_gruppe": None,
    "pk_kompetenz": None,
    "leitperspektive": None,
    "leitperspektive_aspekt": None,
    "themengebiet": None,
    "curriculum": None,
    "kapitel": None,
    "lernsequenz": None,
    "methode": None,
    "sozialform": None,
    "operator": None,
    "jahresplan": None,
    # Ruht nach dem Schuljahr über `metadata.schuljahr` (Archiv), läuft nicht ab (BD).
    "verlaufsplan": None,
    "pruefungsanforderung": None,
    # Der Abgleich beim Start ersetzt und archiviert (BI); ein Ablaufdatum hätte nichts zu tun.
    "hilfe_abschnitt": None,
    "lfdb_baustein": None,
    "lfdb_themenblock": None,
    "lfdb_kompetenz": None,
    # Leitlinien der Schule (0.50): gelten, bis die Schule sie archiviert.
    "leitbild": None,
    "leitbild_aspekt": None,
    # artifact — zeitlich begrenzte Inhalte
    "unterrichtseinheit": None,   # Lehrkraft setzt manuell
    "unterrichtsstunde": None,    # Lehrkraft setzt manuell
    "arbeitsblatt": None,         # permanent wiederverwendbar
    "aufgabe": None,              # permanent wiederverwendbar
    "klausur": None,
    "code_beispiel": None,
    "lerntext": None,
    # Schüler-Artefakte: kein Tages-Offset, sondern `valid_until_default:
    # schuljahresende` in der YAML — dieselbe Grenze wie bei Stunde und Einheit.
    # Bis 02.09.2026 standen hier 42 Tage; die Zahl war ein auf fünf Typen
    # verallgemeinertes Beispiel aus ADR-013 („artifact.lernplan → ~6 Wochen") und
    # nie begründet. Sie ist vorläufig — siehe Todo „valid_until-Defaults prüfen".
    "lernplan": None,
    "schuelertext": None,
    "schuelerpraesentation": None,
    "strukturierung": None,
    "feedback_text": None,
    # concept
    "funktion": None,
    "bauteil": None,
    "begriff": None,
    # Ein Stoff läuft nicht ab. Der Eintrag steht hier trotzdem — ein fehlender
    # hieße „nie ablaufen" aus Versehen statt aus Entscheidung (Falle 1).
    "stoffsteckbrief": None,
}
# ⚠️ **Diese Liste wird von Hand gepflegt und deckt jeden content_type ab.** Ein
# fehlender Eintrag fällt sonst nicht auf: `get_valid_until_offset` liefert über
# `.get()` ein `None`, und `None` heißt hier „läuft nie ab" — ein Typ, der eigentlich
# verfallen sollte, bliebe also stillschweigend für immer stehen. Vier Typen fehlten aus
# genau diesem Grund unbemerkt (`begriff`, die drei LFDB-Typen; bei ihnen war „permanent"
# zufällig richtig). `test_context_taxonomy.py` hält die Vollständigkeit jetzt fest.


# Typische read_scope/write_scope-Defaults pro content_type.
# Tuple: (read_scope, write_scope)
SCOPE_DEFAULTS: Final[dict[str, tuple[str, str]]] = {
    ct["key"]: (
        ct["scope_defaults"]["read_scope"],
        ct["scope_defaults"]["write_scope"],
    )
    for cat_info in _data["categories"].values()
    for ct in cat_info["content_types"]
}


#: content_type → Name der lucide-Komponente.
#:
#: Das Backend benutzt sie nicht — es prüft nur, dass **jeder** Typ eine hat. Ohne
#: diese Prüfung fiele ein neuer Typ im Frontend still auf das Kategorie-Symbol
#: zurück; in artefakt-lastigen Listen trüge dann wieder jede Zeile dasselbe.
#: Ob der Name eine echte Komponente ist, entscheidet der Frontend-Build: Der
#: Generator schreibt daraus statische Importe, ein Tippfehler bricht ihn.
ICONS: Final[dict[str, str]] = {
    ct["key"]: ct.get("icon", "")
    for cat_info in _data["categories"].values()
    for ct in cat_info["content_types"]
}

#: category → Name der lucide-Komponente (Rückfall für Knoten ohne content_type).
CATEGORY_ICONS: Final[dict[str, str]] = {
    name: info.get("icon", "") for name, info in _data["categories"].items()
}


def validate_content_type(category: str, content_type: str | None) -> None:
    """Wirft ValueError wenn content_type zur category nicht passt.

    content_type darf None sein (strukturelle Knoten ohne fachliche Rolle).
    """
    if content_type is None:
        return
    valid = VALID_CONTENT_TYPES.get(category)
    if valid is None:
        raise ValueError(f"Unbekannte category: {category!r}")
    if content_type not in valid:
        raise ValueError(
            f"content_type {content_type!r} ist nicht gültig für category {category!r}. "
            f"Erlaubt: {sorted(valid)}"
        )


def get_valid_until_offset(content_type: str | None) -> int | None:
    """Gibt den empfohlenen valid_until-Offset in Tagen zurück (None = permanent)."""
    if content_type is None:
        return None
    return VALID_UNTIL_DEFAULTS_DAYS.get(content_type)


def get_scope_defaults(content_type: str | None) -> tuple[str, str]:
    """Gibt (read_scope, write_scope)-Defaults für content_type zurück.

    Fallback: ('school', 'private') wenn content_type unbekannt oder None.
    """
    if content_type is None:
        return ("school", "private")
    return SCOPE_DEFAULTS.get(content_type, ("school", "private"))


# ── ui_status (ADR-019 F6) ───────────────────────────────────────────────────
#
# `ruhend` heißt: Der Typ erscheint in **keiner** Auswahl — kein Formular, kein Filter,
# keine Such-Facette, keine Material-Liste. Vorhandene Knoten bleiben les-, such- und
# traversierbar; die Schnittstelle nimmt sie weiterhin an. Es ist eine Aussage über die
# Oberfläche, keine Rechteprüfung.
#
# Warum es das braucht: Mehrere Typen stehen seit dem ersten Entwurf in der Taxonomie,
# ohne dass es einen Weg gäbe, so einen Knoten anzulegen. In einer Auswahlliste sind sie
# ein Versprechen, das die Anwendung nicht einlöst. Der Wechsel `ruhend → aktiv` gehört
# zu dem Arbeitspaket, das den Erzeugungsweg baut, und wird in der YAML begründet.
UI_STATUS: Final[dict[str, str]] = {
    ct["key"]: ct.get("ui_status", "aktiv")
    for cat_info in _data["categories"].values()
    for ct in cat_info["content_types"]
}

GUELTIGE_UI_STATUS: Final[frozenset[str]] = frozenset({"aktiv", "ruhend"})

RUHENDE_CONTENT_TYPES: Final[frozenset[str]] = frozenset(
    key for key, status in UI_STATUS.items() if status == "ruhend"
)


def ist_ruhend(content_type: str | None) -> bool:
    """True, wenn der Typ in keiner Auswahlfläche erscheinen soll."""
    return content_type in RUHENDE_CONTENT_TYPES


# ── Sammlungen (AP5a) ────────────────────────────────────────────────────────
#
# Ein Typ mit `collection:`-Block bekommt eine gepflegte Ansicht unter
# `/knowledge/collections/<typ>`. Der Block beschreibt Liste, Filter **und das
# Metadaten-Feldschema** — Letzteres bewusst an derselben Stelle: Der Editor baut sein
# Formular daraus, das Backend prüft damit. Zwei Orte für dieselbe Regel wären genau die
# Drift, die AP1 bei den Ankertypen vorgefunden hat (drei Listen, zwei Meinungen).
COLLECTIONS: Final[dict[str, dict]] = {
    ct["key"]: ct["collection"]
    for cat_info in _data["categories"].values()
    for ct in cat_info["content_types"]
    if ct.get("collection")
}

# Das Metadaten-Feldschema je Typ. Es steht **neben** `collection:`, nicht darin: Ein Typ
# kann Felder haben, ohne eine Sammlungsansicht zu haben. `strukturierung` ruht bis 0.9,
# seine Regel `form: gliederung | mindmap` gilt trotzdem — wäre das Schema unter
# `collection:` eingehängt, verlöre jeder ruhende Typ seine Feldprüfung, ohne dass es
# auffiele. (Beim Bau von AP5a genau so passiert und von zwei Tests gefangen.)
FELD_SCHEMATA: Final[dict[str, dict]] = {
    ct["key"]: ct["felder"]
    for cat_info in _data["categories"].values()
    for ct in cat_info["content_types"]
    if ct.get("felder")
}

# Feldtypen, die das Schema kennt. Bewusst wenige: Jeder weitere braucht eine Eingabe im
# Editor **und** eine Prüfung im Backend — eine Erweiterung ist kein Konfigurationsakt.
GUELTIGE_FELDTYPEN: Final[frozenset[str]] = frozenset({"int", "text", "auswahl", "liste"})

# Spalten- und Filternamen, die nicht aus `felder` kommen, sondern am Knoten selbst
# hängen. Alles andere muss ein Feld sein — sonst zeigte die Liste eine leere Spalte.
# `aliase` steht seit Migration 0057 hier statt in `felder`: Die weiteren Namen sind
# keine Metadaten eines einzelnen Typs mehr, sondern eine Eigenschaft **jedes** Knotens —
# wie Titel oder Status. Die Sammlungen von `methode` und `sozialform` nennen die Spalte
# weiter, sie wird nur woanders herbezogen.
FESTE_SPALTEN: Final[frozenset[str]] = frozenset(
    {"titel", "fach", "status", "geaendert", "aliase"}
)


def collection_config(content_type: str | None) -> dict | None:
    """Die Sammlungs-Konfiguration eines Typs, oder ``None``."""
    return COLLECTIONS.get(content_type or "")


def feld_schema(content_type: str | None) -> dict[str, dict]:
    """Das Metadaten-Feldschema eines Typs (leer, wenn er keins hat)."""
    return FELD_SCHEMATA.get(content_type or "") or {}


def content_ist_pflicht(content_type: str | None) -> bool:
    """Verlangt dieser Typ einen Knotentext?

    Bei `methode` und `begriff` ja: Ohne Text ist der Eintrag nur unter seinem Namen
    auffindbar — sein Embedding-Input bestünde faktisch aus dem Titel, und genau das
    weist `traegt_substanz()` ab.
    """
    return bool(((collection_config(content_type) or {}).get("content") or {}).get("pflicht"))


# content_types mit valid_until_default: schuljahresende — Lifecycle endet am Schuljahresende
SCHULJAHRESENDE_CONTENT_TYPES: Final[frozenset[str]] = frozenset(
    ct["key"]
    for cat_info in _data["categories"].values()
    for ct in cat_info["content_types"]
    if ct.get("valid_until_default") == "schuljahresende"
)


def get_valid_until_schuljahresende(content_type: str | None) -> bool:
    """True wenn der content_type einen Schuljahresende-Lifecycle hat."""
    return content_type in SCHULJAHRESENDE_CONTENT_TYPES


# ── Persönliche Bausteinarten (AP7) ──────────────────────────────────────────
#
# Was eine Person **selbst pflegt** — im Gegensatz zu dem, was Fachschaft, Schule
# oder ein Import verantworten. Trägt die Abgrenzung von „Meine Bausteine"
# (`/knowledge/mine`).
#
# **Abgeleitet, nicht gepflegt.** Der Vorgabewert `write_scope` sagt bereits, wo die
# Pflege liegt; eine zweite Liste daneben liefe irgendwann auseinander. Die
# Ableitung deckt sich ausnahmslos mit der Einteilung in `KS-Knotentyp-Referenz.md`:
# 16 Typen mit Vorgabe `private` = Lehrkraft-Material (K4), Lehrkraft-Planung (K5)
# und Schüler-Artefakte (K6); `global` ist Import (K1), `subject`/`school` sind
# Fachschaft und Schule (K2/K3).
#
# ⚠️ **Der Vorgabewert des Typs, nicht der Scope des Knotens.** Letzterer ist eine
# Nutzerentscheidung — das Anlegeformular bietet `private`/`group`/`subject` zur
# Wahl — und beantwortet „wer darf diesen einen bearbeiten", nicht „was für ein Ding
# ist das". Wer sein Arbeitsblatt mit der Fachschaft teilt, verlöre es sonst von der
# eigenen Seite; ein privat gesetzter Fachbegriff erschiene dort fälschlich.
# ⚠️ **`group_teachers` zählt mit** (24.09.2026). Der Wert kam mit Alembic 0074 für die
# Planungsknoten; sie sind weiterhin **selbst gepflegt**, nur eben von den Lehrkräften
# einer Gruppe gemeinsam statt von einer Person allein. Ohne diese Zeile fielen
# `unterrichtsstunde`, `unterrichtseinheit` und `jahresplan` aus „Meine Bausteine" heraus
# — die Lehrkraft verlöre ihre eigenen Entwürfe von der eigenen Seite. Ein Test hat es
# gefangen; die Zahl der persönlichen Typen bleibt bei 16.
_SELBST_GEPFLEGT: Final[frozenset[str]] = frozenset({"private", "group_teachers"})

PERSOENLICHE_CONTENT_TYPES: Final[frozenset[str]] = frozenset(
    typ for typ, (_read, write) in SCOPE_DEFAULTS.items() if write in _SELBST_GEPFLEGT
)


def ist_persoenlich(content_type: str | None) -> bool:
    """Ob dieser Typ von der einzelnen Person gepflegt wird.

    `None` ist nicht persönlich: Strukturknoten ohne fachliche Rolle gehören
    niemandem im hier gemeinten Sinn.
    """
    return content_type in PERSOENLICHE_CONTENT_TYPES


_VALID_PHASEN_STATUS = frozenset({"geplant", "erledigt", "offen", "gestrichen"})


def validate_unterrichtsstunde_metadata(metadata: dict) -> None:
    """Validiert das metadata-Objekt eines unterrichtsstunde-Knotens.

    Je Phase gilt **dasselbe Schema wie im Planer** (`LessonPhaseItem`): `name` Pflicht,
    `dauer_min` optional (seit 0.13), `prio`, `sozialform`, `methode` und `material` (eine Liste)
    so, wie Planer und Planungsassistent sie schreiben. Dazu `status`, den das Schema
    nicht kennt: optional (Nachbereitung, Kürzung), aber gültig, wenn gesetzt.

    ⚠️ Bis 0.12.0 verlangte diese Funktion ein eigenes, nie gebautes Format — `titel`
    und `status` als Pflicht, `material` als Einzelobjekt. Jede im Planer bearbeitete
    Stunde scheiterte damit über `PATCH /context/nodes` mit 422. Eine Feldliste statt
    zwei: Was der Planer speichern kann, nimmt dieser Weg auch an.

    Wirft ValueError bei Verstößen.
    """
    from pydantic import ValidationError

    # Erst hier: Das Planungsmodul ist ein Nutzer dieser Datei, kein Teil von ihr.
    from app.planning.schemas import LessonPhaseItem

    phasen = metadata.get("phasen", [])
    if not isinstance(phasen, list):
        raise ValueError("metadata.phasen muss eine Liste sein")

    for i, phase in enumerate(phasen):
        prefix = f"phasen[{i}]"
        if not isinstance(phase, dict):
            raise ValueError(f"{prefix} muss ein Objekt sein")
        try:
            LessonPhaseItem.model_validate(phase).validate_prio()
        except ValidationError as exc:
            gruende = "; ".join(
                f"{'.'.join(str(t) for t in fehler['loc'])}: {fehler['msg']}"
                for fehler in exc.errors()
            )
            raise ValueError(f"{prefix}: {gruende}") from None
        except ValueError as exc:
            raise ValueError(f"{prefix}.prio: {exc}") from None

        status = phase.get("status")
        if status is not None and status not in _VALID_PHASEN_STATUS:
            raise ValueError(
                f"{prefix}.status '{status}' ist ungültig. "
                f"Erlaubt: {sorted(_VALID_PHASEN_STATUS)}"
            )


# content_types die ein Embedding erhalten — abgeleitet aus taxonomy.yaml (embedding: true)
EMBEDDING_CONTENT_TYPES: Final[frozenset[str]] = frozenset(
    ct["key"]
    for cat_info in _data["categories"].values()
    for ct in cat_info["content_types"]
    if ct.get("embedding")
)

# Woraus der Embedding-Input eines Typs **vollständig** besteht — die Liste ersetzt den
# Standardaufbau. Key: (category, content_type), abgeleitet aus taxonomy.yaml
# (embedding_input: [...]). Quellen: `title`, `content`, `metadata.<pfad>` und
# `metadata.<liste>[].<feld>`.
#
# Der Unterschied zu `embedding_enrichment` ist die Richtung: Anreicherung **ergänzt**
# `content`, dieser Eintrag **bestimmt** den Input und kann damit als einziger etwas
# gezielt weglassen (ADR-017, Nachtrag 01.09.2026: das Thema, nicht der Ablauf).
EMBEDDING_INPUT: Final[dict[tuple[str, str], list[str]]] = {
    (cat, ct["key"]): ct["embedding_input"]
    for cat, cat_info in _data["categories"].items()
    for ct in cat_info["content_types"]
    if ct.get("embedding_input")
}

# Welche metadata-Felder der Embedding-Job zusätzlich zu `content` einbezieht.
# Key: (category, content_type) — abgeleitet aus taxonomy.yaml (embedding_enrichment: [...])
EMBEDDING_ENRICHMENT: Final[dict[tuple[str, str], list[str]]] = {
    (cat, ct["key"]): ct["embedding_enrichment"]
    for cat, cat_info in _data["categories"].items()
    for ct in cat_info["content_types"]
    if ct.get("embedding_enrichment")
}


# ── Rollenbasierte Typ-Gewichtung (ADR-017, AP6) ─────────────────────────────
#
# Dieselbe Anfrage meint je nach Rolle etwas anderes. Wer als Schüler:in nach
# „Bruchrechnung" sucht, will lernen; wer als Lehrkraft danach sucht, will unterrichten
# oder prüfen. Beide sollen dieselben Bausteine finden — nur in anderer Reihenfolge.
#
# **Additiv und klein**, in Kosinus-Distanz wie der Fachbonus (0,05). Sie sortieren
# innerhalb dessen, was ohnehin zur Auswahl stand; zwischen Platz 1 und Platz 10 einer
# Zehnerliste liegen im Median 0,063.
#
# ⚠️ **Bildungsplan-Typen bleiben bei 0.** Sie sind für beide Rollen gleich richtig, und
# nur so bleibt der Prüfsatz auf reinem BP-Bestand unverändert — das ist zugleich das
# Abnahmekriterium dieser Tabelle.
#
# ⚠️ **Kein Filter.** Eine Klausur verschwindet für Schüler:innen nicht durch diese
# Tabelle — dafür sorgt der Sichtbarkeits-Scope (`visibility.py`). Wer beides verwechselt,
# baut einen Rechteschutz an die falsche Stelle.
#
# Assistentenbasierte Gewichtung wird ausdrücklich **nicht** gebaut (ADR-017,
# Entscheidung 3): Sie verlagert eine Suchentscheidung in die Assistentenpflege, wo sie
# niemand nachvollziehen kann.
#
# Die Werte sind bewusst noch nicht am Prüfsatz gemessen — messbar werden sie erst mit
# einem heterogenen Bestand nutzererzeugter Inhalte. Bis dahin gilt: so klein, dass sie
# im Zweifel nichts kaputtmachen.
_SCHUELER_BONUS: Final[dict[str, float]] = {
    # Material, das zum Lernen gedacht ist.
    "methodenblatt": 0.03,
    "operatorenblatt": 0.03,
    "lerntext": 0.03,
    "arbeitsblatt": 0.02,
    "aufgabe": 0.02,
    "begriff": 0.02,
    # Nachschlagen im Unterricht — dieselbe Frage wie beim Fachbegriff.
    "stoffsteckbrief": 0.02,
}

_LEHRKRAFT_BONUS: Final[dict[str, float]] = {
    # Material, mit dem unterrichtet und geprüft wird.
    "unterrichtsstunde": 0.03,
    "unterrichtseinheit": 0.03,
    "klausur": 0.03,
    "pruefungsanforderung": 0.03,
    "methode": 0.02,
}

ROLLEN_TYP_BONUS: Final[dict[str, dict[str, float]]] = {
    "student": _SCHUELER_BONUS,
    "teacher": _LEHRKRAFT_BONUS,
}


def rollen_typ_bonus(rollen) -> dict[str, float]:
    """Die Gewichtungstabelle für diese Rollenliste.

    ``admin`` ist eine **Erweiterung** der Lehrkraft-Rolle, kein eigener Nutzertyp
    (CLAUDE.md) — er bekommt dieselbe Tabelle. Wer beides ist, zählt als Lehrkraft: Die
    Rolle bestimmt, wonach gesucht wird, und Lehrkräfte suchen Unterrichtsmaterial.
    """
    rollen = set(rollen or ())
    if rollen & {"teacher", "admin"}:
        return ROLLEN_TYP_BONUS["teacher"]
    if "student" in rollen:
        return ROLLEN_TYP_BONUS["student"]
    return {}


# ── Was das Modell von den Metadaten sieht (Paket 9, AP3) ────────────────────

# Metadatenfelder, die **immer** ans Modell mitgehen — je Knotentyp einzeln benannt.
#
# ⚠️ **Whitelist, nicht „alles Metadata".** Die Spalte trägt neben Fachlichem auch
# Import-Interna (`bp_id`, `breadcrumb`, `reihenfolge`), Anzeigekram und bei
# Abbildungen ganze SVG-Dokumente — im Pilot bis 47 kB je Bild. Pauschal mitgegeben
# kostete sie im Modellkontext ein Vielfaches des Knotentextes, für den sie stehen soll.
#
# Ein Typ, der hier **nicht** steht, gibt nichts mit. Das ist der Normalfall und der
# Stand vor AP3; der Weg dorthin bleibt `Suchprofil.mit_metadaten` für Aufrufer, die
# die rohe Spalte selbst auswerten (Breadcrumb im Ankerkontext).
#
# ⚠️ Diese Tabelle ist **Schritt 14** aus `docs/dev/neuer-knotentyp.md`. Ein neuer
# Typ mit fachlich gehaltvollen Feldern, der hier fehlt, verliert sie im Gespräch
# lautlos — die Felder stehen in der Oberfläche, und niemand merkt, dass der Assistent
# sie nie gesehen hat.
MODELL_METADATA: Final[dict[str, tuple[str, ...]]] = {
    "begriff": (
        # Die an der Schule übliche Bezeichnung: Gefragt nach „Atombindung", antwortet
        # der Assistent mit „Elektronenpaarbindung".
        "bevorzugter_begriff",
        # Welche von mehreren gleichnamigen Definitionen gemeint ist — und ab wann sie
        # gilt. Ohne beides verwechselt das Modell die Klasse-8- mit der
        # Klasse-10-Fassung von „Oxidation".
        "fassung",
        "ab_klasse",
        # Artikel und Mehrzahl, damit die Antwort den Begriff richtig beugt. Genau
        # dafür sind die Felder da (siehe ihren Hinweistext in `taxonomy.yaml`).
        "genus",
        "plural",
        # Der eigentliche Mehrwert im Tutor-Dialog: Was der Assistent ansprechen kann,
        # statt daran vorbeizuerklären. **Nicht** im Embedding — im Vektor zögen sie
        # die Fragen an, die sie widerlegen sollen.
        "fehlvorstellungen",
    ),
    "stoffsteckbrief": (
        "bevorzugter_begriff",
        "genus",
        "plural",
        # „Kochsalz", „Trockeneis" — unter diesen Namen fragen Schüler:innen.
        "trivialnamen",
        "formel",
        # Die Eigenschaftstabelle ist der Zweck des Steckbriefs. Sie steht bewusst
        # **nicht** im Embedding (dort machte sie alle Stoffe einander ähnlich), wohl
        # aber im Gespräch: „Bei welcher Temperatur schmilzt Magnesiumoxid?"
        "eigenschaften",
        "nachweis",
        "fehlvorstellungen",
    ),
    # Punktpfade holen einzelne Unterfelder (`metadata_fuers_modell`). Beschreibung und
    # Kennzeichen („R") tragen im Gespräch; die Normnummer nicht (F6, Jan 06.10.2026).
    # Das SVG filtert `ohne_svg` ohnehin.
    "bauteil": (
        "schaltzeichen.beschreibung",
        "schaltzeichen.kennung",
    ),
    # Anforderungsbereich (I–III) aus dem Bildungsplan-Import. Bis 27.10.2026 sah ihn das
    # Modell nur über `get_operatoren` (rohe Metadaten, entfernt 0.23): Über die Aufzählung beantwortet,
    # riet es bei „Welche Operatoren gehören zu AFB III?“ (Werkzeugwahl-Messung).
    "operator": ("afb",),
    # Leitlinien der Schule (0.50, AT): Über das Kürzel trägt der Curriculum-Assistent einen
    # Aspekt ein; die Leitlinie nennt, zu welchem Rahmenwerk ein Aspekt gehört.
    "leitbild": ("kuerzel",),
    "leitbild_aspekt": ("leitlinie", "kuerzel"),
    # `verlaufsplan` (BD) fehlt hier bewusst: Seine Abschnitte sind erst mit den ausgerechneten
    # Daten verständlich und gehen über eine eigene Funktion an den Jahresplan-Assistenten
    # (BD Schritt 10, mit Messung) — nicht als rohes Metadata.
}


def modell_metadata_felder(content_type: str | None) -> tuple[str, ...]:
    """Welche Metadatenfelder dieses Typs das Modell sehen darf (leer = keine)."""
    return MODELL_METADATA.get(content_type or "", ())


#: Knotenarten, die **ungefragt** im Prompt landen dürfen (Paket 9, N11).
#:
#: Abgeleitet aus dem Flag ``sammlung.schueler`` der Taxonomie, **nicht** von Hand
#: gepflegt. Das Flag beantwortet genau die richtige Frage: „Ist das etwas, das
#: Schüler:innen im Unterricht in die Hand bekommen?" Wer einen neuen Typ so
#: kennzeichnet, entscheidet damit auch, dass er in einem Schüler-Chat ohne Nachfrage
#: erscheinen darf — das steht als Schritt in ``docs/dev/neuer-knotentyp.md``.
#:
#: ⚠️ **Es ist keine Rechteangabe.** Was jemand lesen darf, regelt allein
#: ``app/context/visibility.py``; die Vorab-Suche läuft über dieselbe Grundabfrage wie
#: jede andere Suche. Hier wird nur entschieden, was **ohne Anlass** vorgelegt wird.
#: Bildungsplan-Kompetenzen und Curricula bleiben deshalb draußen: Sie beantworten die
#: Frage einer Lehrkraft, nicht die einer Schülerin, und sie sind zahlreich genug, um
#: jeden Prompt zu füllen.
VORAB_TYPEN: Final[tuple[str, ...]] = tuple(
    ct["key"]
    for cat_info in _data["categories"].values()
    for ct in cat_info["content_types"]
    if (ct.get("collection") or {}).get("schueler") is True
)
