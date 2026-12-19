# Bildschirmfotos für Hilfe und Produktseite

Die Bilder der Hilfe (`frontend/static/help-images/`) und der Produktseite (`site/seiten/bilder/`) entstehen
aus einem Skript, nicht von Hand. Nach jeder Änderung an der Oberfläche lassen sie sich neu erzeugen — mit
denselben Daten, denselben Chat-Antworten und demselben „heute“.

Plan: `Plaene/Produktseite-BL-Plan.md`, Teil B (Päckchen BL) und `Plaene/Hilfe-Navigation-BN-Plan.md`, Teil 2.

## Die Bausteine

| Teil | Ort | Aufgabe |
|---|---|---|
| Foto-Umgebung | `scripts/bildschirmfotos/umgebung.sh` | eigene Datenbank, eigene Konten, Backend auf Port 8100, gebautes Frontend auf 4173 |
| Foto-Welt | `backend/scripts/foto_welt.py` | baut die Datenbank von leer auf und füllt sie über die echten Schnittstellen |
| Stundenplan | `backend/scripts/foto_stundenplan.py` | Stundenplan ohne WebUntis, nur im Foto-Backend |
| Daten | `scripts/bildschirmfotos/daten/` | Curricula (CH, PH, BIO Klasse 8), Fachbegriffe, eine PDF für den Anhang |
| Szenenliste | `scripts/bildschirmfotos/szenen.yaml` | je Bild: Konto, Adresse, Schritte, Ausschnitt, Ziel, **Alternativtext** |
| Werkzeug | `scripts/bildschirmfotos/fotografieren.mjs` | Playwright, nimmt die Szenen auf; Chat-Mitschnitte aufnehmen und abspielen |
| Einsetzen | `scripts/bildschirmfotos/einsetzen.mjs` | ersetzt die Bildstellen der Hilfe durch die Fotos |
| Wächter | `frontend/src/lib/bilder_waechter.test.js` | Bilder existieren, haben Alternativtext, Hilfe und Szenenliste passen zueinander |

Das Werkzeug hat eine eigene `package.json` (nur Playwright und `yaml`), damit ein Testwerkzeug nicht in den
Abhängigkeiten der App landet. Die Dev-Datenbank und das Dev-Backend bleiben unberührt.

## Einrichten

Einmalig:

```bash
cd scripts/bildschirmfotos
npm install
npx playwright install chromium
../../backend/venv/bin/pip install -r requirements.txt   # time-machine, nur für die Foto-Umgebung
```

`FOTO_PASSWORT` ist das Passwort aller Foto-Konten, frei wählbar. Es gehört in die Umgebung, nicht in eine
Datei im Repository.

## Die Datenbank aufbauen

```bash
export FOTO_PASSWORT=…
scripts/bildschirmfotos/umgebung.sh aufbauen   # löscht eine alte Foto-DB und baut sie neu
scripts/bildschirmfotos/umgebung.sh fuellen
```

Die Datenbank heißt `ggd_ki_foto` und liegt auf demselben PostgreSQL-Server wie `DATABASE_URL`
(überschreibbar mit `FOTO_DATABASE_URL`). **Das Skript bricht ab, wenn der Name nicht „foto“ enthält** —
`aufbauen` löscht die Datenbank, auf die es zeigt.

- **`aufbauen`** spielt Migrationen, Fächer, Wechselkurs, Methodik, die mitgelieferten Assistenten und die
  Bildungspläne M, PH, BIO und CH ein, schreibt die Konten (`data/foto/test_users.yaml`) und legt die
  Unterrichtsgruppen an. ⚠️ **Die Reihenfolge der Bildungspläne zählt:** Ein Querverweis entsteht nur, wenn
  sein Ziel schon eingespielt ist. Chemie kommt deshalb zuletzt.
- **`fuellen`** meldet sich echt an (Testadapter, im Prozess, ohne laufenden Server) und legt den Rest über
  die Schnittstellen der App an — so, wie eine Lehrkraft es täte. Die Kennungen, die die Szenen brauchen,
  schreibt es nach `data/foto/kennungen.json`, „heute“ nach `data/foto/heute.txt`.

