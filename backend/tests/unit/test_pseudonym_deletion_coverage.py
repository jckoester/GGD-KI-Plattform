"""Strukturprüfung: Was tut die Kontolöschung mit jeder Spalte, die ein Pseudonym trägt?

**Warum es diesen Test gibt.** `calendar_sync_status` (UP-8, Schritt 10a) wurde angelegt,
ohne die Löschung aus ADR-003 Teil 6 mitzuziehen — aufgefallen ist das erst in Schritt 11,
zufällig. Nichts hätte es gemeldet: Die Tabelle hängt ohne Fremdschlüssel am Pseudonym, ein
vergessener Eintrag fällt nirgends auf, er hinterlässt nur still Daten.

Dieser Test zwingt für **jede** Spalte mit Pseudonym eine Entscheidung (seit Päckchen U je
Spalte, vorher je Tabelle): löschen, auf NULL setzen, per Cascade abdecken oder mit Begründung
behalten — und prüft, dass die Kontolöschung (`loesche_konto_lokal`) sie umsetzt. Ob eine Entscheidung
fachlich richtig ist, prüft er nicht; dafür stehen die Begründungen da.
"""

import ast
import re
from pathlib import Path


from sqlalchemy import inspect as sa_inspect

from app.db.models import Base

# ── Welche Spalten ein Pseudonym tragen ───────────────────────────────────────
#
# ⚠️ **Je Spalte, nicht je Tabelle — und breiter als ein Suffix** (Päckchen U, 28.11.2026). Bis
# dahin erkannte dieser Wächter nur `pseudonym` und `*_pseudonym`. Acht Spalten mit Pseudonym
# hießen anders (`created_by`, `erstellt_von`, `updated_by`, `requested_by`, `coreviewer`,
# `viewer`) und waren für ihn unsichtbar; `assistants` stand als ganze Tabelle in der
# Ausnahmeliste, obwohl nur eine ihrer zwei Spalten gemeint war. Bis 23.09.2026 waren es sogar
# nur drei feste Namen (damals fiel `group_join_codes.erstellt_von` durch).
#
# Neue Pseudonym-Spalten enden auf `_pseudonym` (Konvention, `docs/dev/backend-entwicklung.md`).
# Das Muster hier fängt zusätzlich die Namen ab, die es im Bestand gibt. Was nach dem Muster
# aussieht, aber kein Pseudonym trägt, steht in `KEIN_PSEUDONYM`.
_MUSTER = re.compile(r"^pseudonym$|_pseudonym$|_by$|_von$|^erstellt_von|^viewer$|coreviewer$")

# Die Entscheidungen stehen seit Päckchen BP (0.72) im Code, in
# `app/datenschutz/pseudonymspalten.py` — dieselbe Tabelle speist „Meine Daten“ (Auskunft).
from app.datenschutz.pseudonymspalten import (  # noqa: E402
    BEHALTEN, CASCADE, KEIN_PSEUDONYM, LOESCHEN, NULL, SPALTEN,
)


def _ist_pseudonymspalte(name: str) -> bool:
    return bool(_MUSTER.search(name))


#: Spalte → (Art, Grund); die Prüfungen unten lesen nur diese beiden Felder.
ENTSCHEIDUNG: dict[str, tuple[str, str]] = {k: (v.art, v.grund) for k, v in SPALTEN.items()}

# Seit Päckchen BP (0.72) steht die Löschung je Pseudonym in einer eigenen Funktion; der
# Cron-Lauf `cleanup_inactive_accounts` und der Widerspruch beim Login rufen beide sie.
_CLEANUP = Path(__file__).resolve().parents[2] / "app" / "datenschutz" / "kontoloeschung.py"
_FUNKTION = "loesche_konto_lokal"


