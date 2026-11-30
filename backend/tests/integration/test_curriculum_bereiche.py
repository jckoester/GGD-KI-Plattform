"""Ganze Kompetenzbereiche im Curriculum-Import (0.74, Päckchen BR, Schritt 1).

Beispielcurricula verweisen oft auf ein BP-Kapitel („3.2.1.1“) oder eine PK-Gruppe („2.1“)
statt auf einzelne Kompetenzen. Bis 0.73 gingen diese Verweise mit „IK … nicht gefunden“
verloren. Jetzt werden sie als Bereich verknüpft (`eintraege[].bereiche`), nicht aufgefächert.
"""
import uuid

import pytest_asyncio
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.context.schemas import (
    CurriculumDraftConfirmed,
    CurriculumDraftEntry,
    CurriculumDraftKapitel,
    CurriculumDraftLernsequenz,
)
from app.context.service import import_curriculum_from_draft, load_curriculum_tree, resolve_bereich_node
from app.db.models import ContextEdge, ContextNode

V2, V3 = "2016.V2", "2016.V3"
BP_ID = "BP2016BW_ALLG_GYM_CH_BEREICHTEST.V2"


@pytest_asyncio.fixture
async def db(db_session, monkeypatch):
    async def _flush():
        await db_session.flush()

    monkeypatch.setattr(db_session, "commit", _flush)
    return db_session


def _knoten(subject_id, typ, titel, meta, status="active"):
    return ContextNode(
        id=uuid.uuid4(), category="knowledge", content_type=typ, title=titel, status=status,
        owner_pseudonym="system", read_scope="global", write_scope="school", subject_id=subject_id,
        metadata_=meta, bp_version=meta.get("bp_version", ""),
    )


@pytest_asyncio.fixture
async def welt(db: AsyncSession):
    subject_id = (await db.execute(sa.text(
        "INSERT INTO subjects (slug, name, fach_code) VALUES ('chemie', 'Chemie', 'CH') "
        "ON CONFLICT (slug) DO UPDATE SET fach_code = EXCLUDED.fach_code RETURNING id"))).fetchone()[0]
    k = {
        "fachplan": _knoten(subject_id, "fachplan", "Gymnasium - Chemie", {"bp_id": BP_ID, "bp_version": V2}),
        "kapitel": _knoten(subject_id, "leitidee", "3.2.1 Stoffe und Teilchen", {"nr": "3.2.1", "bp_version": V2}),
        "bereich": _knoten(subject_id, "leitidee", "3.2.1.1 Stoffe und ihre Eigenschaften",
                           {"nr": "3.2.1.1", "bp_version": V2}),
        "bereich_v3": _knoten(subject_id, "leitidee", "3.2.1.1 Stoffe und ihre Eigenschaften",
                              {"nr": "3.2.1.1", "bp_version": V3}),
        "nur_v3": _knoten(subject_id, "leitidee", "3.2.9 Nur in V3", {"nr": "3.2.9", "bp_version": V3}),
        # Wie die Bereiche aus dem PDF-Import (E1, F2): Nummer nur im Titel.
        "ohne_nr": _knoten(subject_id, "leitidee", "3.2.2.1 Qualitative Aspekte", {"bp_version": V2}),
        "ik": _knoten(subject_id, "ik_kompetenz", "CH IK 3.2.1.1(1)",
                      {"kompetenz_nr": "3.2.1.1(1)", "bp_version": V2}),
        "pk_gruppe": _knoten(subject_id, "pk_gruppe", "2.1 Erkenntnisgewinnung", {"nr": "2.1", "bp_version": V2}),
        "pk": _knoten(subject_id, "pk_kompetenz", "CH PK 2.1.1", {"kompetenz_nr": "2.1.1", "bp_version": V2}),
    }
    db.add_all(k.values())
    await db.flush()
    return {"subject_id": subject_id, **k}


def _entwurf(*eintraege: CurriculumDraftEntry) -> CurriculumDraftConfirmed:
    return CurriculumDraftConfirmed(
        schule="Test-Schule", fach_code="CH", fach="Chemie", schulart="Gymnasium", jahrgangsstufe="8",
        fachplan_id=None, bp_id=BP_ID, bp_version=V2,
        kapitel=[CurriculumDraftKapitel(titel="Stoffe", reihenfolge=1, lernsequenzen=[
            CurriculumDraftLernsequenz(bp_titel="Eigenschaften", reihenfolge=1, eintraege=list(eintraege))])],
    )


