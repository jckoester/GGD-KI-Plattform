# Produktseite und veröffentlichte Doku (seit 0.87)

Die öffentliche Seite auf GitHub Pages beschreibt die Software — nicht eine Schule. Sie besteht aus
eigenen Produktseiten (`site/seiten/`) und der Doku aus `docs/`, die sie mitliest. Gebaut wird sie mit
[Zensical](https://zensical.org) (Theme Material, Konfiguration `site/mkdocs.yml`), in einer eigenen
venv unter `site/venv`.

Plan: `Plaene/Produktseite-BL-Plan.md` (Päckchen BL); Inhalte aus der Szenarien-Matrix im PKM.

## Lokal bauen

Einmalig, von der Repo-Wurzel:

```bash
python3 -m venv site/venv
site/venv/bin/pip install -r site/requirements.txt
cd frontend && npm ci        # KaTeX und Pele für den Vorbau, falls noch nicht da
```

Dann:

```bash
site/venv/bin/python site/vorbau.py                        # schreibt site/build/docs
site/venv/bin/zensical serve -f site/mkdocs.yml            # http://localhost:8000
site/venv/bin/zensical build --strict -f site/mkdocs.yml   # nach site/build/html
site/venv/bin/python site/waechter.py                      # keine fremden Server
```

`vorbau.py --entwuerfe` nimmt die Entwürfe aus `site/entwuerfe/` mit — nur zum Ansehen. Nach jeder
Änderung an `docs/` oder `site/seiten/` den Vorbau erneut laufen lassen; `serve` sieht nur
`site/build/docs`.

Der Prüflauf (`scripts/test.sh`) führt die Tests in `site/tests/` immer aus, Bau und Wächter nur, wenn
`site/venv` existiert.

## Aufbau

| Ort | Inhalt |
|---|---|
| `site/mkdocs.yml` | Konfiguration; der **Name der Software** (`site_name`) |
| `site/seiten/` | veröffentlichte Produktseiten: Startseite, Impressum, Datenschutz, `assets/` |
| `site/entwuerfe/` | Seiten in Arbeit — nicht veröffentlicht. Leer (und dann nicht im Repository), seit die vier Einstiege Lernen, Unterrichten, Verantworten, Betreiben in `site/seiten/` liegen |
| `site/overrides/` | Vorlagen, die das Theme ersetzen (Fußzeile) |
| `site/vorbau.py` | schreibt `site/build/docs` aus `seiten/` und `docs/` |
| `site/diagramme.mjs` | Mermaid → SVG mit Pele, vom Vorbau aufgerufen |
| `site/waechter.py` | Prüfung nach dem Bau |
| `.github/workflows/pages.yml` | Bau bei jedem Push, Veröffentlichen bei Release-Tag |

## Der Vorbau

Zensical kennt weder Hooks noch eigene Plugins. Was die Seite über das Markdown hinaus braucht,
erledigt deshalb `site/vorbau.py` vor dem Bau:

- **Bereiche.** `docs/user`, `admin`, `dev`, `runbooks` werden unter gleichem Namen kopiert, damit
  Querverweise wie `../admin/budget.md` gültig bleiben. `README.md` wird `index.md`, Links darauf
  ebenso.
- **Pfade der App.** Die Hilfe verlinkt Seiten der App, die es auf der Produktseite nicht gibt:
  `/help/<slug>` wird zur Seite in `user/`, `/help-images/…` zu den mitkopierten Bildern aus
  `frontend/static/help-images`, `/info/…` zu Text ohne Link. **Jeder andere App-Pfad in `docs/`
  bricht den Vorbau ab** — er wäre auf der Seite tot. Wer in der Hilfe auf eine neue Seite der App
  verlinkt (etwa `/profile`), ergänzt `ziel_umschreiben` in `vorbau.py` oder schreibt den Pfad als Code.
  In Code bleibt alles, wie es ist.
- **Platzhalter.** `{{plattform}}` wird wie in der App ersetzt — in `docs/user` und `site/seiten/`
  überall, auch in Code (die Zitier-Beispiele stehen in Codeblöcken); in `admin`, `dev`, `runbooks`
  gar nicht.
- **Navigation.** `.nav.yml` je Verzeichnis (Plugin `awesome-nav`). Drei Reiter: Startseite,
  **Dokumentation** (Hilfe, Betrieb mit Runbooks) und **Mitentwickeln** (`docs/dev`). „Hilfe“ kommt aus
  `docs/user/hilfe.yaml` mit Gruppen und Labels; „Betrieb“ und „Mitentwickeln“ aus der `README.md`
  ihres Bereichs: Jede `###`-Überschrift im Inhaltsverzeichnis wird ein Abschnitt der Navigation, in
  der Reihenfolge der Links darunter. **Eine neue Seite in `docs/dev` oder `docs/admin` gehört in eine
  Gruppe dieses Inhaltsverzeichnisses** — ein Test (`nicht_eingeordnet`) schlägt sonst an.
- **Übersicht der Hilfe.** Hinweis auf die Du-Form oben; die Marke `<!-- verzeichnis -->` wird zum
  Verzeichnis aus `hilfe.yaml`, mit Angabe, für wen eine Seite ist (die App filtert nach Rolle, die
  Seite nicht).
- **Diagramme.** Jeder `mermaid`-Codeblock auf oberster Ebene wird beim Bau zu SVG — mit Pele und
  `frontend/src/lib/peleHilfen.js`, wie im Render-Sidecar, also so, wie es auch die App zeigt. Ein
  Diagramm, das Pele nicht versteht, bricht den Vorbau ab. Ein Beispiel *in* Code (ein Block mit vier
  Backticks um einen mit drei) bleibt Code.
- **Formeln.** KaTeX wird aus `frontend/node_modules` kopiert (dieselbe Fassung wie die App);
  `site/seiten/assets/formeln.js` rendert die Formeln, die `pymdownx.arithmatex` markiert.

## Was der Markdown kann

Was in der Hilfe der App funktioniert, funktioniert auch hier: GitHub-Hinweise (`> [!NOTE]`,
`[!TIP]`, `[!IMPORTANT]`, `[!WARNING]`, `[!CAUTION]`), Tabellen, Formeln, Diagramme. Die Sprunganker
entstehen wie in der App — Umlaute bleiben (`#was-schülerinnen-mitbekommen`); dafür sorgt
`toc.slugify` in `mkdocs.yml`.

**Listen wie in der App.** Die Doku rückt den Inhalt eines Listenpunkts um 2 Leerzeichen ein, wie
CommonMark es erlaubt. Python-Markdown verlangt 4 — ohne Abhilfe fielen alle Unterlisten flach,
nummerierte Listen rissen an jeder Tabelle oder jedem Codeblock im Schritt ab und begannen neu bei „1.“.
Die Erweiterung `mdx_truly_sane_lists` (`nested_indent: 2`, `truly_sane: false`) gleicht das aus;
`truly_sane: true` würde die Kacheln der Startseite in Einzellisten zerlegen. Der Wächter prüft: Hat die
Quelle einer Seite eine Unterliste, muss ihr HTML eine verschachtelte Liste haben.

**Hinweiskästen wie in der App.** `> [!NOTE]` usw. erscheinen mit den deutschen Titeln, Icons und Farben
der App (Hinweis, Tipp, Wichtig, Achtung, Vorsicht). Den Titel setzt der Vorbau hinter die Marke — nur
in seiner Kopie; die Namen stehen in `HINWEIS_TITEL` (`vorbau.py`), ein Test vergleicht sie mit
`HINWEIS_ARTEN` in `frontend/src/lib/markdown.js`. Icons (Lucide) in `mkdocs.yml` unter
`theme.icon.admonition`, Farben in `site/seiten/assets/seite.css`. Für `important` und `caution` hat
das Theme keinen eigenen Stil: Die Regeln dafür, auch das Icon, stehen ebenfalls in `seite.css`.

Zwei Fallen:

- **Drei Backticks mitten im Satz** öffnen auch hier einen Code-Bereich und zerlegen den Rest der
  Seite. Als Inline-Code schreiben, umschlossen von doppelten Backticks mit Leerzeichen.
- **Keine Emoji-Kürzel.** `pymdownx.emoji` ist bewusst nicht aktiv: Im Doppelpunkt-Gendern entstehen
  Kürzel („Schüler:in: die“ → Flagge Indiens, als Bild von einem CDN).

## Keine fremden Server

Die Datenschutzerklärung der Seite sagt: Beim Lesen werden keine Anfragen an andere Anbieter gestellt.
`site/waechter.py` hält das am gebauten HTML und CSS fest (und prüft nebenbei Listen und Titel der Hinweiskästen, siehe oben) (Skripte, Stylesheets, Bilder, `srcset`,
`url()`, `@import`; Links sind erlaubt). Dafür ist in `mkdocs.yml` abgeschaltet, was sonst nachlädt:

| Einstellung | sonst |
|---|---|
| `theme.font: false` | Schriften von Google Fonts |
| kein `repo_url` | Abfrage der GitHub-API nach Sternen und Forks bei jedem Seitenaufruf |
| kein `pymdownx.emoji` | Emoji-Bilder von jsDelivr |
| Diagramme als SVG beim Bau | Mermaid von unpkg.com |

Manches lädt das Theme erst zur Laufzeit nach; das sieht der Wächter nicht. Bekannt ist Mermaid —
deshalb gilt ein Diagramm im gebauten HTML als Fund. Wer ein Plugin oder eine Erweiterung
hinzunimmt, prüft vorher, ob sie etwas von außen lädt, und passt sonst die Datenschutzerklärung an.

## Name der Software

Steht für die Seite nur in `site_name`. Derselbe Name ist die **Vorgabe für den Namen einer Instanz**,
wenn eine Schule `PUBLIC_SCHOOL_NAME` nicht setzt: `VORGABE_NAME` in `frontend/src/lib/branding.js`
und `backend/app/context/hilfe.py`, dazu `frontend/Dockerfile`, `docker-compose.yml`,
`.env.example`. `backend/tests/unit/test_vorgabename.py` hält alle Stellen gleich; wer den Namen
ändert, zieht sie gemeinsam nach.

## Eine Seite oder einen Einstieg hinzufügen

- **Produktseite:** Datei in `site/seiten/`; in die Navigation über `nav_wurzel` in `vorbau.py`, sonst
  ist sie nur über Links erreichbar (wie Impressum und Datenschutz).
- **Einstieg veröffentlichen** (Lernen, Unterrichten, …): Datei von `site/entwuerfe/` nach
  `site/seiten/` verschieben. Die Navigation nimmt ihn in der Reihenfolge von `EINSTIEGE` auf; die
  Startseite verweist von Hand.
- **Baustein eines Einstiegs:** Aufbau wie in der Szenarien-Matrix — Ausgangslage, Ablauf in drei
  Bildern, was dahinter geschieht, Kernbotschaft, Grenze. Die Produktseite **siezt**; die Nummer des
  Bausteins (L7, U5 …) steht nur als Kommentar darüber.
- **Bilder** liegen unter `site/seiten/bilder/` und entstehen aus der Szenenliste (Kennung = Nummer des
  Bausteins, `L1-1`, `U5-2` …), mit Alternativtext: [Bildschirmfotos](bildschirmfotos.md).

## Veröffentlichen

`.github/workflows/pages.yml` baut und prüft bei jedem Push, der `docs/`, `site/`, die Hilfe-Bilder,
`peleHilfen.js` oder `frontend/package-lock.json` berührt. Veröffentlicht wird nur bei einem Release-Tag
(`0.87.0`, ohne `v`) oder per Knopf („Run workflow“) — die Seite beschreibt die ausgerollte Fassung, nicht `main`.

Beim Veröffentlichen prüft der Wächter zusätzlich die Marke **`AUSSTEHEND`**: Trägt eine Datei in
`site/seiten/` sie (in einem Kommentar oben), wird nicht veröffentlicht. So bleiben Impressum und
Datenschutzerklärung zurück, bis sie fertig sind.

Ein Lauf von Hand veröffentlicht den **aktuellen Stand von `main`**, nicht eine Release-Fassung — gut
für einen ersten Test, sonst sparsam einsetzen.

## GitHub Pages einrichten (einmalig)

Braucht Admin-Rechte am Repository. Die Bezeichnungen sind die der englischen GitHub-Oberfläche.

### 1. Workflow auf `main` bringen

GitHub zeigt einen Workflow erst, wenn seine Datei auf dem Standardzweig liegt. Also
`.github/workflows/pages.yml` committen und **pushen**. Ein lokaler Commit reicht nicht:

```bash
git fetch origin
git log --oneline -1 origin/main -- .github/workflows/pages.yml   # leer → noch nicht auf GitHub
```

Der Push löst den Workflow bereits aus (er berührt `site/`): Er baut und prüft, veröffentlicht aber
nicht. Danach steht im Reiter **Actions** links der Workflow **Produktseite**.

### 2. Pages auf „GitHub Actions“ stellen

**Settings** → linke Leiste, *Code and automation* → **Pages** → unter **Build and deployment** bei
**Source** von „Deploy from a branch“ auf **GitHub Actions** umstellen. Kein Zweig, kein Ordner, kein
Speichern; die vorgeschlagenen Vorlagen-Workflows werden nicht gebraucht.

### 3. Release-Tags veröffentlichen lassen

Mit Schritt 2 entsteht das Environment `github-pages`. Ab Werk darf nur der Standardzweig dorthin
veröffentlichen; ein Tag wird abgewiesen („not allowed to deploy to github-pages due to environment
protection rules“).

**Settings** → **Environments** → **github-pages** → Abschnitt **Deployment branches and tags**
(„Selected branches and tags“) → **Add deployment branch or tag rule**:

- **Ref type:** **Tag** (Vorgabe ist Branch)
- **Name pattern:** `*.*.*`
- **Add rule**

Die Regel für `main` bleibt — sie braucht der Lauf von Hand. Das Muster ist gröber als der Filter im
Workflow (`[0-9]+.[0-9]+.[0-9]+`), weil die Muster der Environments kein `+` kennen; andere Tags lösen
den Workflow ohnehin nicht aus. Wer anders taggt (etwa `v0.87.0`), passt beides an.

### 4. Rechte der Actions prüfen

**Settings** → **Actions** → **General**: Unter **Actions permissions** müssen Actions von GitHub erlaubt
sein (der Workflow nutzt nur `actions/…`). **Workflow permissions** darf auf „Read repository
contents“ bleiben; `pages: write` und `id-token: write` fordert der Workflow selbst an.

### 5. Erster Lauf

Erst wenn keine Datei in `site/seiten/` mehr `AUSSTEHEND` trägt — sonst hält der Wächter an.

**Actions** → **Produktseite** → **Run workflow** → Branch `main` → **Run workflow**. Der Job „Bauen und
prüfen“ dauert ein bis zwei Minuten, danach „Veröffentlichen“ mit dem Link. Unter **Settings → Pages**
steht dann „Your site is live at …“ (für dieses Repository
`https://jckoester.github.io/GGD-KI-Plattform/`).

Nach dem ersten Lauf einmal im Browser ansehen: Formeln (Hilfe → Chat nutzen), Diagramm (Mitentwickeln →
Neuen Knotentyp einführen), Fußzeile mit Impressum und Datenschutz — und in den Entwicklerwerkzeugen
(Reiter *Network*), dass alle Anfragen an die eigene Pages-Adresse gehen.

Danach veröffentlicht jedes Release-Tag von selbst.

### Wenn es hakt

| Lage | Ursache |
|---|---|
| Kein Workflow unter Actions, kein „Run workflow“ | `pages.yml` liegt nicht auf `main` auf GitHub (Schritt 1) |
| Wächter: `AUSSTEHEND: …` | Marke in einer Datei unter `site/seiten/` |
| `configure-pages`: Pages-Seite nicht gefunden | Schritt 2 fehlt |
| Tag abgewiesen („not allowed to deploy …“) | Tag-Regel fehlt oder passt nicht zum Tag (Schritt 3) |
| Nach einem Tag-Push läuft nichts | Tag passt nicht zu `on.push.tags` in `pages.yml` |
| Roter Lauf nach einem gewöhnlichen Push | toter Link, toter Anker oder fremde Adresse — die Ausgabe von „Bau (strict)“ bzw. „Wächter“ nennt die Stelle |
