# Produktseite

Quelle der öffentlichen Seite auf GitHub Pages: Produktseiten (`seiten/`) und die Doku aus `docs/`,
gebaut mit [Zensical](https://zensical.org). Ausführlich — Vorbau, Wächter, Name der Software,
Veröffentlichen: [`docs/dev/produktseite.md`](../docs/dev/produktseite.md).

## Kurz

Von der Repo-Wurzel:

```bash
python3 -m venv site/venv && site/venv/bin/pip install -r site/requirements.txt   # einmalig
(cd frontend && npm ci)                                                             # KaTeX, Pele

site/venv/bin/python site/vorbau.py                        # schreibt site/build/docs (--entwuerfe: mit Entwürfen)
site/venv/bin/zensical serve -f site/mkdocs.yml            # http://localhost:8000
site/venv/bin/zensical build --strict -f site/mkdocs.yml   # nach site/build/html
site/venv/bin/python site/waechter.py                      # keine fremden Server
```

`site/build/` und `site/venv/` sind nicht eingecheckt.
