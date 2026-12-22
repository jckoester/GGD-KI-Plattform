# Updates & Wartung

## Reguläres Update

```bash
git fetch --tags
git checkout 0.29.0          # die auszurollende Version
docker compose build --no-cache
docker compose run --rm backend alembic upgrade head
docker compose up -d
# Nach der Prüfung im Browser: Vorgänger-Images und Build-Zwischenspeicher entfernen
docker image prune -f && docker builder prune -f
```

> **Aufräumen gehört zu jedem Update.** Jeder Neubau lässt das bisherige Image und einen
> wachsenden Build-Zwischenspeicher zurück; nach einer Reihe kurz aufeinanderfolgender Updates
> war die Platte voll, und die Datenbank startete nicht mehr (Oktober 2026). Beide Befehle
> entfernen nur, was kein laufender Container braucht — am besten erst, wenn die neue Version
> läuft und im Browser geprüft ist. Mehr unter
> [Speicherplatz freigeben](#speicherplatz-freigeben).

> **Auf die Version, nicht auf den Zweig.** `git pull` holt, was gerade auf `main` liegt —
> also auch angefangene Arbeit an der nächsten Version. Mit `git checkout <version>` ist
> der Stand des Servers **benannt**: `git status` zeigt `HEAD detached at 0.29.0`, und
> `git describe --tags` beantwortet jederzeit „was läuft hier eigentlich".
>
> Was das laufende Backend **tatsächlich** ist — das gebaute Image, nicht der ausgecheckte
> Stand —, nennt seit 0.13 `/health`. Weichen beide ab, fehlt der Neubau:
>
> ```bash
> docker compose exec backend curl -s localhost:8000/health
> # {"status":"ok","version":"0.29.0"}
> ```
>
> Die eigenen Konfigurationsdateien unter `config/` gehören nicht zum Repository und
> bleiben beim Wechsel unangetastet.
>
> Welche Versionen es gibt: `git tag --sort=-v:refname | head`.

> ⚠️ **Erst migrieren, dann starten — und `run`, nicht `exec`.** Das Backend prüft beim
> Start, ob die Datenbank auf dem erwarteten Stand ist, und bricht sonst ab. Zusammen mit
> `restart: unless-stopped` ergibt die umgekehrte Reihenfolge eine Sackgasse: Der
> Container läuft im Kreis und lebt nie lange genug für ein `docker compose exec`.
>
> `run --rm` startet einen eigenen Container mit überschriebenem Kommando; die
> Startprüfung kommt dabei gar nicht erst dran. Steckt man schon fest, ist derselbe
> Befehl auch der Ausweg — `docker compose stop backend` davor macht die Logs ruhiger.

> **Nur die Konfiguration geändert?** Dann ist `up -d` der **falsche** Befehl: Der Inhalt
> einer eingehängten Datei ist für Compose unsichtbar, der Container wird nicht neu
> erzeugt, und die Änderung bleibt wirkungslos — ohne Fehlermeldung. Welcher Befehl wofür
> gilt (und die beiden Ausnahmen, die sofort wirken), steht in
> [Konfigurationsdateien → Wann Änderungen wirken](konfiguration.md#wann-änderungen-wirken).

`alembic upgrade head` ist immer auszuführen — er ist idempotent und schadet
nicht, wenn keine neuen Migrationen vorliegen.

Nach dem Update die Plattform kurz im Browser prüfen und die Logs beobachten:

```bash
docker compose logs -f backend
```

Läuft alles, kann anschließend der Platz der überholten Images freigegeben werden — jedes
Update hinterlässt welche.

## Eine Version zurück

```bash
git checkout 0.10.3
docker compose build --no-cache
docker compose up -d
```

> ⚠️ **Der Code geht zurück, die Datenbank nicht.** Hat das Update migriert, steht das
> Schema weiter auf dem neueren Stand. Die Startprüfung erkennt genau das („Datenbank
> voraus") und bricht ab — ein `upgrade` hilft dann nicht, es ist ja nichts zu holen.
>
> Zurückgenommen wird **schrittweise**, einmal je Migration, die das Update ausgeführt
> hat:
>
> ```bash
> docker compose run --rm backend alembic downgrade -1
> ```
>
> Wie viele Schritte das sind, nennt der CHANGELOG-Abschnitt „Migration" der Version, die
> **verlassen** wird — er listet die dort ausgeführten Revisionen. (Beim Weg von 0.12.0
> zurück auf 0.11: zwei, nämlich `0081` und `0082`.)
>
> ⚠️ **Nicht jede Migration lässt sich zurücknehmen.** `0080` (in 0.11.0) löscht Zeilen,
> die kein erneuter Import wiederherstellt; ihre Rückrolle tut nichts. Dorthin führt nur
> die Sicherung.
>
> Eine Migration rückwärts kann **Daten verlieren** — eine gelöschte Spalte ist gelöscht.
> Vor dem Zurückgehen einen Auszug der Datenbank anlegen. Ohne Migration im Spiel ist der
> Rückweg dagegen harmlos: Code tauschen, bauen, starten.

## Betrieb überwachen *(seit 0.76)*

Die nächtlichen Läufe schrieben bis 0.76 nur ins Container-Log, und das verschwindet mit jedem
Update. So lief von Mai bis November 2026 kein einziger Lauf, ohne dass es jemand bemerkte; im
Oktober 2026 war die Platte voll, und sichtbar war nur ein „Internal Server Error“ beim Login.
Seit 0.76 hinterlässt jeder Lauf eine Spur, und Probleme melden sich.

**Wo Sie es sehen.** Im Admin-Bereich **Betrieb** (`/operations`):

- **Konfiguration** (oben auf dem System-Status): Hier steht, wo die eigenen Dateien unter
  `config/` von der Vorlage abweichen. Fehlt in der eigenen Datei ein Krisenmuster oder ein
  Gefahrenthema, das die Vorlage kennt, zählt das als Problem und erscheint an Seitenleiste und
  Nutzermenü. Darstellungsstufen, die ignoriert oder umbenannt werden, und Verzeichnisse, in die
  nicht geschrieben werden kann, stehen nur auf der Seite. Nach jedem Update diese Liste ansehen;
  Fehlendes übernehmen Sie von Hand. Krisenmuster sind eine Schulentscheidung: Übernehmen Sie sie
  erst nach Abstimmung mit der Schulsozialarbeit.
- **System-Status** (`/operations/status`): je Lauf der letzte Zeitpunkt, die Dauer und ein
  Zustand — *ok*, *Fehler* (Exit-Code ≠ 0, die letzten Zeilen der Ausgabe lassen sich aufklappen),
  *überfällig* oder *noch nie gelaufen*. Darüber der freie Speicherplatz und der Zustand des
  Jugendschutz-Filters (siehe [Content-Moderation → Überwachung](content-moderation.md#überwachung)):
  ein veralteter Bericht oder ein gestörter Filter zählt als Problem, „kein Bericht“ nicht.
  Seit 0.86 dazu der letzte Stand des **Budget-Wächters** aus dem Montagslauf: Übersteigen die
  Zusagen den Haushaltsansatz, zählt das als Problem (siehe [Budget → Wächter](budget.md#wächter)).
  Seit 10.12.2026 auch **verlorene Buchungen der Systemkosten**: Die Kosten von Einbettungen und
  Klassifikatoren werden je Tag gebucht; scheitert eine Buchung, meist unter Überlast der
  Datenbank, fehlt der Betrag in Statistik und Budget. Das zählt als Problem, bis sieben Tage
  nach dem letzten Verlust (`data/cron_status/_systemkosten_verloren.json`, nur Anzahl, Summe,
  Zeitpunkte).
  Seit Päckchen Q steht dort auch das **Schuljahr**. Als Problem zählen: Das laufende Schuljahr
  fehlt; das kommende fehlt (ab 1. Juni); der Montagslauf hat den Wechsel nicht vollzogen (ab der
  ersten Unterrichtswoche). Von Juni bis Ende Oktober kommt der Abschnitt **Schuljahreswechsel**
  dazu, eine Checkliste für das Schuljahr, das im laufenden Kalenderjahr beginnt. Sie zeigt den
  Kalender, die Zahl der Unterrichtswochen, den Wechsel im Montagslauf mit der Zahl der Konten,
  die Unterrichtsgruppen ohne Wochenmuster oder Termine (nur Zahlen) und alte Jahresdateien. Jede
  Zeile nennt den Schritt im [Runbook](../runbooks/schuljahreswechsel.md). Die Zeilen selbst zählen
  nicht als Problem.
- **Audit-Log** (`/operations/audit`, bis 0.75 unter Einstellungen).
- Gibt es Probleme, steht ihre Zahl gelb an „Betrieb“ in der Seitenleiste und im Nutzermenü.

**Wann ein Lauf überfällig ist.** Wenn sein letzter Lauf älter ist als das Doppelte seines Takts:
täglich 48 Stunden, werktags 4 Tage (damit das Wochenende nicht auslöst), wöchentlich 14 Tage,
monatlich 62 Tage. Ein Lauf ohne jede Statusdatei gilt nach einem Update zunächst als „noch nie
gelaufen“; überfällig wird er, sobald andere Läufe schon länger als seine Grenze Statusdateien
schreiben. Läuft etwa die Datensicherung seit Tagen, der Dienst `cron` aber nicht, fällt das so auf.

**Wann der Speicherplatz knapp ist.** Unter `DISK_WARN_PERCENT` Prozent (Vorgabe 10) **oder** unter
`DISK_WARN_GB` GB frei (Vorgabe 5), je nachdem, was zuerst greift. Gemessen wird das Dateisystem
von `./data`. Die Datenbank liegt im Docker-Volume `postgres_data` unter `/var/lib/docker` — meist
auf derselben Platte, aber nicht zwingend. Liegt `/var/lib/docker` auf einer eigenen Partition,
prüfen Sie diese zusätzlich von Hand (`df -h /var/lib/docker`). Freigeben:
[Speicherplatz freigeben](#speicherplatz-freigeben).

**Mail.** An die Adressen in `OPS_NOTIFY_TO` (Versand wie bei den Krisenmeldungen über `SMTP_*`,
siehe [Benachrichtigung per E-Mail](datenschutz-betrieb.md#benachrichtigung-per-e-mail)):

```
OPS_NOTIFY_TO=["it@schule.de"]
```

- **sofort**, wenn ein Lauf scheitert: Lauf, Zeitpunkt, Exit-Code, die letzten 20 Zeilen;
- **täglich um 06:30** (Lauf `betrieb_pruefen`) für überfällige Läufe, knappen Speicherplatz,
  einen veralteten oder gestörten Jugendschutz-Filter, eine verletzte Budget-Invariante und
  verlorene Buchungen der Systemkosten;
- **sofort aus dem Montagslauf**, wenn der Budget-Wächter eine Verletzung findet (seit 0.86);
- je Befund **höchstens einmal in 24 Stunden** (vermerkt in `data/cron_status/_gemeldet.json`).
  Ein Lauf, der jede Nacht scheitert, meldet sich also jeden Morgen.

Die Ausgabe der Skripte nennt Zählungen, keine Inhalte. Eine Fehlermeldung kann ein Pseudonym
enthalten, nie einen Klarnamen. Bleibt die Liste leer, geht keine Mail hinaus;
`check_production.py` warnt dann.

> **Die eine Lücke:** Steht der ganze Dienst `cron` still, läuft auch der tägliche Prüflauf nicht,
> und es kommt keine Mail. Das zeigen dann nur der System-Status und `check_production.py`
> („überfällig“). Nach einem Update deshalb am nächsten Morgen einmal in den System-Status sehen.

**Auf der Konsole.** `docker compose exec backend python scripts/check_production.py` meldet
gescheiterte und überfällige Läufe, einen veralteten oder gestörten Jugendschutz-Filter und
verlorene Buchungen der Systemkosten als Warnung, knappen Speicherplatz als Fehler.

**Wo die Daten liegen.** Je Lauf eine Datei `data/cron_status/<lauf>.json` mit Beginn, Ende,
Exit-Code und den letzten Zeilen der Ausgabe. Geschrieben werden sie vom Wrapper
`scripts/cron_lauf.py` (Dienst `cron`) und von `backup.sh` (Dienst `backup`, der dafür nur
`./data/cron_status` eingehängt bekommt). Einen Lauf von Hand starten und dabei festhalten:

```bash
docker compose exec cron python /app/scripts/cron_lauf.py cleanup_oauth
docker compose exec backup sh /backup.sh --jetzt
```

## Speicherplatz freigeben

Jedes `docker compose build --no-cache` schreibt vollständig neue Image-Schichten. Das
bisherige Image verschwindet dabei nicht — es verliert nur seinen Namen und bleibt als
`<none>` liegen. Dazu legt der Build-Vorgang einen eigenen Zwischenspeicher an; `--no-cache`
verhindert nur, dass er *gelesen* wird, nicht dass er *wächst*. Nach einigen Updates
summiert sich das auf mehrere Gigabyte.

Erst nachsehen, wo der Platz liegt:

```bash
docker system df
```

Die Spalte `RECLAIMABLE` zeigt je Kategorie (Images, Containers, Local Volumes, Build
Cache), wie viel davon freigegeben werden kann.

**Aufräumen — beides fasst nur an, was nichts mehr braucht:**

```bash
# 1. Überholte Images (Tag <none>) — die Vorgänger der aktuellen Builds
docker image prune -f

# 2. Build-Zwischenspeicher — nach --no-cache-Builds meist der größte Posten
docker builder prune -f
```

Laufende Container behalten ihr Image; die Plattform muss dafür nicht angehalten werden.

> **Erst prüfen, dann aufräumen.** Das vorherige Image ist der schnellste Weg zurück, falls
> ein Update Probleme macht. Deshalb gehört dieser Schritt ans **Ende** des Updates — nach
> dem Blick in Browser und Logs, nicht davor.

Reicht das nicht, lässt sich auch der noch verwendbare Build-Cache verwerfen. Der nächste
Build dauert dann länger, ist aber unverändert korrekt:

```bash
docker builder prune -af
```

Wer regelmäßig aufräumt, aber die letzten Tage behalten will:

```bash
docker builder prune -f --filter until=168h   # alles älter als 7 Tage
```

### Was auf keinen Fall

| Befehl | Wirkung |
|---|---|
| `docker volume prune` | Löscht das Volume `postgres_data` — **die gesamte Datenbank**: Konten, Konversationen, Budgets, Bildungsplan. |
| `docker system prune --volumes` | Dasselbe, zusätzlich zum übrigen Aufräumen. Das `--volumes` ist der gefährliche Teil. |
| `docker image prune -a` bei angehaltener Plattform | Entfernt auch die aktuell benötigten Images, weil ohne laufende Container nichts sie beansprucht. Keine Daten verloren, aber ein vollständiger Neubau nötig. |

Ohne `--volumes` bzw. `docker volume prune` sind Datenbank und `./data` (generierte Bilder,
Artefakte, Export-Vorlagen) nicht in Gefahr — `./data` ist ohnehin ein Verzeichnis des
Servers, kein Docker-Volume. Vor größeren Aufräumaktionen trotzdem sicherheitshalber ein
Auszug ziehen (siehe [Datensicherung](#datensicherung-seit-073): `docker compose exec backup sh /backup.sh --jetzt`).

### Container-Logs

Neben den Builds wachsen die Logdateien der Container unbegrenzt — sie stehen nicht in
`docker system df`. Prüfen und begrenzen:

```bash
sudo du -sh /var/lib/docker/containers/*/*-json.log | sort -h | tail -5
```

Dauerhaft begrenzen lässt sich das je Dienst in `docker-compose.yml`:

```yaml
    logging:
      driver: json-file
      options:
        max-size: "10m"
        max-file: "3"
```

Die Begrenzung greift erst für **neu erzeugte** Container, also nach dem nächsten
`docker compose up -d`.

## Fächer ändern (`subjects.yaml`)

`config/subjects.yaml` ist die einzige Quelle der Wahrheit für die Fächerliste.
Nach **jeder** Änderung (neues Fach, geänderter `fach_code`, Umbenennung, Entfernung)
die `subjects`-Tabelle neu seeden:

```bash
# Vorschau: zeigt an, welche Fächer eingefügt/aktualisiert/verwaist sind (löscht nichts)
docker compose exec backend python scripts/seed_subjects.py
```

Das Skript ist ein **Upsert** über den Slug und legt keine Duplikate an. Es **löscht
standardmäßig nichts** — Fächer, die nicht mehr in der YAML stehen (z. B. nach einer
Umbenennung „Kunst" → „Bildende Kunst" oder Aufspaltung von „Religion" in Ev./Kath./Isl.),
bleiben als **verwaiste Zeilen** in der DB und werden nur als Warnung gemeldet.

Verwaiste Zeilen sind nicht harmlos: Sie erscheinen weiter im Fach-Dropdown, und wenn
der Bildungsplan unter der *neuen* Fach-`id` importiert wurde, zeigt die alte Zeile
einen **leeren Bildungsplan**. Zum Entfernen:

```bash
# entfernt verwaiste Fächer — aber NUR unreferenzierte
docker compose exec backend python scripts/seed_subjects.py --prune
```

`--prune` löscht ein verwaistes Fach nur, wenn es von **keiner** Konversation, Gruppe,
keinem Assistenten usw. mehr referenziert wird. Referenzierte Fächer werden nie gelöscht,
sondern mit Referenzzählung gemeldet — dann muss erst die Referenz umgehängt werden,
bevor die alte Zeile entfernt werden kann.

### Bezugsfächer *(seit 0.16)*

`bezugsfaecher` je Fach nennt die Fächer, deren Fachbegriffe es **mitliest** — etwa
`bezugsfaecher: [biologie, chemie, physik, mathematik]` bei NwT. Gerichtet: NwT → Biologie
heißt nicht Biologie → NwT; wer beides will, trägt beides ein. Sie wirken an drei Stellen:

- **Chat:** Nennt eine Nachricht im NwT-Chat einen Biologie-Begriff, wird er angeboten;
  ein näher liegender Begriff eines Fachs **ohne** Bezug kommt nicht als Inhalt in den
  Prompt, sondern nur als Angebot (Entwicklerdoku: `docs/dev/kontextsuche.md`).
- **Fachbegriff-Import:** Ein Verweis `[[Fotosynthese]]` in einer NwT-Datei findet den
  Biologie-Eintrag. Kennen zwei Bezugsfächer denselben Titel, entsteht keine Verbindung.
- Gleichnamige Begriffe in **verschiedenen** Fächern prüft der Import ohnehin über alle
  Fächer, Bezug oder nicht.

Jeder Slug muss selbst in der Datei stehen; sonst schreibt der Seed **nichts** und meldet
den Eintrag. Die Querverweise des Bildungsplans sind als Vorlage zu breit (Biologie → Ethik,
Religion ↔ Deutsch) — die Liste ist eine fachliche Entscheidung der Schule.

## Proxy-UI und Proxy-API erreichen

Der Port des LiteLLM-Proxys ist **nur an `127.0.0.1` gebunden** (`docker-compose.yml`).
Das ist Absicht: Wer die Proxy-UI erreicht, verwaltet mit dem Master-Key Schlüssel und
Budgets der ganzen Schule. Vom Netz aus ist sie deshalb nicht erreichbar — auch nicht aus
dem Schulnetz.

> **`LITELLM_PORT` ändert nur den Port, nicht die Bindung.** Ein anderer Wert verschiebt
> `127.0.0.1:4000` auf `127.0.0.1:<Port>`; öffentlich wird dadurch nichts.

### Im Alltag genügt die eigene Verwaltung

Vorher prüfen, ob es die Proxy-UI überhaupt braucht — das meiste steht in der Plattform
selbst:

| Aufgabe | Ort |
|---|---|
| Modelle je Nutzergruppe freischalten | `/settings/models` |
| Verbrauch und Budgets | `/budget` |
| Kosten- und Nutzungsstatistik | `/statistics` |
| Zustand des Jugendschutz-Guardrails | `/settings/guardrail` |

Modelle selbst kommen aus `infra/litellm_config.yaml`, nicht aus der Proxy-UI. Es bleiben
Sonderfälle: einen Schlüssel nachsehen, eine Team-Zuordnung prüfen, eine Buchung
nachvollziehen.

### Ohne UI: die Management-API

Aus dem `backend`-Container — er bringt `curl` mit und hat den Master-Key in der Umgebung.
Für ein headless System der bequemere Weg, weil kein Tunnel nötig ist:

```bash
# Modelle, die der Proxy führt (mit Preisen und Fähigkeiten):
docker compose exec backend sh -c \
  'curl -s $LITELLM_PROXY_URL/model/info -H "Authorization: Bearer $LITELLM_MASTER_KEY"'

# Eine Nutzerin samt Budget und Verbrauch (user_id = Pseudonym):
docker compose exec backend sh -c \
  'curl -s "$LITELLM_PROXY_URL/user/info?user_id=<pseudonym>" \
     -H "Authorization: Bearer $LITELLM_MASTER_KEY"'

# Team-Zuordnung und Modell-Allowlist:
docker compose exec backend sh -c \
  'curl -s "$LITELLM_PROXY_URL/team/info?team_id=lehrkraefte" \
     -H "Authorization: Bearer $LITELLM_MASTER_KEY"'

# Buchungen:
docker compose exec backend sh -c \
  'curl -s "$LITELLM_PROXY_URL/spend/logs" -H "Authorization: Bearer $LITELLM_MASTER_KEY"'
```

Ebenfalls verfügbar: `/key/info`, `/key/list`, `/global/spend/keys`.

> Das LiteLLM-Image bringt **kein `curl`** mit (es baut auf wolfi-base) — solche Aufrufe
> gehören deshalb in den `backend`-Container. Der prüft nebenbei den Weg, den die
> Anwendung tatsächlich geht.

### Mit UI: SSH-Tunnel

Der Tunnel läuft auf der Maschine, die **den Browser hat** — nicht auf dem Server:

```bash
# auf dem Arbeitsplatzrechner:
ssh -N -L 4000:127.0.0.1:4000 <nutzer>@<server>
# solange das läuft, dort im Browser: http://localhost:4000/ui
```

Der Server braucht dafür weder Browser noch grafische Oberfläche — genau dafür ist ein
Tunnel da. Führt der Weg über einen Sprungserver: zusätzlich `-J <sprungserver>`.

Ist der Server von außen nicht per SSH erreichbar und nur über einen Fernwartungs-PC im
Schulnetz, läuft der Tunnel **auf diesem PC** und der Browser ebenfalls dort.

Anmeldung mit `UI_USERNAME` / `UI_PASSWORD` aus der `.env`; ohne diese Variablen ist es
`admin` plus `LITELLM_MASTER_KEY`.

### Bewusste Freigabe im Netz

Wer die UI dauerhaft im Schulnetz erreichbar machen will, legt eine
`docker-compose.override.yml` neben die `docker-compose.yml`:

```yaml
services:
  litellm:
    ports:
      - "4000:4000"      # statt 127.0.0.1:4000
```

⚠️ Damit erreicht jedes Gerät im Netz eine Oberfläche, hinter der Schlüssel, Budgets und
Anbieter-Zugänge liegen. Nur mit vorgelagerter Zugangskontrolle, und nie ins offene
Internet.

## LiteLLM updaten

Der Proxy ist ein Dienst **derselben** Compose (`litellm`); alle Befehle laufen im
Anwendungsverzeichnis.

Die Version steht an zwei Stellen, und beide gehören zusammen geändert:

| Stelle | Wofür |
|---|---|
| `image:` am Dienst `litellm` in `docker-compose.yml` | Produktion |
| `litellm[proxy]==…` in `infra/litellm-requirements.txt` | der lokale Dev-Proxy |

Ein Unit-Test (`test_compose_litellm.py`) hält beide gegeneinander — wer nur eine ändert,
merkt es beim nächsten Testlauf statt erst im Betrieb.

```bash
# 1. Version in docker-compose.yml und infra/litellm-requirements.txt anheben
# 2. Neues Image ziehen und starten
docker compose pull litellm
docker compose up -d litellm

# 3. Warten, bis der Proxy wieder gesund ist
docker compose ps litellm
```

Das Schema aktualisiert der Proxy beim Start selbst; das Image bringt den Prisma-Client
mit. Die früher nötigen Schritte `prisma migrate deploy` und `prisma generate` entfallen
damit — sie stammen aus der Zeit selbstgebauter Proxy-Images.

> **Nach einem Versionssprung die Guardrail-Syntax prüfen.** Sie hat sich schon geändert:
> Den Typ `regex` gibt es seit 1.83.7 nicht mehr, und ein Proxy, der die Config nicht
> liest, startet gar nicht erst. Der erste Blick nach dem Update gehört deshalb
> `docker compose logs litellm`, der zweite `/settings/guardrail`.

> **Betreiben Sie den Proxy weiterhin als eigenen Stack?** Dann gelten die Befehle dieses
> Abschnitts für **jenes** Verzeichnis, und das Image dort baut sich womöglich selbst —
> in dem Fall bleiben `prisma migrate deploy` und `prisma generate` nötig. Zum Umstieg:
> [Runbook LiteLLM-Umzug](../runbooks/litellm-in-die-compose.md).

## „No Redis configured" in der Proxy-UI

**Das ist der erwartete Zustand, kein Befund.** Der Proxy läuft mit einem Worker; seine
Zähler liegen dann im Arbeitsspeicher dieses einen Prozesses und sind dort stimmig. Was
tatsächlich zählt, liegt ohnehin woanders: Der **Verbrauch** steht in der Proxy-Postgres,
und **gedrosselt** wird im Backend (`config/rate_limits.yaml`), nicht im Proxy — dessen
`tpm`/`rpm`-Limits setzt die Plattform gar nicht.

Ein gemeinsamer Zähler-Speicher wird erst nötig, wenn der Proxy mit **mehreren Workern**
läuft. Das ist kein Schalter, sondern ein Ausbauschritt mit eigenen Folgen (Budgets können
je Worker überzogen werden, Cooldowns wirken nur lokal) — er gehört gemessen, nicht
vermutet.

## Hilfe im Chat *(seit 0.69)*

Der Chat beantwortet Fragen zur Bedienung aus der Anwenderhilfe (`docs/user`). Die Hilfe ist
Teil des Abbilds: Nach jedem Update übernimmt das Backend beim Start im Hintergrund den neuen
Stand in den Wissensspeicher. Dabei bettet es nur geänderte Abschnitte neu ein; die Kosten
liegen im Bruchteil eines Cents. Zu tun ist dafür nichts. Im Log steht nach dem Start eine Zeile
wie

```
Hilfe-Abgleich: 3 neu, 5 geändert, 1 archiviert, 220 unverändert, 8 eingebettet
```

- **Build-Kontext seit 0.69:** Backend und Cron werden aus dem Wurzelverzeichnis des Checkouts
  gebaut (`docker-compose.yml`: `context: .`, `dockerfile: backend/Dockerfile`), damit
  `docs/user` ins Abbild kommt. Mit `docker compose build` ändert sich für Sie nichts. Wer das
  Abbild mit eigenen Befehlen baut, ruft `docker build -f backend/Dockerfile .` im
  Wurzelverzeichnis auf, nicht mehr in `backend/`.
- **Abschalten** nur zur Fehlersuche: `HILFE_ABGLEICH=false` in der `.env`. Der Chat kennt dann
  den Stand des letzten Abgleichs.
- **„Hilfe-Abgleich übersprungen: … hilfe.yaml fehlt“** heißt: Das Abbild enthält die Hilfe
  nicht, meist weil es noch aus dem alten Build-Kontext stammt. Dann einmal
  `docker compose build --no-cache` ausführen. Archiviert wird in diesem Fall nichts.

## Embeddings: Knoten ohne Vektor

Fehlt einem Knoten das Embedding, taucht er in der semantischen Suche nicht auf. Der
nächtliche Backfill (03:15) holt das nach; er wählt nach `embedding IS NULL`, eine
Fehlermarke aus einem früheren Lauf hält ihn also **nicht** ab.

Alle Befehle im Anwendungsverzeichnis:

```bash
# Überblick: wie viele Knoten haben keinen Vektor, wie viele eine Fehlermarke?
docker compose exec db psql -U postgres -d ggd_ki -c \
  "SELECT count(*) FILTER (WHERE embedding IS NULL)              AS ohne_vektor,
          count(*) FILTER (WHERE metadata ? 'embedding_error')   AS mit_fehlermarke,
          count(*)                                               AS aktive_knoten
     FROM context_nodes WHERE status = 'active';"
```

```bash
# Der eigentliche Grund: LiteLLMs Antworttext, wie er beim Fehlschlag gespeichert wurde.
# -x (erweiterte Ausgabe), weil die Meldungen lang sind.
docker compose exec db psql -U postgres -d ggd_ki -x -c \
  "SELECT count(*) AS knoten, left(metadata->>'embedding_error', 300) AS fehler
     FROM context_nodes WHERE metadata ? 'embedding_error'
    GROUP BY 2 ORDER BY 1 DESC LIMIT 5;"
```

Was der Text verrät:

| Meldung enthält | Bedeutung | Abhilfe |
|---|---|---|
| `No deployments available` + `cooldown_list` | **Folgefehler, keine Ursache.** LiteLLM hat das Modell in den Cooldown genommen und weist seitdem alles mit `429` ab | Nicht die 429 behandeln, sondern den Grund des Cooldowns suchen — siehe Kasten unten |
| `401` / `Incorrect API key` | Der Anbieter-Schlüssel in der LiteLLM-Config ist ungültig oder abgelaufen | Schlüssel erneuern, LiteLLM neu starten |
| `401 Unauthorized` **für die LiteLLM-URL selbst** | Nicht der Anbieter — der Proxy weist das Backend ab: `LITELLM_MASTER_KEY` passt nicht zu LiteLLMs Master-Key | Beide `.env` abgleichen |
| `429` / `rate limit` (ohne `cooldown_list`) | Echtes Kontingent überschritten — typisch nach einem Bildungsplan-Import, wenn der Backfill Tausende Knoten am Stück einbettet | Wird automatisch wiederholt (`EMBEDDING_MAX_RETRIES`, Vorgabe 3). Hält es an: `rpm`/`tpm` am Embedding-Modell setzen oder kleineres `--batch-size` |
| `400` / `Invalid 'input'` | Der Knoteninhalt passt dem Modell nicht (leer, zu lang, Sonderzeichen) | `EMBEDDING_MAX_CHARS` prüfen; einzelne Knoten inhaltlich ansehen |
| `dimensions` / Vektorbreite | Modell und Spaltenbreite passen nicht zusammen | `docs/runbooks/modellwechsel.md` — Migration + Re-Embedding |

> **Der häufigste Irrweg: `429` als Rate-Limit lesen.** LiteLLM kühlt eine Deployment
> ausdrücklich auch bei **401** ab („Cool down 401 Auth Errors"). Führt ein Modell nur
> eine Deployment — bei Embeddings die Regel —, sieht danach *jede* Anfrage so aus:
>
> ```
> {"code":"429","message":"No deployments available for selected model,
>  Try again in 5 seconds. Passed model=text-embedding-3-small,
>  cooldown_list=['19c8a004-…']"}
> ```
>
> Der eigentliche Grund steht bei den *älteren*, selteneren Einträgen derselben Abfrage —
> dort, wo noch `401 Incorrect API key` steht. Deshalb `LIMIT 5` und nicht `LIMIT 1`: Die
> Massenmeldung ist die Folge, die Handvoll darunter die Ursache.
>
> Gegenprobe ohne Umweg über die Knoten:
>
> ```bash
> # Aus dem backend-Container heraus — das LiteLLM-Image bringt kein curl mit,
> # und so wird zugleich der Weg geprüft, den die Anwendung tatsächlich geht:
> docker compose exec backend sh -c \
>   'curl -s -o /dev/null -w "%{http_code}\n" -X POST $LITELLM_PROXY_URL/embeddings \
>      -H "Authorization: Bearer $LITELLM_MASTER_KEY" \
>      -H "Content-Type: application/json" \
>      -d "{\"model\":\"$EMBEDDING_MODEL\",\"input\":[\"Test\"]}"'
> ```

**Der Backfill bricht bei einer Fehlerserie ab.** Zehn Fehlschläge in Folge heißen: Es
liegt am Modellzugang, nicht an den Knoten. Der Lauf endet dann mit `ABBRUCH:` im Log,
statt Tausende Knoten mit vollem Wiederholungsbudget abzuarbeiten. Die nicht versuchten
Knoten bleiben unangetastet und kommen im nächsten Lauf wieder dran.

```bash
# Nachziehen, ohne bis zur Nacht zu warten (klein anfangen):
docker compose exec backend python scripts/embedding_backfill.py --limit 200
```

## Curricula: Kompetenzen aus einem fremden Fach *(seit 0.45)*

Curricula, die vor dem 25.08.2026 importiert wurden, können an prozessbezogenen (selten auch
inhaltsbezogenen) Kompetenzen eines **anderen Fachs** hängen: Der Import löste damals Nummern
wie `2.1.1` ohne Fach auf. Die Fachschaft sieht das in der Abdeckung des Curriculums unter
„aus einem anderen Fach“. Reparieren Sie es einmal mit:

```bash
docker compose exec backend python scripts/curriculum_kompetenzen_reparieren.py             # Probelauf
docker compose exec backend python scripts/curriculum_kompetenzen_reparieren.py --anwenden
```

Das Skript sucht je Kompetenz dieselbe Nummer im Fach und in der Bildungsplan-Fassung des
Curriculums und hängt Eintrag und Verknüpfung dorthin um. Findet es keinen oder mehrere
Treffer, ändert es nichts und nennt den Fall — diese ersetzt die Fachschaft im Editor.
Verweise in Hinweisen und Material bleiben unberührt; dort sind Kompetenzen anderer Fächer
gewollt. Ein zweiter Lauf findet nichts mehr. Mit `--curriculum <id>` nur ein Curriculum.
Seit 0.74 prüft es auch ganze Bereiche (BP-Kapitel und PK-Gruppen), auf die ein Curriculum verweisen
kann; in der Ausgabe stehen sie als „Bereich“.

## PII-NER-Modell aktualisieren

Die PII-Erkennung (Datensparsamkeit) nutzt das deutsche spaCy-Modell `de_core_news_md`,
gepinnt in `backend/requirements.txt`. Zum Aktualisieren die Wheel-URL auf die neue
Version anheben (muss zur `spacy`-Minor-Version passen), den Lockfile neu erzeugen und das
Backend-Image neu bauen:

```bash
# requirements.txt: de_core_news_md-Wheel-URL auf neue Version setzen, dann:
uv pip compile requirements.txt --generate-hashes -o requirements.lock
docker compose build backend && docker compose up -d backend
```

Ein Modell-Update ist selten nötig und betrifft nur die Treffergüte der PII-Warnung —
keine Datenmigration. Es wird **nichts** extern aufgerufen; das Modell läuft lokal.

## Python-Abhängigkeiten aktualisieren

`backend/requirements.txt` listet die **direkten** Abhängigkeiten mit Ober-/Untergrenzen;
`backend/requirements.lock` pinnt daraus **alle** (auch transitiven) Pakete auf exakte Versionen
**mit Integritäts-Hashes** (Sicherheits-Audit #17).

> ⚠️ **Stand 0.34: Das Image und die CI installieren noch aus `requirements.txt`, nicht aus dem
> Lock** (`backend/Dockerfile`, `.github/workflows/tests.yml`). Bis 0.33 stand hier, Produktion
> und CI installierten aus dem Lock — das traf nicht zu. Die Umstellung ist geplant (Todo
> „`requirements.lock` wird nirgends benutzt“). Bis dahin bestimmen die Grenzen in
> `requirements.txt`, was ein Neubau installiert; der Lock ist eine Momentaufnahme, die mit
> `requirements.txt` übereinstimmen soll.

Zum Aktualisieren: die gewünschte Grenze in `requirements.txt` anpassen, Lock neu erzeugen und
die Tests laufen lassen — erst danach ausrollen:

```bash
uv pip compile requirements.txt --generate-hashes -o requirements.lock
pytest tests/unit -q
```

## Datensicherung *(seit 0.73)*

Die Plattform sichert ihre Datenbanken selbst; den Rest übernimmt die Sicherung des Servers
(bei einer VM: die Sicherung der ganzen VM durch den Betreiber).

### Was der Dienst `backup` tut

Jede Nacht um `BACKUP_TIME` (Vorgabe 01:30, vor den Aufräumläufen ab 02:00) legt er je
Datenbank einen Auszug an — `ggd_ki` und die des Proxys (`litellm`):

```
backups/ggd_ki-2026-11-29_0130.dump
backups/litellm-2026-11-29_0130.dump
```

- Format `pg_dump -Fc` (gepackt, gezielt zurückspielbar). Der Dienst läuft auf dem Image der
  Datenbank, `pg_dump` hat daher immer die Version des Servers.
- Auf der Platte bleiben die Auszüge `BACKUP_KEEP_DAYS` Tage (Vorgabe 7), danach räumt der
  Dienst sie ab — aber nur nach einem vollständig gelungenen Lauf. Scheitert die Sicherung,
  bleiben die älteren stehen.
- Ein Auszug entsteht unter `….unvollstaendig` und wird erst nach Erfolg umbenannt. Was auf
  `.dump` endet, ist vollständig.
- `./backups` hat die Rechte 700, die Auszüge 600. Sie enthalten **alle Daten der Plattform**.

Prüfen, ob er läuft:

```bash
docker compose logs backup | head -3    # „Dienst gestartet: täglich 01:30 (Zeitzone CET …)“
docker compose logs backup | tail -5    # letzte Läufe: „gesichert: …“ oder „FEHLER: …“
ls -l backups/
```

⚠️ **Die Startzeile nennt die Zeitzone, die wirklich gilt.** Steht dort `UTC` statt `CET`/`CEST`,
läuft die Sicherung zwei Stunden später — nach den ersten Aufräumläufen. Dann `TZ` in der `.env`
prüfen.

Einen Auszug von Hand anlegen, etwa vor einem Update mit Migration:

```bash
docker compose exec backup sh /backup.sh --jetzt
```

### Was die Sicherung des Servers zusätzlich mitnehmen muss

Die Auszüge decken nur die Datenbanken ab. Mit dem Server zu sichern sind außerdem:

| Was | Wo | Warum |
|---|---|---|
| Auszüge | `./backups` | stimmiger Stand der Datenbanken (die Kopie des laufenden Volumes `postgres_data` ist es nicht verlässlich) |
| Dateien | `./data` | Werkstatt, erzeugte Bilder, Export-Vorlagen, Löschprotokoll |
| Konfiguration | `config/`, `infra/litellm_config.yaml`, `docker-compose.yml` | |
| Geheimnisse | `.env` | darunter `SCHOOL_SECRET` |

⚠️ **`SCHOOL_SECRET` zusätzlich getrennt und sicher aufbewahren** (etwa im Passwortsafe der
Schule). Aus ihm entstehen die Pseudonyme. Ein Auszug, der mit einem anderen Geheimnis
zurückgespielt wird, passt nicht mehr zu den Anmeldungen: Jede Person bekäme ein neues, leeres
Konto, ihre alten Daten blieben unerreichbar liegen.

### Fristen in Sicherungen

Was gelöscht wird, bleibt in Sicherungen noch erhalten: bis zu `BACKUP_KEEP_DAYS` Tage in
`./backups` und darüber hinaus so lange, wie der Betreiber die Sicherungen des Servers aufbewahrt.
Diese Summe ist die Frist, die in DSFA und Verarbeitungsverzeichnis gehört
(siehe [Datenschutz & Betrieb](datenschutz-betrieb.md#datensicherung-seit-073)).

### Zurückspielen

Für den Fall einer misslungenen Migration, einer beschädigten Datenbank oder eines Bedienfehlers.
Beide Datenbanken **aus derselben Nacht** zurückspielen, sonst passen Konten und Schlüssel des
Proxys nicht zusammen. Vorher einmal [proben](#probelauf).

```bash
# 1. Plattform anhalten (Datenbank und Sicherungsdienst laufen weiter)
docker compose stop backend cron litellm

# 2. Beide Datenbanken neu anlegen und den Auszug einspielen
#    ⚠️ dropdb löscht den aktuellen Stand — vorher den richtigen Auszug gewählt?
docker compose exec backup sh -c '
  dropdb --force ggd_ki && createdb ggd_ki &&
  pg_restore --no-owner --dbname ggd_ki /backups/ggd_ki-2026-11-29_0130.dump'
docker compose exec backup sh -c '
  dropdb --force litellm && createdb litellm &&
  pg_restore --no-owner --dbname litellm /backups/litellm-2026-11-29_0130.dump'

# 3. Gab es seit dem Auszug ein Update mit Migration: erst den Code zurücksetzen
#    (siehe „Eine Version zurück“), dann starten
docker compose up -d

# 4. Löschungen seit dem Auszug nachholen — erst trocken, dann richtig
docker compose exec cron python /app/scripts/loeschungen_nachholen.py --seit 2026-11-29_0130 --trocken
docker compose exec cron python /app/scripts/loeschungen_nachholen.py --seit 2026-11-29_0130
```

`pg_restore` meldet am Ende gelegentlich Warnungen zu Erweiterungen (`vector`), die es schon gibt;
die sind harmlos. Ein Fehler zu einer Tabelle ist es nicht.

**Warum Schritt 4.** Ein zurückgespielter Auszug bringt zurück, was Personen seit dem Auszug selbst
gelöscht haben: einzelne Chats und Produkte, zurückgezogene Rückmeldungen, „Alle meine Inhalte
löschen“, Widersprüche — und beendete Sitzungen und widerrufene Zugänge für KI-Programme, die
damit wieder gälten. Das Löschprotokoll unter `data/loeschprotokoll` hält diese Vorgänge fest
(nur Pseudonym oder Kennung, kein Inhalt); das Skript vollzieht sie erneut und startet danach die
Aufräumläufe einmal, damit auch Abgelaufenes sofort geht. `--seit` ist der Zeitpunkt aus dem
Dateinamen des Auszugs, in Ortszeit. Mehrfach aufrufen schadet nicht.

⚠️ **Das Löschprotokoll liegt auf demselben Server.** Wird der **ganze Server** aus seiner
Sicherung zurückgespielt, ist das Protokoll so alt wie der Server. Löschungen zwischen dieser
Sicherung und dem Ausfall gehen dann verloren — höchstens ein Sicherungsrhythmus des Betreibers.
In diesem Fall Schritt 4 trotzdem ausführen, mit dem Zeitpunkt des Auszugs, der in `./backups`
lag: Er holt nach, was das Protokoll noch kennt.

### Probelauf

Einmal nach der Einrichtung und danach gelegentlich, ohne den Betrieb zu stören. Beide Auszüge
der letzten Nacht kommen in eigene Datenbanken neben den echten; der Betrieb läuft weiter.

```bash
# 1. Beide Auszüge der letzten Nacht in Probedatenbanken einspielen (Dauer notieren)
time docker compose exec backup sh -c '
  createdb ggd_ki_probe && createdb litellm_probe &&
  pg_restore --no-owner --dbname ggd_ki_probe  "$(ls -1 /backups/ggd_ki-*.dump  | tail -1)" &&
  pg_restore --no-owner --dbname litellm_probe "$(ls -1 /backups/litellm-*.dump | tail -1)"'
ls -lh backups/*"$(date +%F)"*      # Größe der Auszüge notieren

# 2. Zählen: echte Datenbank gegen Probe
docker compose exec backup sh -c '
  for db in ggd_ki ggd_ki_probe; do echo "== $db: Konten, Chats, Bausteine, Migration"; psql -At -d $db \
    -c "SELECT count(*) FROM pseudonym_audit" -c "SELECT count(*) FROM conversations" \
    -c "SELECT count(*) FROM context_nodes" -c "SELECT version_num FROM alembic_version"; done
  for db in litellm litellm_probe; do echo "== $db: Schlüssel, Nutzer:innen"; psql -At -d $db \
    -c "SELECT count(*) FROM \"LiteLLM_VerificationToken\"" -c "SELECT count(*) FROM \"LiteLLM_EndUserTable\""; done'

# 3. Passt der Code zum Auszug? Löschungen nachholen — nur trocken
docker compose run --rm --no-deps cron sh -c '
  export DATABASE_URL="${DATABASE_URL%/*}/ggd_ki_probe"
  cd /app && alembic current &&
  python scripts/loeschungen_nachholen.py --seit 2026-11-29_0130 --trocken --ohne-aufraeumlaeufe'

# 4. Aufräumen
docker compose exec backup sh -c 'dropdb ggd_ki_probe && dropdb litellm_probe'
```

- **Schritt 2:** Die Zahlen sollten nahe beieinanderliegen; die echte Datenbank hat seit dem
  Auszug weitergearbeitet. Der Migrationsstand muss gleich sein.
- **Schritt 3:** `alembic current` muss `(head)` nennen. Sonst passt der Auszug nicht zum
  laufenden Code (siehe [Zurückspielen](#zurückspielen), Schritt 3). `--seit` ist der Zeitpunkt
  aus dem Dateinamen des Auszugs.
- ⚠️ **In Schritt 3 nur `--trocken` und `--ohne-aufraeumlaeufe`.** Die Aufräumläufe löschen
  auch Dateien unter `./data` (Bilder, Produkte). Die teilt sich die Probe mit dem echten Betrieb.
- Dauer und Größe notieren: Sie sagen, wie lange ein echtes Zurückspielen dauert.

---

## Schuljahreswechsel

> Die vollständige Schritt-für-Schritt-Fassung mit Prüfpunkten steht im
> [Runbook Schuljahreswechsel](../runbooks/schuljahreswechsel.md). Hier nur der Überblick.

### Was automatisch passiert

- **Abgänger** (kein Login > 90 Tage) werden automatisch gelöscht. Nach dem
  Schuljahresende sind Abgänger spätestens in den Herbstferien bereinigt.
- **Neue Schüler:innen** erhalten beim ersten Login automatisch ein Konto und
  werden anhand ihrer SSO-Jahrgangsgruppe der richtigen Budget-Klasse zugeordnet.
- **Jahrgangs­wechsel:** Wenn Schüler:innen im SSO-System in die nächste
  Jahrgangsgruppe verschoben werden, greift der neue Wochenbetrag beim nächsten
  Zuteilungslauf (montags) automatisch; die Team-Zugehörigkeit zieht der
  Monatslauf nach.
- **Budget-Rücksetzung:** Der erste Zuteilungslauf in einer Unterrichtswoche des neuen
  Schuljahres setzt Obergrenze **und** Verbrauch neu. Bis dahin bleibt der Rest des alten Jahres
  nutzbar; ins neue wandert er **nicht** mit — siehe
  [Budget-System → Schuljahreswechsel](budget.md#schuljahreswechsel).
- **Planung des alten Jahres:** Unterrichtsstunden und -einheiten wandern nach dem letzten
  Schultag ins Archiv der Planung. Bausteine von vor dem 04.09.2026 brauchen dafür einmal
  `scripts/ablauf_nachziehen.py` (Runbook, Schritt 4).

### Was manuell geprüft werden sollte

**Im SSO-System (nicht in der Plattform):**
- Wurden alle Schüler:innen in ihre neuen Jahrgangsgruppen verschoben?
- Sind Abgänger aus den Schulgruppen entfernt?

**In der Plattform:**
- Das neue Schuljahr auf der Ferienseite (`/settings/holidays`) eintragen — Beginn, Ende, Ferien,
  Feiertage. **Danach die Zahl der Unterrichtswochen auf `/budget` prüfen:** Sie ist der
  Faktor der Jahreszusage, und ein vergessener Ferienzeitraum erzeugt zusätzliche Wochen
  und damit eine höhere Jahressumme als angezeigt.
- Vergangene Schuljahre bleiben auf der Ferienseite erhalten; sie müssen nichts aufheben. Das **folgende**
  Jahr dort anlegen („Kommendes Schuljahr anlegen“), damit die Fachschaften mit echten Ferien planen. Einzelheiten im
  [Runbook](../runbooks/schuljahreswechsel.md).
- Budget-Stufen (`/budget`): Sollen sich die Wochenbeträge für bestimmte
  Jahrgänge ändern? Dort steht die resultierende Jahressumme daneben.
- `STUDENT_GRADES` in `.env`: Enthält die Liste noch alle relevanten Jahrgänge?
  (Relevant wenn ein neuer 5. Jahrgang hinzukommt oder der 12. endet.)
- Assistenten: Sind alle Assistenten noch aktuell und für das neue Schuljahr passend?

### Abgänger vor der automatischen Löschung bereinigen

Falls Schule oder Datenschutzbeauftragte eine frühere Löschung wünschen:

```bash
# Vorschau: zeigt an, welche Konten gelöscht würden
docker compose exec backend python scripts/cleanup_inactive_accounts.py --dry-run

# Zum Testen mit einem fiktiven "jetzt"-Datum (90 Tage nach Schuljahresende):
docker compose exec backend python scripts/cleanup_inactive_accounts.py \
  --now 2026-10-01T02:00:00+00:00 --dry-run

# Tatsächlich ausführen (ohne --dry-run):
docker compose exec backend python scripts/cleanup_inactive_accounts.py \
  --now 2026-10-01T02:00:00+00:00
```

---

## Log-Auswertung

```bash
docker compose logs -f backend     # Backend-Logs
docker compose logs -f cron        # Cron-Job-Ausgaben
docker compose logs -f litellm     # LiteLLM-Proxy-Logs
```

Häufige Meldungen und ihre Bedeutung:

| Meldung | Bedeutung | Handlungsbedarf |
|---------|----------|----------------|
| `429` von LiteLLM | Budget einer Nutzerin aufgebraucht | Normal, kein Handlungsbedarf |
| `Connection refused` zu LiteLLM | LiteLLM-Container nicht erreichbar | `LITELLM_PROXY_URL` in `.env` prüfen |
| `alembic.util.exc.CommandError` beim Start | Datenbank-Migration fehlt | `alembic upgrade head` ausführen |
| `SCHOOL_SECRET not set` | Pflichtumgebungsvariable fehlt | `.env` prüfen |
| `Hilfe-Abgleich: … neu, … geändert …` | Hilfe nach dem Start übernommen (seit 0.69) | Kein Handlungsbedarf |
| `Hilfe-Abgleich übersprungen: … hilfe.yaml fehlt` | Abbild ohne `docs/user` | `docker compose build --no-cache` ([Hilfe im Chat](#hilfe-im-chat-seit-069)) |
| `… Rückmeldung(en) sind seit über 365 Tagen offen` | Unerledigte Meldungen im Feedback-Kanal | Kein Fehler — unter `/feedback/manage` abschließen oder bewusst behalten ([Leitfaden](feedback.md)) |

## Troubleshooting

**Die erneute Anmeldung vor der Krisen-Einsicht scheitert** *(seit 0.18.1 protokolliert, seit
0.18.4 mit 2FA-Pflicht)*
Vor dem Öffnen eines Falls, der Einsicht und dem Export meldet sich das Krisenteam beim
Schulkonto noch einmal an
([Ablauf](content-moderation.md#erneute-anmeldung-beim-schulkonto-seit-0184)). Scheitert das,
steht im Backend-Log eine Zeile mit dem Grund — die Person bekommt dazu die Uhrzeit angezeigt.
Angenommene Anmeldungen ohne Anmeldezeitpunkt stehen ebenfalls im Log:

```bash
docker compose logs backend | grep -E "Step-up (abgelehnt|angenommen)"
# WARNING Step-up abgelehnt (ohne_2fa): aktion=read nutzer=3f9a1c2e… amr=['pwd'] ohne ['mfa'] diagnose={…}
# INFO    Step-up angenommen ohne auth_time (Vertrauen auf prompt=login): aktion=read nutzer=3f9a1c2e… amr=['pwd', 'mfa', 'otp']
```

| Im Log | heißt |
|---|---|
| `(ohne_2fa)` | Angemeldet ohne zweiten Faktor — oder der Anbieter kennt keinen: dann `oauth.stepup_amr: []` |
| `(nicht_frisch)` mit `alter_s=` groß | Der Anbieter liefert `auth_time`, hat aber keine neue Anmeldung verlangt |
| `(nicht_frisch)` mit `alter_s=` negativ | Der Zeitpunkt liegt in der Zukunft — die Uhr des Anbieters geht vor (oder die des Servers nach) |
| `'signatur': 'ungueltig'` | `oauth.jwks_url` ist gesetzt, die Signatur passt aber nicht — dann fehlt auch `amr` |
| `(anderes_konto)` | Angemeldet wurde mit einem anderen Konto |
| `(abgebrochen)` / `(fehlgeschlagen)` | Abbruch beim Schulkonto / Code-Tausch oder Rücksprung gescheitert |
| `sitzung=` | Hash-Anfang der `sid`, `amr`, `acr` — vergleichbar mit der Zeile `OAuth-Login: … sitzung=` |

Das Log enthält nur Namen und Ja/Nein, keine Token-Inhalte.

**Das Backend startet nicht: „Die Knotentyp-Taxonomie passt nicht zum System (ADR-018)"**
Der Start bricht ab, und das Log nennt jede Abweichung einzeln — welcher Typ, welche
Quelle. Die Meldung ist gewollt: Die Bausteinarten sind eine **Systemdatei** (siehe
[Konfigurationsdateien](konfiguration.md#was-ist-betreiber-konfiguration-was-systemdatei)),
und ohne diesen Abbruch liefe die Plattform mit Bausteinen weiter, für die sich keine
Ansicht mehr zuständig fühlt. Praktisch bedeutet die Meldung fast immer: **Migration
vergessen.** Steht dort „N Knoten tragen den content_type …, den die Taxonomie nicht
(mehr) kennt", fehlt der Datenbankteil des Updates:

```bash
docker compose run --rm backend alembic upgrade head
docker compose up -d backend
```

Vor einem Update lässt sich der datenbankfreie Teil vorab prüfen:

```bash
docker compose exec backend python scripts/check_production.py
```

**Beim Start steht „`…/config/taxonomy.yaml` ist eine Altlast und wird nicht gelesen"**
Kein Fehler. Bis Version 0.7 lag die Liste der Bausteinarten als `config/taxonomy.yaml`
auf dem Host; seit 0.8 gehört sie zum Anwendungsabbild
(`backend/app/context/taxonomy.yaml`) und wird von dort gelesen. Die alte Datei auf dem
Host wirkt nicht mehr — löschen Sie sie, sonst sieht sie bei der nächsten Fehlersuche
aus wie eine gültige Einstellung:

```bash
rm config/taxonomy.yaml
```

**Ein Assistent sagt, in der Bibliothek sei nichts zu einem Thema — obwohl Bausteine
vorhanden sind**
Seit 09/2026 antwortet die Suche in getrennten Abschnitten mit Zählung (siehe
[Bibliothek](../user/bibliothek.md)): Namensträger und Aufzählung sind vollständig, die
thematische Auswahl ist es ausdrücklich nie. Bleibt ein Baustein trotzdem ungenannt,
lohnen zwei Fragen: Hat das Modell **thematisch** gesucht, wo eine Aufzählung nötig
gewesen wäre? Und trägt der Knotentyp überhaupt ein Embedding — 16 der 46 Typen sind
bewusst nur über Name und Aufzählung erreichbar
([neuer-knotentyp.md](../dev/neuer-knotentyp.md)).

Welches Werkzeug der Assistent überhaupt gegriffen hat, steht seit 08/2026 im
Backend-Log:

```bash
docker compose logs backend | grep "^.*Tool '"
# INFO Tool 'search_context_nodes' (Runde 1) → Felder ['exakte_namenstraeger', …]
# INFO Tool 'list_context_nodes' (Runde 1) → Felder ['bausteine', 'gesamt', …]
```

Damit lässt sich unterscheiden, welches der beiden Werkzeuge gegriffen hat:

| Werkzeug | wofür |
|---|---|
| `search_context_nodes` | „Was gibt es zu diesem Thema?" — Namensträger und nächstliegende Bausteine |
| `list_context_nodes` | „Alle, die …" / „Wie viele?" — vollständige, gezählte Liste |

Greift ein Modell für eine „alle …"-Frage zu `search_context_nodes` statt zu
`list_context_nodes`, bekommt es eine nach Ähnlichkeit gekürzte Liste und antwortet
womöglich unvollständig. Solche Fehlgriffe sind hier sichtbar.

Bis 0.22 gab es ein drittes Werkzeug, `get_operatoren` (die Operatoren des Konversationsfachs). Es entfiel in 0.23,
nachdem eine Werkzeugwahl-Messung gezeigt hatte, dass Listen- und Aufzählungsfragen auch ohne es an
`list_context_nodes` gehen (`backend/scripts/werkzeugwahl_messung.py`, gemessen mit `WERKZEUGE_AUS=get_operatoren`,
nur in `development` erlaubt). Ein Modell, das den Namen noch kennt, bekommt die Liste der verfügbaren
Werkzeuge zurück (`Unbekanntes Tool` im Log).

Der Suchtext selbst wird **nicht** protokolliert — er ist Nutzereingabe und gehört nicht
in Logs.

**Nutzer:innen können sich nicht einloggen — „Anmeldung fehlgeschlagen!" trotz
richtigem Passwort**
Häufigste Ursache: Der **OAuth-Client ist für die Gruppe der Person nicht freigegeben**.
IServ bleibt dann auf der eigenen Login-Seite und zeigt diese Meldung, obwohl die Anmeldung
*in IServ* erfolgreich war; gemeint ist „Die Anmeldung am gewünschten Dienst ist nicht
möglich". **In den Logs der Plattform steht dazu nichts** — die Anfrage erreicht sie nie.
Also die Client-Freigabe prüfen, nicht das Konto. Siehe
[Nutzerverwaltung](nutzerverwaltung.md#wer-die-plattform-nutzen-darf).

**Nutzer:innen kommen herein, haben aber die falsche Rolle**
`config/auth.yaml` prüfen: Sind die Gruppen in `group_role_map` exakt so
geschrieben wie im SSO-System? Groß-/Kleinschreibung beachten. Zur Diagnose hilft
`AUTH_DEBUG_USERINFO=true` (zeigt die rohen Claims — enthält Klarnamen, nur temporär).

**Nutzer:innen sehen keine Modelle**
Die Modell-Freischaltungsmatrix unter `/settings/models` ist noch leer.
Für jede Nutzergruppe mindestens ein Modell aktivieren.

**Budget wächst nicht**
Das Guthaben wird je **Unterrichtswoche** aufgestockt (montags 05:00), nicht monatlich.
In Ferienwochen passiert nichts — das ist kein Fehler. Sonst prüfen: Läuft der
`cron`-Container (`docker compose ps cron`)? Was sagt `docker compose logs cron`?
Trockenlauf zur Diagnose:

```bash
docker compose exec backend python scripts/weekly_budget_accrual.py --dry-run
```

Meldet er „kein Wochenbetrag konfiguriert", führen die Budget-Stufen noch das alte
Monatsschema — siehe [Budget-System](budget.md#umstellung-vom-monatsmodell-einmalig).

**Pseudonyme haben sich geändert**
`SCHOOL_SECRET` wurde in `.env` geändert. Dieser Vorgang ist nicht
reversibel — alle bestehenden Nutzerzuordnungen sind ungültig.
Backup einspielen und `SCHOOL_SECRET` auf den ursprünglichen Wert zurücksetzen.

**Ein Fach erscheint doppelt im Dropdown oder zeigt „Kein Bildungsplan für dieses
Fach verfügbar"**
Eine verwaiste Fach-Zeile in der DB — das Fach wurde in `config/subjects.yaml`
umbenannt oder entfernt, die alte Zeile aber nie gelöscht. Der neue Bildungsplan
hängt an der neuen `id`, die alte Zeile bleibt leer. Bereinigen mit
`python scripts/seed_subjects.py --prune` (siehe [Fächer ändern](#fächer-ändern-subjectsyaml)).

**Lehrkraft hat eine `fs.*`-Gruppe, darf aber kein Curriculum im Fach anlegen
(„Sie müssen Mitglied der Fachschaft sein") / eine Fachschaft erscheint doppelt**
Doppelte Gruppen-Zeilen für dieselbe SSO-Gruppe, entstanden vor der case-
insensitiven Behandlung der `sso_group_id` (z. B. `FS.Chemie` **und** `fs.chemie`).
Die Mitgliedschaft sitzt dann evtl. an der „falschen" der beiden. Bereinigen
(verschmilzt Doppelgruppen je `lower(sso_group_id) + Typ + Fach`, hängt
Mitgliedschaften/Curricula auf die überlebende Gruppe um):
```bash
docker compose exec backend python scripts/dedup_groups.py          # Vorschau (Dry-Run)
docker compose exec backend python scripts/dedup_groups.py --apply  # ausführen
```
Neue Dubletten entstehen nicht mehr — der Gruppen-Sync speichert `sso_group_id`
seither normalisiert (lowercase) und sucht case-insensitiv.
