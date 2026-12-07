"""Abdeckungs-PDF mit dem Zustand „über den Bereich“ (0.74, Päckchen BR, F4) — ohne weasyprint."""
import sys
import types

from app.context.curriculum_baender import abdeckung_pdf


def _html(monkeypatch, a, **kw) -> str:
    gesehen = {}

    class _Html:
        def __init__(self, string, base_url=None, url_fetcher=None):
            gesehen["html"] = string

        def write_pdf(self):
            return b"%PDF"

    monkeypatch.setitem(sys.modules, "weasyprint", types.SimpleNamespace(HTML=_Html))
    # Der Export gibt `lokaler_fetcher()` mit (Schritt 10) — der liest `weasyprint.urls`.
    monkeypatch.setitem(sys.modules, "weasyprint.urls", types.SimpleNamespace(URLFetcher=lambda **_: None))
    assert abdeckung_pdf(a, "Chemie", **kw) == b"%PDF"
    return gesehen["html"]


def _ik(zustand, curricula):
    return {"nr": "3.2.1.1(2)", "titel": "Stoffe", "zustand": zustand, "curricula": curricula}


def test_ik_ueber_den_bereich(monkeypatch):
    a = {"bp_version": "2016.V2", "band": {"schluessel": "7/8"}, "mit_entwuerfen": False, "curricula": [],
         "ik": {"gesamt": 2, "verknuepft": 1, "partiell": 0, "ueber_bereich": 1, "fehlt": 0, "gruppen": [
             {"titel": "3.2.1.1", "kompetenzen": [
                 _ik("ueber_bereich", [{"title": "Kl. 7", "partiell": False, "ueber_bereich": True}]),
                 _ik("verknuepft", [{"title": "Kl. 8", "partiell": False}])]}]}}
    html = _html(monkeypatch, a)
    assert "1 von 2 IK verknüpft · 1 über den Bereich" in html
    assert 'class="zustand ueber_bereich">über den Bereich' in html
    assert "Kl. 7 (über den Bereich)" in html
    assert "über den Bereich" in _html(monkeypatch, a, nur_luecken=True)   # zählt als Lücke


def test_pk_ueber_den_bereich(monkeypatch):
    a = {"bp_version": "2016.V2", "mit_entwuerfen": False, "curricula": [],
         "pk": {"gesamt": 1, "gefoerdert": 0, "ueber_bereich": 1, "fehlt": 0, "gruppen": [
             {"titel": "2.1", "kompetenzen": [{"nr": "2.1.2", "titel": "Fragen", "zustand": "ueber_bereich",
                                               "curricula": [{"title": "Kl. 7", "anzahl": 0, "ueber_bereich": 2}]}]}]}}
    html = _html(monkeypatch, a)
    assert "0 von 1 PK gefördert · 1 über den Bereich" in html
    assert "Kl. 7 (0 LS, 2 über den Bereich)" in html