async def _import(db, *eintraege):
    cid, stats = await import_curriculum_from_draft(db, _entwurf(*eintraege), "lk-br")
    tree = await load_curriculum_tree(db, cid)
    ls = tree["kapitel"][0]["lernsequenzen"][0]
    kanten = {(e.to_node_id, e.relation) for e in (await db.execute(
        sa.select(ContextEdge).where(ContextEdge.from_node_id == ls["id"]))).scalars()}
    return stats, ls, kanten


async def test_ik_nummer_eines_bereichs_wird_bereich(db, welt):
    stats, ls, kanten = await _import(db, CurriculumDraftEntry(ik=[{"nr": "3.2.1.1"}]))
    e = ls["metadata"]["eintraege"][0]
    assert e["ik"] == []
    assert e["bereiche"] == [{"node_id": str(welt["bereich"].id), "nr": "3.2.1.1", "art": "ik"}]
    assert (welt["bereich"].id, "references") in kanten
    assert not any("3.2.1.1" in w for w in stats.warnings)
    assert any("3.2.1.1 ist ein ganzer Bereich" in h for h in stats.hinweise)
    assert ls["ik_refs"] == []          # der Bereich ist keine Kompetenz


async def test_beide_ebenen_eines_bp_kapitels(db, welt):
    _, ls, _ = await _import(db, CurriculumDraftEntry(ik="3.2.1, 3.2.1.1"))
    assert [b["nr"] for b in ls["metadata"]["eintraege"][0]["bereiche"]] == ["3.2.1", "3.2.1.1"]


async def test_einzelne_kompetenz_bleibt_kompetenz(db, welt):
    stats, ls, _ = await _import(db, CurriculumDraftEntry(ik=[{"nr": "3.2.1.1(1)", "partiell": True}]))
    e = ls["metadata"]["eintraege"][0]
    assert e["ik"][0]["node_id"] == str(welt["ik"].id) and "bereiche" not in e
    assert stats.hinweise == []


async def test_pk_gruppe_wird_bereich(db, welt):
    stats, ls, kanten = await _import(db, CurriculumDraftEntry(pk=["2.1", {"id": "2.1.1"}]))
    e = ls["metadata"]["eintraege"][0]
    assert [p["pk_id"] for p in e["pk"]] == ["2.1.1"]
    assert e["bereiche"] == [{"node_id": str(welt["pk_gruppe"].id), "nr": "2.1", "art": "pk"}]
    assert (welt["pk_gruppe"].id, "develops") in kanten
    assert any("PK 2.1 ist ein ganzer Bereich" in h for h in stats.hinweise)


async def test_ausdruecklich_mit_und_ohne_art(db, welt):
    stats, ls, _ = await _import(db, CurriculumDraftEntry(
        bereiche=[{"nr": "3.2.1.1", "art": "ik"}, {"nr": "2.1"}, {"nr": "2.1", "art": "ik"}]))
    bereiche = ls["metadata"]["eintraege"][0]["bereiche"]
    assert [(b["nr"], b["art"]) for b in bereiche] == [("3.2.1.1", "ik"), ("2.1", "pk")]
    assert any("Bereich 2.1 nicht gefunden" in w for w in stats.warnings)    # 2.1 ist kein IK-Bereich
    assert stats.hinweise == []         # ausdrücklich geschrieben, nichts anders gelesen


async def test_doppelt_genannt_einmal_verknuepft(db, welt):
    _, ls, _ = await _import(db, CurriculumDraftEntry(ik="3.2.1.1", bereiche=[{"nr": "3.2.1.1"}]))
    assert len(ls["metadata"]["eintraege"][0]["bereiche"]) == 1


async def test_nur_in_der_fassung_des_curriculums(db, welt):
    stats, ls, _ = await _import(db, CurriculumDraftEntry(ik="3.2.9"))
    assert "bereiche" not in ls["metadata"]["eintraege"][0]
    assert any("IK 3.2.9 nicht gefunden" in w for w in stats.warnings)
    assert await resolve_bereich_node(db, welt["subject_id"], "3.2.1.1", "ik", V3) == welt["bereich_v3"].id


