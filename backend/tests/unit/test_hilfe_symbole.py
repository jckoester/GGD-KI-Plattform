"""Symbole der Hilfe im Kontext für das Modell (Hilfe-Durchsicht Teil D, Schritt 7).

Die Hilfeseite zeichnet `{{symbol:voll}}` als Lucide-Symbol (`frontend/src/lib/hilfe_symbole.js`);
das Modell liest nur Text und bekommt deshalb das Wort. Namen und Wörter müssen in beiden Listen
gleich sein — sonst hörte ein Bildschirmleser etwas anderes, als das Modell liest.
"""
import re
from pathlib import Path

from app.context.hilfe import SYMBOL_WORTE, ohne_symbole

FRONTEND = Path(__file__).resolve().parents[3] / "frontend" / "src" / "lib" / "hilfe_symbole.js"


def test_wort_statt_symbol():
    assert ohne_symbole("Stand {{symbol:voll}}, sonst {{symbol:fehlt}}.") == "Stand eingetragen, sonst fehlt."
    assert ohne_symbole("{{symbol:unbekannt}}") == "{{symbol:unbekannt}}"


def test_gleiche_liste_wie_im_frontend():
    quelle = FRONTEND.read_text(encoding="utf-8")
    vorne = dict(re.findall(r"^    (\w+): \{\n        wort: '([^']+)'", quelle, re.MULTILINE))
    assert vorne == SYMBOL_WORTE
