"""Unit-Tests: Curriculum als DOCX/ODT (0.39, Päckchen K, Plan F4). Nur mit Pandoc."""
import io
import json
import subprocess
import zipfile

import pytest

from app.context.curriculum_export import render_curriculum_office
from app.export import pandoc
from app.export.templates import vorlage

pytestmark = pytest.mark.skipif(not pandoc.pandoc_available(), reason="pandoc nicht installiert")

_U = "11111111-1111-1111-1111-111111111111"


def _baum(eintraege=None) -> dict:
    if eintraege is None:
        eintraege = [{
            "ik": [{"node_id": "ik1", "nr": "3.1.1", "partiell": True}],
            "pk": [{"node_id": "pk1", "pk_id": "PK_1"}],
            "konkretisierung": "- Zahlenstrahl\n- Formel $\\frac{a}{b}$",
            "hinweise": f"Siehe @[BNE](lp:{_U}) und #[3.1.2](ik:{_U})",
            "material": f"AB @[Bruchstreifen](node:{_U})",
        }]
    return {
        "title": "Mathematik Klasse 7",
        "metadata": {"schulart": "Gymnasium", "jahrgangsstufe": "7", "bp_version": "2016"},
        "kapitel": [{"title": "Rationale Zahlen", "metadata": {"std": "12"}, "lernsequenzen": [{
            "title": "Brüche vergleichen", "metadata": {"std": "4", "eintraege": eintraege},
            "ik_refs": [{"node_id": "ik1", "title": "3.1.1 die Zahl \\(\\pi\\) als Verhältnis"}],
            "pk_refs": [{"node_id": "pk1", "title": "2.1 Begründen"}],
        }]}],
    }


async def _docx(baum) -> bytes:
    return await render_curriculum_office(None, baum, "docx", reference_doc=vorlage("docx"))


def _klartext(data: bytes) -> str:
    return subprocess.run(["pandoc", "-f", "docx", "-t", "plain", "--wrap=none"], input=data,
                          capture_output=True, check=True).stdout.decode()


@pytest.mark.parametrize("fmt", ["docx", "odt"])
async def test_liefert_datei(fmt):
    data = await render_curriculum_office(None, _baum(), fmt, reference_doc=vorlage(fmt))
    assert data[:2] == b"PK"


async def test_aufbau_wie_im_pdf():
    text = _klartext(await _docx(_baum()))
    for erwartet in ("Mathematik Klasse 7", "Gymnasium | Kl. 7 | BP 2016", "Rationale Zahlen (12 Std.)",
                     "Brüche vergleichen (4 Std.)", "Konkretisierung", "Hinweise & Material",
                     "2.1 Begründen", "(T)", "Zahlenstrahl", "BNE", "3.1.2", "Bruchstreifen"):
        assert erwartet in text, erwartet
    assert "lp:" not in text and "node:" not in text, "Verweise erscheinen mit Beschriftung, ohne Kennung"


async def test_formeln_aus_titel_und_konkretisierung_als_word_formel():
    xml = zipfile.ZipFile(io.BytesIO(await _docx(_baum()))).read("word/document.xml").decode()
    assert xml.count("<m:oMath>") == 2   # \(\pi\) im IK-Titel, \frac in der Konkretisierung


async def test_lernsequenz_ohne_eintraege():
    assert "(keine Einträge)" in _klartext(await _docx(_baum(eintraege=[])))


async def test_spaltenbreiten_wie_im_pdf():
    ast = json.loads(subprocess.run(["pandoc", "-f", "docx", "-t", "json"], input=await _docx(_baum()),
                                    capture_output=True, check=True).stdout)
    t = next(b for b in ast["blocks"] if b["t"] == "Table")
    breiten = [s[1]["c"] for s in t["c"][2]]
    assert [round(b / sum(breiten), 2) for b in breiten] == [0.24, 0.28, 0.26, 0.22]


@pytest.mark.parametrize("fmt, eintrag, merkmal", [
    ("docx", "word/document.xml", '<w:pgSz w:w="16838" w:h="11906" w:orient="landscape" />'),
    # Einzeln geprüft: Reihenfolge und Leerraum der Attribute hängen an der Pandoc-Fassung.
    ("odt", "styles.xml", ('fo:page-width="29.7cm"', 'fo:page-height="21cm"',
                           'style:print-orientation="landscape"')),
])
async def test_querformat_mit_linien(fmt, eintrag, merkmal):
    """Jan, 11.11.2026: Curricula im Querformat, Tabellen mit Linien."""
    data = await render_curriculum_office(None, _baum(), fmt, reference_doc=vorlage(fmt))
    z = zipfile.ZipFile(io.BytesIO(data))
    xml = z.read(eintrag).decode()
    for m in (merkmal,) if isinstance(merkmal, str) else merkmal:
        assert m in xml
    linien = z.read("word/document.xml" if fmt == "docx" else "content.xml").decode()
    assert ("<w:tblBorders>" if fmt == "docx" else "0.5pt solid") in linien


# ── 0.44 (AQ, Schritt 5) ─────────────────────────────────────────────────────