async def test_nummer_aus_dem_titel(db, welt):
    assert await resolve_bereich_node(db, welt["subject_id"], "3.2.2.1", "ik", V2) == welt["ohne_nr"].id
    assert await resolve_bereich_node(db, welt["subject_id"], "3.2.2", "ik", V2) is None


async def test_vorschau_meldet_hinweis_nicht_warnung(db, welt):
    """Die Vorschau (`durchlauf`) trägt den Hinweis getrennt von den Warnungen."""
    import yaml

    from app.auth.jwt import JwtPayload
    from app.context.curriculum_yaml import durchlauf

    admin = JwtPayload(sub="br-admin", roles=["teacher", "admin"], grade=None, jti="j", iat=0, exp=9999999999)
    roh = yaml.safe_dump({
        "schule": "S", "fach_code": "CH", "schulart": "Gymnasium", "jahrgangsstufe": "8", "bp_id": BP_ID,
        "bp_version": V2, "kapitel": [{"titel": "Stoffe", "lernsequenzen": [
            {"bp_titel": "Eigenschaften", "eintraege": [{"ik": [{"nr": "3.2.1.1"}], "pk": [{"id": "2.1"}]}]}]}],
    }, allow_unicode=True)
    aus = await durchlauf(db, roh, admin)
    assert aus["ok"], aus["fehler"]
    assert len(aus["hinweise"]) == 2 and not any("nicht gefunden" in w for w in aus["warnungen"])


async def test_hin_und_zurueck(db, welt):
    """Export → YAML → Import ergibt dieselben Bereiche; der Export schreibt `bereiche`."""
    import yaml

    from app.context.curriculum_export import build_curriculum_export_dict
    from app.context.curriculum_yaml import einlesen

    cid, _ = await import_curriculum_from_draft(db, _entwurf(CurriculumDraftEntry(
        ik="3.2.1.1(1), 3.2.1.1", pk=["2.1"])), "lk-br")
    tree = await load_curriculum_tree(db, cid)
    ls = tree["kapitel"][0]["lernsequenzen"][0]
    assert {(r["nr"], r["art"], r["title"]) for r in ls["bereich_refs"]} == {
        ("3.2.1.1", "ik", "3.2.1.1 Stoffe und ihre Eigenschaften"), ("2.1", "pk", "2.1 Erkenntnisgewinnung")}

    daten = await build_curriculum_export_dict(db, tree)
    e = daten["kapitel"][0]["lernsequenzen"][0]["eintraege"][0]
    assert e["bereiche"] == [{"nr": "3.2.1.1", "art": "ik"}, {"nr": "2.1", "art": "pk"}]
    assert [i["nr"] for i in e["ik"]] == ["3.2.1.1(1)"] and e["pk"] == []

    p = einlesen(yaml.safe_dump(daten, allow_unicode=True, sort_keys=False))
    assert p.ok, p.fehler
    p.entwurf.schule = "Zweite Schule"           # anderer Import-Schlüssel, neues Curriculum
    cid2, stats = await import_curriculum_from_draft(db, p.entwurf, "lk-br")
    ls2 = (await load_curriculum_tree(db, cid2))["kapitel"][0]["lernsequenzen"][0]
    assert ls2["metadata"]["eintraege"][0]["bereiche"] == ls["metadata"]["eintraege"][0]["bereiche"]
    assert stats.hinweise == [] and not stats.warnings


# ── Abdeckung (Schritt 3, F4) ────────────────────────────────────────────────

@pytest_asyncio.fixture
async def band(db, welt):
    """Weitere IK und PK, alle mit `part_of` unter ihren Bereich."""
    from app.db.models import ContextEdge as Kante

    sid = welt["subject_id"]
    k = {
        "ik2": _knoten(sid, "ik_kompetenz", "CH IK 3.2.1.1(2)", {"kompetenz_nr": "3.2.1.1(2)", "bp_version": V2}),
        "ik3": _knoten(sid, "ik_kompetenz", "CH IK 3.2.1.2(1)", {"kompetenz_nr": "3.2.1.2(1)", "bp_version": V2}),
        "bereich2": _knoten(sid, "leitidee", "3.2.1.2 Teilchen", {"nr": "3.2.1.2", "bp_version": V2}),
        "pk2": _knoten(sid, "pk_kompetenz", "CH PK 2.1.2", {"kompetenz_nr": "2.1.2", "bp_version": V2}),
    }
    db.add_all(k.values())
    await db.flush()
    for kind, eltern in ((welt["ik"], welt["bereich"]), (k["ik2"], welt["bereich"]), (k["ik3"], k["bereich2"]),
                         (welt["bereich"], welt["kapitel"]), (k["bereich2"], welt["kapitel"]),
                         (welt["pk"], welt["pk_gruppe"]), (k["pk2"], welt["pk_gruppe"])):
        db.add(Kante(from_node_id=kind.id, to_node_id=eltern.id, relation="part_of"))
    await db.flush()
    return k


