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

KEIN_PSEUDONYM = {
    # Der Modell-Alias, der ohne Weiterleitung geantwortet hätte (Migration 0113).
    "messages.weitergeleitet_von": "Modellname",
}


def _ist_pseudonymspalte(name: str) -> bool:
    return bool(_MUSTER.search(name))


LOESCHEN, NULL, CASCADE, BEHALTEN = "löschen", "null", "cascade", "behalten"

# Was die Kontolöschung (`loesche_konto_lokal`) mit jeder Pseudonym-Spalte tut.
# `löschen`: `delete(Modell)` · `null`: `update(Modell).values(spalte=None)` · `cascade`: die
# Tabelle hängt mit ON DELETE CASCADE an einer gelöschten · `behalten`: mit Begründung.
# Fachliche Begründungen stehen am Code in `cleanup_service.py` und in ADR-003 Teil 6.
ENTSCHEIDUNG: dict[str, tuple[str, str]] = {
    "pseudonym_audit.pseudonym": (LOESCHEN, "Rückrechnung auf die Person endet"),
    "conversations.pseudonym": (LOESCHEN, "Chats samt Nachrichten"),
    "user_preferences.pseudonym": (LOESCHEN, "Einstellungen, Stundenplan-Kürzel"),
    "calendar_sync_status.pseudonym": (LOESCHEN, "Abrufstatus des Stundenplans"),
    "budget_accrual.pseudonym": (LOESCHEN, "Buchführung ohne Fremdbezug"),
    "budget_grants.pseudonym": (LOESCHEN, "Zuschläge der Empfänger:in"),
    "budget_grants.erstellt_von": (NULL, "wer vergeben hat; Spur im Audit-Log (U, F2)"),
    "artifacts.owner_pseudonym": (LOESCHEN, "Werkstatt ist strikt privat"),
    "context_nodes.owner_pseudonym": (NULL, "privat gelöscht, geteilt bleibt ohne Eigentümer:in"),
    "node_engagement.pseudonym": (LOESCHEN, "Lernzustand der Person"),
    "group_memberships.pseudonym": (LOESCHEN, "sonst bleiben Ehemalige Mitglied"),
    "teacher_group_exclusions.pseudonym": (LOESCHEN, "persönliche Ansicht"),
    "sso_group_offers.pseudonym": (LOESCHEN, "Angebot ohne Empfänger:in"),
    "personal_access_tokens.pseudonym": (LOESCHEN, "lebende Zugänge"),
    "oauth_codes.pseudonym": (LOESCHEN, "offene Autorisierungscodes"),
    "jwt_revocations.pseudonym": (LOESCHEN, "Sitzungssperren"),
    "feedback.pseudonym": (NULL, "Meldung bleibt, Personenbezug geht (ADR-020)"),
    "group_join_codes.erstellt_von_pseudonym": (NULL, "Code gehört der Gruppe"),
    "audit_log.actor_pseudonym": (NULL, "nur `auth`/`moderation`; `admin` behält es (ADR-010 §2.5)"),
    "generated_images.pseudonym": (CASCADE, "geht mit den Konversationen"),
    "assistants.created_by": (NULL, "privat gelöscht, geteilt bleibt ohne Eigentümer:in (U, F1)"),
    "assistants.updated_by_pseudonym": (NULL, "Bearbeitungsspur (U, F1)"),
    "slot_plan_snapshots.created_by": (NULL, "Stand des Planers bleibt (U, F3)"),
    "curriculum_snapshots.created_by": (NULL, "Stand des Curriculums bleibt (U, F3)"),
    "site_config.updated_by": (NULL, "Spur im Audit-Log (U, F4)"),
    "conversation_access_requests.requested_by": (BEHALTEN, (
        "Antrag auf Krisen-Einsicht (ADR-008). Wer in den Chat eines Kindes sehen wollte, bleibt "
        "nachvollziehbar, auch wenn diese Person die Schule verlässt; die Zeile geht mit dem Chat "
        "der Schüler:in (Cascade) nach den Fristen von ADR-008 (U, F5)")),
    "conversation_access_requests.coreviewer": (BEHALTEN, "Zweitfreigabe der Krisen-Einsicht (U, F5)"),
    "conversation_access_audit.viewer": (BEHALTEN, "wer in einen geflaggten Chat gesehen hat (U, F5)"),
}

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
