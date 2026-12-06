"""Wächter der Produktseite (Päckchen BL): fremde Server im gebauten HTML, ausstehende Seiten."""

import importlib.util
from pathlib import Path

_PFAD = Path(__file__).resolve().parents[1] / "waechter.py"
_spec = importlib.util.spec_from_file_location("bl_waechter", _PFAD)
waechter = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(waechter)


def funde(tmp_path, html, css=None):
    (tmp_path / "seite").mkdir()
    (tmp_path / "seite" / "index.html").write_text(html, encoding="utf-8")
    if css is not None:
        (tmp_path / "stil.css").write_text(css, encoding="utf-8")
    return waechter.fremde_server(tmp_path)


class TestFremdeServer:
    def test_sauber(self, tmp_path):
        html = (
            '<link rel="stylesheet" href="../assets/a.css"><script src="../assets/b.js"></script>'
            '<a href="https://github.com/x">Quellcode</a><img src="bild.png">'
            '<link rel="alternate" href="https://example.org/en/">'
        )
        assert funde(tmp_path, html, css="a { background: url(../bild.png) }") == []

    def test_skript(self, tmp_path):
        assert "seite/index.html: <script src> https://cdn.example/x.js" in funde(
            tmp_path, '<script src="https://cdn.example/x.js"></script>'
        )

    def test_stylesheet_und_schrift(self, tmp_path):
        html = '<link rel="stylesheet" href="https://fonts.googleapis.com/css?family=Inter">'
        assert len(funde(tmp_path, html)) == 1

    def test_ohne_protokoll(self, tmp_path):
        assert len(funde(tmp_path, '<img src="//cdn.example/a.png">')) == 1

    def test_srcset(self, tmp_path):
        assert len(funde(tmp_path, '<img src="a.png" srcset="b.png 1x, https://x.example/c.png 2x">')) == 1

    def test_css_datei(self, tmp_path):
        css = "@font-face { src: url('https://fonts.gstatic.com/a.woff2') }"
        assert funde(tmp_path, "<p>x</p>", css=css) == ["stil.css: https://fonts.gstatic.com/a.woff2"]

    def test_style_attribut_und_block(self, tmp_path):
        html = (
            '<div style="background:url(https://x.example/a.png)"></div>'
            "<style>@import 'https://x.example/b.css';</style>"
        )
        assert len(funde(tmp_path, html)) == 2

    def test_mermaid_laedt_nach(self, tmp_path):
        # Das Theme lädt Mermaid von unpkg.com, sobald eine Seite ein Diagramm enthält.
        assert "Mermaid" in funde(tmp_path, '<pre class="mermaid"><code>graph LR</code></pre>')[0]

    def test_ohne_bau(self, tmp_path):
        assert "erst bauen" in waechter.fremde_server(tmp_path / "fehlt")[0]


class TestAusstehend:
    def test_marke(self, tmp_path):
        (tmp_path / "impressum.md").write_text("# Impressum\n", encoding="utf-8")
        (tmp_path / "datenschutz.md").write_text("<!-- AUSSTEHEND: x -->\n# D\n", encoding="utf-8")
        assert waechter.ausstehend(tmp_path) == ["datenschutz.md"]

    def test_veroeffentlichen_haelt_an(self, tmp_path, monkeypatch):
        monkeypatch.setattr(waechter, "fremde_server", lambda: [])
        monkeypatch.setattr(waechter, "flache_listen", lambda: [])
        monkeypatch.setattr(waechter, "englische_hinweise", lambda: [])
        monkeypatch.setattr(waechter, "ausstehend", lambda: ["datenschutz.md"])
        assert waechter.main([]) == 0
        assert waechter.main(["--veroeffentlichen"]) == 1


class TestListen:
    def test_unterliste_erkannt(self):
        assert waechter.hat_unterliste("- a\n  - b\n")
        assert waechter.hat_unterliste("1. a\n\n   1. b\n")
        assert waechter.hat_unterliste("- a\n  weiter\n  - b\n")

    def test_keine_unterliste(self):
        assert not waechter.hat_unterliste("- a\n- b\n")
        assert not waechter.hat_unterliste("Text\n\n  - eingerückt, aber in keiner Liste\n")
        # In Code zählt nichts — auch nicht in einem Block mit vier Backticks.
        assert not waechter.hat_unterliste("- a\n\n  ```yaml\n  - b\n  ```\n")
        assert not waechter.hat_unterliste("````\n- a\n  - b\n````\n")

    def _seite(self, tmp_path, quelle, html):
        docs, aus = tmp_path / "docs", tmp_path / "html"
        (docs / "user").mkdir(parents=True)
        (aus / "user" / "x").mkdir(parents=True)
        (docs / "user" / "x.md").write_text(quelle, encoding="utf-8")
        (aus / "user" / "x" / "index.html").write_text(f"<article>{html}</article>", encoding="utf-8")
        return waechter.flache_listen(docs, aus)

    def test_flach_ist_ein_fund(self, tmp_path):
        assert self._seite(tmp_path, "- a\n  - b\n", "<ul><li>a</li><li>b</li></ul>") == ["user/x.md"]

    def test_verschachtelt_ist_gut(self, tmp_path):
        assert self._seite(tmp_path, "- a\n  - b\n", "<ul><li>a<ul><li>b</li></ul></li></ul>") == []

    def test_navigation_zaehlt_nicht(self, tmp_path):
        # Listen mit Klasse (Navigation, Inhaltsverzeichnis des Themes) sind kein Beleg.
        html = '<ul><li>a<ul class="md-nav__list"><li>b</li></ul></li></ul>'
        assert self._seite(tmp_path, "- a\n  - b\n", html) == ["user/x.md"]


class TestHinweise:
    def test_englischer_titel_ist_ein_fund(self, tmp_path):
        html = '<div class="admonition important"><p class="admonition-title">Important</p></div>'
        (tmp_path / "index.html").write_text(html, encoding="utf-8")
        assert waechter.englische_hinweise(tmp_path) == ["index.html: Important"]

    def test_deutscher_titel_ist_gut(self, tmp_path):
        html = '<div class="admonition note"><p class="admonition-title">Hinweis</p></div>'
        (tmp_path / "index.html").write_text(html, encoding="utf-8")
        assert waechter.englische_hinweise(tmp_path) == []
