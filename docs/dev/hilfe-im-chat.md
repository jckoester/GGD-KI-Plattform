# Hilfe als Kontext für den Chat (seit 0.69)

Der Chat beantwortet Fragen zur Bedienung der Plattform aus den Hilfeseiten (`docs/user`) und
verweist auf die Stelle der Hilfe. Die Hilfe ist Teil des Release: Mit jedem Update kennt der
Chat ihren neuen Stand, ohne dass jemand etwas einspielt. Schüler:innen bekommen keine
Abschnitte, die nur Lehrkräfte betreffen.

Plan und Messungen: `Plaene/Hilfe-als-Kontext-BI-Plan.md`, `Plaene/Messungen-Hilfe/`
(Päckchen BI).

## Überblick

```
docs/user/*.md + hilfe.yaml
   │  app/context/hilfe.py           Zerlegung: ein Abschnitt je ##, Anker, Rolle, Hash
   ▼
app/context/hilfe_abgleich.py        beim Start im Hintergrund → Knoten `hilfe_abschnitt`
   │
   ▼
search.vorab()                       eigener Zweig: nah an der Hilfe, weit weg vom Fach
   │
   ├─ service._hilfe_block           Abschnitt „Aus der Hilfe der Plattform“ im Prompt
   ├─ Kontext.bausteine              Kontextzeile unter der Antwort → /help/…#…
   └─ Kontext.nach_hilfe             kein Assistenten-Vorschlag (F11)
```

Dazu kommt `HILFE_REGEL` in `app/pedagogy/compose.py`: ein fester Satz in jedem Systemtext,
der Bedienungsfragen an die Hilfe bindet.

## Zerlegung (`app/context/hilfe.py`)

- **Seitenliste:** `docs/user/hilfe.yaml`. Frontend (`help-nav.js`, über `?raw` und js-yaml)
  und Backend lesen dieselbe Datei. Felder: `label`, `slug`, `file`, `fuer` (`teacher` |
  `admin`, fehlt = alle), `geschuetzt`, `gruppe` (seit 0.82, Pflicht: Zwischenüberschrift im
  Verzeichnis; Einträge einer Gruppe stehen zusammen, `inGruppen` in `help-nav.js`).
- **„?“ an Ort und Stelle** (seit 0.82): `lib/components/HilfeLink.svelte`, `ziel="seite#anker"`
  immer als fester Text; öffnet in neuem Tab. Wächter `hilfe_link_ziele.test.js` liest alle
  Verwendungen aus dem Quelltext und prüft Seite und Anker (`##`/`###`).
- **Suche im Verzeichnis** (seit 0.82): `lib/hilfe_suche.js`, ganz im Browser über die Seiten der
  Rolle, je Abschnitt `##` bis `####`. Alle Wörter müssen vorkommen, Überschrift zählt mehr als Text,
  Umlaute und ß gefaltet. Höchstens 20 Treffer.
- **Suche nach Sinn** (seit 0.82): `GET /context/hilfe-suche?q=` → `search.hilfe_nach_sinn`, nur
  Vektor über `hilfe_abschnitt`, Rolle wie im Chat, höchstens `HILFESUCHE_MAX` (5) bis
  `HILFESUCHE_SCHWELLE` (0,55). Einbettung auf dem Systemkonto, Zweck `hilfesuche`. Das Frontend
  fragt mit Enter oder von selbst bei weniger als 3 Texttreffern (700 ms Pause); ohne Proxy 503,
  dann bleibt die Textsuche.
- **Sprungmarken im Verzeichnis** (seit 0.82): `lib/help-abschnitte.js` liest die `##` einer Seite
  (`abschnitteAus`, ohne Codeblöcke) und bildet die Anker mit `ueberschriftId`. Wächter:
  `help_abschnitte.test.js` vergleicht sie für jede Seite mit den Überschriften, die `marked` erkennt.
