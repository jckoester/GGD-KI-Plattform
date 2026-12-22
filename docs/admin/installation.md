# Installation

## Systemvoraussetzungen

- **Docker** ≥ 24
- **Docker Compose** ≥ 2.20 (als Plugin: `docker compose`, nicht `docker-compose`)
- Eine öffentlich erreichbare Domain (für HTTPS und den OAuth-Redirect des SSO-Providers)
- Internetzugang zu mindestens einem KI-Anbieter
- Internetzugang **beim Build** (das Backend-Image lädt aus `requirements.txt` u. a. das
  deutsche NER-Modell `de_core_news_md` ~45 MB von GitHub für die PII-Erkennung)

## Schritt 1: Repository klonen

```bash
git clone https://github.com/jckoester/GGD-KI-Plattform.git ki-plattform
cd ki-plattform
git checkout "$(git tag --sort=-v:refname | head -1)"   # neueste Version
```

> **Auf eine Version, nicht auf `main`.** Auf `main` liegt auch angefangene Arbeit an der
> nächsten Version. Welcher Stand installiert ist, beantwortet später `git describe --tags`;
> das Aktualisieren beschreibt [Updates & Wartung](updates-und-wartung.md).

## Schritt 2: Konfiguration anlegen

Alle Konfigurationsdateien liegen im Verzeichnis `config/` und `infra/`.
Aus den mitgelieferten Beispieldateien jeweils eine produktive Kopie erstellen:

```bash
cp .env.example                          .env
cp infra/litellm_config.example.yaml     infra/litellm_config.yaml

for f in auth budget_tiers subjects crisis_triggers help_resources \
         rate_limits pedagogy image_blocklist artifact_limits school_year \
         home_experiment_triggers druck_triggers druck_korpus; do
  cp "config/$f.example.yaml" "config/$f.yaml"
done
```

> **Alle kopieren, auch wenn nicht jede den Start verhindert.** Diese Dateien stehen in
> `.gitignore` und werden vom Repository nicht mitgeliefert; **auf die `.example`-Fassung
> fällt keine von ihnen zurück**. `auth`, `crisis_triggers` und `image_blocklist` brechen ohne
> ihre Datei mit `FileNotFoundError` ab. `budget_tiers` und `school_year*` werden seit Stufe B nur
> noch einmal für die Übernahme gelesen; fehlen sie, gelten die Standardwerte, und Budget und
> Schuljahr richten Sie auf der Oberfläche ein.
> ⚠️ **`home_experiment_triggers` ebenfalls — aber erst beim ersten Schüler-Chat**,
> nicht beim Start: Der Sicherheitsauslöser für Versuche zu Hause wird je Nachricht
> gelesen. Ein Rauchtest mit einem Lehrkraft-Konto übersieht das.
> `druck_triggers` und `druck_korpus` fehlen ohne Abbruch: Die Zug-Auslöser greifen dann nicht
> oder nur über die Muster (Warnung im Log).
> `rate_limits` und `artifact_limits` starten mit eingebauten Vorgaben und einer Warnung
> im Log — was leicht übersehen wird. `config/subjects.yaml` braucht spätestens Schritt 6.
>
> **`infra/litellm_config.yaml` ist besonders empfindlich:** Sie wird als Datei in den
> Proxy-Container eingehängt. Fehlt sie, legt Docker an ihrer Stelle ein leeres
> **Verzeichnis** an, und der Proxy startet nicht — mit einer Fehlermeldung, die auf
> alles Mögliche hindeutet, nur nicht auf eine vergessene Kopie.

Anschließend `.env` mit einem Texteditor öffnen und mindestens diese
Pflichtfelder befüllen:

```bash
# Datenbankpasswort (zufällig generieren):
POSTGRES_PASSWORD=$(openssl rand -base64 32)

# Pseudonymisierungsschlüssel — NIEMALS nach Inbetriebnahme ändern:
SCHOOL_SECRET=$(openssl rand -base64 32)

# Schlüssel für JWT-Tokens:
JWT_SECRET=$(openssl rand -base64 32)

# LiteLLM-Zugangsschlüssel (frei wählbar, muss mit litellm_config.yaml übereinstimmen):
LITELLM_MASTER_KEY=sk-$(openssl rand -hex 16)

# Verschlüsselt die in der Proxy-DB abgelegten Anbieter-Zugänge. JETZT setzen und nie
# mehr ändern — sonst sind gespeicherte Credentials später nicht mehr lesbar:
LITELLM_SALT_KEY=sk-$(openssl rand -hex 16)

# Der Proxy läuft als Dienst `litellm` derselben Compose — NICHT localhost:
LITELLM_PROXY_URL=http://litellm:4000

# EIGENE Datenbank für den Proxy — plain postgresql://, nicht der asyncpg-DSN der App:
LITELLM_DATABASE_URL=postgresql://postgres:<POSTGRES_PASSWORD>@db:5432/litellm
```

