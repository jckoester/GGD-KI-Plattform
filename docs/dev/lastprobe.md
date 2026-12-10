# Lastprobe

`backend/scripts/lastprobe.py` misst, was viele gleichzeitige Chats mit der Plattform machen: Zeit
bis zum ersten Wort, Dauer der Antwort, Fehler — und daneben die Verbindungen der Datenbank. Es
gibt zwei Szenarien:

| Szenario | Wer | Wie viele | Anlauf | Dauer | Pause zwischen Nachrichten |
|---|---|---|---|---|---|
| `klasse` | Schüler:innen, Klasse 8, freier Chat | 30 | 60 s | 10 min | 30–90 s |
| `curricula` | Lehrkräfte im Assistenten „Curriculum-Entwurf“ an einem veröffentlichten Curriculum | 30 (obere Grenze: `--personen 50`) | 5 min | 20 min | 60–180 s |

`--sturm` startet alle zugleich mit je einer Nachricht — um die Grenze zu finden, nicht um den
Alltag nachzustellen. `--personen` und `--dauer` verkleinern ein Szenario.

## Was eine Nachricht der Messung tut

Wie im Browser: erst `POST /pii/scan` (die Namensprüfung vor dem Senden), dann `POST /chat` als
Stream. Gemessen wird ab dem Absenden des Chats. Das erste Wort ist der erste Abschnitt mit
Text (`choices[].delta.content`), nicht das erste Ereignis — Kontext- und Bezugsereignisse
kommen früher.

**Kein Testchat.** Ein Testchat (`is_test`) überspringt die Krisen-Erkennung und den
Klassifikator der Aufgaben-Weiterleitung. Beide gehören zur Last. `--testchat` gibt es trotzdem.

Im Szenario `curricula` werden die Lehrkräfte Mitglied der Fachschaft des Curriculums; ohne das
weist der Assistent sie ab (Regel wie im Editor). Die Fragen lassen ihn vorschlagen, nicht
schreiben — er schreibt erst nach Zustimmung.

## Ablauf

```bash
cd backend
venv/bin/python scripts/lastprobe.py konten                  # 30 Schüler:innen, 50 Lehrkräfte
venv/bin/python scripts/lastprobe.py lauf klasse --basis http://localhost:8101
venv/bin/python scripts/lastprobe.py lauf curricula --basis http://localhost:8101
venv/bin/python scripts/lastprobe.py auswerten ../data/lastprobe/klasse-….jsonl
venv/bin/python scripts/lastprobe.py entfernen
```

- **`konten`** legt die Konten an wie eine Anmeldung: Zeile in `pseudonym_audit`, Konto, Budget
  und Team beim Proxy. Die Sitzungen laufen nach `--stunden` ab (Vorgabe 6) und stehen in
  `data/lastprobe/sitzungen.json` (Rechte 600, nicht im Repository).
- **`lauf`** schreibt je Lauf `data/lastprobe/<szenario>-<Zeit>.jsonl`: eine Kopfzeile, je
  Nachricht eine Zeile `chat`, jede Sekunde eine Zeile `db` mit den Verbindungen nach Zustand
  (`pg_stat_activity`, ohne die eigene). Am Ende steht die Auswertung: Median, 95. Perzentil und
  Höchstwert, Fehler nach Art, höchste Zahl gleichzeitiger Verbindungen.
- **`entfernen`** löscht alle Messkonten mit der Kontolöschung der Plattform, lokal und beim
  Proxy. Die Pseudonyme rechnet es aus `SCHOOL_SECRET` nach (`lasttest-s01…`, `lasttest-l01…`,
  bis 200 je Rolle); eine Liste braucht es nicht. Was bleibt, sind die Kostenzeilen des Proxys
  (`LiteLLM_SpendLogs`) — wie bei jeder Kontolöschung, bis zu ihrer Aufbewahrungsfrist.

## Anfragen je Anbieter

