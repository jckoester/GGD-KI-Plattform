# Hilfeseiten: Verzeichnis, Navigation, Suche (seit 0.82)

Die Hilfe sind die Markdown-Dateien in `docs/user`, gerendert unter `/help/<slug>`. Wie der Chat
aus ihnen antwortet, steht in [Hilfe als Kontext für den Chat](hilfe-im-chat.md); dort auch die
Regeln für Autor:innen (Anker, Rollen, Platzhalter `{{plattform}}`, Hinweiskästen).

Dieselben Dateien erscheinen auch auf der öffentlichen [Produktseite](produktseite.md). Ein Link
auf eine Seite der App, die dort nicht vorgesehen ist, bricht deren Bau ab — siehe dort, „Der Vorbau“.

Plan: `Plaene/Hilfe-Navigation-BN-Plan.md` (Päckchen BN).

## Verzeichnis: `docs/user/hilfe.yaml`

Eine Liste für Frontend (`lib/help-nav.js`, beim Bau gelesen) und Backend (`app/context/hilfe.py`).
Die Felder sind in der Datei beschrieben. Neu in 0.82:

| Feld | Wirkung |
|---|---|
| `gruppe` | Zwischenüberschrift in Leiste, Klappmenü und Inhaltsverzeichnis der Übersicht. Pflicht; das Backend bricht ohne sie mit `ValueError` ab. Die Reihenfolge der Gruppen ist die ihres ersten Eintrags (`inGruppen`). |
| `kurz` | Eine Zeile im Inhaltsverzeichnis der Übersicht. Pflicht außer bei der Übersicht selbst. |
| `abschnitt_ebene` | `3`: Der Chat teilt die Seite an jeder `###`, nicht nur an `##` (Vorgabe `2`). Für Seiten, deren `##` nur Gruppen sind; bisher `profil` (seit 04.12.2026). Siehe [Hilfe im Chat](hilfe-im-chat.md). |

Eine neue Seite braucht also: Datei in `docs/user`, Eintrag mit `label`, `slug`, `file`, `gruppe`,
`kurz`, gegebenenfalls `fuer`. `help_nav.test.js` und `test_hilfe.py` halten Liste und Dateien in
beiden Richtungen gleich.

## Übersicht `/help`

`README.md` ist der Text der Übersicht. Zwei HTML-Kommentare setzt die Seite
(`routes/(app)/help/+page.svelte`, `uebersichtTeile` in `help-nav.js`) durch eigenen Inhalt:

- `<!-- einstieg -->` — ein Tipp „Neu hier?“: Lehrkräfte und Admins nach
  `erste-30-minuten`, alle anderen nach `schueler` (`einstiegFuer`).

  Die beiden Einstiegsseiten tragen, was nur eine Rolle betrifft: Einrichtung und Startseite stehen
  für Lehrkräfte in `erste-30-minuten.md` (Titel „Für Lehrkräfte“), für Schüler:innen in `schueler.md`.
  `erste-schritte.md` hält nur, was für alle gilt, und verweist auf beide (BN Teil 3, 07.12.2026).
  Links der Neuigkeiten auf Seite und Anker prüft `test_neuigkeiten.py`.
- `<!-- verzeichnis -->` — das Inhaltsverzeichnis aus `hilfe.yaml`, nach Gruppen und nach Rolle
  gefiltert (`sichtbareHilfe`). Die Marke steht unter `## Inhaltsverzeichnis`; diesen Abschnitt
  übernehmen weder der Chat noch die Suche.

Darüber steht der Kasten „Von deiner Schule“ aus dem Site-Text `hilfe` (Einstellungen → Seitentexte → Hinweise).

## Navigation im Layout (`routes/(app)/help/+layout.svelte`)

- **Sprungmarken:** Unter dem aktiven Eintrag die `##` der Seite (`abschnitteDerSeite` in
  `lib/help-abschnitte.js`). Markiert ist die letzte `##`, die beim Scrollen oben durch ist.
- **Schmale Bildschirme:** zwei Klappmenüs, „Inhaltsverzeichnis“ und „Auf dieser Seite“;
  höchstens eins offen. „Nach oben“ erscheint ab einer Bildschirmhöhe.
- **Scrollen:** Die Hilfe scrollt in `<main>`, nicht im Fenster. Bei einem Seitenwechsel ohne
  Anker setzt `afterNavigate` den Bereich nach oben; SvelteKit selbst setzt nur das Fenster.