- **Ein Abschnitt je `##`**, samt Unterabschnitten. Der Text vor der ersten `##` ist ein eigener
  Abschnitt ohne Anker. Über `MAX_ZEICHEN` (4.000) wird an der nächsten Ebene geteilt (`###`,
  darunter `####`). Eine Seite mit `abschnitt_ebene: 3` in `hilfe.yaml` teilt jede `##` an den
  `###`, auch kurz: Im Profil sind die `##` Gruppen und die `###` die Einstellungen; als ein
  Abschnitt verlöre eine Einstellung „(nur Lehrkräfte)“ ihre Rolle. Ein Vorspann, der nur aus der
  Marke `*(nur für Lehrkräfte)*` besteht, wird kein eigener Abschnitt.
- **Nicht übernommen:** Seiten mit `geschuetzt` oder `fuer: admin` (`guardrails`) und das
  Inhaltsverzeichnis der Übersicht.
- **Anker:** `ueberschrift_id()` bildet `ueberschriftId()` aus `frontend/src/lib/markdown.js`
  nach. Die Eingabe ist der **rohe** Überschriftentext, wie `marked` ihn liefert. Gemeinsame
  Fälle stehen in `frontend/src/lib/ueberschrift_faelle.json` und laufen in beiden Sprachen.
- **Rolle:** die der Seite. Auf Seiten für alle macht eine Überschrift mit „(nur Lehrkräfte)“,
  „(Lehrkräfte)“, „Für Lehrkräfte: …“ oder „Als Lehrkraft …“ den Abschnitt zu einem für
  Lehrkräfte, ebenso eine **erste Zeile** `*(nur für Lehrkräfte)*` direkt unter der
  Überschrift. Die zweite Form ist für verlinkte Abschnitte da, denn eine Marke in der
  Überschrift änderte den Anker (`profil#ki-programme-verbinden`).
- **Verweise:** Die Seiten verlinken einander mit Dateinamen (`werkstatt.md`).
  `verweise_auf_hilfe()` schreibt sie beim Zerlegen auf `/help/…` um. Sonst übernähme das
  Modell Links, die im Chat ins Leere führen.
- **Codeblöcke:** `##` in Codeblöcken ist keine Überschrift.

## Typ `hilfe_abschnitt`

Steht in `taxonomy.yaml` mit Begründung:

| Eigenschaft | Wert |
|---|---|
| Kategorie | `document`, Klasse K1 (das Release ersetzt) |
| Lesen und Schreiben | `global`/`global`; die Rolle steht in `metadata.rolle` |
| Status in der Oberfläche | `ruhend` |
| Embedding | `embedding_input: [title, content]`, Titel „Seite › Abschnitt“ |
| Bibliothek | nicht dort: steht in `planung_content_types` |
| Ablauf | `VALID_UNTIL` None |
| Bausteine und Material | `NICHT_UEBERNEHMBAR`, `KEIN_MATERIAL` |

Die allgemeinen Schreibwege weisen den Typ mit 422 ab: `pruefe_eigener_weg` über
`FREMDE_EIGENE_WEGE` in `verlaufsplan.py`.

Metadata je Knoten: `schluessel` (Seite und Anker, eindeutig, Grundlage des Abgleichs),
`seite`, `anker`, `pfad`, `rolle`, `hash`.

## Abgleich (`app/context/hilfe_abgleich.py`)

- **Wann:** `lifespan` startet `beim_start()` über `im_hintergrund`. Der Start wartet nicht
  darauf.
- **Was:** Neue Abschnitte werden angelegt. Geänderte werden überschrieben, ihr Vektor gelöscht;
  zuvor archivierte kommen dabei zurück. Verschwundene werden archiviert, gleiche nicht
  angefasst. Danach bekommen alle Abschnitte ohne Vektor einen (`backfill_embeddings`).
- **Sicherungen:**
  - Fehlt `docs/user/hilfe.yaml`, bricht der Lauf ab, **ohne zu archivieren**.
  - Eine Advisory-Sperre (`pg_try_advisory_xact_lock`) lässt bei mehreren Prozessen nur einen
    schreiben.
