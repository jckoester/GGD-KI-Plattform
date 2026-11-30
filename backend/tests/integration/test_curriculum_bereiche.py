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
        metadata_=meta,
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