async def _abdeckung(db, *eintraege):
    from app.context.curriculum_abdeckung import abdeckung

    cid, _ = await import_curriculum_from_draft(db, _entwurf(*eintraege), "lk-br")
    return cid, await abdeckung(db, await load_curriculum_tree(db, cid))


def _zustaende(a, teil="ik"):
    return {k["nr"]: k for g in a[teil]["gruppen"] for k in g["kompetenzen"]}


async def test_abdeckung_ueber_den_bereich_zaehlt_nicht_als_verknuepft(db, welt, band):
    _, a = await _abdeckung(db, CurriculumDraftEntry(ik="3.2.1.1(1), 3.2.1.1", pk=["2.1", "2.1.1"]))
    ik = _zustaende(a)
    assert ik["3.2.1.1(1)"]["zustand"] == "verknuepft"            # einzeln verknüpft bleibt
    assert ik["3.2.1.1(2)"]["zustand"] == "ueber_bereich"
    assert ik["3.2.1.1(2)"]["ueber_bereich"] == ["Eigenschaften"]
    assert ik["3.2.1.2(1)"]["zustand"] == "fehlt"
    assert (a["ik"]["verknuepft"], a["ik"]["ueber_bereich"], a["ik"]["fehlt"]) == (1, 1, 1)
    pk = _zustaende(a, "pk")
    assert (pk["2.1.1"]["anzahl"], pk["2.1.1"]["ueber_bereich"]) == (1, 0)
    assert (pk["2.1.2"]["anzahl"], pk["2.1.2"]["ueber_bereich"]) == (0, 1)
    assert (a["pk"]["genutzt"], a["pk"]["ueber_bereich"]) == (1, 1)
    assert a["ausserhalb"] == [] and a["fremdes_fach"] == []


async def test_abdeckung_bp_kapitel_ueber_unterbereiche(db, welt, band):
    _, a = await _abdeckung(db, CurriculumDraftEntry(ik="3.2.1"))
    assert {nr: k["zustand"] for nr, k in _zustaende(a).items()} == {
        "3.2.1.1(1)": "ueber_bereich", "3.2.1.1(2)": "ueber_bereich", "3.2.1.2(1)": "ueber_bereich"}
    assert a["ik"]["verknuepft"] == 0


async def test_abdeckung_kompakt_und_pk_der_fassung(db, welt, band):
    from app.context.curriculum_assistent import abdeckung_kompakt
    from app.context.curriculum_baender import UEBER_BEREICH, pk_abdeckung

    cid, _ = await _abdeckung(db, CurriculumDraftEntry(ik="3.2.1.1", pk=["2.1"]))
    cur = await db.get(ContextNode, cid)
    k = await abdeckung_kompakt(db, cur)
    assert sorted(k["ik"]["nur_ueber_bereich"]) == ["3.2.1.1(1)", "3.2.1.1(2)"]
    assert k["ik"]["verknuepft"] == 0
    assert sorted(k["pk"]["nur_ueber_bereich"]) == ["2.1.1", "2.1.2"] and k["pk"]["ungenutzt"] == []

    p = await pk_abdeckung(db, welt["subject_id"], V2, [cur], mit_entwuerfen=False)
    assert (p["pk"]["gefoerdert"], p["pk"][UEBER_BEREICH], p["pk"]["fehlt"]) == (0, 2, 0)


