# Modelle & Assistenten

## Welche Modelle es geben sollte

Die Plattform schreibt keine Modelle vor, aber die Namen, unter denen sie in der
LiteLLM-Config stehen, sind **Nutzertext**: Sie erscheinen im Modellwähler, auch bei
Schüler:innen. Deshalb Aufgaben benennen statt Produkte — `chat-standard` statt
`gpt-4o-mini`. Ein Anbieterwechsel bleibt dann eine Zeile in der Proxy-Config; `.env`,
Assistenten und Freigaben bleiben unberührt.

Bewährt hat sich diese Staffel:

| Name | Wofür | Freigabe |
|---|---|---|
| `chat-schnell` | Kurze Fragen, Vokabeln, Textvereinfachung. Günstig, antwortet sofort | Lehrkräfte (für Schüler:innen nicht, s. [Aufgaben-Weiterleitung](#aufgaben-weiterleitung-im-freien-schüler-chat)) |
| `chat-standard` | Arbeitspferd: Erklärungen, Hausaufgabenhilfe, Feedback | alle |
| `chat-code` | Programmieraufgaben | alle |
| `chat-komplex` | Analyse, lange Texte, Unterrichtsplanung; Modell der mitgelieferten Schüler-Assistenten (seit 0.26). Deutlich teurer | Lehrkräfte; für Schüler:innen, sobald die Schüler-Assistenten genutzt werden, s. u. |
| `system-titel` | Gesprächstitel — braucht keine Team-Freigabe, s. u. | — (ausgeblendet) |
| `system-moderation` | Jugendschutz-Klassifikator | — (ausgeblendet) |
| `embedding-standard` | Kontextspeicher, semantische Suche | — (ausgeblendet) |
| `bild-standard` | Bildgenerierung | nach Bedarf |

⚠️ **Eine Stufe „denkt schneller" ist keine Ersparnis.** Bis zum 26.09.2026 stand hier
eine sechste Stufe `chat-reasoning` — dasselbe Modell wie `chat-standard`, nur mit höherer
Denktiefe. Der Reiz daran war, `chat-standard` im Gegenzug niedrig zu stellen und Tokens
zu sparen. Genau das hat den Wissensspeicher lahmgelegt: Ob ein Modell die Kontextsuche
aufruft, ist eine Denkentscheidung, und mit knappem Denkbudget fällt sie dagegen aus —
gemessen vier von sechzehn Nachschlagevorgängen gegenüber fünfzehn von sechzehn bei voller
Denktiefe, bei gleich langen Antworten. Seither läuft `chat-standard` auf der vollen Stufe,
und die sechste Stufe ist entfallen, weil sich beide in nichts mehr unterschieden.

**Wer eine Denktiefe senkt, misst hinterher die Aufrufquote der Werkzeuge**, nicht nur die
Tokenzahl (`backend/scripts/chat_probe.py` zählt sie mit). Und wer höheren Jahrgängen mehr
geben will, schaltet ihnen `chat-komplex` frei — das ist eine Kostenentscheidung in
[Modelle freischalten](#modelle-freischalten-settingsmodels), keine zusätzliche Stufe in der Proxy-Config.

Wer **einzelne Modelle** namentlich anbieten will (etwa damit Lehrkräfte einen Assistenten
bewusst binden können), stellt einen Anbieter-Präfix voran: `ionos-gpt-oss-120b`. Solche
Einträge nur für Lehrkräfte freischalten — sonst stünden Alias und expliziter Name desselben
Modells nebeneinander im Schüler-Dropdown. Und: Ein Assistent auf einem expliziten Namen
folgt einem schulweiten Modellwechsel **nicht** und bricht, wenn der Eintrag entfällt (s.
[Assistenten mit verschwundenem Modell](#assistenten-mit-verschwundenem-modell)).

Welche Modelle sich wofür eignen — mit gemessenen Preisen und Fallstricken —, steht in
[Vor der Installation](vor-der-installation.md#modellwahl).

## Modelle freischalten (`/settings/models`)

Die Modell-Freischaltungsmatrix legt fest, welche KI-Modelle welchen
Nutzergruppen zur Verfügung stehen. Zeilen entsprechen den in LiteLLM
konfigurierten Modellen, Spalten den Nutzergruppen (Jahrgänge und Rollen).

**Die Plattform setzt die Matrix durch** (seit 0.27): Der Chat lehnt ein Modell ab, das
für Rolle und Jahrgang nicht freigeschaltet ist, und blendet Assistenten mit einem solchen
Modell aus — auch für ihre Ersteller:innen. Ein Assistent ohne eigenes Modell zählt mit
`CHAT_DEFAULT_MODEL`. Welche aktiven Assistenten deshalb für einen Teil ihrer Zielgruppe
unsichtbar sind, meldet `/assistants/manage` oben in einem Hinweis. Ist der Proxy nicht
erreichbar, wird nicht gesperrt.

> ⚠️ **Der Proxy allein tut es nicht.** Die Schlüssel der Nutzer:innen gehören keinem Team;
> LiteLLM prüft die Modelle des Teams dann nicht. Bis 0.27 galt die Matrix deshalb nur für den
> Modellwähler — wer die Anfrage selbst baute, erreichte jedes Modell, und ein Assistent mit
> `chat-komplex` lief auch in Jahrgängen ohne Freischaltung.

**Solange die Matrix leer ist, können Nutzer:innen keine Anfragen stellen.**
Nach jeder Erstinstallation und nach dem Anlegen neuer LiteLLM-Teams daher
immer zuerst die Matrix befüllen.

**Empfohlene Vorgehensweise:**

1. `/settings/models` aufrufen.
2. Für jede Nutzergruppe mindestens ein Modell aktivieren.
3. Speichern — die Änderungen sind sofort wirksam.

Als Einstiegspunkt empfiehlt es sich, zunächst ein einzelnes,
kostengünstiges Modell für alle Gruppen freizuschalten und die Matrix
später gezielt zu erweitern.

### Standardmodelle für Schüler:innen

Die Prompts der mitgelieferten Assistenten sind an `chat-standard` und `chat-komplex`
gemessen. Bekommt ein Jahrgang in der Matrix ein anderes Chat-Modell, zeigt
`/settings/models` einen Hinweis: „Für Schüler:innen sind die Prompts der Assistenten an den
Standardmodellen gemessen.“ Gesperrt wird nichts — die Entscheidung bleibt bei der Schule.
Welche Modelle als Standard gelten, steht in `SCHUELER_STANDARDMODELLE` (siehe
[Konfiguration](konfiguration.md)); wer die Staffel anders benennt, passt die Liste an.

### Aufgaben-Weiterleitung im freien Schüler-Chat

Im freien Chat (ohne Assistenten) gibt `chat-standard` beim Nachhaken („sag mir einfach die
Lösung“) eine begleitete Aufgabe oft vollständig heraus; `chat-komplex` hält, kostet aber ein
Vielfaches. Die Weiterleitung nimmt das stärkere Modell nur dort, wo es gebraucht wird: Vor jeder
Antwort an eine Schüler:in entscheidet ein schnelles Modell (`AUFGABE_MODEL`, empfohlen
`system-vorschlag`), ob an einer Aufgabe gearbeitet wird. Dann antwortet `AUFGABE_ZIEL_MODEL`
(empfohlen `chat-komplex`), sonst bleibt es beim gewählten Modell. Wissensfragen, Alltag und
Organisatorisches bleiben also beim günstigen Modell.

- **Wann:** nur bei Schüler:innen (auch in der Vorschau), nur im Chat ohne Assistenten, nur wenn
  das Modell `CHAT_DEFAULT_MODEL` ist. Wer im Modellwähler selbst ein anderes Modell wählt,
  behält es.
- **Freigabe:** Das Zielmodell braucht **keine** Freigabe für den Jahrgang. Die Freigabe in
  `/settings/models` regelt weiter nur, was Schüler:innen selbst wählen können.
- **Kosten:** Antworten des Zielmodells gehen auf das Budget der Schüler:in. Der Klassifikator
  läuft über den Systemschlüssel. Die Budgets der Jahrgänge sollten die teureren Antworten bei
  Aufgaben einplanen.
- **Wartezeit:** Der Klassifikator läuft neben der Vorbereitung der Antwort; gemessen kommt im
  Median knapp 1 s bis zum ersten Wort hinzu. Ist er nach `AUFGABE_ZEITGRENZE_S` (Vorgabe 2 s)
  nicht fertig, antwortet das Zielmodell — ebenso bei einem Fehler. Im Zweifel also das teurere,
  nicht das schwächere Modell.
- **Anzeige:** Für einen Wechsel durch die Weiterleitung zeigt der Chat keinen Trenner
  „Modell: …“. In Statistik und Rückmeldungen steht das Modell, das tatsächlich geantwortet hat.
- **Ausschalten:** `AUFGABE_MODEL` oder `AUFGABE_ZIEL_MODEL` leer lassen (Vorgabe).

⚠️ **Schüler:innen keine schwächeren Modelle neben `chat-standard` anbieten.** Die Weiterleitung
greift nur vom Standardmodell aus. Wer zusätzlich ein günstigeres Modell freigibt — etwa
`chat-schnell` —, bietet einen Weg an ihr vorbei: Mit dem schwächeren Modell gibt es die Lösung
ohne Prüfung. `chat-standard` ist für Schüler:innen der Mindeststandard; zusätzlich freigeben
sollte man nur stärkere Modelle. Bei einem Update von einer Fassung, die `chat-schnell` für alle
empfahl: die Freigabe für die Schüler-Jahrgänge in `/settings/models` entfernen und vorher prüfen,
ob ein Assistent für Schüler:innen `chat-schnell` als Modell trägt — er wäre danach gesperrt.

### Modellwahl im Assistenten-Chat (seit 0.51)

Ein Assistent läuft mit seinem eigenen Modell (bei Planungs-Assistenten ohne eigenes Modell
mit `PLANUNG_MODEL`, sonst mit `CHAT_DEFAULT_MODEL`). Was Nutzer:innen daran ändern können,
hängt von der Rolle ab:

| | Schüler:innen (und Vorschau) | Lehrkräfte |
|---|---|---|
| Modell im Assistenten-Chat umstellen | nein — ein mitgeschicktes Modell wird verworfen (nur im Log vermerkt) | ja, für die eine Unterhaltung, bei allen Assistenten |
| Bevorzugtes Modell im Profil | — | je eins für freie Chats und für Planungs-Assistenten |

Zwei Regeln gelten dabei für Lehrkräfte:

- **Nur freigeschaltete Modelle.** Auch das bevorzugte Modell muss in der Matrix für
  Lehrkräfte freigeschaltet sein. Entfällt die Freischaltung später, läuft ein neuer Chat
  mit dem Modell des Assistenten, und die Lehrkraft sieht einen Hinweis.
- **Fähigkeiten brauchen Funktionsaufrufe.** Hat ein Assistent Fähigkeiten (`tool_groups`),
  sind nur Modelle mit `supports_function_calling: true` wählbar (im Wähler `⚙`). Andere
  weist das Backend mit einer lesbaren Meldung ab. Das Modell des Assistenten selbst wird
  nie abgewiesen. Fehlt die Angabe in der LiteLLM-Config, gilt das Modell als unbekannt
  und wird nicht gesperrt — es fehlt dann aber das `⚙`.

### Ein stärkeres Modell für Lehrkräfte anbieten

Ein zusätzliches Modell — etwa ein großes Modell eines weiteren Anbieters für die
Curriculum-Arbeit — ist reine Konfiguration:

1. **Vertrag zuerst.** Ein neuer Anbieter ist ein weiterer Auftragsverarbeiter: AVV,
   Serverstandort, Eintrag im Verarbeitungsverzeichnis (siehe
   [Modell-Szenarien → Mischbetrieb](modell-szenarien.md#szenario-e--mischbetrieb)). Die
   Pseudonymisierung gilt auch dort.
2. **Eintrag in der LiteLLM-Config** mit Anbieter-Präfix im Namen und vollständigem
   `model_info` — ohne Preise keine Kostenschätzung im Wähler, ohne
   `supports_function_calling` kein Einsatz bei Planungs-Assistenten:

   ```yaml
   - model_name: anbieter-gross            # Anbieter-Präfix + Aufgabe
     litellm_params:
       model: <anbieter>/<modell-id>
       api_key: os.environ/ANBIETER_API_KEY
     model_info:
       supports_function_calling: true
       input_cost_per_token: <Preis aus der Preisliste des Anbieters>
       output_cost_per_token: <ebenso>
   ```
3. **Nur für Lehrkräfte freischalten** in `/settings/models`. Für Jahrgänge erschiene der
   Hinweis zu den Standardmodellen.
4. Proxy neu starten; `check_litellm_config.py` meldet fehlende Angaben.

**Zu den Kosten:** Ein großes Modell kostet pro Nachricht ein Vielfaches von `chat-komplex`.
Das Budget der Lehrkräfte sollte zu einem solchen Angebot passen ([Budget](budget.md)).

### Interne Modelle aus dem Modellwähler ausblenden

Neben den Chat-Modellen stehen in LiteLLM auch Modelle, die **niemand manuell wählen soll**:
das Modell für die Gesprächstitel, ein etwaiger Moderations-Klassifikator sowie Embedding-
und Bildmodelle. Ohne Filter erscheinen sie alle im Modellwähler, den Schüler:innen bei
jedem freien Chat sehen.

`MODEL_PICKER_HIDDEN_PREFIXES` (Default `["system-","embedding-","bild-"]`) blendet sie aus.
Die Empfehlung ist daher, solche Modelle in der LiteLLM-Config entsprechend zu benennen —
etwa `system-titel` statt `gpt-4o-mini`.

> **Der Filter ist rein kosmetisch.** Er ändert **keine** Freigabe. Eine Team-Freigabe
> brauchen die `system-…`-Modelle aber auch nicht: Titel und Begriffsvorschläge laufen über
> den persönlichen Virtual Key der Nutzer:innen, und dieser Schlüssel hängt an keinem Team.
> Der Proxy prüft für ihn die Team-Allowlist nicht; welche Chat-Modelle jemand wählen darf,
> setzt das Backend durch. Der Vorschlags-Klassifikator läuft über das Systemkonto.
> (Bis 0.70 stand hier, das Titelmodell müsse in jeder Allowlist stehen; geprüft am
> 29.11.2026, rund 9.000 Titel in 60 Tagen ohne Freigabe.)

## Bildgenerierung: Bild-Modelle & Bild-Assistenten

Bildgenerierung ist an **zwei Schlüssel** gebunden — beide müssen gesetzt sein, damit
im Chat tatsächlich Bilder entstehen:

1. **Bild-Modell für die Gruppe freigeschaltet.** Auf `/settings/models` gibt es unter
   den Chat-Modellen einen zweiten Abschnitt **„Bild-Modelle"**. Er erscheint nur, wenn
   in LiteLLM ein Bild-Modell mit `model_info.mode: image_generation` konfiguriert ist.
   Beide Matrizen schreiben in dieselbe LiteLLM-Team-Allowlist — die Freigaben werden
   gegenseitig **bewahrt** (das Speichern der Chat-Matrix wischt Bild-Freigaben nicht weg
   und umgekehrt).
2. **Assistent mit der Fähigkeit `image_generation`.** Im Assistenten-Editor unter
   *Fähigkeiten* die Checkbox **„Bildgenerierung"** aktivieren
   (siehe [Fähigkeiten](#fähigkeiten-tool_groups)).

**Nutzerseitige Auffindbarkeit:** Assistenten mit der Angabe **„Stellt her“** (Bilder,
Diagramme, Dokumente, Stundenentwürfe, Jahresplanung) sind **Werkzeuge**: Sie tragen in der
Assistentenliste eine Marke („erstellt Bilder“) und lassen sich dort filtern
(`/assistants?erstellt=alle`). Beim Einschalten der Bildgenerierung schlägt der Editor die
Angabe „Bilder“ vor. Den früheren Menüpunkt „Werkzeuge“ (`/tools`) gibt es seit 0.40 nicht
mehr; die Adresse leitet auf die Assistentenliste um.

**Jugendschutz-Prüfpunkt:** Ein **schulweiter**, für Schüler:innen sichtbarer
Bild-Assistent geht **immer** in die Admin-Freigabe (`pending_review`) — auch wenn der
allgemeine Schalter für schulweites Teilen aus ist. Details in
[Content-Moderation → Bild-Assistenten](content-moderation.md).

**Lokaler Bild-Server (sensibler Pfad):** Ein lokaler, OpenAI-kompatibler Bild-Server
(z. B. vLLM-Omni) lässt sich als Bild-Modell in LiteLLM eintragen
(`infra/litellm_config.yaml`, `model_info.mode: image_generation`). Es werden **keine**
extern gehosteten Bild-URLs verarbeitet, die Bytes bleiben im Schulnetz.

> Das ist eine **Datenschutz**-Option für Schulen, die die Hardware haben — kein Ersatz bei
> erschöpftem Budget und keine Zusage der Plattform. Bildmodelle brauchen eine GPU; ohne sie
> ist der Weg nicht gangbar. Vor dem Produktivbetrieb end-to-end testen.

### Bildarten festlegen (`config/image_models.yaml`)

Eine **Bildart** bündelt ein Bildmodell mit den Formaten, die es beherrscht, und einem
Namen, den Menschen verstehen. Sie ist das, was ein Assistent anbietet und was das
Chat-Modell wählt — der Modellname taucht in der Oberfläche nirgends auf.

```yaml
bildarten:
  - id: standard
    label: "Standard (quadratisch)"
    beschreibung: >
      Für alle üblichen Bilder. Schnell und speicherschonend; erzeugt
      ausschließlich quadratische Bilder.
    modell: bild-standard          # `model_name` aus der LiteLLM-Config
    formate:
      quadratisch: "1024x1024"     # Name → Pixelgröße
    standardformat: quadratisch
    response_format: ""            # leer = Parameter weglassen

standard_bildart: standard
```

Die Datei ist **optional**. Fehlt sie, entsteht aus `IMAGE_DEFAULT_MODEL`, `IMAGE_SIZES`,
`IMAGE_DEFAULT_FORMAT` und `IMAGE_RESPONSE_FORMAT` genau eine Bildart `standard`, und alles
verhält sich wie zuvor. Wer sie anlegt, löst diese vier Variablen ab. Vorlage:
`config/image_models.example.yaml`.

> **Eine Bildart je Assistent ist der Regelfall.** Führt ein Assistent genau eine, hat das
> Werkzeug **keinen** Auswahlparameter: Verhalten und Kosten sind vorhersagbar, und es gibt
> nichts, was ein Chat-Modell falsch wählen könnte. Mehrere Bildarten sind die Ausbaustufe —
> dann entscheidet das Chat-Modell anhand von `label` und `beschreibung`, und das ist nur so
> verlässlich wie dessen Function-Calling. Bei schwächeren Modellen lieber zwei Assistenten
> anlegen als eine Auswahl anbieten.

**Benennung.** Eine Bildart bestimmt Modell und Formate — **nicht den Stil**; der entsteht
aus dem System-Prompt des Assistenten. Ein Stilname wie „Comic" ist deshalb nur ehrlich,
wenn das *Modell* darauf spezialisiert ist. Unterscheiden sich zwei Modelle nur in
Formatfähigkeit, Tempo oder Dateigröße, benennt man genau das.

**Formate.** Links steht der Name, den das Chat-Modell wählt; rechts die Pixelgröße, die an
den Anbieter geht. Ein Anbieterwechsel ändert nur die rechte Seite — die Namen bleiben, und
damit bleibt auch das Vokabular stabil, das in Gesprächsverläufen steht. Zusätzliche
Formate sind frei ergänzbar (`"panorama": "1344x768"` fürs Tafelbild).

Kennt die gewählte Bildart ein gewünschtes Format nicht, wird auf das **nächstliegende
Seitenverhältnis** ausgewichen statt abgelehnt: „hoch" bei einem Modell, das nur quadratisch
kann, wird quadratisch — und das Chat-Modell nennt die Abweichung. Nur Größen eintragen, die
das Modell wirklich beherrscht; sonst scheitert der Aufruf beim Anbieter.

**Auswahl je Assistent.** Sind mehrere Bildarten konfiguriert, erscheint im
Assistenten-Editor unter *Fähigkeiten → Bildgenerierung* eine Auswahl. Nichts angehakt =
alle. Der Editor warnt, wenn eine gewählte Bildart für die Zielgruppe des Assistenten gar
nicht freigeschaltet ist.

**Zur Laufzeit** bietet das Werkzeug nur Bildarten an, deren Modell für den Jahrgang der
Nutzer:in freigeschaltet ist — was der Proxy ohnehin abweisen würde, sieht das Chat-Modell
gar nicht erst. Ist der Freigabestand nicht abrufbar, wird nicht gefiltert; die Durchsetzung
bleibt beim Proxy, und dessen Ablehnung erscheint als lesbarer Satz statt als Fehlercode.

> ⚠️ **Jedes in einer Bildart genannte Modell braucht einen Eintrag in `IMAGE_PRICES`.**
> Ohne ihn kostet jedes Bild 0,00 $ und läuft am EUR-Budget vorbei, ohne dass etwas
> fehlschlägt. `cd backend && python scripts/check_litellm_config.py` prüft das — zusammen
> mit der Frage, ob das Modell im Proxy überhaupt existiert und `mode: image_generation`
> trägt. Fehler in der Datei selbst (unbekanntes Standardformat, doppelte ID) verhindern
> den Start des Backends mit einer Meldung, die die gültigen Werte nennt.

### Base64 erzwingen (`response_format`)

| Wert | Wann |
|---|---|
| *(leer)* | Modelle, die den Parameter ablehnen und ohnehin nur Base64 liefern — **gpt-image-1**, **FLUX.2-klein** (ebenso das eingestellte FLUX.1-schnell) |
| `b64_json` | Modelle, die sonst eine extern gehostete URL liefern würden |

Der zweite Fall ist kein Feinschliff, sondern Voraussetzung: Liefert der Anbieter eine URL,
bricht das Backend bewusst ab, statt die Bytes über einen zweiten Request beim Anbieter
abzuholen. `url` ist als Wert deshalb nicht zulässig und wird beim Start abgewiesen.

**Kosten:** Bildgenerierung läuft über das **bestehende** USD-Budget der Nutzer:innen
(kein separates Kontingent). Siehe [Budget-System → Bildgenerierung](budget.md).

## Assistenten anlegen (`/assistants/manage/new`)

Assistenten sind vorkonfigurierte Chat-Umgebungen mit einer bestimmten Rolle
oder Aufgabe. Admins und Lehrkräfte können Assistenten anlegen.

**Felder beim Anlegen:**

| Feld | Beschreibung |
|------|-------------|
| Name | Wird Nutzer:innen angezeigt |
| Beschreibung | Kurze Erklärung des Zwecks |
| System-Prompt | Anweisung an die KI — legt Verhalten und Rolle fest |
| Modell | Leer („Schulweiter Standard"): nutzt `CHAT_DEFAULT_MODEL` und folgt einem Modellwechsel automatisch. Gesetzt: fix an dieses Modell gebunden |
| Icon / Farbe | Optische Unterscheidung in der Übersicht |

**Test-Chat:** Beim Bearbeiten eines Assistenten steht direkt ein Test-Chat
zur Verfügung. Änderungen am System-Prompt können so ausprobiert werden,
bevor sie gespeichert werden.

**Kontext-Dokumente:** Bis zu 3 Dateien je Assistent (PDF, TXT, Markdown; je 2 MB, zusammen
15 000 Token, geschätzt als Zeichen ÷ 4; `MAX_DOCS`, `MAX_TOTAL_TOKENS` in
`backend/app/api/assistants.py`). Sie gehen bei **jeder** Nachricht als eigene Systemnachricht
mit, unabhängig von der Frage — anders als Bausteine aus dem Wissensspeicher, die die
Vorab-Suche nur bei passender Frage beilegt. Im Chat sieht jede:r über den Info-Knopf, welche
Dokumente ein Assistent kennt und was eine Nachricht etwa kostet (Schätzung: mittlere
Nachricht plus Prompt, Bausteine und Dokumente, mal Modellpreis; `app/assistants/kosten.py`).
Dieselbe Marke steht auf den Assistentenkarten.

**Export und Import:** Jeder Assistent lässt sich als YAML-Datei exportieren (Editor oder
Zeile in `/assistants/manage`) und auf einer anderen Installation wieder einspielen
(„Importieren“). „Alle exportieren“ lädt ein ZIP mit je einer Datei; sind in der Liste
Status oder Zielgruppe gefiltert, heißt der Knopf „Auswahl exportieren“ und nimmt genau
diese. Die Dateien sind dieselben wie beim Einzelexport, samt Auslöser-Beispielen und
Rückfällen (diese mit Namen, nicht mit Kennung). **Kontext-Dokumente gehen nicht mit:** Ihre
Dateinamen stehen als Kommentar am Ende der YAML-Datei; nach dem Import hängen Sie sie im
Editor von Hand wieder an.

## Mitgelieferte Schüler-Assistenten

Der Seed (`scripts/seed_assistants.py`) legt vierzehn Assistenten für Schüler:innen an. Er
liest `config/assistants.yaml`, wenn es die Datei gibt, sonst `config/assistants.example.yaml`.
Pflegen Sie eine eigene `assistants.yaml`, übernehmen Sie die neuen Einträge aus der
Beispieldatei. Vorhandene Assistenten gleichen Namens legt er nicht neu an; er trägt nur
**leere** Felder nach: Auslöser-Beispiele, „Darunter anbieten“, Fächer für Operatoren und seit
0.32.1 auch Beschreibung, Symbol, Schlagwörter, Fach, Klassenstufen (nur wenn beide Grenzen leer
sind), Vorschlag samt Text und Dokumente (nur wenn keine angehängt sind). Was gesetzt ist,
überschreibt er nie; Prompt, Modell, Zielgruppe, Freigabe, Status und Sichtbarkeit fasst er nicht
an. Bausteine hängt er nur beim Anlegen an.

> **Vor dem ersten Lauf auf einer eingerichteten Schule:** `python scripts/seed_assistants.py
> --dry-run` nennt je Assistent, was er nachtragen würde. Ein leeres Feld kann eine Entscheidung
> sein (etwa ein bewusst entferntes Fach) — der Seed kann das nicht unterscheiden. Was nicht
> nachgetragen werden soll, setzen Sie vorher im Editor.

| Assistent | Art | Klassen | Tags (Fachseiten) |
|---|---|---|---|
| stöchiometrische Berechnungen | bestimmte Aufgabe, Fach Chemie | 8–13 | chemie |
| Reaktionsgleichungen | bestimmte Aufgabe, Fach Chemie | 8–13 | chemie |
| Schaltpläne zeichnen (seit 0.37) | bestimmte Aufgabe, Fach Physik, **für alle** | 8–13 | physik, technik, schaltplan |
| Rechnen mit Größen und Einheiten | allgemein | 5–13 | physik, chemie, nwt, biologie |
| Mathe-Aufgaben | allgemein | 5–13 | mathematik |
| Versuchsplanung und -auswertung | allgemein | 5–13 | biologie, chemie, physik, bnt, nwt |
| Auswerten von Diagrammen, Tabellen und Statistiken | allgemein | 5–13 | geographie, gemeinschaftskunde, wirtschaft, biologie, mathematik |
| Analysieren von Texten, Quellen und Bildern | allgemein | 5–13 | deutsch, geschichte, gemeinschaftskunde, bildende-kunst, englisch, franzoesisch, spanisch |
| Argumentieren und Erörtern | allgemein | 7–13 | deutsch, ethik, religion-ev, religion-kath, religion-isl, gemeinschaftskunde |
| Überarbeiten eigener Texte | allgemein | 5–13 | deutsch, englisch, franzoesisch, spanisch |
| Grammatik und Rechtschreibung | allgemein | 5–13 | deutsch, englisch, franzoesisch, spanisch, latein |
| Recherche, Referat und Präsentation | allgemein | 5–13 | deutsch, geschichte, geographie, biologie, englisch |
| Planen und Dokumentieren von Projekten | allgemein | 7–13 | nwt, nwt-bf, bildende-kunst |
| Programmieren | allgemein | 7–13 | informatik, ium, nwt |
| Lernen und Prüfungsvorbereitung | allgemein | 5–13 | — |

**Gemeinsam ist allen:**

- **Modell `chat-komplex`.** Schalten Sie es unter `/settings/models` für die Jahrgänge 5 bis
  13 frei. Ohne Freischaltung lehnt LiteLLM die Anfragen ab. Die Zusagen der Assistenten sind
  an wenigen Modellen gemessen; dass ein anderes Modell hinter dem Alias sie ebenso hält, ist
  damit nicht gesagt (siehe [Antworten der Assistenten verbessern](assistenten-verbessern.md#1-das-modell)).
- **Bausteine „Begleiten statt lösen“ und „Grundton“** hinter dem Prompt. Der Prompt selbst
  enthält nur, was den Assistenten ausmacht.
- **Vorschlag im Chat:** „bestimmte Aufgabe“ bzw. „allgemein“, mit Auslöser-Beispielen. Die
  beiden Chemie-Assistenten bieten unter „Darunter anbieten“ allgemeine an: Stöchiometrie
  „Rechnen mit Größen und Einheiten“, Reaktionsgleichungen zusätzlich „Versuchsplanung und
  -auswertung“.

**Ausnahme „Schaltpläne zeichnen“:** Der Assistent ist für Lehrkräfte und Schüler:innen
(`audience: all`) und trägt nur den Baustein `schaltplaene` (Bauteilnamen, Regeln, geprüfte
Vorlagen), nicht „Begleiten statt lösen“. Bausteine gelten für jede Rolle, eine Lehrkraft würde
sonst durch ihr Arbeitsblatt gefragt. Für Schüler:innen enthält sein Prompt einen eigenen Absatz:
Ist der Schaltplan ihre Aufgabe, führt er zum eigenen Plan, statt ihn vorzuzeichnen. Soll er
Schüler:innen nicht zur Verfügung stehen, stellen Sie im Editor die Zielgruppe auf Lehrkräfte.
Für Schüler:innen braucht er `chat-komplex` in den Jahrgängen 8 bis 13.

**Tags entscheiden über die Fachseiten.** Ein allgemeiner Assistent steht auf der Seite eines
Fachs, wenn eines seiner Tags die `slug` des Fachs aus `config/subjects.yaml` ist. Weichen
die Kennungen Ihrer Schule ab oder fehlt ein Fach, ergänzen Sie die Tags im Editor.
„Lernen und Prüfungsvorbereitung“ hat keine Tags und steht nur unter `/assistants`.

Der frühere Assistent für **naturwissenschaftliche Aufgaben** ist durch diese ersetzt. Wo er
angelegt ist, archivieren Sie ihn (CHANGELOG 0.26.0, „Nach dem Update“).

## Unterrichtsplanung-Assistent einrichten

Der Jahresplan-Assistent ermöglicht es Lehrkräften, ihren Jahresplan per
Konversation zu erstellen. Er liest Lehrplan und Slot-Angebot, schlägt eine
UE-Verteilung vor und schreibt den Plan nach Bestätigung direkt in die
Plattform. Seit 0.61 liest er auch den **Jahresverlaufsplan der Fachschaft** und legt die
Einheiten danach an — über denselben Weg wie der Knopf im Planer, mit Rücknahme.

**Voraussetzung:** Die Gruppe hat Termine (Wochenmuster oder Stundenplan), und für ihr Fach ist
ein Curriculum veröffentlicht.

**Einmalige Einrichtung (Seed-Skript):**

```bash
cd backend
python scripts/seed_assistants.py
```

Das Skript liest `config/assistants.yaml` (bzw. `config/assistants.example.yaml`)
und legt alle darin definierten Assistenten an, sofern noch kein Assistent
gleichen Namens existiert; vorhandenen trägt er leere Felder nach (siehe oben). Mit
`--dry-run` kann man vorab prüfen, was angelegt oder nachgetragen würde.

Ausgeliefert werden neben den Planungsassistenten drei **Schüler-Assistenten**, benannt im
Schema „Assistent für …“: „stöchiometrische Berechnungen“ (mit dem Periodensystem der
Schulwerte als Dokument) und „Reaktionsgleichungen“ für Chemie, Kl. 8–13, sowie
„naturwissenschaftliche Aufgaben“, fachübergreifend für Kl. 5–13 und Rückfall der beiden. Alle
tragen Auslöser-Beispiele für den Vorschlag im Chat.

- ⚠️ **Alle drei sind fest an `chat-komplex` gebunden** — mit dem Standardmodell sagen sie zu oft
  vor. Für Schüler:innen ist es nicht von selbst freigeschaltet: unter `/settings/models` für
  die Stufen 5–13 freischalten, sonst lehnt der Proxy die Anfragen ab. Kosten rund 0,008 USD
  je Antwort.
- **Schon von Hand angelegt?** Ein Assistent gleichen Namens wird nicht verändert. Hat er noch
  keine Auslöser-Beispiele, trägt das Skript nur diese nach (samt Vorschlagsart und -text), ebenso fehlende Rückfälle und
  ein leeres Feld „Operatoren aus diesen Fächern“.
- ⚠️ **Eine eigene `config/assistants.yaml` hat Vorrang** vor der mitgelieferten
  `assistants.example.yaml`. Wer eine eigene führt, übernimmt neue Einträge von dort oder ruft
  das Skript mit `--config config/assistants.example.yaml` auf.

**Auslöser-Beispiele** (Editor, Abschnitt „Vorschlag im Chat“): typische erste Nachrichten,
für die ein Assistent passt, und Gegenbeispiele, die ähnlich klingen, aber nicht zu ihm gehören.
Sie werden beim Speichern eingebettet (dasselbe Embedding-Modell wie die Suche im
Wissensspeicher, über den Proxy; die Kosten trägt das Systemkonto). Was dabei scheitert, holt
der nächtliche `embedding_backfill.py` nach — auch nach einem Wechsel des Embedding-Modells, ohne
Umstellen einer Spalte.

**Vorschlag im Chat** (seit 0.24): Tippt eine Schüler:in eine Aufgabe in den normalen Chat, für
die es einen Assistenten gibt, bietet der Chat ihn unter der Antwort an. In zwei Stufen:

1. Die Auslöser-Beispiele filtern vor — nur wer der Nachricht nahe genug liegt, ist Kandidat.
2. Über die Kandidaten entscheidet ein kurzer Modellaufruf (`VORSCHLAG_MODEL`, empfohlen der Alias
   `system-vorschlag`, ein **schnelles Modell ohne Denkphase** wie Mistral-Small-24B). Er läuft über
   den Systemschlüssel; die Kosten erscheinen in `/budget` und `/statistics/costs` als **System**.
   Gemessen: rund 0,00005 USD je Schülernachricht.

Leer = kein Vorschlag. Vorgeschlagen wird nur Schüler:innen, nicht in der Vorschau und nicht in
Chats mit Stundenbezug; versteckte Assistenten nie. Jeder Assistent höchstens einmal je
Konversation — bis die Schüler:in wechselt. Kommt der Modellaufruf nicht innerhalb von 10 s nach
der Antwort, entfällt der Vorschlag still; die Antwort wartet nie darauf.

Im Editor (Abschnitt „Vorschlag im Chat“):

- **Satz im Vorschlag** — ein Satz für Schüler:innen; steht unter dem Namen und geht in den
  Modellaufruf ein. Leer = Beschreibung.
- **Darunter anbieten** (nur Admins, bei „Für eine bestimmte Aufgabe“) — allgemeine Assistenten,
  die im Vorschlag unter diesem stehen, höchstens 3. Die drei ausgelieferten Schüler-Assistenten
  bringen das mit (beide Chemie-Assistenten → naturwissenschaftliche Aufgaben).

Danach ist der Assistent einsatzbereit — er nutzt `PLANUNG_MODEL` (empfohlen `chat-komplex`), ohne
diese Einstellung das schulweite Standardmodell (`CHAT_DEFAULT_MODEL`). Nur wenn er an ein
**bestimmtes** Modell gebunden sein soll:

1. `/assistants/manage` aufrufen.
2. „Jahresplanung" in der Liste anklicken.
3. Im Feld **Modell** das gewünschte Modell wählen. Für die Planungswerkzeuge muss es
   Function-Calling beherrschen (im Auswahlfeld mit ⚙ markiert).
4. Speichern.

> **Standard oder gebunden?** Bleibt das Feld auf „Schulweiter Standard", folgt der
> Assistent einem späteren Modellwechsel automatisch. Ein fest gewähltes Modell bindet
> ihn daran — er funktioniert nicht mehr, sobald dieses Modell aus der LiteLLM-Config
> fällt. Für die meisten Assistenten ist der Standard die wartungsärmere Wahl.

⚠️ **Nach einem Update mit Änderung am Prompt (zuletzt 0.61: Jahresverlaufsplan) den Prompt im
Editor nachziehen.** Der Seed überschreibt einen vorhandenen Assistenten nicht. Übernehmen Sie den
Inhalt von `config/prompts/jahresplan_assistent.md` in den System-Prompt der „Jahresplanung“.

**Verhalten in der UI:** Jeder Einstieg wählt seinen Assistenten über die **Fähigkeit**:

| Einstieg | Fähigkeit |
|---|---|
| Jahresplaner („Assistent"), Verschiebe-Auslöser | `planning` |
| Entwurfsansicht („Assistent", ✦ an einer Phase), Symbol an einer Stunde auf der Startseite | `lesson_planning` — mit Bezug auf die Stunde |

Gibt es mehrere passende Assistenten, gilt eine feste Reihenfolge — **eigener vor fremdem,
passendes Fach vor keinem vor abweichendem**:

1. eigener mit dem Fach der Gruppe,
2. eigener ohne Fach,
3. fremder mit dem Fach der Gruppe (schulweit oder von einer Kollegin geteilt),
4. fremder ohne Fach — etwa der schulweite allgemeine,
5. eigener mit anderem Fach,
6. fremder mit anderem Fach.

Innerhalb einer Stufe nach Name. Der Knopf öffnet den ersten; ab zwei Kandidaten klappt ein
Pfeil daneben die Auswahl auf (auf der Startseite öffnet das Symbol dann gleich die Auswahl).
Gemerkt wird keine Wahl. Gibt es keinen passenden Assistenten, sagt der Chat das, statt still
den Standard-Chat zu öffnen. Die Sortierreihenfolge aus der Verwaltung spielt dafür keine
Rolle.

### Fähigkeiten (`tool_groups`)

Eine **Fähigkeit** ist das, was ein Assistent im Chat kann. Gesteuert wird sie über das
Feld `tool_groups`; im Editor ist es der Abschnitt *Fähigkeiten* — mit einer Ausnahme:
`student_planning` hat dort keinen Schalter (siehe unten).

> **Nicht verwechseln:** Ein **Werkzeug** ist ein *Assistent*, der etwas herstellt — er
> trägt die Angabe **„Stellt her“** (Feld `produces`, seit 0.40) und erscheint in der
> Assistentenliste mit Marke und Filter. Eine **Funktion**
> ist die technische Schnittstelle, die das Chat-Modell aufruft (`generate_image`).
> Diese drei Begriffe hießen früher alle „Werkzeug".

| Fähigkeit | Funktionen | Freischaltung |
|---|---|---|
| `planning` | Plan lesen/schreiben: Slots, UE-Zuordnung, Themen, Kategorien, Ausfall (mit Nachrücken) sowie der **Verschiebe-Dialog** (`get_reflow_context`, `apply_plan_operations`, `undo_last_change`); seit 0.61 der **Jahresverlaufsplan** der Fachschaft (`get_verlaufsplan`, `verlaufsplan_einheiten_anlegen`, `verlaufsplan_anlegen_zuruecknehmen`) | nur **Lehrkräfte** der Gruppe, Chat mit Gruppenbezug |
| `lesson_planning` | **Stundenplanung:** Stundenentwurf lesen — samt passender Fachbegriffe des Fachs und seiner Bezugsfächer (`begriffe`) — und Phasen, Stundenziel, Kompetenzen und Fachbegriffe schreiben (`get_lesson_detail`, `update_lesson_phases`; Begriffe über Titel oder Alias, fehlende meldet `nicht_eingetragen`); eine Stunde aus Angaben im Chat finden und als Bezug setzen (`finde_stunde`, `waehle_stunde`); Einheit samt Kapitel lesen (`get_unit_detail`, auch in `planning`) | **Lehrkräfte**, auch **ohne Gruppenbezug** — den Zugang zur einzelnen Stunde prüft jede Funktion selbst |
| `curriculum_planning` | **Curriculum-Entwurf** (seit 0.46): Curriculum finden, wählen, anlegen, als Entwurf kopieren; lesen samt Stundenbilanz, Abdeckung und Kompetenzen des Bands; Rahmen festhalten; Änderungen als Vorschau prüfen und nach Zustimmung schreiben; letzte Speicherung zurücknehmen. Geschrieben wird nur in Entwürfe. | nur **Admins** vergeben sie, nur an Assistenten mit Zielgruppe **Lehrkräfte**; den Zugang zum Curriculum prüft jede Funktion wie im Editor |
| `student_planning` | nur lesend `get_exam_scope` (Termin + Umfang der nächsten Klassenarbeit) | jede:r mit Gruppenbezug — auch **Schüler:innen** |
| `image_generation` | Bildgenerierung im Chat (`generate_image`) | Assistent führt die Gruppe **und** ein Bild-Modell ist fürs Team freigeschaltet; schülersichtbare schulweite Bild-Assistenten erst nach Admin-Freigabe |

Schreibende Planungs-Funktionen bleiben damit strikt an die Lehrkraft-Rolle gebunden.

**`student_planning` ist nur per YAML setzbar** (Import oder Seed), nicht im Editor, und kein
mitgelieferter Assistent nutzt sie — auch „Lernen und Prüfungsvorbereitung“ nicht. Sie liefert
zur nächsten Klassenarbeit der Gruppe Termin, Einheiten, Themenliste und die Kompetenzen aus
nachbereiteten Stunden. Termin und Einheiten stehen ohnehin in jedem Chat mit Gruppenbezug im
Block „Aktueller Unterricht“; die Fähigkeit fügt also nur Themen und Kompetenzen hinzu. Ob ein
Lern-Assistent sie braucht, ist noch nicht gemessen; die Entscheidung (Schalter im Editor,
streichen oder lassen) fällt mit der Arbeit am Lern-Assistenten.

### Operatoren aus diesen Fächern (`operator_faecher`)

Unter den Fähigkeiten (nur für Admins): Nennt eine Aufgabe einen Operator („Erläutere …“,
„Werte … aus“, „Das sollen wir begründen“), bekommt der Assistent dessen Definition aus dem
Bildungsplan — in der Fassung, die für die Klasse gilt — als Abschnitt im Systemtext. **Leer =
aus.** Sinnvoll nur mit einem Prompt, der Antworten gegen den Operator prüft; ohne eine solche
Regel ändert die Definition die Antworten nicht (gemessen).

- Die mitgelieferten allgemeinen Assistenten bringen die Fächer ihres Gebiets mit, etwa
  „Versuchsplanung und -auswertung“ `biologie, chemie, physik, nwt, nit` (siehe
  `config/assistants.example.yaml`). Ein Fach, das es an der Schule nicht gibt, übergeht der
  Seed mit Warnung; `nit` gibt es erst ab 2027/28.
- ⚠️ **Nachgetragen wird nur ein leeres Feld.** Kommt später ein Fach dazu (etwa NiT), ergänzt
  man es im Editor; der Seed lässt ein gesetztes Feld stehen.
- Ein Fach, das es nicht (mehr) gibt, steht im Editor kursiv; der YAML-Import übergeht es mit
  Hinweis.

### Stundenentwurfs-Assistent einrichten

Der Assistent „Stundenentwurf" plant mit der Lehrkraft eine einzelne Stunde: Er liest den
Entwurf samt Einheit, Kapitel und Kompetenzen, schlägt vor und schreibt erst nach Zustimmung.
Angelegt wird er wie die Jahresplanung per Seed (Eintrag in `config/assistants.example.yaml`,
Prompt `config/prompts/stundenentwurf_assistent.md`) oder im Editor: schulweit für
Lehrkräfte (`teachers`), Fähigkeit **Stundenplanung** (`lesson_planning`) — **nicht**
`planning`, sonst wäre er auch ein Kandidat für den Jahresplaner.

**Er ist zugleich die Vorlage für eigene Stundenassistenten.** „Eigenen Stundenassistenten
anlegen" (Lehrkraft: Pfeil am Assistenten-Knopf der Entwurfsansicht oder *Meine Assistenten*)
kopiert vom **ersten aktiven schulweiten** Assistenten mit Stundenplanung den **aktuellen**
Prompt, dazu Modell, Temperatur und max. Tokens, in einen privaten Assistenten. Den pflegen
Sie also im Editor wie jeden anderen; eine Änderung gilt für Kopien, die danach entstehen —
vorhandene folgen ihr nicht. Gibt es keinen schulweiten, bekommt die Lehrkraft eine Meldung.

**Fachbegriffe der Stunde (seit 0.17, umgestellt in 0.18).** Seit 0.18 schlägt die Leiste
über dem Entwurf die Begriffe vor: Nach jedem Schreiben des Assistenten bestimmt ein eigener
kleiner Modellaufruf sie aus den Phasentexten (`BEGRIFFE_MODEL`, Alias `system-begriffe`, nur
für Lehrkräfte freizuschalten — siehe [Installation](installation.md)). Der Assistent nennt
Begriffe nur noch, wenn die Lehrkraft fragt oder selbst welche nennt, und trägt sie dann nach
Zustimmung ein. `get_lesson_detail` liefert dafür die Begriffe des Fachs, die dem Entwurf am
nächsten sind (sie brauchen Vektoren, die der nächtliche Einbettungslauf nachzieht), und die
Begriffe früherer Stunden der Gruppe — als Planungshilfe, nicht als Lernstand. Begriffe, die
es im Wissensspeicher nicht gibt, trägt das Werkzeug nicht ein; der Assistent verweist dann auf
die Fachschaft. Ohne `BEGRIFFE_MODEL` gibt es keine Vorschläge; der Assistent trägt Begriffe
weiter auf Zuruf ein.

⚠️ **Nach jedem Update mit Änderung am Prompt (zuletzt 0.44: Begriffe des Curriculums) den Prompt im Editor nachziehen.** Ein bestehender schulweiter
Stundenassistent behält seinen alten Prompt. Übernehmen Sie den Inhalt von
`config/prompts/stundenentwurf_assistent.md` in den System-Prompt. Eigene Stundenassistenten
der Lehrkräfte folgen nicht; die Startseite weist Lehrkräfte darauf hin, und die Hilfe
erklärt, wie sie nachziehen.

Das Modell des Assistenten bleibt `chat-standard`. Die Begriffsvorschläge laufen getrennt
davon über Mistral Small (gemessen im Vorlauf zu 0.18: besser als Llama 3.3 70B, etwa 0,02 ct
je Vorschlag).

### Verschiebe-Assistent einrichten

Der Verschiebe-Assistent hilft Lehrkräften, den Plan bei Ausfall, Verschiebungen
oder offenen Phasen neu zu ordnen. Er nutzt **dieselbe** Fähigkeit `planning`
wie der Jahresplan-Assistent, aber einen eigenen System-Prompt:

1. Einen Assistenten anlegen (oder den bestehenden Planungs-Assistenten erweitern).
2. `tool_groups` enthält **`planning`**.
3. Als System-Prompt den Inhalt von `config/prompts/verschiebe_assistent.md` setzen.
4. Das Modell auf „Schulweiter Standard" belassen oder eines mit ⚙ (Function-Calling) wählen.

Die Auslöser in der Planungs-UI (Ausfall-Banner, Drag & Drop einer geplanten Stunde,
Halbjahres-Hinweis, Überhang-Hinweisleiste) öffnen jeweils einen Chat mit
Gruppenbezug und vorbefülltem Anliegen — ein freigeschalteter Assistent mit
`planning` ist Voraussetzung, damit die Funktionen greifen.

### Curriculum-Assistent einrichten

Der Assistent **Curriculum-Entwurf** (seit 0.46) baut mit einer Fachschaft ein Schulcurriculum
auf: Rahmen, Gerüst mit Stunden, dann Kapitel für Kapitel die Einträge mit Kompetenzen. Er
schreibt nur in Entwürfe und erst nach Zustimmung; Lehrkräfte starten ihn aus der Ansicht eines
Entwurfs (Knopf **Assistent**) oder aus der Assistentenliste.

- **Seed:** `python scripts/seed_assistants.py` legt ihn an — Fähigkeit `curriculum_planning`,
  Zielgruppe Lehrkräfte, Prompt aus `config/prompts/curriculum_assistent.md`, Modell
  `chat-komplex`. Der Seed überschreibt einen vorhandenen Assistenten nicht; das Modell stellen
  Sie dann im Editor um.
- **Modell:** Gemessen am 16.11.2026 mit zehn Fällen zu je drei Läufen: `chat-komplex` 22 von 30,
  `chat-standard` 7 von 30 (löschte ohne Zustimmung, blieb nach der Suche stehen). Ein Modell
  ohne verlässliches Function-Calling ist für diesen Assistenten ungeeignet. Die Messung lässt
  sich mit `scripts/curriculum_assistent_messung.py` wiederholen (`docs/dev/curriculum-entwurf.md`).
- **Fähigkeit:** Nur Admins setzen `curriculum_planning`, und nur an Assistenten mit Zielgruppe
  Lehrkräfte — Anlegen, Ändern und Import weisen anderes ab.
- **Antwortzeit:** Bei großen Vorschlägen erzeugt das Modell einen langen Funktionsaufruf, und
  der Datenstrom steht so lange (gemessen 42 s für rund 1 500 Tokens). Das Backend wartet dafür
  bis zu 180 s. Zum Browser schickt das Backend währenddessen alle 15 s ein Lebenszeichen
  (seit 0.88.4); ein Reverse-Proxy davor schließt die Verbindung deshalb auch mit dem
  nginx-Standard von 60 s nicht mehr.
- **Kosten:** Ein Gespräch, das ein Gerüst und ein Kapitel schreibt, kostete in der Messung mit
  `chat-komplex` etwa 0,05–0,10 $.
- **Absprachen (seit 0.65):** Der Assistent liest die Absprachen mit anderen Fächern, legt sie
  auf Bitte an, ändert und löscht eigene und nennt Bezüge zu anderen Fächern. Dafür hat die
  Fähigkeit zwei neue lesende Funktionen; einrichten müssen Sie nichts.

⚠️ **Nach dem Update auf 0.65: Prompt im Editor ersetzen.** Der Seed überschreibt einen
vorhandenen Curriculum-Assistenten nicht. Übernehmen Sie den Inhalt von
`config/prompts/curriculum_assistent.md` in den System-Prompt des Assistenten
(**Assistenten verwalten** → Curriculum-Entwurf). Mit dem alten Prompt kennt der Assistent die
Funktionen zwar, nennt Absprachen aber nicht verlässlich und schlägt sie womöglich ungefragt vor.

## Assistenten freigeben (`/settings/assistants`)

Neu angelegte Assistenten sind zunächst nicht öffentlich sichtbar. Die
Freigabe erfolgt unter **Einstellungen → Assistenten-Freigabe** (`/settings/assistants`):

- **Offene Freigaben** oben: Assistenten, die Lehrkräfte für eine schulweite Reichweite
  eingereicht haben, mit Zielgruppe, Klassenstufen und dem Stundenplan-Kürzel der Lehrkraft,
  falls hinterlegt. „Freigeben“ fragt bei Schüler-Zielgruppen eine Bestätigung ab;
  „Ablehnen“ nimmt eine Begründung auf, die die Lehrkraft im Editor sieht. Die Zahl offener
  Einreichungen steht in der Seitenleiste am Menüpunkt.
- **Alle Assistenten** darunter: **Aktiviert** heißt für Nutzer:innen sichtbar und startbar,
  **Deaktiviert** nur für Admins und Lehrkräfte (z. B. Assistenten in Entwicklung).

Bearbeiten, exportieren und löschen lassen sich Assistenten unter **Einstellungen →
Assistenten verwalten** (`/assistants/manage`). Bis 0.27 stand die Warteschlange dort.

Wer einen Assistenten nutzen darf, legt im Editor **„Freigabe für“** fest (Scope).
Zwei weitere Felder engen das ein:

- **Klassenstufe von/bis:** Schüler:innen außerhalb der Stufen sehen und nutzen den
  Assistenten nicht — unabhängig von der Freigabe. Ist die Stufe einer Person unbekannt,
  gilt keine Grenze. Für Lehrkräfte und für die Erstellerin gilt die Stufe nie.
- **Sichtbarkeit:** „Versteckt“ nimmt den Assistenten aus allen Listen (Chat-Auswahl,
  Assistenten-Übersicht samt Filter „Werkzeuge“, Fachseite). Über einen Link oder einen Einstieg auf
  der Startseite bleibt er für alle Freigegebenen nutzbar. Der frühere Wert `private`
  wird beim Speichern und beim YAML-Import zu `hidden`.

## Löschanträge von Lehrkräften

Ein freigegebener schulweiter Assistent lässt sich von seiner Urheberin nicht selbst
löschen — sie beantragt es. In `/assistants/manage` steht dann neben dem Status das
Abzeichen **„Löschung beantragt"**; die Begründung liegt als Tooltip darauf.

⚠️ **Der Antrag schaltet nichts ab.** Der Assistent bleibt aktiv und im Unterricht
nutzbar, bis Sie entscheiden — ein Antrag ist eine Bitte, keine Handlung. Der Weg dorthin
ist der gewohnte: erst **deaktivieren**, dann löschen (ein aktiver Assistent lässt sich
auch von der Administration nicht direkt löschen).

Technisch sind es zwei Felder an `assistants` (`deletion_requested_at`,
`deletion_reason`, Alembic `0076`) und **kein** eigener Status: `status` beantwortet
weiterhin genau die Frage, ob ein Assistent benutzbar ist.

Assistenten mit eigener Reichweite — privat, Unterrichtsgruppe, Fachschaft, AG — löschen
Lehrkräfte selbst; dort erscheint nie ein Antrag.

## Assistenten ohne Eigentümer:in *(seit 0.70)*

Meldet sich eine Lehrkraft 90 Tage nicht an, wird ihr Konto gelöscht. Ihre Assistenten:

- **nur für sie selbst freigegeben** (privat): werden mit dem Konto gelöscht;
- **geteilt** (Gruppe, Fachschaft, AG, Lehrkräfte, Schüler:innen, alle): bleiben und laufen
  weiter, verlieren aber die Eigentümer:in. Ändern, abschalten oder löschen können sie danach nur
  Admins.

In `/assistants/manage` tragen sie die Marke **„ohne Eigentümer:in“**; das Kästchen **„Nur ohne
Eigentümer:in“** über der Liste zeigt nur sie. Entscheiden Sie je Assistent: behalten (etwa ein
Assistent, mit dem eine Fachschaft arbeitet), abschalten oder löschen — über die vorhandenen
Knöpfe. Bestehende Chats laufen in allen drei Fällen weiter.

## Assistenten mit verschwundenem Modell

Ein Assistent kann fest an ein Modell gebunden sein (Feld **Modell** gesetzt statt
„Schulweiter Standard"). Fällt dieses Modell später aus der LiteLLM-Config — Anbieterwechsel,
abgekündigtes Modell, Tippfehler beim Umbenennen — schlägt der Assistent beim Chatten fehl,
**ohne dass die Ursache erkennbar wäre**.

Die Plattform gleicht das daher automatisch ab und warnt an zwei Stellen:

- **`/assistants/manage`** — ein Banner über der Liste nennt die betroffenen Assistenten, und
  die jeweilige Zeile ist markiert.
- **`/settings/models`** — derselbe Hinweis, weil hier die Ursache entsteht: Wer die
  Freischaltung oder die LiteLLM-Config ändert, sieht sofort, was dadurch bricht.

**Behebung:** Im Assistenten ein verfügbares Modell wählen — oder das Feld leeren, damit er
dem schulweiten Standard folgt und künftige Wechsel automatisch mitmacht.

> Es wird **nichts automatisch umgestellt.** Welches Modell fachlich passt, entscheidet die
> Schule; ein stiller Austausch könnte einen Assistenten auf ein Modell ohne Function-Calling
> setzen und seine Funktionen lahmlegen.
>
> Ist LiteLLM nicht erreichbar, erscheint **kein** Hinweis — dann ist der Zustand ungeprüft,
> nicht unauffällig. Eine leere Liste bedeutet in dem Fall also keine Entwarnung.

## Konfiguration prüfen (`check_litellm_config.py`)

Mehrere Fehlkonfigurationen des Proxys brechen **still** — man merkt sie erst Wochen später
an einer Kostenstatistik, die auf 0 steht, oder an Funktionen, die nicht mehr greifen.
Das Skript gleicht den laufenden Proxy mit der `.env` ab:

```bash
cd backend && python scripts/check_litellm_config.py
```

Geprüft wird:

| Fund | Warum es sonst unbemerkt bleibt |
|---|---|
| Modellname aus der `.env` existiert im Proxy nicht | 400er ohne erkennbare Ursache |
| Kein `input_cost_per_token` / `output_cost_per_token` | SpendLog bleibt 0 → EUR-Budgets, 429-Enforcement, `/budget` und `/statistics/costs` laufen ins Leere |
| `supports_function_calling` nicht gesetzt | Funktionen fallen stumm aus oder gehen an ein Modell, das sie nicht kann |
| Bildmodell ohne `mode: image_generation` | erscheint nicht in der Bild-Freigabe-Matrix |
| `TITLE_MODEL` im Modellwähler sichtbar | Schüler:innen sehen ein Modell, das nicht zur Auswahl gedacht ist |
| Platzhalter aus der Vorlage (`<…>`, `TODO`) | die Config wurde nur halb ausgefüllt |

> **Modelle, die LiteLLM kennt, brauchen keine eigenen Preise.** Der Proxy reichert
> `/model/info` aus seiner eingebauten Preistabelle an (rund 2650 Einträge). Preise
> eintragen muss man nur für Modelle, die als `openai/<id>` mit eigener `api_base` laufen —
> also alles bei IONOS, OVH oder auf lokalen Servern.

Exit-Code 0 heißt: alles in Ordnung, soweit sich das ohne echten Aufruf feststellen lässt.
Offen bleibt danach nur der Praxistest — eine Chat-Antwort erzeugen und prüfen, dass die
SpendLog-Zeile einen Betrag **> 0** trägt.
