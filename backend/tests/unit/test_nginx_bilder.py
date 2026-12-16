"""Bilder nur von der eigenen Adresse (Hilfe-Durchsicht Teil D, Schritt 11).

Die CSP kommt seit BX Teil 1 aus der App (`kit.csp` in `frontend/svelte.config.js`) und setzt
`img-src 'self' data: blob:` — zweite Sicherung neben dem Renderer (`frontend/src/lib/fremde_quellen.js`). Damit ein Schullogo trotzdem erscheint, liefert
nginx `./static` unter `/static/` aus; Vorlage und Compose müssen dafür zusammenpassen. Docker läuft
im Entwicklungsbetrieb nicht — der Test prüft den Text der Konfiguration.
"""
import re
from pathlib import Path

import yaml

WURZEL = Path(__file__).resolve().parents[3]
VORLAGE = (WURZEL / "infra" / "nginx.conf.template").read_text(encoding="utf-8")


def _aktive_zeilen(text: str) -> str:
    return "\n".join(z for z in text.splitlines() if not z.lstrip().startswith("#"))


def test_csp_laesst_nur_eigene_bilder_zu():
    svelte = (WURZEL / "frontend" / "svelte.config.js").read_text(encoding="utf-8")
    assert "'img-src': ['self', 'data:', 'blob:']" in svelte
    # nginx setzt keine eigene CSP mehr (sonst gelten zwei Köpfe nebeneinander).
    assert "Content-Security-Policy" not in _aktive_zeilen(VORLAGE)


def test_static_wird_ausgeliefert_und_eingebunden():
    aktiv = _aktive_zeilen(VORLAGE)
    block = re.search(r"location /static/ \{(.*?)\}", aktiv, re.S)
    assert block, "location /static/ fehlt"
    assert "alias /usr/share/nginx/static/;" in block.group(1)
    # Ein eigenes add_header im Block hebt die Vererbung der Sicherheitsköpfe auf.
    assert "add_header" not in block.group(1)

    compose = yaml.safe_load((WURZEL / "docker-compose.yml").read_text(encoding="utf-8"))
    assert "./static:/usr/share/nginx/static:ro" in compose["services"]["nginx"]["volumes"]
