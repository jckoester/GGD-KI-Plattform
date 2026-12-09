# Bildschirmfotos

Bilder für die Hilfe (`frontend/static/help-images/`) und die Produktseite (`site/seiten/bilder/`) entstehen
aus einer Szenenliste, nicht von Hand — nach jeder Änderung der Oberfläche neu erzeugbar (Päckchen BL Teil B,
BN Teil 2). Eigene `package.json`, damit Playwright nicht in den Abhängigkeiten der App landet.

## Einrichten

```bash
cd scripts/bildschirmfotos
npm install
npx playwright install chromium
```

## Foto-Umgebung (eigene Datenbank)

Die Fotos zeigen nicht den Dev-Stand, sondern eine eigene Welt, von leer aufgebaut (`umgebung.sh`,
`backend/scripts/foto_welt.py`): Datenbank `ggd_ki_foto` auf demselben PostgreSQL-Server, Konten mit
erfundenen Namen (Anna Berger, Mia K., Jonas T., Verwaltung), Chemie 8b als roter Faden, Mathematik 6a.
Backend auf Port **8100**, das Dev-Backend auf 8000 läuft weiter.

```bash
../../backend/venv/bin/pip install -r requirements.txt   # einmal: time-machine, nur für die Foto-Umgebung
export FOTO_PASSWORT=…                       # frei wählbar, gilt für alle Foto-Konten
scripts/bildschirmfotos/umgebung.sh aufbauen # Datenbank neu (löscht eine alte Foto-DB), Bildungsplan CH/M, Assistenten
scripts/bildschirmfotos/umgebung.sh fuellen  # Fachbegriffe, Curriculum Chemie 8, Verlaufsplan, Planer 8b/8c, Werkstatt …
scripts/bildschirmfotos/umgebung.sh backend  # eigenes Terminal; nach `aufbauen` neu starten
scripts/bildschirmfotos/umgebung.sh frontend # eigenes Terminal: baut ohne Schulname und Logo, zeigt auf 4173
```

- **Keine Modellaufrufe** beim Aufbau (`EMBEDDINGS_ENABLED=false`, kein Abgleich der Hilfe). Die Anmeldung
  legt die Konten aber im LiteLLM-Proxy der Dev-Umgebung an, wie jede Anmeldung.
- **Stundenplan:** Chemie 8b mit einer Doppelstunde dienstags (3./4.); die Kapitel des Curriculums der Reihe nach,
  der Verlaufsplan der Fachschaft mit derselben Verteilung.
- **„Heute“ der Fotos:** der zweite Termin der Einheit „Redoxreaktionen“, 7:45 Uhr — davor eine nachbereitete
  Stunde, heute ein Entwurf. `fuellen` merkt das Datum in `data/foto/heute.txt`; das Foto-Backend läuft mit dieser
  Uhr (`time-machine`, die Uhr läuft von dort weiter), der Browser bekommt dieselbe (`clock.setFixedTime`).
  `FOTO_HEUTE` (ISO-Zeitpunkt) überschreibt beides.
- **Daten** in `daten/`: Curriculum Chemie 8, zwei Fassungen von „Oxidation“, eine kleine PDF für „Anhang“.
- **Für die Hilfe** legt `fuellen` außerdem an: zwei eigene Bausteine der Lehrerin, einen Ausfall (Fortbildung),
  Termine der 6a, in der 8c eine Einheit mit Überhang vor einer Klassenarbeit, die Chemie-AG (nicht aus dem
  Schulkonto, mit Beitrittscode und einem Beitritt), einen Bild-Assistenten der Schule und die Curricula Physik
  und Biologie Klasse 8 (Querverweise, Absprache, Vernetzung). `aufbauen` spielt dafür auch die Bildungspläne
  PH und BIO ein, vor CH — ein Querverweis entsteht nur, wenn sein Ziel schon da ist.
- **Stundenplan ohne WebUntis:** `backend/scripts/foto_stundenplan.py` ersetzt im Foto-Backend den WebUntis-Adapter
  (`WEBUNTIS_SERVER=foto` sagt der Plattform nur „eingerichtet“). Plan der Lehrerin (Kürzel BER) mit 8b, 8c, 6a,
  einer 14-täglichen Stunde und in der Woche von „heute“ Ausfall, Vertretung und Verlegung. Dev und Prod berührt
  das nicht.
- **Kennungen:** `fuellen` schreibt die Kennungen der Datenbank (Curriculum, Gruppen, Stunden, Arbeitsblatt …)
  nach `data/foto/kennungen.json`; Szenen setzen sie mit `{id:<name>}` in ihre Adresse ein.
- **KI-Programm (U2):** `fuellen` verbindet „Mein KI-Programm“ über den ganzen OAuth-Weg. Die Zustimmungsseite
  braucht eine frische Anfrage (gilt zehn Minuten); die holt das Foto-Werkzeug selbst (`{oauth:anfrage}`).
