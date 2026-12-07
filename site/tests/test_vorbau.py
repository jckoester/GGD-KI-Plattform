"""Vorbau der Produktseite (Päckchen BL): Umschreibungen, Navigation, Vollständigkeit.

Läuft im Prüflauf mit der venv des Backends (`scripts/test.sh`, Abschnitt „Skripte“).
Geladen über den Dateipfad: `site` ist auch der Name eines Moduls der Standardbibliothek.
"""

import importlib.util
import re
from pathlib import Path

import pytest

_PFAD = Path(__file__).resolve().parents[1] / "vorbau.py"
_spec = importlib.util.spec_from_file_location("bl_vorbau", _PFAD)
vorbau = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(vorbau)

SLUGS = {"": "index", "feedback": "feedback", "chat": "chat"}


def umschreiben(text, datei="user/datenschutz.md"):
    return vorbau.links_umschreiben(text, datei, SLUGS)


class TestName:
    def test_aus_der_konfiguration(self, tmp_path):
        konfig = tmp_path / "mkdocs.yml"
        konfig.write_text("# Kommentar\nsite_name: 'Name X'\ndocs_dir: d\n", encoding="utf-8")
        assert vorbau.name_der_software(konfig) == "Name X"

    def test_fehlt(self, tmp_path):
        konfig = tmp_path / "mkdocs.yml"
        konfig.write_text("docs_dir: d\n", encoding="utf-8")
        with pytest.raises(vorbau.VorbauFehler):
            vorbau.name_der_software(konfig)

    def test_platzhalter_ueberall_auch_in_code(self):
        # Wie `mitPlattformname` in der App: Die Zitier-Beispiele stehen in Codeblöcken.
        text = "A {{plattform}} `{{plattform}}`\n```\n{{plattform}}\n```\n"
        assert vorbau.platzhalter_ersetzen(text, "N") == "A N `N`\n```\nN\n```\n"


class TestLinks:
    def test_hilfeseite(self):
        assert umschreiben("[F](/help/feedback)") == "[F](feedback.md)"
        assert umschreiben("[F](/help/chat#abschnitt)") == "[F](chat.md#abschnitt)"
        assert umschreiben("[H](/help)") == "[H](index.md)"

    def test_hilfeseite_aus_anderem_bereich(self):
        assert umschreiben("[F](/help/feedback)", "admin/budget.md") == "[F](../user/feedback.md)"

    def test_unbekannte_hilfeseite_bricht_ab(self):
        with pytest.raises(vorbau.VorbauFehler, match="unbekannte Hilfeseite"):
            umschreiben("[X](/help/gibt-es-nicht)")

    def test_bilder(self):
        assert umschreiben("![B](/help-images/chat/x.png)", "user/chat.md") == (
            "![B](../help-images/chat/x.png)"
        )

    def test_info_wird_text(self):
        text = "die [Datenschutzerklärung](/info/datenschutz) und das [Impressum](/info/impressum)"
        assert umschreiben(text) == "die Datenschutzerklärung und das Impressum"

    def test_anderer_app_pfad_bricht_ab(self):
        with pytest.raises(vorbau.VorbauFehler, match="App-Pfad /chat"):
            umschreiben("[C](/chat)")

    def test_readme_wird_index(self):
        assert umschreiben("[Ü](README.md)") == "[Ü](index.md)"
        assert umschreiben("[A](../admin/README.md#x)") == "[A](../admin/index.md#x)"

    def test_bleibt(self):
        for text in (
            "[W](werkstatt.md#a)",
            "[B](../admin/budget.md)",
            "[E](https://example.org/x)",
            "[M](mailto:a@b.de)",
            "[A](#nur-anker)",
            '[T](werkstatt.md "Titel")',
        ):
            assert umschreiben(text) == text

    def test_titel_bleibt_beim_umschreiben(self):
        assert umschreiben('[F](/help/feedback "Titel")') == '[F](feedback.md "Titel")'

    def test_code_bleibt(self):
        text = "`[C](/chat)`\n\n```\n[I](/info/x) ![B](/help-images/a.png)\n```\n"
        assert umschreiben(text) == text


