# Produktseite

Quelle der öffentlichen Seite auf GitHub Pages: Produktseiten (`seiten/`) und die Doku aus
`docs/`. Gebaut mit [Zensical](https://zensical.org) (Theme Material, `mkdocs.yml`).
Getrennt von der Hilfe der Plattform: Die Plattform liest `docs/user` selbst, diese Seite
liest es nur mit.

## Einrichten (einmalig)

Eigene venv, nicht die des Backends:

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
```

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

Tests: `site/tests/test_vorbau.py`, im Prüflauf (`scripts/test.sh`) mit der venv des Backends,
dazu der Bau mit `--strict`, wenn `site/venv` existiert.

## Name der Software

Steht nur in `mkdocs.yml` (`site_name`). Der Vorbau setzt ihn für `{{plattform}}` ein — in
`docs/user` und `seiten/` überall, auch in Code (wie die App); in `admin`, `dev`, `runbooks` nicht,
denn `dev` erklärt den Platzhalter.