def _funktion() -> ast.AsyncFunctionDef:
    """Der Syntaxbaum von `loesche_konto_lokal` — nicht der ganzen Datei.

    Über den Baum statt per Textsuche: Ein `delete(` in einem Kommentar oder in
    `cleanup_stale_conversations` soll nicht mitzählen.
    """
    baum = ast.parse(_CLEANUP.read_text(encoding="utf-8"))
    return next(
        k
        for k in ast.walk(baum)
        if isinstance(k, ast.AsyncFunctionDef) and k.name == _FUNKTION
    )


def _geloeschte_modelle() -> set[str]:
    """Modellnamen aus den `delete(X)`-Aufrufen in `loesche_konto_lokal`."""
    funktion = _funktion()
    namen = set()
    for knoten in ast.walk(funktion):
        if (
            isinstance(knoten, ast.Call)
            and isinstance(knoten.func, ast.Name)
            and knoten.func.id == "delete"
            and knoten.args
            and isinstance(knoten.args[0], ast.Name)
        ):
            namen.add(knoten.args[0].id)
    return namen


def _genullte_spalten() -> set[tuple[str, str]]:
    """(Modell, Spalte) aus `update(X)…values(spalte=None)` in `loesche_konto_lokal`.

    Gezählt wird nur, was eine **Pseudonym-Spalte auf NULL** setzt. Ein `update(...)`, das
    irgendetwas anderes schreibt, macht eine Spalte nicht personenbezugsfrei.
    """
    paare = set()
    for knoten in ast.walk(_funktion()):
        if not (isinstance(knoten, ast.Call) and isinstance(knoten.func, ast.Attribute)
                and knoten.func.attr == "values"):
            continue
        genullt = [kw.arg for kw in knoten.keywords
                   if kw.arg is not None and _ist_pseudonymspalte(kw.arg)
                   and isinstance(kw.value, ast.Constant) and kw.value.value is None]
        if not genullt:
            continue
        # `update(X)` steht am Anfang derselben Aufrufkette (`update(X).where(…).values(…)`).
        for teil in ast.walk(knoten.func):
            if (isinstance(teil, ast.Call) and isinstance(teil.func, ast.Name)
                    and teil.func.id == "update" and teil.args
                    and isinstance(teil.args[0], ast.Name)):
                paare |= {(teil.args[0].id, spalte) for spalte in genullt}
    return paare


def _anonymisierte_modelle() -> set[str]:
    """Modelle, in denen die Löschung mindestens eine Pseudonym-Spalte auf NULL setzt."""
    return {modell for modell, _ in _genullte_spalten()}


def _spalten_mit_pseudonym() -> dict[str, tuple[str, object]]:
    """„tabelle.spalte" → (Modellname, Tabelle) für jede Spalte, die nach Pseudonym aussieht."""
    gefunden = {}
    for mapper in Base.registry.mappers:
        modell = mapper.class_
        for spalte in sa_inspect(modell).columns:
            schluessel = f"{modell.__tablename__}.{spalte.name}"
            if _ist_pseudonymspalte(spalte.name) and schluessel not in KEIN_PSEUDONYM:
                gefunden[schluessel] = (modell.__name__, modell.__table__)
    return gefunden


def _haelt(schluessel: str) -> bool:
    """Tut die Löschung, was `ENTSCHEIDUNG` für diese Spalte sagt?"""
    art, grund = ENTSCHEIDUNG[schluessel]
    modell, tabelle = _spalten_mit_pseudonym()[schluessel]
    spalte = schluessel.split(".", 1)[1]
    if art == LOESCHEN:
        return modell in _geloeschte_modelle()
    if art == NULL:
        return (modell, spalte) in _genullte_spalten()
    if art == CASCADE:
        geloeschte_tabellen = {
            m.class_.__tablename__ for m in Base.registry.mappers
            if m.class_.__name__ in _geloeschte_modelle()
        }
        return any(fk.ondelete == "CASCADE" and fk.column.table.name in geloeschte_tabellen
                   for fk in tabelle.foreign_keys)
    if art == BEHALTEN:
        return len(grund) >= 20
    raise AssertionError(f"Unbekannte Entscheidung {art!r} für {schluessel}")