Die Grenzen der Anbieter gelten je Sekunde, nicht je Chat. Nach jedem Lauf wartet `lauf` 20 s und
liest dann das Kostenprotokoll des Proxys im Zeitfenster des Laufs (`/spend/logs`, alle Anfragen,
auch die der Systemmodelle). Es zählt je Modell und ordnet die Modelle über `ANBIETER` einem
Anbieter zu; `GRENZEN` nennt Dauergrenze und kurzzeitige Spitze in Anfragen je Sekunde. Beides
steht oben im Skript und muss zur eigenen Proxy-Config passen — ein Modell ohne Eintrag erscheint
als „nicht zugeordnet“.

Ausgegeben wird je Anbieter die Zahl der Anfragen und die höchste Rate in einem gleitenden Fenster
von 1, 10 und 60 Sekunden, mit ⚠️, wenn sie über der Grenze liegt.

- **Der Jugendschutz ist geschätzt.** Der Guardrail fragt sein Modell direkt beim Anbieter, nicht
  über den Proxy, und steht deshalb nicht im Kostenprotokoll. Gezählt wird eine Anfrage am Ende
  jeder gestreamten Antwort der Modelle in `MIT_JUGENDSCHUTZ`.
- Mit der Attrappe sind die Zahlen die der echten Last, nur ohne Ablehnungen: Die Attrappe kennt
  keine Grenzen. Ob ein Anbieter ablehnt, zeigt erst der Lauf auf dem Server (`429` im Proxy-Log).

## Lokal mit Attrappe

Ohne Anbieter und ohne Kosten: ein zweiter Proxy, in dem jedes Chat-Modell nach einer festen
Verzögerung einen festen Text streamt (`mock_response`, `mock_delay` von LiteLLM), und ein
zweites Backend, das ihn benutzt. Der Dev-Proxy und das Dev-Backend laufen unverändert weiter.

```bash
# Config der Attrappe — muss in infra/ liegen: Der Proxy sucht seine Callbacks neben der Config
backend/venv/bin/python backend/scripts/lastprobe.py attrappe \
    --aus infra/litellm_config.dev.yaml --nach infra/litellm_config.attrappe.yaml
PORT=4001 CONFIG=infra/litellm_config.attrappe.yaml ./infra/litellm_start_dev.sh

# zweites Backend gegen die Attrappe
cd backend && LITELLM_PROXY_URL=http://localhost:4001 \
    venv/bin/uvicorn app.main:app --port 8101

# Konten, Läufe und Entfernen ebenfalls mit LITELLM_PROXY_URL=http://localhost:4001
```

- Chat-Modelle antworten nach `--verzoegerung` (Vorgabe 6 s), Systemmodelle (Titel,
  Klassifikator, Moderation) nach `--verzoegerung-system` (Vorgabe 1 s).
- Einbettungen und Bilder bleiben echt (die Vorab-Suche braucht Vektoren; die Kosten sind
  Bruchteile eines Cents).
- **Der Jugendschutz fehlt.** Er fragt den Anbieter selbst und schreibt seine Statusdatei; die
  Attrappe lässt ihn weg. Auf dem Server ist er Teil der Messung.
- Die Antworten der Attrappe sind kein JSON. Wo das Backend eine strukturierte Antwort erwartet
  (Klassifikator), nimmt es seinen Rückfall — die Laufzeit stimmt, der Inhalt nicht.
- Die Attrappe teilt sich Datenbank und Schlüssel mit dem Dev-Proxy.

## Auf dem Server

Im Container `backend` gegen ihn selbst — die Messung geht dann nicht durch nginx:

```bash
docker compose exec backend python scripts/lastprobe.py konten
docker compose exec backend python scripts/lastprobe.py lauf klasse
docker compose exec backend python scripts/lastprobe.py lauf curricula
docker compose exec backend python scripts/lastprobe.py entfernen
```

Mehr als zwei Lehrkräfte je Fach arbeiten nicht zugleich an einem Curriculum: realistisch 30,
höchstens 50.

Die Messdateien liegen unter `data/lastprobe/`. Daneben lohnt `docker stats` (CPU und Speicher
je Container) und im Proxy-Log die Zahl der `429` des Anbieters.

⚠️ **Echte Modelle kosten.** Grob: ein Klassensatz mit dem Schülermodell wenige Cent, der
Curricula-Tag mit 30 Lehrkräften ein paar Euro. Die Messkonten haben die Budgets ihrer Rolle.