**Die Welt der Fotos:** Lehrerin Anna Berger (Chemie 8b und 8c, Mathematik 6a, Chemie-AG), Mia K. (Klasse 6),
Jonas T. (Klasse 8) und die Verwaltung — erfundene Namen, kein Schulname, kein Logo. Chemie 8b ist der rote
Faden: Curriculum, Jahresverlaufsplan, Planer mit einer Doppelstunde dienstags, Klassenarbeiten und Puffer,
Stundenentwurf, Nachbereitung, Fachbegriff „Oxidation“ in zwei Fassungen. Was einzelne Bilder der Hilfe
brauchen (Ausfall, Überhang, Beitrittscode, Bild-Assistent, Curricula PH/BIO …), steht in der Kopfzeile von
`foto_welt.py`.

**„Heute“ der Fotos** ist der zweite Termin der Einheit Redoxreaktionen um 7:45 Uhr. Das Foto-Backend läuft
mit dieser Uhr (`time-machine`, die Uhr läuft von dort weiter), der Browser bekommt dieselbe
(`clock.setFixedTime`). `FOTO_HEUTE` (ISO-Zeitpunkt) überschreibt beides.

**Stundenplan ohne WebUntis:** `umgebung.sh` setzt `WEBUNTIS_SERVER=foto` — die Plattform hält damit eine
Quelle für eingerichtet —, und `foto_welt.py` ersetzt im Prozess den WebUntis-Adapter durch
`foto_stundenplan.py`. Der liefert den Plan der Lehrerin (Kürzel BER) mit einer 14-täglichen Stunde und in der
Woche von „heute“ einem Ausfall, einer Vertretung und einer Verlegung. An der App ändert sich nichts.

## Backend und Frontend

```bash
scripts/bildschirmfotos/umgebung.sh backend    # eigenes Terminal, Port 8100; nach `aufbauen` neu starten
scripts/bildschirmfotos/umgebung.sh frontend   # eigenes Terminal: baut ohne Schulname und Logo, zeigt auf 4173
```

Das Frontend wird gebaut, nicht im Entwicklungsmodus gestartet — Fotos ohne Entwickler-Einblendungen. Nach
einer Änderung am Frontend neu bauen, nach einer am Backend das Foto-Backend neu starten.

## Chat-Antworten aufnehmen und abspielen

Chat-Szenen tragen `chat: <name>`. Beim Fotografieren fängt das Werkzeug jeden `POST /api/chat` der Szene ab und
spielt der Reihe nach `data/foto/aufnahmen/<name>-<n>.json` ab — denselben SSE-Strom samt allem, was nur live
erscheint: Vorschlag eines Assistenten, „Kontext“, Hilfe-Banner, Bilder. Jedes Foto zeigt so dieselbe Antwort und
kostet nichts. Szenen mit demselben Namen teilen sich die Aufrufe: L1-3 spielt die Aufrufe 1 und 2 ab und
braucht Aufruf 3.

Aufgenommen wird einmal, echt gegen das Foto-Backend. **Das kostet** — Einbettungen der Bausteine einige Cent,
dazu jede Antwort (ein Bild mehr als ein Text):

```bash
scripts/bildschirmfotos/umgebung.sh einbetten                 # einmal nach `aufbauen`
FOTO_EMBEDDINGS=true scripts/bildschirmfotos/umgebung.sh backend
cd scripts/bildschirmfotos
FOTO_PASSWORT=… node fotografieren.mjs --probe --aufnehmen    # nimmt nur auf, was fehlt
```

- **Mitschnitte gehören zu ihrer Datenbank.** Sie verweisen auf Konversation, Nachrichten und Bausteine der
  Foto-Datenbank, in der sie entstanden. Nach `aufbauen` neu aufnehmen; darum liegen sie unter `data/foto/` und
  nicht im Repository.
