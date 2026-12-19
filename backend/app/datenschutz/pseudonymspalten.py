"""Jede Spalte, die ein Pseudonym trägt: was die Kontolöschung mit ihr tut, und wie „Meine Daten“
sie zeigt (Päckchen BP, F7).

**Eine Tabelle für beides.** Bis 0.71 stand die Entscheidung je Spalte nur im Test
`tests/unit/test_pseudonym_deletion_coverage.py`. Jetzt liegt sie hier, im Code, und dient zwei
Zwecken:

* Die **Kontolöschung** (`kontoloeschung.loesche_konto_lokal`) setzt `art` um. Der Wächter
  prüft das am Syntaxbaum.
* **„Meine Daten“** (Auskunft nach Art. 15 DSGVO) zählt je Spalte die Zeilen der Person und
  zeigt `bezeichnung`, Zeitraum (`zeit`) und `frist`.

Weil der Wächter jede Pseudonym-Spalte des Datenmodells hier verlangt, ist eine neue Tabelle
mit Pseudonym ohne Eintrag rot. Sie fehlt also weder in der Löschung noch in der Auskunft.

**`eigen`** unterscheidet Daten der Person (ihre Chats, ihre Einstellungen) von einer **Spur in
Daten anderer**, etwa „hat einen Zuschlag vergeben“ oder „hat eine Stunde der Gruppe geplant“.
Spuren zeigt „Meine Daten“ als eigenen Abschnitt, ohne Inhalt.

Neue Pseudonym-Spalten enden auf `_pseudonym` (`docs/dev/backend-entwicklung.md`). Fachliche
Begründungen stehen am Code in `kontoloeschung.py` und in ADR-003 Teil 6.
"""
from dataclasses import dataclass

LOESCHEN, NULL, CASCADE, BEHALTEN = "löschen", "null", "cascade", "behalten"

#: Fristen in Klartext. Die Zahlen kommen aus den Läufen selbst (`app/crons/cleanup_service.py`),
#: der Wächter `test_doku_deckt_wirklichkeit` hält die Betriebsdoku daran fest.
MIT_DEM_KONTO = "wird mit dem Konto gelöscht, 90 Tage nach der letzten Anmeldung"
VERLIERT_PSEUDONYM = "bleibt bestehen; der Bezug zu dir wird mit dem Konto entfernt"


@dataclass(frozen=True)
class Spalte:
    art: str
    grund: str
    bezeichnung: str
    frist: str
    #: Spalte mit Zeitpunkt für den Zeitraum in „Meine Daten“; None = keiner gespeichert.
    zeit: str | None = None
    #: True = Daten der Person; False = Spur der Person in Daten anderer.
    eigen: bool = True


#: Sieht nach Pseudonym aus, trägt aber keins.
KEIN_PSEUDONYM: dict[str, str] = {
    # Der Modell-Alias, der ohne Weiterleitung geantwortet hätte (Migration 0113).
    "messages.weitergeleitet_von": "Modellname",
}

