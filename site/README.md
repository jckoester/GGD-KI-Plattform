# Produktseite

Quelle der öffentlichen Seite auf GitHub Pages: Produktseiten (`seiten/`) und die Doku aus
`docs/`. Gebaut mit [Zensical](https://zensical.org) (Theme Material, `mkdocs.yml`).
Getrennt von der Hilfe der Plattform: Die Plattform liest `docs/user` selbst, diese Seite
liest es nur mit.

## Einrichten (einmalig)

Eigene venv, nicht die des Backends. Dazu braucht der Vorbau `node` und `frontend/node_modules`
(KaTeX und Pele, dieselben Fassungen wie die App — `cd frontend && npm ci`):

```bash
python3 -m venv site/venv
site/venv/bin/pip install -r site/requirements.txt
```

## Bauen und ansehen

Von der Repo-Wurzel:

```bash
site/venv/bin/python site/vorbau.py                        # schreibt site/build/docs
site/venv/bin/zensical serve -f site/mkdocs.yml            # http://localhost:8000
site/venv/bin/zensical build --strict -f site/mkdocs.yml   # nach site/build/html, bricht bei toten Links ab
site/venv/bin/python site/waechter.py                      # keine fremden Server; mit --veroeffentlichen auch AUSSTEHEND
```

Veröffentlicht wird über `.github/workflows/pages.yml`: gebaut und geprüft bei jedem Push, der die
Seite berührt; veröffentlicht nur bei einem Tag `v*` oder per Knopf.

Mit `site/venv/bin/python site/vorbau.py --entwuerfe` kommen die Entwürfe aus `entwuerfe/` dazu
(Einstiege Lernen, Unterrichten, Verantworten, Betreiben) — nur zum Ansehen. Veröffentlicht wird
ein Einstieg, indem seine Datei nach `seiten/` wandert; die Navigation nimmt ihn dann von selbst auf.

`site/build/` ist erzeugt und nicht eingecheckt. Nach einer Änderung an `seiten/` oder `docs/`
den Vorbau erneut laufen lassen.

## Was der Vorbau tut

Zensical hat keine Hooks; alles, was über das Markdown hinausgeht, steht in `vorbau.py`:

- `docs/user`, `admin`, `dev`, `runbooks` unter gleichem Namen kopieren; `README.md` → `index.md`.
- Pfade der App umschreiben: `/help/…` → Seite in `user/`, `/help-images/…` → mitkopierte Bilder,
  `/info/…` → Text ohne Link. **Ein neuer App-Pfad in `docs/` bricht den Vorbau ab** — dann
  hier ergänzen.
- Navigation als `.nav.yml`: „Nutzen“ aus `docs/user/hilfe.yaml`, die anderen Bereiche in der
  Reihenfolge der Links in ihrer `README.md`, der Rest alphabetisch.
- Verzeichnis der Hilfe-Übersicht an der Marke `<!-- verzeichnis -->`, Hinweis auf die Du-Form.
- Mermaid-Diagramme → SVG beim Bau (`diagramme.mjs`, Pele und `peleHilfen.js` aus dem Frontend).
  Ein Diagramm, das Pele nicht versteht, bricht den Vorbau ab. Beispiele in Code (```` ```` ````
  um ```` ```mermaid ````) bleiben Code.
- KaTeX nach `assets/katex`; `seiten/assets/formeln.js` rendert die Formeln im Browser.

Tests: `site/tests/`, im Prüflauf (`scripts/test.sh`) mit der venv des Backends,
dazu Bau mit `--strict` und Wächter, wenn `site/venv` existiert.

## Keine Anfragen an fremde Server

Die Seite soll beim Lesen nichts von außen laden; `waechter.py` prüft das am gebauten HTML. Deshalb `theme.font: false` (keine Google
Fonts), **kein `repo_url`** (sonst fragt das Theme beim Laden die GitHub-API nach Sternen und Forks)
und **kein `pymdownx.emoji`**: Es liest im Doppelpunkt-Gendern Emoji-Kürzel („Schüler:in:
die“ → Flagge Indiens, als Bild von jsDelivr). Mermaid lüde das Theme von unpkg nach — deshalb
rendert der Vorbau Diagramme schon beim Bau, und es gibt auf der Seite kein Mermaid-Skript.

## Impressum und Datenschutz

`seiten/impressum.md` und `seiten/datenschutz.md` tragen oben die Marke `AUSSTEHEND`, bis sie
fertig und gegengelesen sind. Die Datenschutzerklärung sagt „keine Inhalte fremder Server“ — wer
der Seite etwas hinzufügt, das von außen lädt, muss sie anpassen.

## Name der Software

Steht nur in `mkdocs.yml` (`site_name`). Der Vorbau setzt ihn für `{{plattform}}` ein — in
`docs/user` und `seiten/` überall, auch in Code (wie die App); in `admin`, `dev`, `runbooks` nicht,
denn `dev` erklärt den Platzhalter.