- **Eine Aufnahme wiederholen:** ihre Datei löschen und `--aufnehmen` erneut laufen lassen.
- Fehlt ein Mitschnitt und läuft **kein** `--aufnehmen`, schlägt die Szene fehl, statt echt zu senden.
- **Was das Modell antwortet, entscheidet die Aufnahme.** Ein Vorschlag, eine Strukturformel als Bild statt als
  Text — gefällt das Ergebnis nicht, die Datei löschen und neu aufnehmen. Die Strukturformel nimmt deshalb
  `chat-komplex`.

## Fotografieren

```bash
cd scripts/bildschirmfotos
node fotografieren.mjs --pruefen                          # nur die Liste prüfen
FOTO_PASSWORT=… node fotografieren.mjs --probe            # alle Szenen, Bilder in den Temp-Ordner
FOTO_PASSWORT=… node fotografieren.mjs --szene hilfe/chat # diese Kennung oder dieses Präfix, ins Repository
FOTO_PASSWORT=… node fotografieren.mjs                    # alle Szenen ins Repository
```

Darstellung: 1280 × 800, doppelte Pixeldichte, hell, „Bewegung reduzieren“, deutsch, Europe/Berlin. Angemeldet
wird über `POST /api/auth/login` des Testadapters, einmal je Konto.

**Bilder in die Hilfe einsetzen:** Die Hilfe trägt an jeder Stelle, die ein Bild bekommt, eine unsichtbare
Marke `<!-- bild: chat/kontext — Beschreibung -->` (oder noch einen alten Platzhalter „📷 Screenshot folgt“).

```bash
node einsetzen.mjs --pruefen   # je Stelle: keine Szene, noch kein Foto, Foto da
node einsetzen.mjs             # ersetzt jede Stelle mit Foto durch ![Alternativtext](/help-images/….png)
```

Stellen ohne Foto bleiben stehen; ein zweiter Lauf setzt den Rest ein.

**Zeitstempel richten:** Die Uhr der Fotos (`time-machine`) reicht nur in den Python-Prozess. Was der
PostgreSQL-Server selbst stempelt (`now()` als Vorgabe: Chats und Nachrichten der Aufnahme, Bausteine, Gruppen …),
trägt das echte Datum — auf den Fotos stünde „09.12.2026“ neben dem „heute“ im Juni.
`umgebung.sh zeitstempel` rückt alle Zeitpunkte, die auf den echten heutigen Tag fallen, um den Abstand bis
„heute“ der Fotos; Kalenderdaten (der Tag einer Stunde) bleiben, das Audit-Log ist ausgenommen (nur anhängbar).
Der Befehl lässt sich wiederholen — er fasst nur an, was noch das echte Datum trägt.

**Ablauf für eine Bildrunde** (zuerst am 09.12.2026): Datenbank aufbauen und füllen, einbetten, Mitschnitte
aufnehmen (`--probe --aufnehmen`), alle Szenen ansehen, `zeitstempel`, dann ins Repository fotografieren
(`node fotografieren.mjs`), `einsetzen.mjs`, den Prüflauf laufen lassen.

## Eine Szene ergänzen

In `szenen.yaml` einen Eintrag anlegen; die Felder stehen oben in der Datei.

```yaml
- id: hilfe/chat/kontext                  # Hilfe: hilfe/<Stelle>; Produktseite: L1-1, U5-2 …
  konto: schueler8                        # Schlüssel unter `konten`
  adresse: /chat?id={chat:L2}             # Platzhalter: {id:…}, {chat:…}, {oauth:anfrage}
  schritte:
    - klick: button:has-text("Kontext (")
  ausschnitt: fenster                     # fenster | seite | { element: <Selektor>, rand: <px> }
  ziel: frontend/static/help-images/chat/kontext.png
  alt: „Kontext“ unter einer Antwort aufgeklappt, mit Fach und Link je Baustein
  verwendet: Hilfe, Chat
```

- **Schritte:** `klick`, `tippe`, `tastatur` (Tasten einzeln, etwa im Formel-Editor), `druecke`, `waehle`,
  `datei`, `zeige`, `scrolle`, `warte`, `warte_ms`, `warte_chat` (bis die nächste Chat-Antwort da ist).
  Selektoren sind die von Playwright.
