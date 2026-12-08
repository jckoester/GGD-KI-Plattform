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
scripts/bildschirmfotos/umgebung.sh fuellen  # Fachbegriffe, Curriculum Chemie 8, Verlaufsplan, Planer 8b, Werkstatt …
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
- **Daten** in `daten/`: Curriculum Chemie 8 und zwei Fassungen von „Oxidation“.
- Das Skript bricht ab, wenn die Datenbank nicht „foto“ im Namen trägt.

## Fotografieren

Gegen das **gebaute** Frontend der Foto-Umgebung (`umgebung.sh frontend`), ohne Entwickler-Einblendungen.

```bash
cd scripts/bildschirmfotos
node fotografieren.mjs --pruefen                     # nur die Liste prüfen
FOTO_PASSWORT=… node fotografieren.mjs --probe       # alle Szenen, Bilder in den Temp-Ordner
FOTO_PASSWORT=… node fotografieren.mjs --szene hilfe/chat   # nur diese Kennung oder dieses Präfix, ins Repository
```

- **Darstellung:** 1280 × 800, doppelte Pixeldichte, hell, „Bewegung reduzieren“, deutsch, Europe/Berlin.
- **Anmeldung** über `POST /api/auth/login` des Testadapters, einmal je Konto. Das Passwort kommt aus
  `FOTO_PASSWORT` (oder der Variablen in `passwort_env` am Konto).
- **Adresse** der Plattform: `basis` in `szenen.yaml`, überschreibbar mit `FOTO_BASIS`.

## Eine Szene ergänzen

In `szenen.yaml` einen Eintrag mit Kennung, Konto, Adresse, Schritten, Ausschnitt, Ziel und **Alternativtext**
anlegen (Felder oben in der Datei). `--pruefen` findet fehlende Alternativtexte, doppelte Ziele, unbekannte
Konten und Ziele außerhalb der beiden Bildordner; der Prüflauf (`scripts/test.sh`) testet die Prüfung selbst.
