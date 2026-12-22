# Backend-Entwicklung

## Datenbank-Migrationen (Alembic)

Migrationen liegen in `backend/alembic/versions/`. Alembic vergleicht die
SQLAlchemy-Modelle (`app/db/models.py`) mit dem DB-Schema und generiert
daraus Migrationsskripte.

```bash
# Aktuelle Migration anwenden
alembic upgrade head

# Nach einer Modelländerung: Migration generieren
alembic revision --autogenerate -m "kurze beschreibung der aenderung"

# Einen Schritt zurückrollen
alembic downgrade -1

# Aktuellen Migrations-Stand anzeigen
alembic current
```

**Generierte Migrationen immer vor dem Commit prüfen.** `autogenerate` erkennt
nicht alles zuverlässig — insbesondere CHECK-Constraints, benutzerdefinierte
Datentypen und Index-Optionen können fehlen oder falsch sein.

### Spalten mit Pseudonym

Eine neue Spalte, die ein Pseudonym trägt, **endet auf `_pseudonym`** (`owner_pseudonym`,
`erstellt_von_pseudonym`). Ältere Spalten heißen anders (`created_by`, `erstellt_von`,
`updated_by`, `requested_by`, `coreviewer`, `viewer`); umbenannt werden sie nicht.

Jede solche Spalte braucht eine Entscheidung, was die Kontolöschung mit ihr tut: löschen, auf
NULL setzen, per Cascade abdecken oder mit Begründung behalten. Die Liste steht seit 0.72 im
Code, in `SPALTEN` in `app/datenschutz/pseudonymspalten.py`. Jede Zeile trägt zusätzlich
Bezeichnung, Frist und Zeitspalte für „Meine Daten“ (Auskunft) und ob die Spalte der Person
gehört oder nur ihre Spur in Daten anderer ist. Der Wächter
`tests/unit/test_pseudonym_deletion_coverage.py` erkennt die Spalten
am Namen und prüft die Entscheidung gegen `loesche_konto_lokal` (`app/datenschutz/kontoloeschung.py`). Eine Spalte, die dem
Muster folgt, aber kein Pseudonym trägt, kommt in `KEIN_PSEUDONYM`. Ein Pseudonym **im JSON**
sieht der Test nicht; dafür gibt es keine allgemeine Prüfung (Beispiel:
`curriculum_snapshots.payload`, Päckchen U).

### Löschwege und das Löschprotokoll *(seit 0.73)*

Was eine Person **auf Wunsch** löscht, ginge mit dem Zurückspielen einer Sicherung verloren — der
Auszug kennt die Löschung nicht. Deshalb vermerkt jeder solche Weg sie vorher im Löschprotokoll
(`app/datenschutz/loeschprotokoll.py`, eine JSONL-Datei je Tag unter `LOESCHPROTOKOLL_DIR`), und
`scripts/loeschungen_nachholen.py` vollzieht sie nach dem Zurückspielen erneut
(`app/datenschutz/nachholen.py`). Löschungen nach Frist gehören nicht hinein; die holen die
Aufräumläufe von selbst nach.

Ein neuer Löschweg auf Wunsch braucht drei Dinge:

1. eine Art in `ARTEN` (Tabelle, Pflichtangaben) — oder, wenn er bewusst fehlt, die Tabelle mit
   Grund in `AUSGENOMMEN`;
2. den Aufruf `loeschprotokoll.vermerke(art, …)` **vor** der Löschung und erst **nach** den
   Prüfungen (Eigentum, Status). Wer vorher vermerkt, lässt das Nachholen fremde Daten löschen;
3. einen Weg zurück in `nachholen.WEGE`, der idempotent ist und selbst nicht vermerkt.

`vermerke` wirft nie: Scheitert das Schreiben, läuft die Löschung weiter, der Fehler steht im
Log. Die Wächter `tests/unit/test_loeschprotokoll.py` und `test_loeschungen_nachholen.py`
verlangen eine Entscheidung für jede eigene Pseudonym-Spalte aus `SPALTEN`, einen Vermerk an den
bekannten Löschwegen und an jedem Widerruf eines Zugangs, und einen Weg zurück je Art. Tests
schreiben das Protokoll in ein Temp-Verzeichnis (autouse-Fixture in beiden `conftest.py`).

## Tests

### Struktur

