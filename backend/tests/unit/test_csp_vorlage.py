"""Wächter für die Inhaltsrichtlinie (BX Teil 1).

Die Richtlinie kommt aus der App (`kit.csp` in `frontend/svelte.config.js`): SvelteKit
schickt sie als Antwortkopf und setzt je Antwort den Hash des Startskripts ein. nginx
setzt keine eigene CSP, sonst würden zwei Köpfe nebeneinander gelten.
"""
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
VORLAGE = REPO / "infra" / "nginx.conf.template"


def test_nginx_setzt_keine_eigene_csp():
    zeilen = VORLAGE.read_text(encoding="utf-8").splitlines()
    aktiv = [z for z in zeilen if "Content-Security-Policy" in z and not z.lstrip().startswith("#")]
    assert aktiv == [], "nginx darf keine CSP setzen; die Richtlinie kommt aus kit.csp"
