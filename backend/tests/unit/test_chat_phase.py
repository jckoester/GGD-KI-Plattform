"""Phasen bis zum ersten Wort (Päckchen BG, Schritte 2–3): Texte für Menschen.

Wächter: Jedes registrierte Werkzeug hat einen eigenen Text; keiner steht in der 1. Person
(Jan, 28.11.2026) oder nennt einen Funktionsnamen.
"""
import json
import re

from app.chat import phase as ph


def _registry():
    import app.chat.router  # noqa: F401 — registriert die Werkzeuge
    import app.context.curriculum_tools  # noqa: F401
    import app.planning.assistant_tools  # noqa: F401
    from app.chat.tools import FAEHIGKEITEN, TOOL_REGISTRY
    return TOOL_REGISTRY, FAEHIGKEITEN


def test_jedes_werkzeug_hat_einen_text():
    reg, faehigkeiten = _registry()
    fehlt = sorted(set(reg) - set(ph.WERKZEUG_TEXTE))
    assert not fehlt, f"Ohne Text in app/chat/phase.py, WERKZEUG_TEXTE: {fehlt}"
    assert not sorted(set(ph.WERKZEUG_TEXTE) - set(reg)), "Text für ein Werkzeug, das es nicht mehr gibt"
    assert set(faehigkeiten) <= set(ph.FAEHIGKEIT_TEXTE)


def test_texte_ohne_erste_person_und_ohne_funktionsnamen():
    reg, _ = _registry()
    alle = [ph.DENKT_TEXT, ph.RUECKFALL_TEXT, *ph.WERKZEUG_TEXTE.values(), *ph.FAEHIGKEIT_TEXTE.values()]
    for t in alle:
        assert not re.search(r"\b(ich|mich|mir|mein\w*|wir|uns|unser\w*)\b", t, re.IGNORECASE), t
        assert "_" not in t and not any(n in t for n in reg), t
        assert not t.endswith(("…", ".", "!")), f"„…“ hängt die Oberfläche an: {t}"


def test_rueckfall_ueber_faehigkeit_und_ganz_zuletzt():
    assert ph.werkzeug_text("search_context_nodes") == "Sucht in der Bibliothek"
    assert ph.werkzeug_text("neu", {"curriculum_planning"}) == "Arbeitet am Curriculum"
    assert ph.werkzeug_text("neu") == ph.RUECKFALL_TEXT and ph.werkzeug_text(None) == ph.RUECKFALL_TEXT


def test_ereignis_traegt_den_text_und_wiederholt_sich_nicht():
    p = ph.Phasen()
    e = p.ereignis(ph.WERKZEUG_LAEUFT, 1, "generate_image")
    assert json.loads(e.split("data: ", 1)[1]) == {
        "phase": "werkzeug_laeuft", "runde": 1, "text": "Erstellt ein Bild", "werkzeug": "generate_image"}
    assert p.ereignis(ph.WERKZEUG_LAEUFT, 1, "generate_image") is None
    assert p.ereignis(ph.DENKT, 2) is not None