- **Platzhalter in der Adresse:** `{id:<name>}` aus `kennungen.json` — eine neue Kennung legt `fuellen` an;
  `{chat:<name>}` die Konversation eines Mitschnitts; `{oauth:anfrage}` eine frische Anfrage eines KI-Programms
  (sie gilt zehn Minuten, deshalb holt das Werkzeug sie selbst).
- **`dunkel: true`** nur, wo das Bild sonst grell aus der dunklen Seite fiele.
- **`hoehe: <Pixel>`** setzt für eine Szene ein höheres Fenster, wenn ein Dialog sonst nur rollend ganz zu
  sehen wäre (etwa „Was sich geändert hat“). Die Breite bleibt die aus `fenster`.
- **Szenen, die etwas auslösen** (etwa „Jetzt abgleichen“), ändern die Foto-Datenbank. Ein zweiter Lauf zeigt
  dann ein anderes Bild; vorher `aufbauen` und `fuellen` wiederholen.
- **Neue Daten** gehören nach `fuellen` und laufen über die Schnittstellen der App — sie sollen nach jedem
  Neuaufbau wieder entstehen. Für einen schnellen Versuch lässt sich dasselbe gegen das laufende Foto-Backend
  schicken, `fuellen` muss es danach trotzdem können: Einmal gegen eine Wegwerf-Datenbank laufen lassen
  (`FOTO_DATABASE_URL=…/ggd_ki_foto_probe`, eigener `FOTO_DATEN`).
- `node fotografieren.mjs --pruefen` findet fehlende Alternativtexte, doppelte Ziele, unbekannte Konten und
  Platzhalter ohne Mitschnitt. **Für eine neue Bildstelle der Hilfe** gehört die Marke in `docs/user` — der
  Wächter verlangt zu jeder Stelle eine Szene und umgekehrt.

## Wächter

`frontend/src/lib/bilder_waechter.test.js` läuft im Prüflauf und in der CI:

1. Jedes Bild in `docs/user` und `site/seiten` existiert und hat einen Alternativtext.
2. Jede Bildstelle der Hilfe hat eine Szene `hilfe/<Stelle>`, jede solche Szene eine Stelle; das Ziel ist
   `frontend/static/help-images/<Stelle>.png`.
3. Liegt das Foto einer Stelle schon vor, ist es eingesetzt — nach einer Bildrunde gibt es also kein
   „Screenshot folgt“ mehr.

Ob jedes Bild der Produktseite auch verwendet wird, prüft er nicht: Dort entstehen die Bilder vor den Texten.
Die Prüfung der Szenenliste selbst (`szenen.mjs`) testet `scripts/bildschirmfotos/test/` im Prüflauf.

## Fallen

- **Native Bedienelemente** zeichnet Chromium ohne Kopf nicht wie ein Browser mit Oberfläche: Die Dateiauswahl
  heißt „Choose Files“, ein geöffnetes `<select>` erscheint gar nicht auf dem Foto. Dort einen anderen
  Ausschnitt wählen.
- **Spät geladene Schriften:** Die KaTeX-Schrift lädt erst, wenn eine Formel gebraucht wird; bis dahin blendet
  der Browser die Ziffern aus, ein Bruch erschien nur als Strich. Das Werkzeug wartet deshalb nach jedem Schritt,
  bis keine Schrift mehr lädt.
- **Die Vorschau** („Als Schüler:in ansehen“) setzt ein Vorschau-Token in die Sitzung. Sie läuft deshalb mit dem
  Konto `lehrerin_vorschau` — derselben Lehrerin in einem eigenen Browserkontext.
- **Daten ändern andere Bilder.** Eine weitere Gruppe erscheint in Seitenleiste, Startseite und Unterricht; ein
  eingerichteter Stundenplan blendet Bedienelemente ein. Nach einer Änderung an `fuellen` alle Szenen mit
  `--probe` ansehen, nicht nur die neue.
- **Hintergrundprozesse:** Backend und Frontend der Foto-Umgebung laufen, bis sie beendet werden — das
  Dev-Backend auf Port 8000 bleibt daneben unberührt.