SPALTEN: dict[str, Spalte] = {
    "pseudonym_audit.pseudonym": Spalte(
        LOESCHEN, "die Kontozeile selbst; mit ihr endet das Konto",
        "Konto: Rolle, Jahrgangsstufe, letzte Anmeldung", MIT_DEM_KONTO, zeit="last_login_at"),
    "conversations.pseudonym": Spalte(
        LOESCHEN, "Chats samt Nachrichten",
        "Chats mit allen Nachrichten und Anhängen",
        "werden 93 Tage nach der letzten Nachricht gelöscht", zeit="last_message_at"),
    "generated_images.pseudonym": Spalte(
        CASCADE, "geht mit den Konversationen",
        "Erzeugte Bilder im Chat", "werden mit ihrem Chat gelöscht", zeit="created_at"),
    "user_preferences.pseudonym": Spalte(
        LOESCHEN, "Einstellungen, Stundenplan-Kürzel",
        "Einstellungen (Darstellung, ausgeblendete Fächer, Stundenplan-Kürzel)", MIT_DEM_KONTO),
    "calendar_sync_status.pseudonym": Spalte(
        LOESCHEN, "Abrufstatus des Stundenplans",
        "Stand des Stundenplan-Abgleichs", MIT_DEM_KONTO, zeit="updated_at"),
    "calendar_group_mapping.pseudonym": Spalte(
        LOESCHEN, "Zuordnungen des Stundenplans",
        "Bestätigte Zuordnungen Stundenplan-Lerngruppe → eigene Unterrichtsgruppe",
        MIT_DEM_KONTO, zeit="erstellt_am"),
    "budget_accrual.pseudonym": Spalte(
        LOESCHEN, "Buchführung ohne Fremdbezug",
        "Wöchentliche Budget-Zuteilung", MIT_DEM_KONTO, zeit="aktualisiert_am"),
    "budget_grants.pseudonym": Spalte(
        LOESCHEN, "Zuschläge der Empfänger:in",
        "Budget-Zuschläge für dich", MIT_DEM_KONTO, zeit="erstellt_am"),
    "budget_grants.erstellt_von": Spalte(
        NULL, "wer vergeben hat; Spur im Audit-Log (U, F2)",
        "Budget-Zuschläge, die du vergeben hast", VERLIERT_PSEUDONYM, zeit="erstellt_am",
        eigen=False),
    "artifacts.owner_pseudonym": Spalte(
        LOESCHEN, "Werkstatt ist strikt privat",
        "Produkte in der Werkstatt (Bilder, Diagramme, Dokumente)",
        "werden nach der eingestellten Frist ab der letzten Benutzung gelöscht, "
        "spätestens mit dem Konto", zeit="updated_at"),
    "context_nodes.owner_pseudonym": Spalte(
        NULL, "privat gelöscht, geteilt bleibt ohne Eigentümer:in",
        "Eigene Bausteine und Planungen",
        "private werden mit dem Konto gelöscht; geteilte bleiben ohne Bezug zu dir",
        zeit="updated_at"),
    "node_engagement.pseudonym": Spalte(
        LOESCHEN, "Lernzustand der Person",
        "Lernzustand zu Bausteinen (persönlich)", MIT_DEM_KONTO, zeit="updated_at"),
    "group_memberships.pseudonym": Spalte(
        LOESCHEN, "sonst bleiben Ehemalige Mitglied",
        "Mitgliedschaften in Klassen, Kursen und Fachschaften", MIT_DEM_KONTO,
        zeit="beigetreten_am"),
    "teacher_group_exclusions.pseudonym": Spalte(
        LOESCHEN, "persönliche Ansicht",
        "Ausgeblendete Unterrichtsgruppen", MIT_DEM_KONTO),
    "sso_group_offers.pseudonym": Spalte(
        LOESCHEN, "Angebot ohne Empfänger:in",
        "Angebote neuer Unterrichtsgruppen aus dem Schulkonto", MIT_DEM_KONTO),
    "personal_access_tokens.pseudonym": Spalte(
        LOESCHEN, "lebende Zugänge",
        "Zugänge für KI-Programme und Zugangstoken",
        "gelten bis zum Ablauf oder Widerruf; spätestens mit dem Konto gelöscht",
        zeit="created_at"),
    "oauth_codes.pseudonym": Spalte(
        LOESCHEN, "offene Autorisierungscodes",
        "Offene Anmeldecodes für KI-Programme", "laufen nach wenigen Minuten ab",
        zeit="created_at"),
    "jwt_revocations.pseudonym": Spalte(
        LOESCHEN, "Sitzungssperren",
        "Beendete Sitzungen (technische Sperrliste)", MIT_DEM_KONTO,
        zeit="created_at"),
    "feedback.pseudonym": Spalte(
        NULL, "Meldung bleibt, Personenbezug geht (ADR-020)",
        "Dein Feedback",
        "werden 180 Tage nach Abschluss gelöscht; mit dem Konto verlieren sie den Bezug zu dir",
        zeit="created_at"),
    "audit_log.actor_pseudonym": Spalte(
        NULL, "nur `auth`/`moderation`; `admin` behält es (ADR-010 §2.5)",
        "Einträge im Protokoll (Anmeldungen, Verwaltungshandlungen), ohne Inhalte",
        "je nach Art 90 Tage bis 2 Jahre", zeit="occurred_at"),
    "group_join_codes.erstellt_von_pseudonym": Spalte(
        NULL, "Code gehört der Gruppe",
        "Beitrittscodes, die du ausgegeben hast", VERLIERT_PSEUDONYM, zeit="erstellt_am",
        eigen=False),
    "assistants.created_by": Spalte(
        NULL, "privat gelöscht, geteilt bleibt ohne Eigentümer:in (U, F1)",
        "Assistenten, die du angelegt hast",
        "private werden mit dem Konto gelöscht; geteilte bleiben ohne Bezug zu dir",
        zeit="updated_at"),
    "assistants.updated_by_pseudonym": Spalte(
        NULL, "Bearbeitungsspur (U, F1)",
        "Assistenten, die du zuletzt bearbeitet hast", VERLIERT_PSEUDONYM, zeit="updated_at",
        eigen=False),
    "slot_plan_snapshots.created_by": Spalte(
        NULL, "Stand des Planers bleibt (U, F3)",
        "Gespeicherte Stände der Unterrichtsplanung („Rückgängig“)", VERLIERT_PSEUDONYM,
        zeit="created_at", eigen=False),
    "curriculum_snapshots.created_by": Spalte(
        NULL, "Stand des Curriculums bleibt (U, F3)",
        "Gespeicherte Stände von Curricula („Rückgängig“)", VERLIERT_PSEUDONYM,
        zeit="created_at", eigen=False),
    "betreiber_konfiguration.updated_by": Spalte(
        NULL, "Spur im Audit-Log (BY, Stufe B; wie site_config)",
        "Schulentscheidungen der Plattform, die du zuletzt geändert hast", VERLIERT_PSEUDONYM,
        zeit="updated_at", eigen=False),
    "site_config.updated_by": Spalte(
        NULL, "Spur im Audit-Log (U, F4)",
        "Texte der Plattform, die du zuletzt geändert hast", VERLIERT_PSEUDONYM,
        zeit="updated_at", eigen=False),
    "conversation_access_requests.requested_by": Spalte(
        BEHALTEN, (
            "Antrag auf Krisen-Einsicht (ADR-008). Wer in den Chat eines Kindes sehen wollte, "
            "bleibt nachvollziehbar, auch wenn diese Person die Schule verlässt; die Zeile geht "
            "mit dem Chat der Schüler:in (Cascade) nach den Fristen von ADR-008 (U, F5)"),
        "Anträge auf Einsicht in einen Krisenfall, die du gestellt hast",
        "bleiben bis zum Ende der Aufbewahrung des Falls", zeit="requested_at", eigen=False),
    "conversation_access_requests.coreviewer": Spalte(
        BEHALTEN, "Zweitfreigabe der Krisen-Einsicht (U, F5)",
        "Einsichten in Krisenfälle, die du als zweite Person freigegeben hast",
        "bleiben bis zum Ende der Aufbewahrung des Falls", zeit="requested_at", eigen=False),
    "conversation_access_requests.identification_requested_by_pseudonym": Spalte(
        BEHALTEN, (
            "Auftrag des Krisenteams zur Identifizierung (BV). Wer die Person hinter einem "
            "Pseudonym ermitteln ließ, bleibt nachvollziehbar; die Zeile geht mit dem Fall (U, F5)"),
        "Aufträge zur Identifizierung in Krisenfällen, die du erteilt hast",
        "bleiben bis zum Ende der Aufbewahrung des Falls", zeit="identification_requested_at",
        eigen=False),
    "conversation_access_requests.identification_done_by_pseudonym": Spalte(
        BEHALTEN, "wer eine Identifizierung im Krisenfall erledigt hat (BV, U, F5)",
        "Identifizierungen in Krisenfällen, die du erledigt hast",
        "bleiben bis zum Ende der Aufbewahrung des Falls", zeit="identification_done_at",
        eigen=False),
    "conversation_access_audit.viewer": Spalte(
        BEHALTEN, "wer in einen geflaggten Chat gesehen hat (U, F5)",
        "Protokoll deiner Einsichten in Krisenfälle",
        "bleibt bis zum Ende der Aufbewahrung des Falls", zeit="viewed_at", eigen=False),
}