- **Schalter:** `HILFE_ABGLEICH=false`. In Unit- und Integrationstests ist er abgeschaltet;
  `test_hilfe_abgleich.py` ruft den Abgleich ausdrücklich.
- **Log:** `Hilfe-Abgleich: n neu, n geändert, n archiviert, n unverändert, n eingebettet`.
- **Kosten:** Nur geänderte Abschnitte werden neu eingebettet. Der erste Lauf (rund 230
  Abschnitte) kostet Bruchteile eines Cents.

## Backend-Abbild

Seit 0.69 baut Compose Backend und Cron aus der **Repo-Wurzel**
(`context: .`, `dockerfile: backend/Dockerfile`):

- Das Dockerfile kopiert `backend/` nach `/app` und `docs/user/` nach `/app/docs/user`. Dort
  sucht `app.core.paths.aufloesen("docs/user")` im Container.
- Was hineindarf, steht als Positivliste in `backend/Dockerfile.dockerignore`. BuildKit liest
  sie statt der `.dockerignore` der Wurzel. `backend/.dockerignore` gibt es nicht mehr.
- Die `docker-compose.yml` darf nicht ins Abbild, denn sie ist das Merkmal des
  Entwicklungsbaums (`app/core/paths.py`). `test_hilfe.py` hält das statisch fest.

## Suche

**Vorab-Zweig (`search._hilfe_vorab`, F6′ a):**
- Ein Abschnitt ist sicher, wenn er höchstens `VORAB_HILFE_SCHWELLE` (0,36) entfernt liegt
  **und** der nächste Kandidat der Vorab-Typen mindestens `VORAB_HILFE_ABSTAND` (0,18) weiter
  weg ist. Höchstens `VORAB_HILFE_MAX` (2) Abschnitte; kein Weg über Namen, kein Angebot.
- Die Hilfe läuft **nicht** über `VORAB_TYPEN` (kein `collection.schueler`). Sonst verschöbe
  sie die gemessenen Prompts.

**Rolle (`search._hilfe_nach_rolle` in `_grundabfrage`):**
- Ohne `teacher` oder `admin` fallen Abschnitte mit `rolle` ≠ `alle` heraus. Das gilt für
  Vorab-Suche, `suche()` und damit für `search_context_nodes`.
- In der Vorschau gilt die simulierte Rolle.
- `IS DISTINCT FROM` statt `!=`, weil `content_type` NULL sein darf.

**Bedienungsfrage (F11, `sieht_nach_hilfe`):**
- Liegt der nächste Abschnitt **jeder Rolle** höchstens `HILFE_FRAGE_SCHWELLE` (0,42) entfernt,
  bei einem Fachabstand ≥ `HILFE_FRAGE_ABSTAND` (0,12), setzt der Chat `Kontext.nach_hilfe`.
- Der Router startet dann keinen Assistenten-Vorschlag. Der Messkanal zeigt
  `unterdrueckt: hilfe`.
- Die Grenze ist breiter als die für den Prompt, denn ein Fehlgriff kostet hier nur einen
  Vorschlagskasten.

**Bibliothek:** Die Abschnitte stehen in `planung_content_types`. Die Suchseite
(`exclude_planning`) und „Alle Bausteine“ blenden sie deshalb aus.

## Antwort

- **Prompt:** `service._hilfe_block` steht hinter der Grundschicht. Er enthält die Überschrift
  „Aus der Hilfe der Plattform“, `HILFE_SATZ` (Herkunft, Link mit genau dem Pfad und ohne
  Adresse davor, nichts erfinden) und je Abschnitt Titel, `Pfad:` und Text.
- **Fester Satz `HILFE_REGEL`** (F10 b), für alle Rollen nach den Präambeln: Bedienungsfragen
  nur aus der Hilfe beantworten, sonst nachschlagen; ohne Fund auf `/help` verweisen, statt
  etwas zu erfinden oder eine Funktion abzustreiten.
