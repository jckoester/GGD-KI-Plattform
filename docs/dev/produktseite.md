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
| `site/entwuerfe/` | Einstiege Lernen, Unterrichten, Verantworten, Betreiben — nicht veröffentlicht |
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
- **Navigation.** `.nav.yml` je Verzeichnis (Plugin `awesome-nav`): „Hilfe“ aus `docs/user/hilfe.yaml`
  mit Gruppen und Labels, „Betrieb“ und „Entwicklung“ in der Reihenfolge der Links in ihrer
  `README.md`, der Rest alphabetisch. **Eine neue Seite in `docs/dev` oder `docs/admin` gehört deshalb
  in die `README.md` ihres Bereichs** — sonst steht sie am Ende.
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

Zwei Fallen:

- **Drei Backticks mitten im Satz** öffnen auch hier einen Code-Bereich und zerlegen den Rest der
  Seite. Als Inline-Code schreiben, umschlossen von doppelten Backticks mit Leerzeichen.
- **Keine Emoji-Kürzel.** `pymdownx.emoji` ist bewusst nicht aktiv: Im Doppelpunkt-Gendern entstehen
  Kürzel („Schüler:in: die“ → Flagge Indiens, als Bild von einem CDN).

## Keine fremden Server

Die Datenschutzerklärung der Seite sagt: Beim Lesen werden keine Anfragen an andere Anbieter gestellt.
`site/waechter.py` hält das am gebauten HTML und CSS fest (Skripte, Stylesheets, Bilder, `srcset`,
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

## Veröffentlichen

`.github/workflows/pages.yml` baut und prüft bei jedem Push, der `docs/`, `site/`, die Hilfe-Bilder,
`peleHilfen.js` oder `frontend/package-lock.json` berührt. Veröffentlicht wird nur bei einem Release-Tag
(`0.87.0`, ohne `v`) oder per Knopf („Run workflow“) — die Seite beschreibt die ausgerollte Fassung, nicht `main`.

Beim Veröffentlichen prüft der Wächter zusätzlich die Marke **`AUSSTEHEND`**: Trägt eine Datei in
`site/seiten/` sie (in einem Kommentar oben), wird nicht veröffentlicht. So bleiben Impressum und
Datenschutzerklärung zurück, bis sie fertig sind.

Einmalig in den Einstellungen des Repositorys: Pages → Source „GitHub Actions“; Environments →
`github-pages` → Tag-Regel `*.*.*` (sonst weist GitHub die Veröffentlichung von einem Tag ab).
