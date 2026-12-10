# Betrieb überwachen

Seit 0.76 hinterlässt jeder automatische Lauf eine Statusdatei, und Probleme melden sich im
Admin-Bereich „Betrieb“, in `check_production.py` und per Mail. Bedienung für die Schul-IT:
[Updates & Wartung → Betrieb überwachen](../admin/updates-und-wartung.md#betrieb-überwachen-seit-076).

## Bausteine

| Wo | Was |
|---|---|
| `app/betrieb/laeufe.py` | Liste `LAEUFE`: Name (= Skript ohne `.py`), Takt, ein Satz für die Übersicht, `ueber_cron` |
| `scripts/cron_lauf.py` | Wrapper: startet `scripts/<name>.py`, reicht Ausgabe und Exit-Code durch, schreibt `<CRON_STATUS_DIR>/<name>.json`, meldet bei Exit-Code ≠ 0 |
| `infra/backup/backup.sh` | schreibt `datensicherung.json` selbst (Image ohne Python) |
| `app/betrieb/zustand.py` | bewertet die Dateien (`ok`, `fehler`, `ueberfaellig`, `nie`) und misst den Speicherplatz — reine Funktion über Dateien und Uhrzeit, keine Datenbank |
| `app/betrieb/guardrail.py` | Zustand des Jugendschutz-Filters aus `GUARDRAIL_HEALTH_FILE` (`ok`, `gestoert`, `veraltet`, `kein_bericht`) — eine Regel für `GET /admin/guardrail/health`, den System-Status, die Mail und `check_production.py`; nur `gestoert` und `veraltet` sind Probleme |
| `app/betrieb/buchungen.py` | verlorene Buchungen der Systemkosten (`systemkonto.verbuche` scheitert): `vermerke` schreibt `_systemkosten_verloren.json` (Anzahl, Summe, erster/letzter Zeitpunkt; ein Zeitraum endet nach 7 Tagen ohne Verlust), `lies` liefert das Problem — seit 10.12.2026 |
| `app/betrieb/meldung.py` | Mail an `OPS_NOTIFY_TO`, gedämpft je Befund auf 24 Stunden (`_gemeldet.json`) |
| `scripts/betrieb_pruefen.py` | täglicher Prüflauf (06:30): überfällige Läufe und knapper Speicher |
| `app/core/production_check.py` | `pruefe_betrieb()` für `check_production.py` |
| `app/api/admin/betrieb.py` | `GET /admin/betrieb` für `/operations/status` und die Zahl an „Betrieb“ |
| `frontend/src/lib/components/GuardrailZustand.svelte` | Abschnitt „Jugendschutz-Filter“ im System-Status (bis 0.75 auf `/settings/guardrail`) |
| `frontend/src/lib/betrieb.js`, `stores/betriebAlerts.js` | Anzeige, Hinweistext, Zahl in Seitenleiste und Nutzermenü |

**Warum Dateien und keine Tabelle.** Die Spur soll auch dann entstehen, wenn ein Lauf an der
Datenbank scheitert, und sie soll das Zurückspielen einer Sicherung überstehen. `./data` teilen
`backend` und `cron` ohnehin; `backup` bekommt nur `./data/cron_status` eingehängt.

**Überfällig** heißt: älter als `GRENZE[takt]` (das Doppelte des Takts, werktags 96 Stunden). Ein
Lauf ohne Datei bleibt `nie`, bis der älteste vorhandene Lauf (die *Referenz*) älter ist als seine
Grenze — dann `ueberfaellig`. So meldet sich ein Dienst `cron`, der gar nichts startet, sobald die
Datensicherung ein paar Tage geschrieben hat. `ueberfaellig` geht vor `fehler`.

## Einen neuen Lauf einführen

1. Skript `backend/scripts/<name>.py`, das bei einem Fehler mit Exit-Code ≠ 0 endet. Die Ausgabe
   nennt Zählungen, keine Inhalte — ihre letzten Zeilen gehen per Mail hinaus.
2. Eintrag in `LAEUFE` mit Takt und einem Satz, der mit einem Punkt endet.
3. Zeile in der Compose (Dienst `cron`), immer über den Wrapper:
   `echo 'M H * * * root python /app/scripts/cron_lauf.py <name> >> /proc/1/fd/1 2>&1' >> /etc/cron.d/ggd-ki &&`
4. Zeile in der Tabelle „Automatische Läufe“ in `docs/admin/datenschutz-betrieb.md`.

Die Wächter prüfen das gegeneinander: `test_betrieb_laeufe.py` (Compose ↔ Liste, Takt ↔
Cron-Ausdruck, Skript vorhanden, alles über den Wrapper) und `test_doku_deckt_wirklichkeit.py`
(Compose ↔ Doku). Ein Takt, den `_takt()` dort nicht kennt (etwa „alle zwei Stunden“), braucht
einen neuen Wert in `Takt` und `GRENZE` — und im Frontend in `TAKT` (`lib/betrieb.js`).

## Tests

`test_betrieb_laeufe.py`, `test_betrieb_zustand.py`, `test_betrieb_meldung.py`,
`test_betrieb_guardrail.py`, `test_guardrail_admin.py` (Endpunkt, unverändert seit dem Umzug der Regel),
`test_betrieb_admin.py`, `test_betrieb_buchungen.py`, `test_compose_backup.py` (Statusdatei von `backup.sh` mit nachgestelltem
`pg_dump`), `test_production_check.py`; im Frontend `betrieb.test.js`.

Auf Dev läuft kein `cron`. Einzelne Läufe von Hand: `python scripts/cron_lauf.py <name>` aus
`backend/` — die Dateien landen unter `data/cron_status/` in der Repo-Wurzel. Nach 48 Stunden
zeigt der System-Status dort die übrigen Läufe als überfällig; das ist richtig so.