class TestHinweise:
    def test_titel_wie_in_der_app(self):
        # Gleich `HINWEIS_ARTEN` in frontend/src/lib/markdown.js — sonst hießen die Kästen in App und
        # Seite verschieden.
        quelle = (vorbau.WURZEL / "frontend" / "src" / "lib" / "markdown.js").read_text(encoding="utf-8")
        app = dict(re.findall(r"^\s*(NOTE|TIP|IMPORTANT|WARNING|CAUTION): \{ name: '([^']+)'", quelle, re.M))
        assert app == vorbau.HINWEIS_TITEL

    def test_marke_bekommt_titel(self):
        text = "> [!NOTE]\n> Text\n\n> [!CAUTION]  \n> Achtung\n"
        assert vorbau.hinweise_betiteln(text) == "> [!NOTE] Hinweis\n> Text\n\n> [!CAUTION] Vorsicht\n> Achtung\n"

    def test_eingerueckt_und_verschachtelt(self):
        assert vorbau.hinweise_betiteln("- Punkt\n\n  > [!TIP]\n  > x\n") == "- Punkt\n\n  > [!TIP] Tipp\n  > x\n"

    def test_code_bleibt(self):
        text = "```\n> [!NOTE]\n```\n\n`> [!NOTE]`\n"
        assert vorbau.hinweise_betiteln(text) == text

    def test_ganzer_vorbau_ohne_marke_ohne_titel(self, tmp_path):
        vorbau.vorbau(tmp_path / "docs")
        marke = re.compile(r"^[ \t>]*\[!(?:NOTE|TIP|IMPORTANT|WARNING|CAUTION)\][ \t]*$", re.M)
        for datei in (tmp_path / "docs").rglob("*.md"):
            assert not marke.findall(_nur_text(datei.read_text(encoding="utf-8"))), datei


class TestCodebloecke:
    def test_vier_backticks_umschliessen_drei(self):
        text = "a\n````markdown\n```mermaid\ngraph LR\n```\n````\nb\n"
        bloecke = vorbau.codebloecke(text)
        assert len(bloecke) == 1
        assert bloecke[0][2:] == ("````", "markdown")
        assert text[bloecke[0][0]:bloecke[0][1]].endswith("````\n")

    def test_backtick_in_info_ist_kein_zaun(self):
        assert vorbau.codebloecke("in Code/```-Blöcken `x`\n") == []
        assert vorbau.codebloecke("```a`b\n[x](/chat)\n```\n")[0][3] == ""

    def test_ohne_schluss_bis_zum_ende(self):
        text = "a\n~~~\nx\n"
        assert vorbau.codebloecke(text) == [(2, len(text), "~~~", "")]

    def test_links_in_verschachteltem_code_bleiben(self):
        text = "````\n```\n[C](/chat)\n```\n````\n"
        assert umschreiben(text) == text


class TestDiagramme:
    def test_finden(self):
        text = "x\n\n```mermaid\ngraph LR\n  A-->B\n```\n\ny\n"
        (anfang, ende, quelle), = vorbau.diagramme_finden(text)
        assert quelle == "graph LR\n  A-->B"
        assert text[anfang:ende] == "```mermaid\ngraph LR\n  A-->B\n```\n"

    def test_eingerueckt_in_liste(self):
        text = "- Punkt\n\n    ```mermaid\n    graph LR\n      A-->B\n    ```\n"
        assert vorbau.diagramme_finden(text)[0][2] == "graph LR\n  A-->B"

    def test_beispiel_in_code_ist_kein_diagramm(self):
        assert vorbau.diagramme_finden("````\n```mermaid\ngraph LR\n```\n````\n") == []

    def test_ersetzen_rendert_svg(self):
        # Braucht node und frontend/node_modules (Pele) — wie der Prüflauf ohnehin.
        texte = {"a.md": "# A\n\n```mermaid\ngraph LR\n  A-->B\n```\n\nText\n", "b.md": "# B\n"}
        neu = vorbau.diagramme_ersetzen(texte)
        assert neu["b.md"] == "# B\n"
        zeile = next(z for z in neu["a.md"].splitlines() if z.startswith("<figure"))
        assert zeile.startswith('<figure class="diagramm" markdown="0"><svg')
        assert zeile.endswith("</svg></figure>")
        assert "```" not in neu["a.md"]

    def test_diagramm_in_liste_bleibt_eingerueckt(self):
        texte = {"a.md": "- Punkt\n\n  ```mermaid\n  graph LR\n    A-->B\n  ```\n\n  weiter im Punkt\n"}
        zeile = next(z for z in vorbau.diagramme_ersetzen(texte)["a.md"].splitlines() if "<figure" in z)
        assert zeile.startswith('  <figure class="diagramm"')

    def test_fehlerhaftes_diagramm_bricht_ab(self):
        with pytest.raises(vorbau.VorbauFehler, match="Diagramm 1"):
            vorbau.diagramme_rendern(["das ist kein diagramm"])


