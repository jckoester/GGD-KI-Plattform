"""PDF-Export lädt nichts von fremden Servern (Hilfe-Durchsicht Teil D, Schritt 10).

Anlass: Ein Modell schrieb `![Testbild](https://image.pollinations.ai/prompt/…)` in seine Antwort.
Als Dokument exportiert, hätte weasyprint die Adresse vom Server aus abgerufen.
"""
from unittest.mock import patch

import pytest

from app.export.lokal import lokaler_fetcher

weasyprint = pytest.importorskip("weasyprint")

HTML = """<html><body><p>Vorher</p>
<img src="https://image.pollinations.ai/prompt/Testbild">
<img src="data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==">
<p>Nachher</p></body></html>"""


def test_fremde_adresse_wird_nicht_abgerufen():
    aufgerufen = []
    original = __import__("urllib.request", fromlist=["OpenerDirector"]).OpenerDirector.open

    def mitschreiben(self, fullurl, *args, **kwargs):
        aufgerufen.append(getattr(fullurl, "full_url", fullurl))
        return original(self, fullurl, *args, **kwargs)

    with patch("urllib.request.OpenerDirector.open", mitschreiben):
        pdf = weasyprint.HTML(string=HTML, url_fetcher=lokaler_fetcher()).write_pdf()

    assert pdf.startswith(b"%PDF")
    assert not [u for u in aufgerufen if str(u).startswith("http")]


def test_alle_pdf_exporte_nutzen_den_fetcher():
    """Jede Stelle, die weasyprint aufruft, gibt `lokaler_fetcher()` mit — eine neue vergisst es sonst."""
    from pathlib import Path

    app = Path(__file__).resolve().parents[2] / "app"
    ohne = []
    for datei in app.rglob("*.py"):
        for nr, zeile in enumerate(datei.read_text(encoding="utf-8").splitlines(), 1):
            if "weasyprint.HTML(" in zeile and "url_fetcher=lokaler_fetcher()" not in zeile:
                ohne.append(f"{datei.relative_to(app)}:{nr}")
    assert ohne == []
