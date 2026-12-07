# Lokales Dev-Setup

Die Entwicklung läuft lokal ohne Docker Compose. Backend und Frontend werden
direkt gestartet; der LiteLLM-Proxy läuft als Prozess in der backend-venv (siehe
[LiteLLM lokal starten](#litellm-lokal-starten)).

## Voraussetzungen

- Python 3.10+ (`python3 --version`)
- Node.js 20+ (`node --version`)
- PostgreSQL erreichbar (lokal installiert oder als einzelner Docker-Container)
- LiteLLM-Proxy lokal in der backend-venv (Abschnitt unten)
- **Pandoc** — für den Office-Export (DOCX/ODT) von Werkstatt, Stundenentwurf und Curriculum:
  `brew install pandoc` (macOS) bzw. `apt-get install pandoc` (Linux). Fehlt es, ist der
  Office-Export deaktiviert (Feature-Flag) — der Rest läuft normal.

PostgreSQL als Docker-Container (ohne Compose):
```bash
docker run -d --name ki-postgres \
  -e POSTGRES_PASSWORD=devpassword \
  -e POSTGRES_DB=ggd_ki \
  -p 5432:5432 \
  postgres:16-alpine
```

## Backend

```bash
cd backend

# Virtuelle Umgebung anlegen und aktivieren
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate

# Abhängigkeiten installieren (inkl. spaCy + deutschem NER-Modell ~45 MB
# für die PII-Erkennung — als gepinntes Wheel in requirements.txt verankert)
pip install -r requirements.txt

# Konfiguration anlegen
cp .env.example .env
```

> **Reproduzierbare Installs (`requirements.lock`):** `requirements.txt` enthält die direkten
> Abhängigkeiten mit Ober-/Untergrenzen (menschlich gepflegt). Der daraus erzeugte
> `requirements.lock` pinnt **alle** (auch transitiven) Pakete auf exakte, getestete Versionen
> **mit Integritäts-Hashes** (inkl. des spaCy-Wheels). Für einen exakt reproduzierbaren Stand
> (CI/Fehlersuche, gleiche Python-Version wie die Dev-venv):
> ```bash
> uv pip install --require-hashes -r requirements.lock
> ```
> Nach dem Ändern einer Grenze in `requirements.txt` den Lock neu erzeugen und die Tests laufen
> lassen:
> ```bash
> uv pip compile requirements.txt --generate-hashes -o requirements.lock
> pytest tests/unit -q
> ```
>
> **Plattform-Hinweis:** Der Lock ist eine flache Auflösung ohne Environment-Marker — er gilt für
> die Python-Version/Plattform, auf der er erzeugt wurde (Dev-venv). Der Prod-Container
> (`backend/Dockerfile`, aktuell `python:3.12-slim`) installiert weiterhin aus `requirements.txt`
> (mit Obergrenzen). Soll der Lock dort erzwungen werden, ihn zielgerichtet **universal** für die
> Prod-Python-Version erzeugen und den Build als Validierung nutzen:
> ```bash
> uv pip compile --universal --python-version 3.12 requirements.txt --generate-hashes -o requirements.lock
> ```

> **Hinweis (PII-Modell):** Das deutsche NER-Modell `de_core_news_md` wird über eine
> gepinnte Wheel-URL in `requirements.txt` mitinstalliert — **nicht** über
> `python -m spacy download` (das scheitert in uv-/manchen Umgebungen). Schlägt der
> Wheel-Download fehl, das Wheel manuell laden und `pip install <pfad>.whl` ausführen.

Minimale `.env` für die lokale Entwicklung:

```
POSTGRES_PASSWORD=devpassword
DATABASE_URL=postgresql+asyncpg://postgres:devpassword@localhost:5432/ggd_ki
SCHOOL_SECRET=dev-school-secret-not-for-production
JWT_SECRET=dev-jwt-secret-not-for-production
LITELLM_PROXY_URL=http://localhost:4000
LITELLM_MASTER_KEY=sk-dev
# Provider-Key(s), die der lokale Proxy nutzt — nur die, die in der Dev-Config vorkommen.
OPENAI_API_KEY=sk-...
# oder für den EU-Pfad:
# IONOS_API_KEY='eyJ...'
# IONOS_API_BASE=https://openai.inference.de-txl.ionos.com/v1
LITELLM_DATABASE_URL=postgresql://postgres:devpassword@localhost:5432/litellm
# Namen aus der LiteLLM-Config, NICHT Anbieter-Modell-IDs.
CHAT_DEFAULT_MODEL=chat-standard
TITLE_MODEL=system-titel
BEGRIFFE_MODEL=system-begriffe
FRONTEND_ORIGIN=http://localhost:5173
ENVIRONMENT=development
AUTH_CONFIG_PATH=config/auth.yaml
BUDGET_TIERS_PATH=config/budget_tiers.yaml
PUBLIC_SCHOOL_NAME=GGD-KI-Plattform
```

```bash
# Datenbank-Migration
alembic upgrade head

# Entwicklungsserver starten (auto-reload bei Dateiänderungen)
uvicorn app.main:app --reload --reload-dir app --timeout-graceful-shutdown 3
# Backend läuft auf http://localhost:8000
# API-Doku: http://localhost:8000/docs
```

> **Warum die beiden Schalter:** Ohne `--reload-dir app` beobachtet uvicorn das ganze `backend/`,
> und jede Änderung an einem Test startet den Server neu. Ohne `--timeout-graceful-shutdown`
> wartet der Neustart, bis alle Verbindungen zu sind — ein offener Chat-Stream oder ein
> Abfrage-Intervall der Oberfläche hielt ihn dann unbegrenzt auf („Waiting for connections to
> close“, bis Strg+C). Mit 3 Sekunden bricht er sie ab. Auf Prod läuft uvicorn ohne `--reload`;
> dort ändert sich nichts.

## LiteLLM lokal starten

Früher zeigte `LITELLM_PROXY_URL` auf den im Homelab gehosteten Proxy
(`https://alan-dev.jckoester.de`). Im Dev-Setup läuft LiteLLM stattdessen lokal
als Prozess in der backend-venv auf `http://localhost:4000`. Das Backend spricht
den Proxy sowohl über die Management-API (User/Teams/Keys/Budgets/SpendLogs) als
auch über die OpenAI-kompatiblen Endpunkte (`/chat/completions`, `/embeddings`)
an — beides braucht einen **DB-gestützten** Proxy.

> **In Produktion läuft er als Dienst `litellm` der `docker-compose.yml`** (dort
> `http://litellm:4000`). Die Fassung ist dieselbe: `infra/litellm-requirements.txt` und
> das `image:` in der Compose sind aneinander gebunden, ein Unit-Test hält sie zusammen.
> Auch der Guardrail-Modulpfad ist absichtlich derselbe — der Container bindet
> `infra/guardrails` so ein, dass die Config-Vorlagen hier wie dort unverändert gelten.

### 1. Proxy-Abhängigkeiten installieren

Das Backend importiert `litellm` nicht (nur HTTP), daher steht es nicht in
`backend/requirements.txt`. Der Proxy inkl. Prisma bekommt eine **eigene venv**.

> **⚠ Nicht die backend-venv verwenden.** Die läuft auf Python 3.14; Proxy-Deps
> wie `orjson` haben dafür keine vorgebauten Wheels und scheitern beim
> Rust/PyO3-Build (`PyO3's maximum supported version (3.13)`). Deshalb eine
> dedizierte venv auf **Python 3.13** (oder ≤3.13) — dort gibt es Binär-Wheels,
> kein Compiler/Rust-Toolchain nötig.

```bash
# aus dem Repo-Root:
python3.13 -m venv infra/litellm-venv
source infra/litellm-venv/bin/activate
pip install -r infra/litellm-requirements.txt

# Prisma-Client einmalig erzeugen. Wichtig: --schema auf LiteLLMs mitgeliefertes
# Schema zeigen (nacktes `prisma generate` sucht im Projektordner und findet es
# nicht). Pfad versionsunabhängig auflösen:
SCHEMA=$(python -c "import litellm, os; print(os.path.join(os.path.dirname(litellm.__file__), 'proxy', 'schema.prisma'))")
prisma generate --schema="$SCHEMA"
```

Die venv `infra/litellm-venv/` ist in `.gitignore` ausgenommen. Das Start-Skript
(Schritt 4) aktiviert die venv **und** generiert den Prisma-Client automatisch,
falls er noch fehlt — die beiden Zeilen oben sind also optional, aber nützlich
zum Verifizieren.

> **Warum `prisma` extra?** Bei LiteLLM 1.83.7 hängt `prisma` am Extra
> `extra-proxy`, nicht an `proxy` — `litellm[proxy]` allein lässt den Proxy mit
> `ModuleNotFoundError: No module named 'prisma'` abbrechen. Deshalb ist
> `prisma==0.11.0` in `infra/litellm-requirements.txt` explizit gepinnt.

### 2. Eigene Postgres-DB für den Proxy anlegen

LiteLLM legt seine Tabellen (Virtual Keys, Teams, Budgets, SpendLogs) über
Prisma an. Dafür eine **separate** Datenbank verwenden — nicht die App-DB, damit
sich Prisma- und Alembic-Schema nicht in die Quere kommen:

```bash
createdb -U postgres litellm
# oder in psql:  CREATE DATABASE litellm;
```

`LITELLM_DATABASE_URL` in `.env` muss ein **plain** `postgresql://`-DSN sein
(nicht der `postgresql+asyncpg://`-DSN des Backends).

### 3. Config anlegen

```bash
cp infra/litellm_config.dev.example.yaml infra/litellm_config.dev.yaml
```

Die Config bestimmt, unter welchen Namen die Modelle ansprechbar sind — die `.env` fragt
genau diese Namen an. **Kein Modellname steht im Code.** Wer andere will, ändert
`model_name` hier und die passende Variable in `.env`.

Wer den EU-Pfad lokal nachstellen möchte, nimmt statt der Dev-Vorlage die vollständige
IONOS-Fassung; sie bringt das Namensschema, Preise und den Jugendschutz-Klassifikator mit:

```bash
cp infra/litellm_config.ionos.example.yaml infra/litellm_config.dev.yaml
# darin health_file auf einen lokalen Pfad setzen: ../data/guardrail_health.json
```

Beim Embedding-Modell zusätzlich `EMBEDDING_DIMENSIONS` beachten — der Wert muss zur
Datenbankspalte passen, siehe
[Runbook: Embedding-Modell wechseln](../runbooks/modellwechsel.md).

> Das Startskript prüft, welche `os.environ/…`-Variablen die **gewählte** Config
> referenziert, und bricht ab, wenn eine davon fehlt. Es verlangt also keinen
> OpenAI-Schlüssel, wenn die Config gar keinen braucht.

### 4. Proxy starten

Am einfachsten über das Start-Skript (lädt `.env`, aktiviert die venv, prüft
Pflicht-Variablen):

```bash
./infra/litellm_start_dev.sh          # Port 4000; PORT=… / CONFIG=… überschreibbar
```

Oder von Hand — dann genau wie das Skript **aus `infra/` heraus und mit den Guardrails im
`PYTHONPATH`**. Sonst bricht der Proxy beim Start mit `No module named 'moderation_core'` ab: Die
Jugendschutz-Guardrails der Vorlagen liegen als Python-Module in `infra/guardrails/`.

```bash
# aus dem Repo-Root:
source infra/litellm-venv/bin/activate
set -a && source .env && set +a          # OPENAI_API_KEY, LITELLM_MASTER_KEY, … exportieren
export PYTHONPATH="$PWD/infra/guardrails${PYTHONPATH:+:$PYTHONPATH}"
cd infra && litellm --config litellm_config.dev.yaml --port 4000
```

> **Postgres.app:** Verbindungen ohne Passwort verlangen eine Freigabe je aufrufender App — beim
> ersten Start erscheint ein Dialog. Aus einem losgelösten Prozess (`nohup`, eine Shell ohne
> Fenster, ein Agent) kann er nicht erscheinen; die Verbindung schlägt dann scheinbar grundlos
> fehl. Den Proxy einmal aus einem Terminal starten und die Freigabe erteilen.

### 5. Prüfen

```bash
# Modelle sichtbar? (Master-Key aus .env)
curl -s http://localhost:4000/models -H "Authorization: Bearer $LITELLM_MASTER_KEY"

# Chat-Completion durchreichen
curl -s http://localhost:4000/chat/completions \
  -H "Authorization: Bearer $LITELLM_MASTER_KEY" \
  -H "Content-Type: application/json" \
  -d '{"model":"chat-standard","messages":[{"role":"user","content":"ping"}]}'
```

Liefern beide Aufrufe eine sinnvolle Antwort, kann das Backend gestartet werden.
Zum schnellen Zurückschalten auf den Homelab-Proxy die auskommentierte
`LITELLM_PROXY_URL`-Zeile in `.env` wieder aktivieren.

### Admin-UI des Proxys (optional)

Der Proxy bringt eine eigene Admin-UI unter `http://localhost:4000/ui` mit
(Keys, Teams, Budgets, SpendLogs einsehen). Der Login ist standardmäßig:

- **Username:** `admin`
- **Passwort:** der Wert von `LITELLM_MASTER_KEY`

Häufiger Stolperstein: Der Master-Key gehört ins **Passwort**-Feld, nicht ins
Username-Feld. Wer lieber einen kurzen Dev-Login statt des langen Keys möchte,
setzt in `.env` `UI_USERNAME`/`UI_PASSWORD` und startet den Proxy neu:

```
UI_USERNAME=admin
UI_PASSWORD=dev
```

Diese UI betrifft **nur** den Proxy. Der Login der GGD-KI-Plattform selbst
(`http://localhost:5173`) läuft unabhängig davon über den `yaml_test`-Adapter
(siehe [Test-Authentifizierung](#test-authentifizierung)).

**Persistenz von UI-Einträgen:** Über die UI angelegte Modelle/Credentials
überleben einen Neustart nur, wenn `store_model_in_db: true` in
`general_settings` gesetzt ist (in der Dev-Config bereits aktiv). Ohne die
Option leben sie nur im Speicher und sind nach dem Stopp weg. Die statische
`model_list` in der Config bleibt davon unberührt; die UI-Einträge kommen
additiv aus der DB dazu. Die api_keys der Credentials werden verschlüsselt
gespeichert — der Schlüssel ist `LITELLM_SALT_KEY` (Fallback: `LITELLM_MASTER_KEY`).
Wird der Master-Key rotiert, ohne dass ein fester `LITELLM_SALT_KEY` gesetzt ist,
sind bereits gespeicherte Credentials nicht mehr entschlüsselbar — für stabile
Dev-Umgebungen daher am besten einen festen `LITELLM_SALT_KEY` setzen.

## Frontend

```bash
cd frontend

npm install

npm run dev
# Frontend läuft auf http://localhost:5173
# /api wird automatisch an http://localhost:8000 proxied (vite.config.js)
```

`npm run dev` und `npm run build` erzeugen vorher `src/lib/taxonomy.js` aus
`backend/app/context/taxonomy.yaml` (`scripts/generate_taxonomy.py`, braucht PyYAML). Dafür
nehmen sie das Python der Backend-venv, falls es `backend/venv` gibt, sonst `python3` — so
wie im Frontend-Image, das `python3-yaml` mitbringt. Das System-`python3` zu nehmen, ging
schief, sobald Homebrew es auf eine neue Version hob: Dort fehlte PyYAML, und der Start
brach mit `ModuleNotFoundError: No module named 'yaml'` ab (11.10.2026, Python 3.15).

### Von anderen Geräten im Netz testen (Handy, Tablet)

Standardmäßig lauscht der Dev-Server nur auf `localhost`. Mit `--host` lauscht er auf allen
Netzwerkschnittstellen:

```bash
cd frontend
npm run dev -- --host
#   ➜  Local:   http://localhost:5173/
#   ➜  Network: http://192.168.x.y:5173/   ← diese Adresse auf dem Gerät öffnen
```

Das Gerät muss im selben Netz sein (WLAN). Die eigene Adresse zeigt Vite unter „Network" an,
sonst `ipconfig getifaddr en0` (macOS).

**Nur das Frontend wird freigegeben.** Backend, LiteLLM und Postgres bleiben auf `localhost`:
Alle Aufrufe gehen über den Vite-Proxy (`/api` → `localhost:8000`), das Gerät spricht nur mit
Vite. Deshalb ist auch sonst nichts umzustellen:

- **Anmeldung:** Die Cookies tragen in `ENVIRONMENT=development` kein `Secure`
  (`app/auth/router.py`), sie funktionieren also über `http://` mit IP-Adresse.
- **`FRONTEND_ORIGIN`** bleibt `http://localhost:5173`. Es steuert CORS und die Links in
  Krisen-Benachrichtigungen; über den Proxy ist jede Anfrage same-origin, CORS greift nicht.
- **`ALLOWED_HOSTS`** ist in Dev nicht gesetzt (`*`). Wer es lokal setzt, muss die IP
  ergänzen — sonst antwortet das Backend mit 400.

Zwei Dinge, die auffallen können:

- **macOS-Firewall:** Beim ersten Start mit `--host` fragt macOS womöglich, ob `node`
  eingehende Verbindungen annehmen darf. Ohne Zustimmung lädt die Seite auf dem Gerät nicht.
- **Hostname statt IP** (`http://macbook.local:5173`): Vite lässt fremde Hostnamen erst zu,
  wenn sie in `server.allowedHosts` (`vite.config.js`) stehen. Mit der IP-Adresse ist nichts
  einzutragen.

⚠️ Mit `--host` ist der Dev-Server für **jedes Gerät im Netz** erreichbar, samt
Test-Anmeldung (`yaml_test`). Nur im eigenen WLAN so starten, nicht in fremden Netzen.

## Render-Sidecar (für Schaltpläne & PDF-Mathe)

Server-Rendering (CircuiTikZ, MathJax-Mathe im PDF) läuft über einen **eigenen Node-Dienst**,
der — wie LiteLLM — lokal in einem separaten Terminal gestartet wird:

```bash
cd render-sidecar
npm install          # einmalig (node-tikzjax + mathjax-full, ~5 MB WASM)
npm start            # http://127.0.0.1:3200
```

Das Backend erreicht ihn per Default unter `http://127.0.0.1:3200` (`RENDER_SIDECAR_URL`).
**Läuft er nicht**, zeigen Schaltpläne im Chat einen Fehler-Platzhalter und PDF-Formeln
erscheinen als Quelltext — Funktionsgraphen (```plot) laufen dagegen in-process im Backend und
brauchen den Sidecar nicht. Details: [Server-Rendering](server-rendering.md).

## Test-Authentifizierung

Für die lokale Entwicklung den `yaml_test`-Adapter verwenden — kein SSO-Provider
erforderlich, Login über ein einfaches Formular.

`config/auth.yaml`:
```yaml
adapter: yaml_test
yaml_test:
  users_file: config/test_users.yaml
```

`config/test_users.yaml` aus der Beispieldatei anlegen:
```bash
cp config/test_users.example.yaml config/test_users.yaml
```

Die Beispieldatei enthält bereits Testnutzer für alle Rollen. Der Login
erfolgt über die normale Login-Seite der Plattform mit Benutzername und Passwort.

## Typ-Prüfung und Linting

```bash
# Frontend: Svelte-Typen prüfen
cd frontend && npm run check

# Frontend: ESLint
cd frontend && npm run lint

# Backend: keine automatische Typ-Prüfung konfiguriert (mypy optional)
```

## Prüflauf und Push-Hook

`scripts/test.sh` führt alles zusammen aus — Backend-Unit- und Integrationstests, den
Abgleich von Modell und Schema (`alembic check`, seit 0.34), die Scraper-Tests
(`scripts/tests`, seit 0.34), Frontend-Tests, Svelte-Typprüfung und ESLint. Der Rückgabewert
ist nur bei durchweg grünem Lauf 0.

```bash
scripts/test.sh              # alles, ~2½ min
scripts/test.sh --schnell    # ohne Integrationstests und alembic check (wenn PostgreSQL nicht läuft)
```

`alembic check` läuft gegen die **Entwicklungsdatenbank** (`DATABASE_URL`) und verlangt, dass sie
auf dem neuesten Stand ist (`alembic upgrade head`). Schlägt der Schritt fehl, steht ein Index,
eine Spalte oder eine Bedingung nur in einer Migration oder nur im Modell — tragen Sie sie dort
nach, wo sie fehlt. Sonst schlüge `alembic revision --autogenerate` vor, sie zu löschen.

Bei Erfolg steht je Schritt eine Zeile da; schlägt einer fehl, erscheinen die
letzten Ausgabezeilen und der Befehl zum Nachstellen. Die übrigen Schritte laufen
trotzdem weiter — ein Lauf, der beim ersten Fehler abbricht, verschweigt den Rest.

**Als Push-Hook aktivieren** (einmalig je Arbeitskopie — `.git/hooks/` ist nicht
versioniert, `core.hooksPath` zeigt deshalb auf ein Verzeichnis im Repo):

```bash
git config core.hooksPath .githooks
```

Danach läuft die Prüfung vor jedem `git push`. Ausgenommen ist ein Push nur von Tags
(`git push --tags`, seit 0.50): Der getaggte Commit ist mit dem Branch schon geprüft
worden. Ob er wirklich schon auf dem Remote liegt, prüft der Hook nicht. Bewusst umgehen
geht mit `git push --no-verify`; rückgängig machen mit `git config --unset core.hooksPath`.

> **Warum vor dem Push und nicht vor jedem Commit:** Zuerst hing der Lauf am
> Commit. Bei rund neun Commits am Tag (Spitzen über dreißig) summierte sich das
> auf über zwei Stunden Wartezeit in zwei Monaten, ohne mehr zu schützen —
> ungepushter Code stört niemanden. Ein Pre-Commit-Hook prüft zudem den
> Arbeitsbaum, nicht den Index: Er kann grün sein, während der Commit kaputt ist,
> und rot wegen einer unbeteiligten Baustelle.
>
> **Der eigenständige Beitrag dieses Laufs sind die Integrationstests** — der
> GitHub-Workflow fährt sie noch nicht (siehe unten). Steht diese Stufe, kann der
> Hook ersatzlos weg.

> **Warum es das überhaupt gibt:** Bis 09/2026 lief die Suite nur von Hand, und
> zwar meist nur `tests/unit`. Drei Integrationstests standen dadurch wochenlang
> rot, ohne dass es auffiel.

### Auf GitHub

`.github/workflows/tests.yml` fährt bei jedem Push denselben Umfang wie
`scripts/test.sh --schnell` — Frontend-Tests, `check`, `lint`, die
Backend-Unit-Tests und (seit 0.34) die Scraper-Tests, in zwei parallelen Jobs auf Linux. Der Hook ist eine lokale
Leitplanke (umgehbar, nur in dieser Arbeitskopie); der Workflow ist die Instanz,
die unabhängig von der eigenen Maschine urteilt.

**Die Integrationstests laufen dort noch nicht.** Sie brauchen einen
Service-Container mit pgvector; das ist die nächste Stufe.

⚠️ **Die Suite ist nicht aus sich heraus lauffähig.** In einem frischen Klon
fallen 110 der 2478 Unit-Tests, weil sie `config/*.yaml` lesen — Dateien, die
zu Recht gitignored sind und nur als `.example` im Repo liegen. Der Workflow
kopiert die Beispiele deshalb vor dem Lauf. Das ist ein Notnagel: Tests sollten
Betreiber-Konfiguration nicht lesen, sondern ihren Loader mit einem Literal
patchen (Vorbild: `test_budget_tiers.py`). Wer eine dieser Testdateien anfasst,
räumt am besten gleich mit auf.

Ein zweiter Punkt derselben Art: `budget_tiers_path` hat einen cwd-relativen
Vorgabewert, der aus `backend/` heraus ins Leere trifft — lokal rettet das ein
`.env`-Eintrag, im Workflow eine gesetzte `BUDGET_TIERS_PATH`.