class TestNavigation:
    def test_nutzen_aus_hilfe_yaml(self):
        eintraege = vorbau.hilfe_eintraege()
        nav = vorbau.nav_nutzen(eintraege)["nav"]
        assert nav[0] == "index.md"
        gruppen = [next(iter(g)) for g in nav[1:]]
        # Reihenfolge der Gruppen = die ihres ersten Eintrags in hilfe.yaml.
        erwartet = list(dict.fromkeys(e["gruppe"] for e in eintraege if e["file"] != "README"))
        assert gruppen == erwartet
        dateien = [next(iter(s.values())) for g in nav[1:] for s in next(iter(g.values()))]
        assert dateien == [f"{e['file']}.md" for e in eintraege if e["file"] != "README"]

    def test_reihenfolge_nach_readme(self, tmp_path):
        for name in ("a.md", "b.md", "c.md"):
            (tmp_path / name).write_text("# x\n", encoding="utf-8")
        (tmp_path / "README.md").write_text("[C](c.md) und [A](a.md) und wieder [C](c.md)\n", encoding="utf-8")
        assert vorbau.nav_nach_readme(tmp_path)["nav"] == ["index.md", "c.md", "a.md", "b.md"]

    def test_gruppen_aus_zwischenueberschriften(self, tmp_path):
        for name in ("a.md", "b.md", "c.md", "d.md", "e.md"):
            (tmp_path / name).write_text("# x\n", encoding="utf-8")
        (tmp_path / "README.md").write_text(
            "# R\n\n[E](e.md) vorab\n\n## Inhaltsverzeichnis\n\n### Zwei\n\n- [C](c.md)\n- [A](a.md)\n\n"
            "### Eins\n\n- [B](b.md)\n- [Fremd](../x/y.md)\n- [A nochmal](a.md)\n",
            encoding="utf-8",
        )
        assert vorbau.nav_nach_readme(tmp_path)["nav"] == [
            "index.md", "e.md", {"Zwei": ["c.md", "a.md"]}, {"Eins": ["b.md"]}, "d.md",
        ]
        assert vorbau.nicht_eingeordnet(tmp_path) == ["d.md", "e.md"]

    def test_jede_seite_von_betrieb_und_entwicklung_in_einer_gruppe(self):
        # Eine neue Seite gehört in eine Gruppe des Inhaltsverzeichnisses ihrer README.md — sonst
        # hängt sie ungeordnet am Ende der Navigation.
        for bereich in ("admin", "dev"):
            assert vorbau.nicht_eingeordnet(vorbau.DOCS / bereich) == [], bereich

    def test_ohne_readme(self, tmp_path):
        for name in ("b.md", "a.md"):
            (tmp_path / name).write_text("# x\n", encoding="utf-8")
        assert vorbau.nav_nach_readme(tmp_path)["nav"] == ["a.md", "b.md"]

    def test_wurzel_nur_vorhandene_einstiege(self, tmp_path):
        (tmp_path / "unterrichten.md").write_text("# U\n", encoding="utf-8")
        nav = vorbau.nav_wurzel(tmp_path)["nav"]
        assert nav[0] == "index.md"
        assert nav[1] == {"Unterrichten": "unterrichten.md"}
        assert nav[-2:] == [vorbau.NAV_DOKU, vorbau.NAV_MITENTWICKELN]
        assert len(nav) == 4

    def test_wurzel_reihenfolge_der_einstiege(self, tmp_path):
        for _, datei in vorbau.EINSTIEGE:
            (tmp_path / datei).write_text("# x\n", encoding="utf-8")
        titel = [next(iter(e)) for e in vorbau.nav_wurzel(tmp_path)["nav"][1:-2]]
        assert titel == ["Lernen", "Unterrichten", "Verantworten", "Betreiben"]

    def test_verzeichnis_nennt_alle_seiten(self):
        eintraege = vorbau.hilfe_eintraege()
        text = vorbau.verzeichnis(eintraege)
        for e in eintraege:
            if e["file"] != "README":
                assert f"]({e['file']}.md)" in text
        assert "*(Lehrkräfte)*" in text