def _mit_begriffen() -> dict:
    return _baum([{
        "konkretisierung": "Redoxreihe",
        "begriffe": [{"name": "Oxidation", "fassung": "Elektronen"}, {"name": "Reduktion"}],
        "fachmethoden": [{"name": "Titration"}],
        "hinweise": f"Grenzwert $\\lim x$ siehe @[BNE](lp:{_U})",
        "material": "Tabelle $\\vert x \\vert$",
    }])


async def test_begriffe_und_fachmethoden_als_zeilen():
    text = _klartext(await _docx(_mit_begriffen()))
    assert "Begriffe: Oxidation (Elektronen), Reduktion" in text
    assert "Fachmethoden: Titration" in text


async def test_formeln_in_hinweisen_und_material_als_word_formel():
    """Nebenbefund aus Schritt 0: TeX stand als Quelltext in „Hinweise & Material“."""
    data = await _docx(_mit_begriffen())
    xml = zipfile.ZipFile(io.BytesIO(data)).read("word/document.xml").decode()
    assert xml.count("<m:oMath>") == 2
    text = _klartext(data)
    assert "\\lim" not in text and "\\vert" not in text
    assert "BNE" in text and "siehe" in text, "der Verweis hinter der Formel bleibt"


async def test_ohne_formel_bleibt_der_hinweis_klartext():
    """Nur Stücke mit Formel gehen durch Pandoc — `*` bleibt sonst ein Stern."""
    text = _klartext(await _docx(_baum([{"hinweise": "Punkte *a* und *b*", "material": ""}])))
    assert "*a*" in text


async def test_entwurf_mit_vermerk_veroeffentlichtes_ohne():
    """0.45: Ein Entwurf trägt „Entwurf, Stand …“ unter dem Titel."""
    assert "Entwurf, Stand" in _klartext(await _docx({**_baum(), "status": "draft"}))
    assert "Entwurf" not in _klartext(await _docx({**_baum(), "status": "active"}))


# ── 0.46 (AP Teil B, Schritt 4): Rahmen ──────────────────────────────────────


async def test_rahmen_vor_dem_ersten_kapitel():
    baum = _baum()
    baum["metadata"] = {**baum["metadata"], "rahmen": {
        "wochenstunden": {"7": 2}, "lehrwerk": "Lambacher Schweizer", "beschluesse": "- Mathe-Känguru"}}
    data = await _docx(baum)
    text = _klartext(data)
    assert text.index("Rahmen") < text.index("Rationale Zahlen")
    assert "Wochenstunden: Kl. 7: 2 — verplanbar: 60 Std." in text
    assert "Lambacher Schweizer" in text and "Mathe-Känguru" in text
    ast = json.loads(subprocess.run(["pandoc", "-f", "docx", "-t", "json"], input=data,
                                    capture_output=True, check=True).stdout)
    assert any(b["t"] == "BulletList" for b in ast["blocks"]), "Textfelder sind Markdown"


async def test_ohne_rahmen_kein_abschnitt():
    assert "Rahmen" not in _klartext(await _docx(_baum()))


def test_ik_texte_mit_querverweisen():
    """AY Teil 1 (F7): Fächer der Querverweise kompakt hinter dem Titel, nach „(T)“."""
    from app.context.curriculum_export import _ik_pk_texte

    e = {"ik": [{"node_id": "a", "nr": "3.1.1", "partiell": True}, {"node_id": "b", "nr": "3.1.2"}]}
    ls = {"ik_refs": [{"node_id": "a", "title": "3.1.1 Zahlen"}]}
    iks, _ = _ik_pk_texte(e, ls, {"a": "↔ PH"})
    assert iks == ["3.1.1 Zahlen (T) ↔ PH", "3.1.2"]


async def test_absprachen_unter_dem_kapitel(monkeypatch):
    """AY Teil 2 (F7): die eigenen Absprachen kompakt unter der Kapitelüberschrift."""
    from app.context import curriculum_export

    baum = _baum()
    baum["kapitel"][0]["id"] = "k1"

    async def _zeilen(db, tree):
        return {"k1": ["Physik · Dichte — kommt vorher: Bruchrechnung zuerst"]}

    monkeypatch.setattr(curriculum_export, "export_zeilen", _zeilen)
    text = _klartext(await _docx(baum))
    assert "Absprache: Physik · Dichte — kommt vorher: Bruchrechnung zuerst" in text
    assert text.index("Rationale Zahlen") < text.index("Absprache:") < text.index("Brüche vergleichen")


def test_bereiche_in_derselben_spalte():
    """0.74 (BR): ganze Bereiche mit Titel und Marke „(Bereich)“, IK- bzw. PK-Spalte."""
    from app.context.curriculum_export import _ik_pk_texte

    e = {"ik": [], "pk": [], "bereiche": [{"node_id": "b1", "nr": "3.2.1.1", "art": "ik"},
                                          {"node_id": "b2", "nr": "2.1", "art": "pk"}]}
    ls = {"bereich_refs": [{"node_id": "b1", "title": "3.2.1.1 Stoffe", "nr": "3.2.1.1", "art": "ik"}]}
    assert _ik_pk_texte(e, ls) == (["3.2.1.1 Stoffe (Bereich)"], ["2.1 (Bereich)"])