```
backend/tests/
├── unit/               Unittests ohne DB-Zugriff
│   ├── conftest.py     Absichtlich leer (verhindert übergeordnete Fixtures)
│   └── test_*.py
└── test_db_*.py        Manuelle DB-Tests (nicht in CI)
```

### Unittests ausführen

```bash
cd backend
pytest tests/unit -v

# Mit Coverage
pytest tests/unit --cov=app --cov-report=term-missing
```

Die `tests/unit/conftest.py` ist **absichtlich leer**. Das verhindert, dass
ein übergeordneter `conftest.py` DB-Fixtures einschleust und Unittests
ungewollt datenbankabhängig macht.

### Abhängigkeiten mocken

Für HTTP-Calls (LiteLLM-Client, ECB-API) wird `pytest-httpx` verwendet:

```python
from pytest_httpx import HTTPXMock

def test_something(httpx_mock: HTTPXMock):
    httpx_mock.add_response(url="http://...", json={"key": "value"})
    # ... Code aufrufen, der httpx verwendet
```

### Integrationstests

Integrationstests laufen gegen eine lokale PostgreSQL-Instanz mit pgvector.
Die Verbindungs-URL wird aus `TEST_DATABASE_URL` (`.env`) gelesen.
Alembic-Migrationen werden automatisch vor der Test-Session eingespielt.

**Sitzungen in Tests brauchen ein Konto** *(seit 0.72)*. Ein Token ohne Zeile in
`pseudonym_audit` gilt als beendet (siehe [Auth-Flow](auth-flow.md)). Die Fixture
`jwt_service` in `tests/integration/conftest.py` legt deshalb beim Ausstellen die Kontozeile
an (`konto_anlegen`), mit eigener Verbindung und Commit und mit Anlagedatum 2020, damit
nichts vom „neuen Konto“ abhängt. Wer ein Token mit `get_jwt_service()` direkt ausstellt,
legt das Konto selbst an.

## Plattformversion

Die Version steht in **`backend/VERSION`** — eine Zeile, die einzige Quelle. Bei der
Release-Vorbereitung wird sie dort hochgezählt, nirgends sonst. Das Backend meldet sie in
`GET /health` (`app/version.py`), der Frontend-Build setzt sie als `__APP_VERSION__`
(Über-Seite, Feedback; `vite.config.js` liest die Datei, `frontend/Dockerfile` kopiert sie
mit). `frontend/package.json` trägt bewusst **keine** Version; `src/lib/version.test.js`
schlägt an, falls dort wieder eine entsteht.

Clients prüfen daran Fähigkeiten: Das Obsidian-Plugin schreibt Phasen erst zurück, wenn
`/health` mindestens 0.13.0 nennt. `GET /planning/groups` gibt es ab 0.13.1.

Zur Release-Vorbereitung gehört auch die Frage, ob eine Neuerung einen Hinweis auf der
Startseite braucht ([Hinweise auf Neuerungen](neuigkeiten.md)).

## Skripte (`backend/scripts/`)

Alle Skripte sind eigenständig ausführbar und können sowohl direkt als auch
im Container aufgerufen werden:

```bash
# Lokal (venv aktiv)
python scripts/<skript>.py

# Im Container
docker compose exec backend python scripts/<skript>.py
```