class TestGanzerVorbau:
    def test_mit_entwuerfen(self, tmp_path):
        vorbau.vorbau(tmp_path / "docs", entwuerfe=True)
        for _, datei in vorbau.EINSTIEGE:
            assert (tmp_path / "docs" / datei).exists(), datei

    @pytest.fixture(scope="class")
    def ziel(self, tmp_path_factory):
        ziel = tmp_path_factory.mktemp("bl") / "docs"
        vorbau.vorbau(ziel)
        return ziel

    def test_alle_seiten_da(self, ziel):
        for bereich in vorbau.BEREICHE:
            for quelle in (vorbau.DOCS / bereich).glob("*.md"):
                assert (ziel / bereich / vorbau.seitenname(quelle.name)).exists(), quelle

    def test_kein_readme_und_keine_yaml(self, ziel):
        assert not list(ziel.rglob("README.md"))
        assert not list(ziel.rglob("hilfe.yaml"))

    def test_kein_app_pfad_mehr(self, ziel):
        # Der Kern des Vorbaus: Auf der Seite gibt es `/help`, `/info`, `/help-images` nicht.
        # In Code dürfen App-Pfade stehen (Seiten, die sie erklären).
        for datei in ziel.rglob("*.md"):
            rest = re.findall(r"\]\((/[^)]*)\)", _nur_text(datei.read_text(encoding="utf-8")))
            assert not rest, f"{datei}: {rest}"

    def test_kein_diagramm_mehr_als_mermaid(self, ziel):
        # Sonst lüde das Theme Mermaid von unpkg.com nach.
        for datei in ziel.rglob("*.md"):
            assert vorbau.diagramme_finden(datei.read_text(encoding="utf-8")) == [], datei

    def test_katex_kopiert(self, ziel):
        for teil in vorbau.KATEX_DATEIEN:
            assert (ziel / "assets" / "katex" / teil).exists(), teil

    def test_platzhalter_nur_noch_in_dev(self, ziel):
        for datei in ziel.rglob("*.md"):
            if "{{plattform}}" in datei.read_text(encoding="utf-8"):
                assert datei.parent.name == "dev", datei

    def test_hinweis_auf_duzen(self, ziel):
        uebersicht = (ziel / "user" / "index.md").read_text(encoding="utf-8")
        assert "duzt" in uebersicht
        assert "<!-- verzeichnis -->" not in uebersicht

    def test_ohne_entwuerfe_keine_einstiege(self, ziel):
        # F5/F6: Was in `entwuerfe/` liegt, wird nicht veröffentlicht — auch nicht als Datei.
        for _, datei in vorbau.EINSTIEGE:
            if not (vorbau.SEITEN / datei).exists():
                assert not (ziel / datei).exists(), datei

    def test_impressum_und_datenschutz_ausserhalb_der_navigation(self, ziel):
        for datei in ("impressum.md", "datenschutz.md"):
            assert (ziel / datei).exists()
            assert datei not in (ziel / ".nav.yml").read_text(encoding="utf-8")

    def test_navigation_geschrieben(self, ziel):
        for verzeichnis in ("", "user", "admin", "dev", "runbooks"):
            assert (ziel / verzeichnis / ".nav.yml").exists(), verzeichnis


def _nur_text(text: str) -> str:
    """Alles außer Code."""
    teile = []
    vorbau.ausser_code(text, lambda t: teile.append(t) or t)
    return "".join(teile)


class TestSymbole:
    """`{{symbol:…}}` aus der Hilfe (Hilfe-Durchsicht D, Schritt 7) — Liste aus der App."""

    def test_liest_die_liste_der_app(self):
        symbole = vorbau.symbole_lesen()
        assert set(symbole) == {"voll", "teil", "bereich", "fehlt"}
        assert symbole["voll"][0] == "eingetragen"
        assert "<path" in symbole["voll"][1]

    def test_ersetzt_ausser_code(self):
        symbole = vorbau.symbole_lesen()
        text = vorbau.symbole_ersetzen("Stand {{symbol:fehlt}} und `{{symbol:fehlt}}`", symbole)
        assert 'aria-label="fehlt"' in text and "<svg" in text
        assert "`{{symbol:fehlt}}`" in text

    def test_unbekannt_bleibt(self):
        assert vorbau.symbole_ersetzen("{{symbol:x}}", {}) == "{{symbol:x}}"
