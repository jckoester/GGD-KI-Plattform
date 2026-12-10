from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Bekannte Platzhalter-/Beispiel-Keys, die in Produktion abgelehnt werden (Audit #9).
_PLACEHOLDER_MASTER_KEYS = {
    "sk-1234", "sk-1234567890", "changeme", "sk-changeme", "your-master-key", "sk-your-key",
}

# Mindestlänge für die Krypto-Geheimnisse in Produktion (Audit #7).
# `openssl rand -base64 32` erzeugt ~44 Zeichen — 32 ist die untere Schranke.
_MIN_SECRET_LEN = 32

# Bekannte Platzhalter-/Test-Werte für SCHOOL_SECRET/JWT_SECRET (Audit #7).
_PLACEHOLDER_SECRETS = {
    "changeme", "change-me", "secret", "your-secret", "your-school-secret", "your-jwt-secret",
    "test", "test-secret", "test-school-secret", "test-jwt-secret", "dev", "development",
}


# Regel für Modell-Defaults in dieser Datei (IONOS-Plan, Schritt 8):
#
# * `chat_default_model` / `title_model` sind **leer**. Beide Variablen sind in jeder
#   Installation gesetzt; ein Anbietername als Code-Default wäre ein verstecktes
#   Routing-Ziel, das niemand konfiguriert hat und das der Proxy womöglich gar nicht kennt.
#   Fehlt `CHAT_DEFAULT_MODEL`, meldet das der Startup-Check in `app/main.py`.
# * `embedding_model` und `image_default_model` behalten dagegen einen konkreten Default —
#   beide Variablen sind neu, ihr Default IST also das bisherige Verhalten. Ein leerer Wert
#   würde bestehende Installationen brechen, die die Variable noch nicht kennen. Sie zu
#   neutralisieren lohnt erst, wenn alle Installationen sie explizit setzen.
class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file="../.env",
        case_sensitive=False,
        extra="ignore",
    )

    database_url: str
    # Pool der Datenbankverbindungen je Prozess (Plan Chat-DB-Verbindungen, 10.12.2026). Bis dahin
    # die SQLAlchemy-Vorgabe 5 + 10; unter Last (Lastprobe) war er nach 15 gleichzeitigen Chats
    # erschöpft. Die Summe aller Dienste muss unter `max_connections` von PostgreSQL bleiben (100).
    db_pool_size: int = 10
    db_max_overflow: int = 20
    db_pool_timeout: float = 30.0
    school_secret: str
    jwt_secret: str
    litellm_proxy_url: str = "http://localhost:4000"
    litellm_master_key: str = ""
    # Schlüssel für Modellaufrufe, die keiner Person gehören (heute: Einbettungen für
    # Suche, Import und Backfill). Leer → Master-Key mit Warnung beim Start, damit eine
    # bestehende Installation nicht stehenbleibt. Siehe `app/litellm/systemkonto.py`.
    litellm_system_key: str = ""
    litellm_verify_ssl: bool = True
    # Inline-Embedding-Generierung beim Anlegen/Ändern von Knoten (enqueue_embedding_job).
    # In Tests deaktivierbar, da dort kein LiteLLM-Proxy läuft.
    embeddings_enabled: bool = True
    # Hilfe als Kontext für den Chat (0.69, BI): Beim Start spielt ein Hintergrundlauf die
    # Abschnitte aus `docs/user` in den Kontextspeicher (`app/context/hilfe_abgleich.py`).
    # Abschalten nur zur Fehlersuche — ohne ihn kennt der Chat einen veralteten Stand.
    hilfe_abgleich: bool = True
    # ── Embedding-Modell (Kontextspeicher) ────────────────────────────────────
    # Der Name, unter dem der LiteLLM-Proxy das Embedding-Modell führt. Die Defaults
    # entsprechen bewusst dem BISHERIGEN Stand (OpenAI text-embedding-3-small, 1536
    # Dimensionen), damit bestehende Installationen ohne .env-Änderung weiterlaufen.
    # Der Wechsel auf ein anderes Modell (z. B. BGE-M3 mit 1024 Dimensionen) läuft über
    # .env + Migration + vollständiges Re-Embedding — siehe docs/runbooks/modellwechsel.md.
    embedding_model: str = "text-embedding-3-small"
    # Vektorbreite. MUSS zur Spalte `context_nodes.embedding` passen; ein Wechsel
    # erfordert eine Migration und ein Re-Embedding aller Knoten (alte Vektoren eines
    # anderen Modells sind semantisch wertlos, nicht nur formal inkompatibel).
    embedding_dimensions: int = 1536
    # Zeichen-Cap vor dem Embedding-Call (Token-Limit des Modells; konservativ, da
    # Zeichen ≠ Token). text-embedding-3-small und BGE-M3 liegen beide bei ~8k Tokens.
    embedding_max_chars: int = 16000
    # `dimensions`-Parameter mitsenden. Nur für Modelle, die das Kürzen der Vektorbreite
    # unterstützen (OpenAI text-embedding-3-*). BGE-M3 lehnt den Parameter ab.
    embedding_send_dimensions: bool = False
    # Wie viele Texte pro Embedding-Anfrage. Betrifft nur den Stapelbetrieb (Backfill,
    # Import) — ein einzeln angelegter Knoten geht weiterhin allein raus.
    # Der Hebel ist groß: Ein Aufruf je Knoten macht aus dem Re-Embedding des
    # Bildungsplans (~14.000 Knoten) einen mehrstündigen Lauf, im Stapel sind es Minuten.
    # Nach oben begrenzen ihn die Anfragegröße (batch × EMBEDDING_MAX_CHARS) und das
    # Zeitbudget des Anbieters, nicht die Vektorbreite.
    # 64 gemessen gegen BGE-M3 bei IONOS (28.08.2026): 1 → 0,8 Knoten/s · 8 → 11,5 ·
    # 32 → 22,4 · 64 → 32,7 · 128 → 35,0. Ab 64 ist der Zugewinn klein, während eine
    # fehlgeschlagene Anfrage immer mehr Knoten mitreißt.
    embedding_batch_size: int = 64
    # Obergrenze für den Tokendurchsatz im Stapelbetrieb; **0 = keine Drosselung**.
    # Getaktet wird nach dem tatsächlich abgerechneten Verbrauch (`usage.total_tokens`),
    # nicht nach einer Schätzung.
    #
    # Warum konfigurierbar und nicht einfach aus: Das passende Tempo hängt am Anbieter und
    # am Tarif. 3000/s ≈ 180.000 Tokens/Minute ist ein vorsichtiger Wert, der auch auf
    # kleinen Kontingenten trägt; wer Luft hat, setzt ihn hoch oder auf 0. Ohne Drosselung
    # laufen wir bei Stapel 64 auf grob 300.000 Tokens/Minute.
    #
    # Sich allein auf die 429-Wiederholung zu verlassen genügt nicht: Sie greift dreimal
    # und höchstens `EMBEDDING_RETRY_MAX_WAIT_S` lang. Bei anhaltender Drosselung ist das
    # Budget erschöpft, die Knoten bekommen Fehlermarken, und nach drei gescheiterten
    # Stapeln bricht der Lauf ab — aus „langsam, aber vollständig" würde „schnell abgebrochen".
    embedding_tokens_per_second: float = 3000.0
    # Wiederholversuche bei 429/503 (Rate-Limit bzw. vorübergehend nicht verfügbar).
    # Ein Rate-Limit ist ausdrücklich ein *vorübergehender* Zustand — ohne Wiederholung
    # bekommt der Knoten einen dauerhaften `embedding_error` und bleibt bis zum nächsten
    # Backfill-Lauf ohne Vektor. Betrifft vor allem den Massenfall: Nach einem
    # Bildungsplan-Import stehen Tausende Knoten ohne Embedding an.
    # 0 = nicht wiederholen. Die Wartezeit folgt `Retry-After`, sonst exponentiell.
    embedding_max_retries: int = 3
    # Obergrenze je Wartezeit. Begrenzt, wie lange ein Knoten-Anlegen im Request hängt
    # (enqueue_embedding_job läuft inline), auch wenn der Anbieter ein großes
    # `Retry-After` schickt.
    embedding_retry_max_wait_s: float = 5.0
    frontend_origin: str = "http://localhost:5173"
    environment: str = "development"
    # Nur für Messungen (Werkzeugwahl ohne ein bestimmtes Werkzeug): kommagetrennte Namen
    # aus `TOOL_REGISTRY`, die keiner Konversation angeboten werden. Außerhalb von
    # `development` verweigert der Start (`_werkzeuge_aus_nur_in_dev`).
    werkzeuge_aus: str = ""
    auth_config_path: str = "config/auth.yaml"
    budget_tiers_path: str = "config/budget_tiers.yaml"
    crisis_triggers_path: str = "config/crisis_triggers.yaml"
    help_resources_path: str = "config/help_resources.yaml"
    pedagogy_path: str = "config/pedagogy.yaml"
    home_experiment_triggers_path: str = "config/home_experiment_triggers.yaml"
    druck_triggers_path: str = "config/druck_triggers.yaml"
    druck_korpus_path: str = "config/druck_korpus.yaml"
    rate_limits_path: str = "config/rate_limits.yaml"
    auth_iserv_client_secret: str = ""
    # Wenn True, loggt der OAuth-Adapter beim Login die rohen userinfo-Gruppen/-Rollen
    # (zur Diagnose der Rollen-/Fächer-Zuordnung). Enthält Gruppennamen → nur temporär
    # aktivieren. Standard-Log (ohne Werte: Claim-Keys + Anzahl) läuft immer.
    auth_debug_userinfo: bool = False
    jwt_algorithm: str = "HS256"
    # ── Stundenplan-Quelle (UP-8) ─────────────────────────────────────────────
    # Ein schulweites Dienstkonto, einmal gesetzt, selten geändert — also dieselbe
    # Behandlung wie die übrigen Geheimnisse der Plattform. Bewusst KEINE Tabelle mit
    # verschlüsselter Konfiguration: Die stammte aus dem verworfenen Entwurf, in dem
    # jede Lehrkraft eine eigene Abo-URL gehabt hätte (75 Geheimnisse statt einem).
    #
    # `webuntis_server` leer = keine Stundenplan-Integration. Dann verschwinden die
    # zugehörigen Bedienelemente, statt Fehler zu melden (Plan §0) — eine Schule ohne
    # WebUntis soll davon nichts merken.
    webuntis_server: str = ""
    webuntis_user: str = ""
    webuntis_password: str = ""
    # NUR bei geteiltem Server nötig. Bei eigener Subdomain (z. B. ggd.webuntis.com) leer
    # lassen — sonst antwortet WebUntis mit `invalid schoolname` (-8500).
    webuntis_school: str = ""
    # ── Chat-Modelle ──────────────────────────────────────────────────────────
    # Beides sind die Namen, unter denen der LiteLLM-Proxy die Modelle führt — nicht die
    # IDs der Anbieter. Bewusst OHNE Code-Default: Ein hier hinterlegter Anbietername wäre
    # ein verstecktes Routing-Ziel, das niemand konfiguriert hat und das der Proxy womöglich
    # gar nicht kennt (dann: unverständlicher 400er). Fehlt der Wert, meldet das der
    # Startup-Check in app/main.py.
    chat_default_model: str = ""
    # Modell für Assistenten mit einer Planungs-Fähigkeit (`planning`, `lesson_planning`,
    # `curriculum_planning`), wenn der Assistent selbst keins nennt (0.49). Leer = wie alle
    # anderen `CHAT_DEFAULT_MODEL`. Anlass: Diese Assistenten schreiben über Funktionsaufrufe,
    # und ein günstiges Standardmodell, das im freien Chat genügt, scheitert dort (Mistral Small 4:
    # 13/30 am Stundenassistenten, Messung 17.11.2026).
    planung_model: str = ""
    # Leer = keine automatische Titelgenerierung (der Chat-Flow prüft darauf).
    title_model: str = ""
    # Modell für die Begriffsvorschläge aus den Phasentexten (0.18), Alias `system-begriffe`.
    # Leer = keine Vorschläge. Der Aufruf läuft über den Virtual Key der Lehrkraft — das
    # Modell muss in der Allowlist der Lehrkräfte stehen (nur dort; Schüler:innen rufen es nie).
    begriffe_model: str = ""
    # Klassifikator des Assistenten-Vorschlags im Chat (Päckchen C2), Alias `system-vorschlag`.
    # Leer = kein Vorschlag. Läuft über das **Systemkonto** (C2 F1): Der Vorschlag ist eine
    # Leistung der Plattform, keine Anfrage der Schüler:in. Gemessen (28.10.2026): ein schnelles
    # Modell ohne Denkphase (Mistral-Small-24B); Denkmodelle brauchten 4–60 s.
    vorschlag_model: str = ""
    # Aufgaben-Weiterleitung im freien Schüler-Chat (Plan „Freier Schüler-Chat
    # Lösungsvorgriff“, 7a): Erkennt `aufgabe_model` je Zug, dass an einer Aufgabe gearbeitet
    # wird, antwortet `aufgabe_ziel_model` statt CHAT_DEFAULT_MODEL. Beide leer = aus. Der
    # Klassifikator läuft über das Systemkonto (wie C2), die Antwort über den Schlüssel der
    # Schüler:in — das Zielmodell geht auf ihr Budget. Es braucht **keine** Freigabe für den
    # Jahrgang (Jan, F1 b): Die Freigabe regelt nur die eigene Wahl im Modellwähler.
    # Gemessen (24.11.2026): `system-vorschlag` 98 % der Aufgaben-Züge, Median 0,98 s.
    aufgabe_model: str = ""
    aufgabe_ziel_model: str = ""
    # Ist der Klassifikator dann nicht fertig, antwortet das Zielmodell (die sichere Seite).
    aufgabe_zeitgrenze_s: float = 2.0
    # Präfixe, deren Modelle NICHT im Chat-Modellwähler erscheinen: interne Modelle
    # (Titelgenerierung, Moderations-Klassifikator) und andere Modalitäten. Rein kosmetisch —
    # die Team-Allowlist bleibt unberührt, `system-titel` muss dort sogar stehen bleiben
    # (der Titel-Aufruf läuft über den Virtual Key der Nutzer:innen).
    #
    # Über Präfixe statt `model_info.mode`, weil Titel- und Moderationsmodell technisch
    # ebenfalls `mode: chat` sind. Konfigurierbar, weil die Namen eine Konvention des Admins
    # sind — wer anders benennt, passt die Liste an, statt dass der Filter stumm ins Leere greift.
    model_picker_hidden_prefixes: list[str] = ["system-", "embedding-", "bild-"]
    # Die Modelle, an denen die Prompts der Assistenten für Schüler:innen gemessen sind (0.51,
    # AV F1). `/settings/models` weist darauf hin, wenn ein Jahrgang ein anderes bekommt —
    # gesperrt wird nichts, die Freigabe entscheidet die Schule. Aufgabennamen, keine
    # Produktnamen (ADR-015 §6); wer seine Aliasse anders nennt, passt die Liste an.
    # Ohne `chat-schnell` (Plan „Freier Schüler-Chat“, 7a, Jan 24.11.2026): `chat-standard` ist
    # für Schüler:innen der Mindeststandard; ein schwächeres Modell umginge die Aufgaben-
    # Weiterleitung, die nur vom Standardmodell aus greift.
    schueler_standardmodelle: list[str] = ["chat-standard", "chat-komplex"]
    exchange_rate_fallback: float = 1.10
    # In welcher Währung die Preise in der LiteLLM-Config stehen (`input_cost_per_token`
    # & Co.) — NICHT, worin der Anbieter Rechnungen stellt.
    #
    # LiteLLM ist die Währung gleichgültig; „USD" ist nur ein Etikett auf einer Zahl.
    # Steht hier `EUR`, sind die eingetragenen Preise bereits Euro und es wird **nicht**
    # umgerechnet (Kurs 1,0). Das ist der Regelfall für Anbieter, die in Euro abrechnen —
    # IONOS listet ausschließlich Euro-Preise.
    #
    # Warum das mehr ist als Bequemlichkeit: Wer Euro-Preise zum Tageskurs in Dollar
    # umrechnet und einträgt, friert diesen Kurs ein. Das Budget wird aber mit dem
    # *aktuellen* EZB-Kurs umgerechnet — beide kürzen sich nur, solange die Kurse gleich
    # sind. Wertet der Euro auf, überschreitet die Schule ihr Budget genau um diesen
    # Faktor, jeden Monat, ohne dass etwas auffällt.
    #
    # `USD` bleibt der Vorgabewert: Anbieter wie OpenAI, Anthropic und Mistral rechnen in
    # Dollar, und LiteLLMs eingebaute Preistabelle ist durchgängig USD.
    litellm_price_currency: str = "USD"
    student_grades: list[int] = Field(default=[5, 6, 7, 8, 9, 10, 11, 12], alias="public_student_grades")
    # Host-Header-Allowlist für TrustedHostMiddleware (Audit #18). Default `*` (aus, wie bisher);
    # in Produktion die echten Hostnamen setzen, z. B. ["ki.example.de"]. Defense-in-Depth
    # zusätzlich zum Reverse-Proxy.
    # ── Mailversand (Krisen-Benachrichtigung, ADR-008) ────────────────────────
    #
    # **Standardmäßig aus.** Ohne `SMTP_HOST` wird nichts versendet, sondern geloggt —
    # eine Entwicklungsumgebung braucht keine Konfiguration. Im Produktivsystem ist
    # ein fehlender Wert dagegen ein Befund: Benachrichtigungen zu Krisenfällen
    # verschwänden still. Die Startprüfung sagt es deshalb (`app/mail`).
    #
    # ⚠️ Die Empfänger stehen **hier**, nicht in der Datenbank: Die Plattform kennt
    # keine E-Mail-Adressen. Nur Pseudonyme verlassen die Anmeldung; es gibt niemanden
    # nachzuschlagen. Adressiert wird ein gemeinsames Postfach der Zuständigen.
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    smtp_starttls: bool = True
    # Wer über **Aufträge zur Identifizierung** informiert wird — die Admins (seit 0.85,
    # Päckchen BV; bis 0.84 die neuen Krisenfälle). Liste, weil ein einzelnes Postfach
    # in den Ferien niemanden erreicht (Entscheidung Jan, 10.09.2026).
    crisis_notify_to: list[str] = []
    # Wer über **neue und offene Krisenfälle** informiert wird — das Krisenteam (Rolle
    # `review`), das die Fälle öffnet (seit 0.85; bis 0.84 die wartenden Einsicht-Anträge).
    #
    # ⚠️ **Bewusst getrennt von `crisis_notify_to`, und ohne Rückfall darauf.** Das
    # Krisenteam sieht die Fälle, der Admin nur den Auftrag zur Identifizierung (F3); ein
    # gemeinsames Postfach brächte die Admins an die Meldungen, ohne dass es jemandem
    # auffiele. Wer beides in derselben Hand hat, trägt denselben Wert bewusst zweimal ein
    # — eine Entscheidung der Schule, kein stiller Vorgabewert. Bleibt die Liste leer, wird
    # nicht versendet, sondern geloggt (`app/mail`), und `check_production.py` sagt es.
    crisis_review_notify_to: list[str] = []
    # Wer über neue Rückmeldungen aus dem Feedback-Kanal informiert wird (ADR-020).
    #
    # Getrennt von den Krisen-Adressen und **ohne Rückfall** darauf: Das eine ist eine
    # Fehlermeldung über eine Schaltfläche, das andere ein Hinweis auf eine mögliche
    # Notlage. Wer beides in dieselbe Liste legte, stumpfte die Aufmerksamkeit für das
    # Zweite ab. Leer heißt: keine Mail, der Eingang wird nur in der Oberfläche
    # sichtbar — das ist ein zulässiger Betriebszustand, keine Fehlkonfiguration.
    feedback_notify_to: list[str] = []
    # Wer über Probleme im Betrieb informiert wird (0.76): gescheiterte oder überfällige Läufe,
    # knapper Speicherplatz. Getrennt von den übrigen Listen und ohne Rückfall darauf, wie dort.
    # Leer heißt: keine Mail, der Bereich „Betrieb“ zeigt es trotzdem; `check_production.py`
    # warnt, wenn SMTP eingerichtet ist und die Liste leer.
    ops_notify_to: list[str] = []
    # ── Fristen des Krisenprozesses (ADR-008 Teil 7) ──────────────────────────
    # Ab wann an einen unerledigten Fall erinnert wird — und danach höchstens
    # wöchentlich erneut.
    crisis_reminder_days: int = 7
    # Wie lange ein Fall offen bleiben darf, bevor die Konversation wie jede andere
    # gelöscht wird. 365 Tage: Kürzer träfe Ferien und Krankheit, länger widerspräche
    # der Zusage, dass nichts unbegrenzt liegt (Entscheidung Jan, 10.09.2026).
    crisis_max_open_days: int = 365
    # Vorlauf der letzten Warnung vor dieser Grenze.
    crisis_final_warning_days: int = 14

    # Schnittstelle für KI-Abos (MCP, 0.54, Päckchen AW). Aus, bis die Schule sie bewusst
    # einschaltet (F4) — Inhalte gehen dann an den Anbieter des Abos. Die öffentliche Adresse
    # des Servers, wie Clients sie aufrufen (hinter nginx mit `/api`), etwa
    # `https://ki.schule.de/api/mcp`; aus ihr kommen die erlaubten Host- und Origin-Werte und
    # in AX `issuer`/`resource` der OAuth-Metadaten. Ohne sie startet der Server nicht.
    mcp_aktiv: bool = False
    mcp_oeffentliche_url: str = ""

    allowed_hosts: list[str] = ["*"]
    # Vertrauenswürdige Reverse-Proxy-Adressen für die Audit-IP-Ableitung (Audit #13). Nur wenn
    # der direkte TCP-Peer hier gelistet ist, wird `X-Forwarded-For` ausgewertet — sonst spoofbar.
    trusted_proxies: list[str] = ["127.0.0.1", "::1"]
    # Wie viele Wissensknoten die Suche eines Assistenten zurückgibt. Getrennt von der
    # Anzeigezahl im Vorschlagsfenster (Profil, Vorgabe 8): Dort ging es um Platz, hier um
    # Kosten und Trefferabdeckung. Im Prüfsatz steht der erwartete Knoten in einem Fall
    # auf Rang 9 — mit 8 Plätzen wäre er unsichtbar. Jeder Treffer wiegt grob 75–100
    # Token, 20 also rund 2.000.
    assistant_context_limit: int = 20
    upload_max_bytes: int = 10 * 1024 * 1024  # 10 MB
    upload_max_files: int = 3
    # ── Fachbegriff-Import (Paket 10/AP3) ────────────────────────────────────
    # Eine Fachschaft spielt ihre Begriffe als Bündel ein: einzelne `.md`/`.svg` oder
    # ein Zip. Die Zahlen sind am Pilot gemessen (36 Knoten plus 31 Abbildungen ≈
    # 400 KB) und großzügig aufgerundet — sie sollen eine vollständige Sammlung
    # tragen, nicht knapp reichen.
    #
    # ⚠️ **Der Reverse-Proxy muss mitwachsen.** `NGINX_MAX_BODY_SIZE` (Vorgabe 24m in
    # `docker-compose.yml`) begrenzt den Anfragekörper, bevor er das Backend erreicht.
    # Ist er kleiner als `fachbegriffe_import_max_bytes`, bekommt die Fachschaft ein
    # nacktes 413 vom nginx statt eines Satzes, der sagt, was zu tun ist.
    # `tests/unit/test_upload_grenzen_passen.py` hält beide zusammen.
    fachbegriffe_import_max_bytes: int = 20 * 1024 * 1024        # Bündel, entpackt
    fachbegriffe_import_max_file_bytes: int = 2 * 1024 * 1024    # je `.md`/`.svg`
    fachbegriffe_import_max_files: int = 500                     # Dateien je Lauf
    assistant_schema_path: str = "config/assistant_schema.json"
    teacher_schoolwide_sharing_requires_admin: bool = True
    # Begrenzter Testbetrieb: Schüler:innen sehen nur Fächer, deren Unterrichtsgruppe
    # die Lehrkraft ausdrücklich freigegeben hat (`groups.student_visible`, Alembic
    # 0063). Aus heißt: Die Spalte wird nicht gelesen, die Fachsicht ist die gewohnte.
    # Die Freigabe selbst lässt sich unabhängig davon setzen — eine Lehrkraft darf
    # vorbereiten, auch wenn der Modus gerade aus ist.
    student_subjects_opt_in: bool = False
    schulart: str = "GYM"
    export_school_name: str = ""  # Schulname für Curriculum-Export (PDF-Kopfzeile + YAML `schule`)
    # Name der Plattform, wie ihn auch das Frontend anzeigt (`branding.name`). Wird in der
    # Herkunftszeile exportierter Dokumente als **Werkzeug** genannt — das ist die Angabe,
    # die eine Quellenangabe braucht. Leer = die Zeile nennt nur Modell und Datum.
    public_school_name: str = ""
    # ── Bildgenerierung (Phase 16) ────────────────────────────────────────────
    # Default-Bildmodell (Name laut LiteLLM-Config) und großzügigeres Timeout, da die
    # Generierung Sekunden dauert und (anders als Chat) nicht gestreamt wird.
    image_default_model: str = "gpt-image-1"
    image_generation_timeout: float = 120.0
    # `response_format` für /images/generations. `b64_json` erzwingt Base64 — nötig für
    # Modelle, die sonst eine (extern gehostete) URL liefern würden; die verarbeitet der
    # Client bewusst nicht (Datenschutzgrenze). **Leer** = Parameter weglassen, für Modelle,
    # die ihn ablehnen und ohnehin nur Base64 liefern (gpt-image-1).
    #
    # Default leer, weil das dem bisherigen (hartcodierten) Verhalten entspricht: gpt-image-1
    # würde den Parameter mit 400 quittieren. Für FLUX/SDXL auf `b64_json` setzen.
    image_response_format: str = ""
    # Benannte Bildformate: Name → Pixelgröße. Der Name ist das, was das Modell im
    # `generate_image`-Tool wählt; die Pixelgröße geht an den Provider. Ein Anbieterwechsel
    # ändert damit nur die rechte Seite — die Schnittstelle zum Modell bleibt gleich.
    #
    # ⚠️ Nur Größen eintragen, für die in der LiteLLM-Config ein Preis hinterlegt ist:
    # sonst bleibt der Spend bei 0 und Budgets/Statistik greifen nicht. Die Defaults sind
    # gpt-image-1-Größen; SDXL/FLUX kennen andere (z. B. 1152x896, 1344x768).
    image_sizes: dict[str, str] = {
        "quadratisch": "1024x1024",
        "hoch": "1024x1536",
        "quer": "1536x1024",
    }
    # Format, das gilt, wenn das Modell keines oder ein unbekanntes angibt.
    image_default_format: str = "quadratisch"
    # Bildarten (Modell + Formate je Einsatzzweck). Fehlt die Datei, wird aus den vier
    # `image_*`-Werten oben genau eine Bildart `standard` synthetisiert — das Verhalten
    # bleibt dann exakt wie vor der Einführung. Damit sind jene vier Werte abgelöst.
    image_models_path: str = "config/image_models.yaml"
    image_blocklist_path: str = "config/image_blocklist.yaml"
    # Zustandsbericht des Jugendschutz-Klassifikators. Geschrieben wird er vom Guardrail
    # IM LITELLM-PROXY (`health_file` in dessen Config), gelesen von
    # `/admin/guardrail/health`. Beide müssen auf dieselbe Datei zeigen — in Docker also
    # auf einen gemeinsam gemounteten Pfad. Fehlt sie, meldet der Endpunkt „kein Bericht",
    # nicht „alles in Ordnung".
    guardrail_health_file: str = "data/guardrail_health.json"
    # Ab diesem Alter gilt der Bericht als veraltet und NICHT mehr als gesund. Schützt
    # gegen den gefährlichsten Zustand: Ein gestoppter Proxy (oder eine weggebrochene
    # gemeinsame Ablage) hinterlässt eine Datei mit `healthy: true`, die sonst unbegrenzt
    # Entwarnung gäbe. 24 h ist großzügig — der Proxy schreibt bei jeder geprüften Antwort.
    guardrail_health_max_age_h: float = 24.0
    # Ablage generierter Bilder (repo-root-relativ, falls nicht absolut) + harte
    # Maximal-Aufbewahrung als Backstop. Normalerweise stirbt ein Bild mit seiner
    # Konversation (93-Tage-Lifecycle); der Max-Wert (>> 93+180) fängt Anomalien ab.
    image_storage_dir: str = "data/generated_images"
    image_max_retention_days: int = 400

    # ── Server-Rendering (Phase 17) ──────────────────────────────────────────
    # Interner Node-Render-Sidecar (CircuiTikZ→SVG, KaTeX). Nur lokal/compose-intern
    # erreichbar; nie öffentlich. render_timeout etwas höher als der sidecar-eigene
    # Render-Timeout, damit ein legitimer, langsamer Render nicht clientseitig abbricht.
    render_sidecar_url: str = "http://127.0.0.1:3200"
    render_timeout: float = 15.0
    # Aufbewahrung des SVG-Caches (rendered_svg); altersbasierter Aufräum-Cron.
    render_cache_max_age_days: int = 90
    # Plot-Rendering (matplotlib, in-process): Timeout gegen pathologische Funktionen.
    plot_render_timeout: float = 10.0
    # Strukturformeln (0.30, ```smiles): RDKit in-process, wie der Plot.
    smiles_render_timeout: float = 10.0

    # ── Artefaktbibliothek (Phase 18) ────────────────────────────────────────
    # Ablage der Artefakt-Bytes (repo-root-relativ, falls nicht absolut).
    artifact_storage_dir: str = "data/artifacts"

    # ── Datensicherung (0.73, Päckchen BQ) ───────────────────────────────────
    # Löschprotokoll außerhalb der Datenbank (app/datenschutz/loeschprotokoll.py): übersteht
    # das Zurückspielen einer Sicherung. Muss in backend UND cron derselbe Ort sein.
    loeschprotokoll_dir: str = "data/loeschprotokoll"

    # ── Betrieb überwachen (0.76) ────────────────────────────────────────────
    # Statusdatei je automatischem Lauf (`scripts/cron_lauf.py`, `app/betrieb`). Schreiben cron
    # und backup, lesen backend und `check_production.py` — überall derselbe Ort.
    cron_status_dir: str = "data/cron_status"
    # Warnung bei knappem Speicherplatz auf dem Dateisystem von `cron_status_dir` (also ./data):
    # unter so viel Prozent frei ODER unter so vielen GB (10^9 Byte) frei — was zuerst greift.
    # Bei kleinen Platten sind 10 % zu wenig, bei großen 5 GB.
    disk_warn_percent: float = 10.0
    disk_warn_gb: float = 5.0
    # Aufbewahrung der Auszüge auf der Platte (Dienst `backup`); das Protokoll hält 1 Tag länger.
    backup_keep_days: int = 7
    # Role-/jahrgangsbasierte Aufbewahrung + Quota (Struktur wie budget_tiers.yaml).
    artifact_limits_path: str = "config/artifact_limits.yaml"

    # ── Material-Werkstatt / Pandoc (Phase 19) ───────────────────────────────
    # Office-Export (DOCX/ODT) läuft über Pandoc als Subprozess. PDF nutzt weiterhin die
    # weasyprint-Pipeline (Phase 17). Fehlt das Binary, wird der Office-Export sauber
    # deaktiviert (Feature-Flag), statt zu crashen.
    pandoc_bin: str = "pandoc"
    pandoc_timeout: float = 20.0
    pandoc_max_input_chars: int = 500_000
    # Ablage schulweiter Export-Vorlagen (DOCX/ODT-reference-docs). CSS liegt in site_config.
    # In Docker absolut aufs ./data-Volume setzen (persistent), sonst repo-root-relativ.
    export_template_dir: str = "data/export_templates"
    export_reference_max_bytes: int = 5_242_880  # 5 MB

    @model_validator(mode="after")
    def _require_consistent_image_formats(self) -> "Settings":
        """`IMAGE_DEFAULT_FORMAT` muss ein Schlüssel aus `IMAGE_SIZES` sein.

        Bewusst ein harter Fehler statt einer stillen Korrektur: Eine falsche Größe wird
        beim Provider unter Umständen erzeugt, aber nicht abgerechnet (Spend = 0) — das
        fällt sonst erst auf, wenn die Budget-Statistik nicht mehr stimmt. Die Prüfung
        kostet nichts und die Fehlermeldung nennt die gültigen Werte.
        """
        if not self.image_sizes:
            raise ValueError(
                "IMAGE_SIZES ist leer. Mindestens ein Format als Name→Pixelgröße angeben, "
                'z. B. {"quadratisch": "1024x1024"}.'
            )
        if self.image_default_format not in self.image_sizes:
            raise ValueError(
                f"IMAGE_DEFAULT_FORMAT='{self.image_default_format}' ist kein Schlüssel aus "
                f"IMAGE_SIZES. Gültig: {', '.join(sorted(self.image_sizes))}."
            )
        return self

    @model_validator(mode="after")
    def _werkzeuge_aus_nur_in_dev(self) -> "Settings":
        """`WERKZEUGE_AUS` verändert, was das Modell kann — auf einer echten Instanz wäre das
        ein stiller Funktionsverlust. Deshalb nur in `development`."""
        if self.werkzeuge_aus.strip() and self.environment != "development":
            raise ValueError("WERKZEUGE_AUS ist nur für Messungen in development gedacht.")
        return self

    @property
    def werkzeuge_aus_menge(self) -> frozenset[str]:
        return frozenset(n.strip() for n in self.werkzeuge_aus.split(",") if n.strip())

    @model_validator(mode="after")
    def _require_strong_master_key_in_prod(self) -> "Settings":
        """In Produktion muss `LITELLM_MASTER_KEY` stark sein (Sicherheits-Audit #9).

        Der Master-Key gibt volle Kontrolle über den LiteLLM-Proxy (Key-Minting, Budgets) —
        ein leerer/Platzhalter-/zu kurzer Wert wäre bei Netz-Exposition fatal. In `development`
        bleibt der schwache Dev-Key (z. B. `sk-1234`) für den lokalen Proxy erlaubt.
        """
        if self.environment == "development":
            return self
        key = (self.litellm_master_key or "").strip()
        if len(key) < 20 or key.lower() in _PLACEHOLDER_MASTER_KEYS:
            raise ValueError(
                "LITELLM_MASTER_KEY fehlt, ist ein Platzhalter oder zu kurz. In Produktion einen "
                "starken, zufälligen Schlüssel (≥ 20 Zeichen) setzen — er gewährt volle Kontrolle "
                "über den LiteLLM-Proxy."
            )
        return self

    @model_validator(mode="after")
    def _require_strong_secrets_in_prod(self) -> "Settings":
        """In Produktion müssen `SCHOOL_SECRET` und `JWT_SECRET` stark sein (Sicherheits-Audit #7).

        `SCHOOL_SECRET` ist der HMAC-Schlüssel der Pseudonymisierung — ist er schwach/erratbar,
        lassen sich Pseudonyme rückführen (Bruch der Datenschutz-Invariante). `JWT_SECRET` signiert
        die Auth-Cookies — schwach bedeutet fälschbare Sitzungen. In `development` bleiben kurze
        Test-Werte erlaubt, damit die lokale Umgebung/Tests nicht brechen.
        """
        if self.environment == "development":
            return self
        for name, value in (("SCHOOL_SECRET", self.school_secret), ("JWT_SECRET", self.jwt_secret)):
            secret = (value or "").strip()
            if len(secret) < _MIN_SECRET_LEN or secret.lower() in _PLACEHOLDER_SECRETS:
                raise ValueError(
                    f"{name} fehlt, ist ein Platzhalter oder zu kurz. In Produktion einen starken, "
                    f"zufälligen Wert (≥ {_MIN_SECRET_LEN} Zeichen, z. B. `openssl rand -base64 32`) "
                    "setzen — schwache Krypto-Geheimnisse erlauben Pseudonym-Rückführung bzw. "
                    "Token-Fälschung."
                )
        return self


settings = Settings()