def test_jede_pseudonym_spalte_hat_eine_entscheidung():
    """Keine Spalte mit Pseudonym rutscht unbemerkt durch — auch keine mit anderem Namen."""
    offen = sorted(set(_spalten_mit_pseudonym()) - set(ENTSCHEIDUNG))
    assert not offen, (
        f"Spalte(n) mit Pseudonym ohne Entscheidung: {offen}. In `ENTSCHEIDUNG` eintragen "
        "(löschen, null, cascade oder behalten mit Grund) und in `loesche_konto_lokal` "
        "umsetzen — oder, wenn sie kein Pseudonym trägt, in `KEIN_PSEUDONYM`."
    )


def test_entscheidungen_und_ausnahmen_gehoeren_zu_echten_spalten():
    """Ein Eintrag für eine Spalte, die es nicht mehr gibt, verschleiert den Stand."""
    vorhanden = set(_spalten_mit_pseudonym())
    assert not sorted(set(ENTSCHEIDUNG) - vorhanden)
    alle = {f"{m.class_.__tablename__}.{c.name}" for m in Base.registry.mappers
            for c in sa_inspect(m.class_).columns}
    assert not sorted(set(KEIN_PSEUDONYM) - alle)


def test_die_loeschung_tut_was_entschieden_ist():
    falsch = sorted(s for s in ENTSCHEIDUNG if not _haelt(s))
    assert not falsch, (
        f"Die Kontolöschung weicht von der Entscheidung ab: "
        f"{[(s, ENTSCHEIDUNG[s][0]) for s in falsch]}. War das Absicht, gehört die neue "
        "Entscheidung in ADR-003 Teil 6 und in `ENTSCHEIDUNG` — sonst die Zeile in "
        "`loesche_konto_lokal` zurückholen."
    )


def test_krisen_einsicht_bleibt_bewusst():
    """U, F5 — die Spur der Vier-Augen-Einsicht wird nicht genullt."""
    for spalte in ("conversation_access_requests.requested_by",
                   "conversation_access_requests.coreviewer", "conversation_access_audit.viewer"):
        assert ENTSCHEIDUNG[spalte][0] == BEHALTEN
        modell, _ = _spalten_mit_pseudonym()[spalte]
        assert (modell, spalte.split(".")[1]) not in _genullte_spalten()


def test_stundenplan_kuerzel_und_abrufstatus_werden_geloescht():
    """UP-8, Schritt 11 — die beiden Spuren der Kalenderanbindung namentlich festgehalten.

    Die allgemeine Prüfung oben ließe sich durch eine geänderte `ENTSCHEIDUNG`
    stilllegen; diese hier nicht.
    """
    geloescht = _geloeschte_modelle()
    assert "UserPreference" in geloescht      # trägt das Kürzel
    assert "CalendarSyncStatus" in geloescht  # trägt den Abrufstatus


def test_die_vier_entschiedenen_altfaelle_werden_geloescht():
    """08.09.2026 — namentlich festgehalten, damit die Entscheidung nicht still zurückfällt.

    Die allgemeine Prüfung oben ließe sich durch eine geänderte `ENTSCHEIDUNG`
    stilllegen; diese hier nicht. Jede Zeile stand vorher als „OFFEN" in der
    damaligen Ausnahmeliste bzw. — bei `artifacts` — als Beschreibung des Status quo.
    """
    geloescht = _geloeschte_modelle()
    assert "Artifact" in geloescht               # Bibliothek ist strikt privat
    assert "NodeEngagement" in geloescht         # Lernzustand je Person
    assert "GroupMembership" in geloescht        # sonst bleiben Ehemalige Mitglied
    assert "TeacherGroupExclusion" in geloescht  # persönliche Ansichtseinstellung