async def test_bereich_eines_fremden_fachs(db, welt, band):
    """Bereich aus einem anderen Fach: in `fremdes_fach`, und die Reparatur hängt ihn um."""
    from app.context.kompetenz_reparatur import kompetenzen_reparieren

    ph = (await db.execute(sa.text(
        "INSERT INTO subjects (slug, name, fach_code) VALUES ('physik', 'Physik', 'PH') "
        "ON CONFLICT (slug) DO UPDATE SET fach_code = EXCLUDED.fach_code RETURNING id"))).fetchone()[0]
    fremd = _knoten(ph, "leitidee", "3.2.1.1 Fremd", {"nr": "3.2.1.1", "bp_version": V2})
    db.add(fremd)
    await db.flush()
    cid, _ = await import_curriculum_from_draft(db, _entwurf(CurriculumDraftEntry(ik="3.2.1.1")), "lk-br")
    ls = (await load_curriculum_tree(db, cid))["kapitel"][0]["lernsequenzen"][0]
    knoten = await db.get(ContextNode, ls["id"])
    eintraege = knoten.metadata_["eintraege"]
    eintraege[0]["bereiche"][0]["node_id"] = str(fremd.id)          # wie ein alter Fehlgriff
    knoten.metadata_ = {**knoten.metadata_, "eintraege": eintraege}
    kante = (await db.execute(sa.select(ContextEdge).where(
        ContextEdge.from_node_id == ls["id"], ContextEdge.to_node_id == welt["bereich"].id))).scalar_one()
    kante.to_node_id = fremd.id
    await db.flush()

    from app.context.curriculum_abdeckung import abdeckung
    a = await abdeckung(db, await load_curriculum_tree(db, cid))
    assert [(f["typ"], f["nr"], f["fach"]) for f in a["fremdes_fach"]] == [("bereich", "3.2.1.1", "Physik")]

    funde = await kompetenzen_reparieren(db, curriculum_id=cid, anwenden=True)
    assert [(f.typ, f.neu_id) for f in funde] == [("bereich_ik", welt["bereich"].id)]
    ls = (await load_curriculum_tree(db, cid))["kapitel"][0]["lernsequenzen"][0]
    assert ls["metadata"]["eintraege"][0]["bereiche"][0]["node_id"] == str(welt["bereich"].id)
    assert [r["node_id"] for r in ls["bereich_refs"]] == [str(welt["bereich"].id)]


# ── Übrige Leser (Schritt 5, F6) ─────────────────────────────────────────────

async def test_relink_haengt_bereich_um(db, welt):
    """Neue Fassung: gleiche Nummer, gleicher Titel → umhängen (Eintrag und Kante)."""
    from app.context import relink

    cid, _ = await import_curriculum_from_draft(db, _entwurf(CurriculumDraftEntry(ik="3.2.1.1")), "lk-br")
    ls = (await load_curriculum_tree(db, cid))["kapitel"][0]["lernsequenzen"][0]
    refs = await relink._same_subject_refs(db, ls["id"], welt["subject_id"])
    assert refs["bereich_ik"] == [{"node_id": str(welt["bereich"].id), "nr": "3.2.1.1",
                                   "title": "3.2.1.1 Stoffe und ihre Eigenschaften"}]
    zwillinge = await relink._twin_map(db, welt["subject_id"], "leitidee", "kompetenz_nr", V3)
    d = relink._decide(refs["bereich_ik"][0], zwillinge.get("3.2.1.1"), "3.2.1.1")
    assert (d["decision"], d["new_node_id"]) == ("relink", str(welt["bereich_v3"].id))
    plan = {"items": [{"kind": "bereich_ik", "ls_id": str(ls["id"]), **d}], "target_bp_version": V3,
            "summary": {}}
    await relink.apply_relink(db, cid, plan)
    ls = (await load_curriculum_tree(db, cid))["kapitel"][0]["lernsequenzen"][0]
    assert ls["metadata"]["eintraege"][0]["bereiche"][0]["node_id"] == str(welt["bereich_v3"].id)
    assert [r["node_id"] for r in ls["bereich_refs"]] == [str(welt["bereich_v3"].id)]


async def test_querverweise_vom_bereich(db, welt):
    from app.context.querverweise import ik_ids_im_baum, querverweise

    ph = (await db.execute(sa.text(
        "INSERT INTO subjects (slug, name, fach_code) VALUES ('physik', 'Physik', 'PH') "
        "ON CONFLICT (slug) DO UPDATE SET fach_code = EXCLUDED.fach_code RETURNING id"))).fetchone()[0]
    ziel = _knoten(ph, "ik_kompetenz", "PH 3.2.1(1) Dichte", {"kompetenz_nr": "3.2.1(1)", "bp_version": V2})
    db.add(ziel)
    await db.flush()
    db.add(ContextEdge(from_node_id=welt["bereich"].id, to_node_id=ziel.id, relation="related_to"))
    await db.flush()
    cid, _ = await import_curriculum_from_draft(db, _entwurf(CurriculumDraftEntry(ik="3.2.1.1", pk=["2.1"])), "lk-br")
    tree = await load_curriculum_tree(db, cid)
    assert ik_ids_im_baum(tree) == [welt["bereich"].id]          # PK-Gruppe trägt keine Querverweise
    qv = await querverweise(db, ik_ids_im_baum(tree))
    assert [e["nr"] for e in qv[str(welt["bereich"].id)]] == ["3.2.1(1)"]