| Skript | Zweck | Flags |
|--------|-------|-------|
| `check_production.py` | **Betriebsprüfung vor der Inbetriebnahme.** Secrets, `ALLOWED_HOSTS`, `TRUSTED_PROXIES`, Auth-Adapter/`jwks_url`, `AUTH_DEBUG_USERINFO`, Proxy-Adresse, laufendes Schuljahr — die Einstellungen aus dem Sicherheits-Audit, deren Fehlen **nichts auslöst**. Rein lokal: kein Netz, keine DB. Exit 1 bei Fehlern | — |
| `check_litellm_config.py` | Modelle, Preise, `mode`, Function-Calling gegen den laufenden Proxy prüfen. Ergänzt `check_production.py` um die Modellseite | — |
| `create_litellm_teams.py` | LiteLLM-Teams einmalig anlegen (idempotent) | — |
| `weekly_budget_accrual.py` | **Budget-Zuteilung je Unterrichtswoche.** Hebt `max_budget` um einen Wochenbetrag an, gedeckelt auf `vorsprung_wochen` über dem Verbrauch. Idempotent; holt ausgefallene Wochen nach. Stellt beim Schuljahreswechsel Grenze **und** Verbrauch neu: Verbrauch seit Schulbeginn (SpendLogs, mindestens Nachrichten), versäumte Wochen nachgebucht | `--dry-run`, `--stichtag`, `--pseudonym`, `--neuaufbau` |
| `monthly_team_reconcile.py` | LiteLLM-Team-Zugehörigkeit angleichen (Jahrgang/Rolle). Rührt **keine** Budgets mehr an — hieß bis 08/2026 `monthly_budget_reconcile.py` | `--dry-run`, `--limit`, `--pseudonym` |
| `migrate_budget_duration.py` | **Einmalig:** entfernt `budget_duration: 1mo` aus der Proxy-DB (Umstellung Monats- → Wochenmodell). Über die API nicht möglich | `--dry-run`, `--verbrauch-zuruecksetzen` |
| `refresh_ecb_rate.py` | ECB-Wechselkurs abrufen und in DB speichern. Ohne Wirkung bei `LITELLM_PRICE_CURRENCY=EUR` | — |
| `seed_exchange_rate.py` | Wechselkurs für frische DB setzen (einmalig) | — |
| `cleanup_inactive_accounts.py` | Konten ohne Login > 90 Tage löschen | `--dry-run`, `--now`, `--limit` |
| `cleanup_stale_conversations.py` | Konversationen ohne Nachrichten > 93 Tage löschen | `--dry-run`, `--now` |
| `embedding_backfill.py` | Embeddings für Knoten ohne Embedding nachgenerieren | `--dry-run`, `--batch-size`, `--limit`, `--content-type` |
| `seed_methodik.py` | **Grundvokabular Methoden und Sozialformen** (schulweit, fachübergreifend). Idempotent über (Art, Titel); **füllt Lücken, überschreibt nichts** — nach dem ersten Lauf gehören die Knoten der Schule. Einträge ohne Kurzbeschreibung werden als `unvollstaendig` markiert und bekommen keinen Vektor; geänderte verlieren ihren, der Backfill legt einen neuen an | `--dry-run`, `--ueberschreiben` |
| `seed_fachbegriffe.py` | **Fachbegriffe und Stoffsteckbriefe aus einem Obsidian-Ordner** (Format: `_Format.md` im Quellordner; eine Datei = ein Knoten). Zwei Durchläufe — erst Knoten, dann Kanten, weil Wikilinks auf **Dateinamen** zeigen und gleichnamige Fassungen denselben Titel tragen. Anders als `seed_methodik.py` **gewinnt hier die Quelle**, solange in der Oberfläche niemand am Knoten gearbeitet hat (`metadata.seed_hash`); sonst überspringt der Lauf ihn und sagt es. Kanten des Seeds tragen `{"seed": true}` und werden nur bei Unterschied ersetzt — von Hand angelegte bleiben. Nicht auflösbare Verweise erzeugen **keine** Stubs, sie stehen nach Häufigkeit im Bericht | `--quelle` (Pflicht), `--fach`, `--dry-run`, `--ueberschreiben` |
| `seed_search_eval_nodes.py` | **Testknoten für die S2-Fälle des Prüfsatzes** (beschreibende Titel, wie sie der Bildungsplan nicht kennt). Ohne sie messen diese Fälle nichts. Weigert sich bei `ENVIRONMENT=production` | `--entfernen` |
| `search_eval.py` | **Prüfsatz für die semantische Suche.** Misst je Anfrage aus `config/search_eval.yaml`, ob das richtige Fach oben steht, auf welchem Platz der erwartete Knoten landet und ob das Nachschlagen ausgelöst hat. Ruft die **echte** Suchfunktion auf; der Recall-Vergleich gegen einen erzwungenen vollständigen Durchlauf bleibt als Wächter gegen einen wiederkehrenden Vektorindex | `--details`, `--frage`, `--fach`, `--knoten`, `--top-k`, `--json`, `--pruefsatz` |

`--dry-run` gibt aus, was gelöscht würde, ohne etwas zu löschen.
`--now <ISO-Timestamp>` simuliert einen anderen „Jetzt"-Zeitpunkt —
nützlich für Tests und für den Schuljahreswechsel.
