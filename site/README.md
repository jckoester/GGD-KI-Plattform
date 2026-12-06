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

## Name der Software

Steht nur in `mkdocs.yml` (`site_name`). Der Vorbau setzt ihn für `{{plattform}}` ein — nicht in
Code, damit Seiten, die den Platzhalter erklären, ihn auch zeigen.