async def test_planung_zeigt_bereiche_gesondert(db, welt):
    """Im Kapitel für den Planungsassistenten: Bereiche ohne Kennung, nicht unter `kompetenzen`."""
    from app.auth.jwt import JwtPayload
    from app.chat.tools import ToolContext
    from app.planning.assistant_tools import _kapitel

    cid, _ = await import_curriculum_from_draft(db, _entwurf(CurriculumDraftEntry(ik="3.2.1.1(1), 3.2.1.1",
                                                                                  pk=["2.1"])), "lk-br")
    kap_id = (await load_curriculum_tree(db, cid))["kapitel"][0]["id"]
    lk = JwtPayload(sub="lk-br", roles=["teacher"], grade=None, jti="j", iat=0, exp=9999999999)
    ctx = ToolContext(db=db, user=lk, group_id=None, conversation_id=None)
    (ls,) = (await _kapitel(ctx, kap_id))["lernsequenzen"]
    assert [k["code"] for k in ls["kompetenzen"]] == ["3.2.1.1(1)"]
    assert sorted((b["art"], b["code"]) for b in ls["bereiche"]) == [("ik", "3.2.1.1"), ("pk", "2.1")]
    assert all("node_id" not in b for b in ls["bereiche"])


async def test_mcp_curriculum_lesen_mit_bereichen(db, welt):
    from app.auth.jwt import JwtPayload
    from app.mcp.werkzeuge import lies_curriculum

    cid, _ = await import_curriculum_from_draft(db, _entwurf(CurriculumDraftEntry(ik="3.2.1.1")), "lk-br")
    lk = JwtPayload(sub="lk-br", roles=["teacher", "admin"], grade=None, jti="j", iat=0, exp=9999999999)
    aus = await lies_curriculum(db, lk, str(cid))
    (e,) = aus["kapitel"][0]["lernsequenzen"][0]["eintraege"]
    assert e["bereiche"] == ["3.2.1.1"] and "ik" not in e


async def test_mcp_kompetenzen_nennen_die_nummer_des_bereichs(db, welt, band):
    """0.74.1: Die Übersicht in `bildungsplan_kompetenzen` nennt je Bereich seine eigene Nummer."""
    from app.auth.jwt import JwtPayload
    from app.mcp.werkzeuge import lies_kompetenzen

    for k, gruppe in ((welt["ik"], "Stoffe"), (band["ik2"], "Stoffe"), (band["ik3"], "Teilchen"),
                      (welt["pk"], "Erkenntnisgewinnung"), (band["pk2"], "Erkenntnisgewinnung")):
        k.metadata_ = {**k.metadata_, "thematische_gruppe": gruppe}
    await db.flush()
    lk = JwtPayload(sub="lk-br", roles=["teacher"], grade=None, jti="j", iat=0, exp=9999999999)
    aus = await lies_kompetenzen(db, lk, "CH", "8", V2, None, "ik")
    assert {b["bereich"]: b.get("nr") for b in aus["ik"]["bereiche"]} == {"Stoffe": "3.2.1.1", "Teilchen": "3.2.1.2"}
    assert {b["bereich"]: b.get("nr") for b in aus["pk"]["bereiche"]} == {"Erkenntnisgewinnung": "2.1"}
    detail = await lies_kompetenzen(db, lk, "CH", "8", V2, "Stoffe", "ik")
    assert [b.get("nr") for b in detail["bereiche"]] == ["3.2.1.1"]