- **Aus dem Chat:** Hilfe-Links in Antworten und Kontextzeilen bekommen `?von=chat`
  (`lib/hilfe_link.js`) und öffnen in einem neuen Tab. Das Layout zeigt dann über dem Text
  einen festen Hinweis, dass der Chat im anderen Tab offen ist.

## Darstellung

`renderMarkdown(text, { dokuLinks: true })`:

- Links auf `seite.md#anker` werden zu `/help/seite#anker`.
- **Kein `breaks`:** Die Hilfe ist im Quelltext fest umbrochen; ein Zeilenumbruch ist dort kein
  `<br>`. Im Chat bleibt `breaks: true`. Andere fest umbrochene Texte (Bausteine, seit 0.84) setzen
  `renderMarkdown(text, { festUmbrochen: true })`.
- Hinweiskästen `> [!NOTE]` usw. wirken überall, nicht nur in der Hilfe.
- Überschriftengrößen: `HILFE_TEXT` in `lib/help-abschnitte.js`, für beide Hilfeseiten.
- **Diagramme** (```` ```mermaid ````) rendert `use:renderDiagrams` (`lib/diagrams.js`) an beiden
  Hilfeseiten, wie im Chat (seit 0.87; vorher gab es in der Hilfe kein Diagramm). Wächter
  `lib/hilfe_diagramme.test.js`.
- **Symbole der Oberfläche:** `{{symbol:voll}}`, `teil`, `bereich`, `fehlt` zeichnet die Hilfeseite
  als Lucide-Symbol in der Farbe der Oberfläche, mit `aria-label` (`lib/hilfe_symbole.js`, Erweiterung
  `hilfesymbol` in `lib/markdown.js`). Nur bei `dokuLinks`; im Chat, in Bausteinen und in
  Suchtreffern steht das Wort, ebenso im Hilfe-Kontext für das Modell (`ohne_symbole` in
  `app/context/hilfe.py`). Ein neues Symbol trägt man in beiden Listen ein; `test_hilfe_symbole.py`
  vergleicht sie, `lib/hilfe_symbole.test.js` meldet unbekannte Namen in `docs/user`.
- **Bilder** liegen unter `frontend/static/help-images/<Stelle>.png` und entstehen aus einem Skript; eine
  Stelle, die ein Bild bekommen soll, trägt bis dahin die Marke `<!-- bild: <Stelle> — Beschreibung -->`.
  Wie man fotografiert und einsetzt: [Bildschirmfotos](bildschirmfotos.md). Wächter
  `lib/bilder_waechter.test.js`.

## Suche

Feld über dem Verzeichnis, zwei Stufen:

1. **Text** im Browser (`lib/hilfe_suche.js`): Abschnitte `##` bis `####` aller sichtbaren Seiten,
   alle Wörter müssen vorkommen, Umlaute gefaltet, Titel zählt mehr, höchstens 20 Treffer.
2. **Nach Sinn**: `GET /context/hilfe-suche?q=` → `search.hilfe_nach_sinn`, nur Vektor über die
   Knoten `hilfe_abschnitt`, höchstens 5 Treffer bis Kosinus-Abstand 0,55 (`HILFESUCHE_MAX`, `HILFESUCHE_SCHWELLE`),
   Rolle wie im Chat. Läuft bei
   Enter oder von selbst, wenn die Textsuche weniger als 3 Treffer hat (nach 700 ms). Die
   Einbettung der Anfrage bucht auf das Systemkonto, Zweck `hilfesuche`. Schlägt sie fehl,
   antwortet der Endpunkt mit 503 und die Textsuche bleibt stehen.

## „?“ an Ort und Stelle: `HilfeLink.svelte`

```svelte
<HilfeLink ziel="profil#budget" titel="Hilfe zum Budget" />
```

Öffnet `/help/profil#budget` in einem neuen Tab. `ziel` muss ein **fester Text** sein:
`hilfe_link_ziele.test.js` liest alle Verwendungen aus dem Quelltext und prüft, dass Seite und
Anker existieren. Ein umbenannter Abschnitt bricht dann den Test, nicht den Link.

Sparsam einsetzen: an Stellen, an denen eine Frage typisch ist (Budget, Planer, Jahresplan,
Modellwahl), nicht an jeder Überschrift.