> **`localhost` ist im Container das Backend selbst.** Bleibt `LITELLM_PROXY_URL` auf
> dem Vorgabewert aus `.env.example` (der für die lokale Entwicklung gilt), startet alles
> normal — nur jeder Chat scheitert mit „Connection refused".

Die Modell-Variablen (`CHAT_DEFAULT_MODEL`, `TITLE_MODEL`, `EMBEDDING_MODEL`) und den
Zugang zum KI-Anbieter füllt der nächste Schritt — sie hängen davon ab, welche Modelle
in der LiteLLM-Config stehen.

Die vollständige Beschreibung aller Variablen steht in [Konfigurationsdateien](konfiguration.md).

## Schritt 3: Modelle eintragen

Ohne diesen Schritt startet die Plattform, aber **kein Chat funktioniert**. Er ist der
einzige Schritt, den keine Vorlage vorwegnehmen kann: Welcher Anbieter, welche Modelle und
welche Preise, entscheidet die Schule.

**1. Anbieter wählen.** Gemessene Preise, Fähigkeiten und Fallstricke je Anbieter stehen
in [Vor der Installation → Modellwahl](vor-der-installation.md#modellwahl). Die
Entscheidung über das **Embedding-Modell** vorziehen: Seine Vektorbreite lässt sich später
nur mit Schemaänderung und vollständigem Re-Embedding korrigieren
([Runbook Modellwechsel](../runbooks/modellwechsel.md)).

**2. `model_list` befüllen.** Fertige, vollständige Blöcke für IONOS, Mistral, OpenAI,
Anthropic und den Mischbetrieb stehen in
[Modell-Szenarien](modell-szenarien.md) — sie lassen sich übernehmen und nur beim
Preis nachziehen. Für den EU-Betrieb ist `infra/litellm_config.ionos.example.yaml` die
bessere Ausgangsdatei als die allgemeine Vorlage.

> **Die `model_name`s sind Aufgabennamen, keine Produktnamen** — `chat-standard` statt
> `gpt-4o-mini`. Sie stehen in der `.env`, in Assistenten-Datensätzen und in den
> Team-Allowlists, und Schüler:innen lesen sie im Modellwähler. Wer rohe Produktnamen
> einträgt, macht den Filter `MODEL_PICKER_HIDDEN_PREFIXES` wirkungslos (das Titelmodell
> steht dann sichtbar im Dropdown) und fasst bei jedem Anbieterwechsel `.env` und
> Datenbank an. Begründung und Stufenschema:
> [Modelle & Assistenten](modelle-und-assistenten.md#welche-modelle-es-geben-sollte).

**3. Zugang und Namen in die `.env` eintragen.** Die Werte sind die `model_name`s aus der
LiteLLM-Config, nicht die Modell-IDs des Anbieters:

```bash
OPENAI_API_KEY=…            # bzw. IONOS_API_KEY / MISTRAL_API_KEY / ANTHROPIC_API_KEY
CHAT_DEFAULT_MODEL=chat-standard
PLANUNG_MODEL=chat-komplex   # seit 0.49: Planungsassistenten ohne eigenes Modell
TITLE_MODEL=system-titel
BEGRIFFE_MODEL=system-begriffe
VORSCHLAG_MODEL=system-vorschlag
AUFGABE_MODEL=system-vorschlag      # Aufgaben-Weiterleitung im freien Schüler-Chat
AUFGABE_ZIEL_MODEL=chat-komplex
EMBEDDING_MODEL=embedding-standard
EMBEDDING_DIMENSIONS=1536   # muss zur Vektorbreite des gewählten Modells passen
```

Drei Dinge scheitern hier **still** — nichts stürzt ab, es passiert nur nicht das
Gewünschte. Sie stehen mit ihren Folgen in
[Konfiguration → Drei Dinge, die still schiefgehen](konfiguration.md#drei-dinge-die-still-schiefgehen):
fehlendes `supports_function_calling`, fehlende Token-Preise, fehlende `IMAGE_PRICES`.

Geprüft wird das in Schritt 9, sobald der Proxy läuft.

## Schritt 4: Docker Compose starten

```bash
docker compose up -d
```

Alle Container starten nun. Den Status prüfen:

```bash
docker compose ps
```

Alle Services sollten den Status `healthy` bzw. `running` erreichen. Der
`db`-Container muss healthy sein, bevor `backend` startet — das wird durch
den `depends_on`-Healthcheck im `docker-compose.yml` sichergestellt.

**Der LiteLLM-Proxy startet mit.** Er ist ein Dienst dieser Compose (`litellm`), kein
eigener Stack. Beim ersten Start legt er sein Datenbankschema an; bis er `healthy` meldet,
vergeht bis zu eine Minute. Die Datenbank dafür — `litellm`, getrennt von `ggd_ki` —
erzeugt `infra/db-init/` beim allerersten Hochlauf des `db`-Containers.

> **Nur bei einer bestehenden Installation:** Postgres führt das Init-Verzeichnis
> ausschließlich bei leerem Datenverzeichnis aus. Wer eine schon laufende Datenbank hat,
> legt die zweite Datenbank einmalig selbst an — sonst bleibt `litellm` in einer
> Neustartschleife:
>
> ```bash
> docker compose exec db psql -U postgres -c "CREATE DATABASE litellm"
> ```
>
> Kommt der Proxy aus einem bisher getrennten Stack, ist das nur der erste von mehreren
> Schritten: [Runbook LiteLLM-Umzug](../runbooks/litellm-in-die-compose.md).

Die Proxy-Oberfläche (`/ui`) ist absichtlich **nur auf `127.0.0.1`** veröffentlicht: Wer
sie erreicht, hat mit dem Master-Key Zugriff auf Schlüssel und Budgets. Zugriff von einem
Arbeitsplatz aus über einen SSH-Tunnel:

```bash
ssh -L 4000:127.0.0.1:4000 admin@ki.beispielschule.de
```

## Schritt 5: Datenbank-Migration

```bash
docker compose run --rm backend alembic upgrade head
```

Dieser Befehl legt alle Datenbanktabellen an. Er ist bei jeder Installation
und nach jedem Update mit neuen Migrationen auszuführen.

## Schritt 6: Fächer einspielen

Die Fächer-Tabelle wird nicht automatisch befüllt. Vor dem ersten Login müssen
die Fächer aus `config/subjects.yaml` in die Datenbank eingespielt werden:

```bash
docker compose exec backend python scripts/seed_subjects.py
```

Das Skript liest `config/subjects.yaml` und legt alle darin definierten Fächer
(Slug, Name, Icon, Farbe, Jahrgangsstufen, Bildungsplan-Fachcode, SSO-Aliase)
per Upsert an. Es ist idempotent — mehrfaches Ausführen aktualisiert bestehende
Einträge, legt keine Duplikate an.

> **Nach Code-Änderung in `subjects.yaml`** (neuer/geänderter `fach_code`) dieses
> Seed-Skript erneut ausführen — sonst kennt die Datenbank die neuen Codes nicht.

> **Entfernte oder umbenannte Fächer:** Der Standardlauf *löscht nichts*. Fächer,
> die nicht (mehr) in der YAML stehen (z. B. nach Umbenennung wie „Kunst" →
> „Bildende Kunst" oder Aufspaltung von „Religion" in Ev./Kath./Isl.), bleiben
> sonst als verwaiste Zeilen in der DB — sie tauchen weiter im Fach-Dropdown auf
> und zeigen u. U. einen leeren Bildungsplan (die andere `id` trägt den Fachplan).
> Solche Zeilen meldet das Skript als Warnung. Zum Entfernen:
>
> ```bash
> docker compose exec backend python scripts/seed_subjects.py --prune
> ```
>
> `--prune` löscht **nur unreferenzierte** verwaiste Fächer; Fächer, die noch von
> Konversationen, Gruppen, Assistenten o. Ä. referenziert werden, werden nie
> gelöscht, sondern mit Referenzzählung gemeldet.

> **Wichtig:** Ohne diesen Schritt können Nutzer:innen zwar Fächer und Gruppen
> aus dem SSO-System sehen, aber die Fach-Zuordnung (Icon, Farbe) fehlt. Bei
> Lehrkräften erscheinen SSO-Unterrichtsgruppen nicht in der Fach-Ansicht.

## Schritt 7: Initialen Wechselkurs eintragen

Das Budget-System rechnet intern in USD und benötigt einen EUR/USD-Wechselkurs
in der Datenbank. Den aktuellen Kurs (z. B. von der EZB) eintragen:

```bash
docker compose exec backend python scripts/seed_exchange_rate.py --rate 1.08
```

Der monatliche Cron-Job aktualisiert den Kurs danach automatisch. Das Skript
bricht ab, wenn bereits ein Eintrag vorhanden ist.

## Schritt 8: LiteLLM-Teams anlegen

Einmalig nach der Erstinstallation. **Zuerst prüfen, dass der Proxy bereit ist** — dieser
Schritt und der nächste sprechen ihn an:

```bash
docker compose ps litellm      # STATUS muss (healthy) zeigen
```

```bash
docker compose exec backend python scripts/create_litellm_teams.py
```

Dieses Skript legt in LiteLLM die Teams an, über die Budgets und
Modell-Freischaltungen pro Nutzergruppe durchgesetzt werden. Es ist idempotent —
mehrfaches Ausführen ist unschädlich.

### Systemschlüssel

Einbettungen für Suche, Import und Backfill gehören keiner Person. Sie laufen über einen
eigenen Schlüssel, damit nicht jede Suche den Master-Key trägt, der am Proxy alles darf.
Ein gewöhnlicher Virtual Key genügt, ohne Budget:

```bash
docker compose exec backend sh -c \
  'curl -s $LITELLM_PROXY_URL/key/generate \
     -H "Authorization: Bearer $LITELLM_MASTER_KEY" -H "Content-Type: application/json" \
     -d "{\"key_alias\": \"system\"}"'
```

Den Wert von `"key"` aus der Antwort als `LITELLM_SYSTEM_KEY` in die `.env` eintragen und
das Backend neu erzeugen — `restart` liest die `.env` nicht neu:

```bash
docker compose up -d backend
```

Ohne diesen Schlüssel läuft alles weiter, nur über den Master-Key; der Start meldet das
als Warnung. Was die Plattform für sich selbst verbraucht, zeigen `/budget` und
`/statistics/costs` als Zeile **System** — unabhängig davon, welcher Schlüssel benutzt
wird.

## Schritt 9: Modellkonfiguration prüfen

Jetzt läuft der Proxy, und die Konfiguration aus Schritt 3 lässt sich gegen ihn abgleichen:

```bash
docker compose exec backend python scripts/check_litellm_config.py
```

Das Skript meldet genau die Fälle, die sonst erst im Betrieb auffallen — und dort nicht als
Fehler, sondern als „funktioniert irgendwie nicht": Modellnamen aus der `.env`, die der
Proxy nicht kennt, fehlendes `supports_function_calling`, fehlende Token- oder Bildpreise,
falsch gesetztes `mode` und nicht ersetzte Platzhalter.

Was es **nicht** prüfen kann, ist der Praxistest: eine Chat-Antwort erzeugen und
nachsehen, dass die zugehörige SpendLog-Zeile einen Betrag **größer als 0** trägt. Steht
dort 0, greifen weder Budgets noch die 429-Sperre noch die Kostenstatistik.

Die zweite Hälfte der Prüfung betrifft den Betrieb — Secrets, Host-Schutz, Audit-IP,
Anmeldung, Schuljahr:

```bash
docker compose exec backend python scripts/check_production.py
```

Sie kommt ohne Netz aus. Nur das Schuljahr liest sie, nur lesend, aus der Datenbank; ist sie
nicht erreichbar, etwa vor dem ersten Start, nimmt sie die Jahresdateien in `config/` und sagt
das. In den Sommerferien zwischen zwei Schuljahren gibt sie dazu nur einen Hinweis, nach dem
Stichtag ohne neues Schuljahr einen Fehler. Sie meldet die Einstellungen, deren Fehlen
**nichts auslöst**: `ALLOWED_HOSTS` auf `*` heißt Host-Schutz aus, ein
Loopback-`TRUSTED_PROXIES` hinter dem nginx-Container heißt, dass im Protokoll der
Krisen-Einsicht (`conversation_access_audit`) die Adresse des Proxys statt der lesenden
Person steht. Beides läuft sonst jahrelang
unbemerkt.

Was auch dieses Skript nicht sehen kann, sagt es am Ende selbst — allen voran, ob die
Rolle `review` tatsächlich an Personen vergeben ist. Ohne sie gibt es kein Krisenteam:
Niemand sieht die Krisen-Meldungen, niemand kann einen Fall öffnen; nachsehen unter `/settings/users` mit dem Rollenfilter.

## Schritt 10: Reverse Proxy einrichten

Der nginx-Container hört auf Port 80 und leitet Anfragen intern an Backend und
Frontend weiter. Für HTTPS wird ein vorgelagerter Reverse Proxy empfohlen.

### Option A: Caddy (empfohlen — automatisches TLS via Let's Encrypt)

```
# infra/Caddyfile (aus infra/Caddyfile.example anpassen)
ki.beispielschule.de {
    reverse_proxy localhost:80
}
```

Caddy als Systemdienst oder in einem separaten Container betreiben.

### Option B: Externer nginx mit TLS

Den internen nginx-Port in `docker-compose.yml` auf einen anderen Host-Port
legen (z. B. `8080:80`) und einen externen nginx als TLS-Terminator davor
schalten.

⚠️ **Die Upload-Grenze gilt am äußersten Proxy.** Steht ein eigener nginx oder Caddy
davor, entscheidet dessen `client_max_body_size` — der mitgelieferte nginx sieht eine zu
große Anfrage dann gar nicht mehr, und die Fachschaft bekommt beim Einspielen ihrer
Fachbegriffe ein nacktes „Request Entity Too Large" ohne Hinweis, was zu groß war. Den
Wert dort mindestens so hoch setzen wie `NGINX_MAX_BODY_SIZE` (Vorgabe `24m`, siehe
[Upload-Grenzen](konfiguration.md#upload-grenzen)).

## Schritt 11: Erster Login und Grundkonfiguration

1. Die Plattform im Browser unter der konfigurierten Domain aufrufen.
2. Mit einem Konto einloggen, das im SSO-Provider der Gruppe mit der Rolle
   `admin` zugeordnet ist (gemäß `group_role_map` in `auth.yaml`).
3. **Modell-Freischaltung:** Unter `/settings/models` für jede Nutzergruppe
   mindestens ein Modell aktivieren — solange die Matrix leer ist, können
   Nutzer:innen keine Anfragen stellen.

   > **Das Titelmodell (`TITLE_MODEL`) gehört in *jede* Gruppe.** Die Titelgenerierung
   > läuft über den persönlichen Virtual Key der Nutzer:innen, nicht über den Master-Key —
   > LiteLLM prüft also deren Allowlist. Fehlt es, bleiben die Gespräche unbetitelt, ohne
   > dass irgendwo ein Fehler erscheint. Dass `MODEL_PICKER_HIDDEN_PREFIXES` es aus dem
   > Chat-Dropdown ausblendet, ändert daran nichts: Der Filter ist rein kosmetisch, in
   > dieser Matrix bleibt das Modell sichtbar.

   > **Das Begriffsmodell (`BEGRIFFE_MODEL`) gehört in die Gruppe der Lehrkräfte.** Aus
   > demselben Grund wie das Titelmodell: Der Vorschlag läuft über den Virtual Key der
   > Lehrkraft. Fehlt die Freigabe, bleibt die Vorschlagszeile im Stundenentwurf leer.

4. **Texte hinterlegen:** Unter `/settings/texts` Impressum, Datenschutzerklärung
   und Nutzungsregeln eingeben (rechtlich erforderlich). Optional der **„Hinweis in der
   Einrichtung“** (seit 0.43): ein Absatz in Markdown, den neue Lehrkräfte beim ersten Login
   auf der Seite „Gut zu wissen“ unter „Von deiner Schule“ lesen — etwa eine Ansprechperson
   oder schuleigene Regeln. Leer bleibt der Absatz weg. Seit 0.47 gibt es einen eigenen
   **„Hinweis in der Einrichtung (Schüler:innen)“** für neue Schüler:innen, etwa wen sie bei
   Fragen ansprechen; Lehrkräfte und Schüler:innen sehen jeweils nur ihren.