async def test_mcp_kompetenzen_einer_kommenden_fassung(db, welt):
    """0.74.1: Eine Fassung, die erst im kommenden Schuljahr gilt (`upcoming`), findet der MCP-Server
    auf Nachfrage; ohne Angabe bleibt es bei der geltenden."""
    import pytest

    from app.auth.jwt import JwtPayload
    from app.mcp.werkzeuge import ToolError, lies_kompetenzen

    sid = welt["subject_id"]
    db.add_all([
        _knoten(sid, "ik_kompetenz", "CH IK 3.1.1(1)", {"kompetenz_nr": "3.1.1(1)", "bp_version": V3},
                status="upcoming"),
        _knoten(sid, "ik_kompetenz", "CH IK 3.1.9(1) Nur V2", {"kompetenz_nr": "3.1.9(1)", "bp_version": V2}),
    ])
    for k in (welt["bereich_v3"], welt["nur_v3"]):
        k.status = "upcoming"
    await db.flush()
    lk = JwtPayload(sub="lk-br", roles=["teacher"], grade=None, jti="j", iat=0, exp=9999999999)

    kommend = await lies_kompetenzen(db, lk, "CH", "8", V3, "alle", "ik")
    assert [k["nr"] for b in kommend["bereiche"] for k in b["kompetenzen"]] == ["3.1.1(1)"]
    assert kommend["kommende_fassungen"] == [V3] and "fassung_gilt_ab" in kommend
    assert V3 in kommend["fassungen"]

    ohne = await lies_kompetenzen(db, lk, "CH", "8", None, None, "ik")
    assert ohne["bp_version"] == V2

    with pytest.raises(ToolError, match="kommend: 2016.V3"):
        await lies_kompetenzen(db, lk, "CH", "8", "2016.V9", None, "ik")


# ── Bereiche anderer Fächer in den Hinweisen (0.74.2) ─────────────────────────

async def test_hinweis_verweist_auf_bereich_eines_anderen_fachs(db, welt):
    """`#[…](ik:BIO:3.2.3)` trifft einen ganzen Bereich der Biologie: Kante, Hin- und Rückweg;
    kein Bereich der Lernsequenz, keine Abdeckung. Andere Fassung → nicht gefunden."""
    import yaml

    from app.context.curriculum_export import build_curriculum_export_dict
    from app.context.curriculum_yaml import einlesen

    bio = (await db.execute(sa.text(
        "INSERT INTO subjects (slug, name, fach_code) VALUES ('biologie', 'Biologie', 'BIO') "
        "ON CONFLICT (slug) DO UPDATE SET fach_code = EXCLUDED.fach_code RETURNING id"))).fetchone()[0]
    bio_bereich = _knoten(bio, "leitidee", "3.2.3 Zelle", {"nr": "3.2.3", "bp_version": V2})
    bio_ik = _knoten(bio, "ik_kompetenz", "BIO 3.2.3(1)", {"kompetenz_nr": "3.2.3(1)", "bp_version": V2})
    db.add_all([bio_bereich, bio_ik])
    await db.flush()

    cid, stats = await import_curriculum_from_draft(db, _entwurf(CurriculumDraftEntry(
        ik="3.2.1.1(1)", hinweise="Siehe #[Biologie 3.2.3](ik:BIO:3.2.3), #[Zellen](ik:BIO:3.2.3(1)) "
                                  "und #[V3](ik:BIO:3.9.9)")), "lk-br")
    assert [w for w in stats.warnings if "BIO:3.9.9" in w]
    assert not [w for w in stats.warnings if "BIO:3.2.3" in w]
    tree = await load_curriculum_tree(db, cid)
    ls = tree["kapitel"][0]["lernsequenzen"][0]
    assert f"(ik:{bio_bereich.id})" in ls["metadata"]["eintraege"][0]["hinweise"]
    ziele = set((await db.execute(sa.select(ContextEdge.to_node_id).where(
        ContextEdge.from_node_id == ls["id"], ContextEdge.relation == "references"))).scalars())
    assert {bio_bereich.id, bio_ik.id} <= ziele
    assert ls["bereich_refs"] == [] and "bereiche" not in ls["metadata"]["eintraege"][0]

    daten = await build_curriculum_export_dict(db, tree)
    hinweise = daten["kapitel"][0]["lernsequenzen"][0]["eintraege"][0]["hinweise"]
    assert "#[Biologie 3.2.3](ik:BIO:3.2.3)" in hinweise and "#[Zellen](ik:BIO:3.2.3(1))" in hinweise
    assert einlesen(yaml.safe_dump(daten, allow_unicode=True)).ok
