"""Wächter für die Planung über MCP (0.75, Päckchen BC, Stufe 1): Nachbereitung geht nie hinaus.

1. `ohne_nachbereitung` nimmt die Felder auch verschachtelt heraus.
2. Jedes Werkzeug in `app/mcp/planung.py`, das Daten der Planung liefert, schickt sie durch
   `_ergebnis` (und damit durch den Filter) — ein neues Werkzeug ohne Filter fällt hier auf.
3. Die Liste kennt die Felder der Nachbereitung, die es im Code gibt (Gegenprobe gegen das Schema).
"""
import ast
from pathlib import Path

from app.mcp.planung import NACHBEREITUNG, ohne_nachbereitung

DATEI = Path(__file__).resolve().parents[2] / "app" / "mcp" / "planung.py"


def test_filter_verschachtelt():
    roh = {"phasen": [{"name": "E", "status": "erledigt", "reflexion": "x"}], "note": "x",
           "slot": {"refs_offen": ["a"], "datum": "d"}, "notiz_aus_vorlage": {"text": "x"}}
    assert ohne_nachbereitung(roh) == {"phasen": [{"name": "E", "status": "erledigt"}], "slot": {"datum": "d"}}


def test_jede_lesefunktion_filtert():
    baum = ast.parse(DATEI.read_text(encoding="utf-8"))
    offen = []
    for f in baum.body:
        if isinstance(f, ast.AsyncFunctionDef) and not f.name.startswith("_") and f.name != "gruppen_finden":
            aufrufe = {n.func.id for n in ast.walk(f) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
            if "_ergebnis" not in aufrufe:
                offen.append(f.name)
    assert not offen, f"Werkzeug ohne Filter der Nachbereitung: {offen}"


def test_felder_der_nachbereitung_bekannt():
    from app.db.models import LessonSlot
    from app.planning.schemas import LessonRead, ReviewCreate

    assert "note" in LessonSlot.__table__.columns and "note" in NACHBEREITUNG
    assert "reflexion" in ReviewCreate.model_fields and "reflexion" in NACHBEREITUNG
    assert "refs_offen" in ReviewCreate.model_fields and "refs_offen" in NACHBEREITUNG
    assert "notiz_aus_vorlage" in LessonRead.model_fields and "notiz_aus_vorlage" in NACHBEREITUNG