- **Kontextzeile:**
  - Die Abschnitte hängen als `vorab` an der Nachricht.
  - `KontextBaustein.pfad` trägt das Linkziel, nur bei `hilfe_abschnitt`.
  - `kontext_anzeige.js` verlinkt dann `/help/…` statt `/knowledge/…`.
- **Link im Chat:** `/help/…` öffnet in einem neuen Tab (Regel in `markdown.js`). Seit 0.82 tragen
  Hilfe-Links aus Antworten und Quellen `?von=chat` (`lib/hilfe_link.js`, `renderMarkdown(…, { ausChat })`);
  die Hilfe zeigt dann „Dein Chat ist im anderen Tab noch offen“.

## Messen

- **`backend/scripts/hilfe_abstaende.py --aus <dir> --datei laufN.json`** (nur Embeddings):
  - Abstände von 40 Plattformfragen, allen Nachrichten aus `scripts/szenarien` und
    Beiläufigem zu den Abschnitten.
  - Dazu eine Tabelle der Schwellen.
  - **Nachmessen, wenn die Hilfe stark wächst oder neue Szenarien dazukommen.**
- **`backend/scripts/hilfe_antwort_messung.py --aus <dir> --lauf <name>`** (Chat-Modell, rund
  0,03 USD):
  - Je 4–8 Fragen in Gruppen: Zweig greift, greift nicht, Fachfragen, Schülerfragen nach
    Lehrkräfte-Funktionen, Szenario-Nachrichten.
  - Geprüft werden die Links: gültig und passend zur Rolle.
  - Den Inhalt beurteilt der Mensch.
- **Prüfsatz:** Fall „Kann meine Lehrerin meine Chats lesen?“ in `config/search_eval.yaml`.

## Für Autor:innen der Hilfe

- **Überschriften sind Anker, und der Chat verlinkt sie.** Wer eine Überschrift umbenennt,
  bricht Links in alten Antworten. Neue, gut benannte Überschriften helfen der Suche: „Antwort
  stoppen“ wurde erst mit eigener Überschrift gefunden.
- **Ein Abschnitt spricht eine Rolle an.** Gilt er nur für Lehrkräfte, kommt die Marke in die
  Überschrift oder als erste Zeile `*(nur für Lehrkräfte)*` darunter.
- **Eine Zeile, die mit ```` ``` ```` beginnt, öffnet einen Codeblock**, auch mitten im Satz.
  Den Fall hält `doku_anker.test.js` fest.
- **Den Namen der Plattform nie ausschreiben**, sondern `{{plattform}}` (seit 0.82). Die
  Hilfeseiten setzen `PUBLIC_SCHOOL_NAME` ein (`mitPlattformname` in `lib/help-nav.js`), der
  Abgleich in den Chat `public_school_name` (`hilfe.abschnitte`), beide **vor** dem Rendern
  bzw. Zerlegen, damit Anker übereinstimmen. Wächter: `test_kein_fester_plattformname_in_der_hilfe`.
  Ein neuer Name ändert die Hashes; der nächste Abgleich bettet die betroffenen Abschnitte neu ein.
- **Hinweiskästen schreiben Sie als GitHub-Alert** (seit 0.82): Marke allein in der ersten
  Zeile, kein Titel dahinter.

  ```markdown
  > [!WARNING]
  > Jeder Versuch kostet wie ein neues Bild.
  ```

  Arten: `NOTE` (Hinweis), `TIP` (Tipp), `IMPORTANT` (Wichtig), `WARNING` (Achtung),
  `CAUTION` (Vorsicht). Den Namen setzt `renderMarkdown` (`lib/markdown.js`); ein Vorwort wie
  „**Hinweis:**“ im Text ist dann doppelt. Ein Blockzitat ohne Marke bleibt ein Zitat, etwa für
  Beispiel-Eingaben. Wächter: `hinweiskaesten.test.js`. Die Suche in der Hilfe lässt die Marke
  weg; der Chat bekommt den Abschnitt mit Marke.
