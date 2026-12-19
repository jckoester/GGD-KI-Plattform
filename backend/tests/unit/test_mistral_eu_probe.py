"""Direkte Mistral-Probe (`scripts/mistral_eu_probe.py`, BO; erweitert für BZ)."""
import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "mistral_eu_probe", Path(__file__).resolve().parents[2] / "scripts" / "mistral_eu_probe.py")
M = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(M)


def test_teile_string_ist_sichtbarer_text():
    assert M.teile("Hallo") == ("", "Hallo")
    assert M.teile(None) == ("", "")
    assert M.teile("") == ("", "")


def test_teile_trennt_denken_und_text():
    inhalt = [{"type": "thinking", "thinking": [{"type": "text", "text": "Erst "}, {"type": "text", "text": "denken"}]},
              {"type": "text", "text": "Antwort"}]
    assert M.teile(inhalt) == ("Erst denken", "Antwort")


def test_teile_nur_denken_zaehlt_nicht_als_erstes_wort():
    """Sonst misst die Probe die erste Denkausgabe als „erstes Wort“ (Prüfung BZ, 19.12.2026)."""
    denken, text = M.teile([{"type": "thinking", "thinking": [{"type": "text", "text": "hm"}]}])
    assert denken == "hm" and text == ""


def test_anfrage_sendet_denkstufe_nur_wenn_gesetzt():
    assert "reasoning_effort" not in M.anfrage("mistral-5-0-nano", None, stream=True)
    assert M.anfrage("mistral-5-0-nano", "none")["reasoning_effort"] == "none"


def test_endpunkte():
    assert M.endpunkte("eu") == [("eu", M.EU)]
    assert [n for n, _ in M.endpunkte("beide")] == ["eu", "global"]