- Das Skript bricht ab, wenn die Datenbank nicht „foto“ im Namen trägt.

## Fotografieren

Gegen das **gebaute** Frontend der Foto-Umgebung (`umgebung.sh frontend`), ohne Entwickler-Einblendungen.

```bash
cd scripts/bildschirmfotos
node fotografieren.mjs --pruefen                     # nur die Liste prüfen
FOTO_PASSWORT=… node fotografieren.mjs --probe       # alle Szenen, Bilder in den Temp-Ordner
FOTO_PASSWORT=… node fotografieren.mjs --szene hilfe/chat   # nur diese Kennung oder dieses Präfix, ins Repository
```

- **Darstellung:** 1280 × 800, doppelte Pixeldichte, hell (`dunkel: true` je Szene), „Bewegung reduzieren“,
  deutsch, Europe/Berlin. Native Bedienelemente des Browsers (Dateiauswahl, geöffnetes Auswahlfeld) zeichnet
  Chromium ohne Kopf englisch bzw. gar nicht — dort einen anderen Ausschnitt wählen.
- **Vorschau:** Das Konto `lehrerin_vorschau` ist dieselbe Lehrerin in eigenem Browserkontext — das
  Vorschau-Token bleibt so aus den übrigen Szenen draußen.
- **Anmeldung** über `POST /api/auth/login` des Testadapters, einmal je Konto. Das Passwort kommt aus
  `FOTO_PASSWORT` (oder der Variablen in `passwort_env` am Konto).
- **Adresse** der Plattform: `basis` in `szenen.yaml`, überschreibbar mit `FOTO_BASIS`.

## Chat-Antworten aufnehmen und abspielen (F20)

Chat-Szenen tragen `chat: <name>`. Beim Fotografieren fängt das Werkzeug jeden `POST /api/chat` der Szene ab und
spielt der Reihe nach `data/foto/aufnahmen/<name>-<n>.json` ab — derselbe SSE-Strom mit allem, was nur live
erscheint (Vorschlag eines Assistenten, „Kontext“, Hilfe-Banner). Jedes Foto zeigt dieselbe Antwort und kostet
nichts. Szenen mit demselben Namen teilen die Aufrufe: L1-2 spielt Aufruf 1 ab und braucht Aufruf 2.

Aufgenommen wird einmal, echt gegen das Foto-Backend — **das kostet** (Einbettungen einige Cent, sieben
Antworten am 09.12.2026 zusammen wenige Cent):

```bash
scripts/bildschirmfotos/umgebung.sh einbetten                # einmal nach `aufbauen`
FOTO_EMBEDDINGS=true scripts/bildschirmfotos/umgebung.sh backend
FOTO_PASSWORT=… node fotografieren.mjs --probe --aufnehmen   # nimmt nur auf, was fehlt
```

Die Mitschnitte gehören zur Datenbank, in der sie entstanden (Konversation, Nachrichten, Bausteine) — nach
`aufbauen` neu aufnehmen; darum liegen sie unter `data/foto/`, nicht im Repository. Eine einzelne Aufnahme
wiederholen: ihre Datei löschen und `--aufnehmen` erneut laufen lassen. Fehlt ein Mitschnitt ohne
`--aufnehmen`, schlägt die Szene mit diesem Hinweis fehl. Was der Klassifikator vorschlägt, entscheidet die
Aufnahme (L1 am 09.12.: „Rechnen mit Größen und Einheiten“); die Szene klickt den ersten Vorschlag.

## Bilder in die Hilfe einsetzen (Schritt 20)

Die Hilfe trägt an jeder Stelle, die ein Bild bekommen soll, eine unsichtbare Marke
`<!-- bild: chat/kontext — Beschreibung -->` oder noch den alten Platzhalter „📷 Screenshot folgt“. Die Szene
dazu heißt `hilfe/<Stelle>` und schreibt nach `frontend/static/help-images/<Stelle>.png`.

```bash
node einsetzen.mjs --pruefen   # je Stelle: keine Szene, noch kein Foto, Foto da
node einsetzen.mjs             # ersetzt jede Stelle mit Foto durch ![Alternativtext](/help-images/….png)
```

Stellen ohne Foto bleiben stehen; ein zweiter Lauf setzt den Rest ein. Der Alternativtext kommt aus der Szene.

## Eine Szene ergänzen

In `szenen.yaml` einen Eintrag mit Kennung, Konto, Adresse, Schritten, Ausschnitt, Ziel und **Alternativtext**
anlegen (Felder oben in der Datei). `--pruefen` findet fehlende Alternativtexte, doppelte Ziele, unbekannte
Konten und Ziele außerhalb der beiden Bildordner; der Prüflauf (`scripts/test.sh`) testet die Prüfung selbst.