def test_feedback_wird_anonymisiert_statt_geloescht():
    """ADR-020 — die Meldung bleibt, der Personenbezug geht.

    Zwei Zusagen in einem Test, weil sie nur zusammen etwas wert sind: Ein `delete`
    statt der Nullung nähme der Sichtung die Vorgeschichte einer Regression; eine
    Nullung, die `contact` vergisst, ließe den einzigen möglichen Klarnamen im System
    stehen. Die allgemeine Prüfung oben deckt nur die erste Hälfte ab.
    """
    assert "Feedback" in _anonymisierte_modelle()
    assert "Feedback" not in _geloeschte_modelle()

    quelle = ast.unparse(_funktion())
    assert "contact=None" in quelle, "Die Kontaktangabe bleibt stehen"


def test_privates_geht_geteiltes_bleibt_ohne_eigentuemerin():
    """Bausteine (M2, 07.09.2026): Die Spalte wird genullt — **und** Privates gelöscht.

    `ENTSCHEIDUNG` kennt je Spalte nur eine Art; die zweite Hälfte hält dieser Test fest. Bis
    Päckchen U stand sie in `test_was_mit_dem_konto_geht_geht_auch_morgen_mit`.
    """
    assert "ContextNode" in _geloeschte_modelle()
    assert ("ContextNode", "owner_pseudonym") in _genullte_spalten()


def test_staende_des_curriculums_tragen_keine_eigentuemerin():
    """U, F3: Ein Pseudonym im JSON sieht keine Spaltenprüfung.

    `curriculum_snapshots.payload` hält je Knoten die Felder aus `curriculum_verlauf.FELDER` —
    bis Päckchen U samt `owner_pseudonym`. „Rückgängig“ schriebe damit das Pseudonym eines
    gelöschten Kontos an den Knoten zurück, aus dem die Löschung es gerade entfernt hat.
    """
    from app.context.curriculum_verlauf import FELDER

    assert "owner_pseudonym" not in FELDER


# ── „Meine Daten“ (Päckchen BP, F7) ──────────────────────────────────────────
#
# Dieselbe Tabelle speist die Auskunft. Eine Spalte, die gelöscht wird, aber in „Meine Daten“
# keine Bezeichnung hat, fehlte dort still — genau das soll nicht gehen.


def test_jede_spalte_hat_bezeichnung_und_frist_fuer_meine_daten():
    leer = sorted(k for k, v in SPALTEN.items()
                  if len(v.bezeichnung.strip()) < 8 or len(v.frist.strip()) < 8)
    assert not leer, f"Spalte(n) ohne Bezeichnung oder Frist für „Meine Daten“: {leer}"


def test_zeitspalte_gibt_es_in_der_tabelle():
    """`zeit` liefert den Zeitraum (ältester, jüngster Eintrag); ein Tippfehler fiele sonst erst
    zur Laufzeit auf."""
    falsch = []
    for schluessel, spalte in SPALTEN.items():
        if spalte.zeit is None:
            continue
        _, tabelle = _spalten_mit_pseudonym()[schluessel]
        if spalte.zeit not in tabelle.columns:
            falsch.append((schluessel, spalte.zeit))
    assert not falsch, f"Zeitspalte(n) gibt es nicht: {falsch}"


def test_spuren_werden_nicht_geloescht():
    """`eigen=False` heißt: die Zeile gehört anderen. Wer sie löschte, nähme ihnen etwas weg."""
    falsch = sorted(k for k, v in SPALTEN.items() if not v.eigen and v.art in (LOESCHEN, CASCADE))
    assert not falsch, f"Spur in fremden Daten, aber gelöscht: {falsch}"


def test_gegenprobe_fehlender_eintrag_ist_rot(monkeypatch):
    """Eine Pseudonym-Spalte ohne Eintrag in `SPALTEN` muss den Wächter rot machen."""
    import pytest

    gekuerzt = dict(SPALTEN)
    gekuerzt.pop("calendar_sync_status.pseudonym")
    monkeypatch.setitem(globals(), "ENTSCHEIDUNG", {k: (v.art, v.grund) for k, v in gekuerzt.items()})
    with pytest.raises(AssertionError):
        test_jede_pseudonym_spalte_hat_eine_entscheidung()
