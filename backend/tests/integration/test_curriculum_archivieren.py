"""Ein veröffentlichtes Curriculum archivieren (Hilfe-Durchsicht Teil D, Schritt 5; F4, Jan 07.12.2026).

Bisher verlangte die Sperre beim Veröffentlichen „archiviere es zuerst“, ohne dass es einen Weg
dafür gab. Archiviert wird der ganze Baum wie beim Ersetzen; Einheiten und Jahresverlaufspläne
bleiben und nennt die Übersicht vorher. Erfordert TEST_DATABASE_URL.
"""
import uuid

import httpx
import pytest
import pytest_asyncio
import sqlalchemy as sa
from fastapi import FastAPI

from app.auth.dependencies import get_current_user
from app.auth.jwt import JwtPayload
from app.context.curriculum_yaml import zu_entwurf
from app.context.router import router
from app.context.service import import_curriculum_from_draft
from app.db.models import ContextEdge, ContextNode
from app.db.session import get_db
from app.planning.calendar import load_school_year

pytestmark = pytest.mark.asyncio

BP_ID = "BP2016BW_ALLG_GYM_CH_ARCHIV"
ADMIN = JwtPayload(sub="ar-admin", roles=["admin", "teacher"], grade=None, jti="j", iat=0, exp=9999999999)
FREMD = JwtPayload(sub="ar-fremd", roles=["teacher"], grade=None, jti="j", iat=0, exp=9999999999)


def _datei(*kapitel):
    return {"schule": "", "fach_code": "CH", "fach": "Chemie", "schulart": "Gymnasium", "jahrgangsstufe": "8",
            "bp_id": BP_ID, "bp_version": "2016.AR",
            "kapitel": [{"titel": t, "reihenfolge": i, "std": 4, "lernsequenzen": [
                {"bp_titel": f"LS {t}", "reihenfolge": 1, "eintraege": [{"konkretisierung": "x"}]}]}
                for i, t in enumerate(kapitel or ("Stoffe",), 1)]}


@pytest_asyncio.fixture
async def db(db_session, monkeypatch):
    async def _flush():
        await db_session.flush()

    monkeypatch.setattr(db_session, "commit", _flush)
    subject_id = (await db_session.execute(sa.text(
        "INSERT INTO subjects (slug, name, fach_code) VALUES ('chemie', 'Chemie', 'CH') "
        "ON CONFLICT (slug) DO UPDATE SET fach_code = EXCLUDED.fach_code RETURNING id"))).scalar_one()
    db_session.add(ContextNode(
        id=uuid.uuid4(), category="knowledge", content_type="fachplan", title="Gymnasium - Chemie",
        status="active", owner_pseudonym="system", read_scope="global", write_scope="school",
        subject_id=subject_id, metadata_={"bp_id": BP_ID, "bp_version": "2016.AR"}))
    await db_session.flush()
    return db_session


def _client(db, user=ADMIN):
    app = FastAPI()
    app.include_router(router)

    async def _db():
        yield db

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_current_user] = lambda: user
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")


async def _baum(db, cid):
    kapitel = (await db.execute(sa.select(ContextNode).join(ContextEdge, ContextEdge.from_node_id == ContextNode.id)
                                .where(ContextEdge.to_node_id == cid, ContextNode.content_type == "kapitel"))).scalars().all()
    sequenzen = (await db.execute(sa.select(ContextNode).join(ContextEdge, ContextEdge.from_node_id == ContextNode.id)
                                  .where(ContextEdge.to_node_id.in_([k.id for k in kapitel]),
                                         ContextNode.content_type == "lernsequenz"))).scalars().all()
    return kapitel, sequenzen


async def _verweis(db, typ, ziel, **meta):
    node = ContextNode(id=uuid.uuid4(), category="knowledge", content_type=typ, title=f"{typ} X", status="active",
                       owner_pseudonym=ADMIN.sub, read_scope="private", write_scope="private", metadata_=meta)
    db.add(node)
    await db.flush()
    db.add(ContextEdge(from_node_id=node.id, to_node_id=ziel, relation="references"))
    await db.flush()
    return node


async def test_archiviert_den_baum_und_nennt_was_daran_haengt(db):
    cid, _ = await import_curriculum_from_draft(db, zu_entwurf(_datei("Stoffe", "Reaktionen")).entwurf, "system")
    kapitel, sequenzen = await _baum(db, cid)
    stoffe = next(k for k in kapitel if k.title == "Stoffe")
    await _verweis(db, "unterrichtseinheit", stoffe.id, schuljahr=load_school_year().schuljahr)
    await _verweis(db, "unterrichtseinheit", stoffe.id, schuljahr="1999/00")   # früheres Schuljahr: nicht genannt
    await _verweis(db, "verlaufsplan", sequenzen[0].id, schuljahr=load_school_year().schuljahr)

    async with _client(db) as c:
        u = (await c.get(f"/context/curricula/{cid}/archive")).json()
        assert u["darf_archivieren"] is True
        assert [e["kapitel"] for e in u["einheiten"]] == ["Stoffe"]
        assert len(u["verlaufsplaene"]) == 1
        r = await c.post(f"/context/curricula/{cid}/archive")
        assert r.status_code == 200, r.text
        assert r.json()["archiviert"] == 1 + len(kapitel) + len(sequenzen)

    for node in [await db.get(ContextNode, cid), *kapitel, *sequenzen]:
        await db.refresh(node)
        assert node.status == "archived" and node.archived_at is not None
    # Nichts umgehängt: die Einheit zeigt weiter auf das (jetzt archivierte) Kapitel.
    assert (await db.execute(sa.select(sa.func.count()).select_from(ContextEdge).where(
        ContextEdge.to_node_id == stoffe.id, ContextEdge.relation == "references"))).scalar_one() == 2


async def test_danach_laesst_sich_ein_ersatz_veroeffentlichen(db):
    """Der Fall, für den die Sperre „archiviere es zuerst“ sagte."""
    original, _ = await import_curriculum_from_draft(db, zu_entwurf(_datei("Stoffe")).entwurf, "system")
    # Ein zweites veröffentlichtes derselben Stufe — der Import legt keins an, deshalb von Hand
    # (so entstanden sie vor 0.64).
    zweites, _ = await import_curriculum_from_draft(db, zu_entwurf(_datei("Anderes")).entwurf, "zweit",
                                                    als_entwurf=True)
    for node in [await db.get(ContextNode, zweites), *sum(await _baum(db, zweites), [])]:
        node.status = "active"
    await db.flush()
    kopie, _ = await import_curriculum_from_draft(db, zu_entwurf(_datei("Stoffe", "Neu")).entwurf, ADMIN.sub,
                                                  als_entwurf=True)
    k = await db.get(ContextNode, kopie)
    k.metadata_ = {**k.metadata_, "kopie_von": str(original)}
    await db.flush()
    async with _client(db) as c:
        assert (await c.post(f"/context/curricula/{kopie}/publish")).status_code == 409
        assert (await c.post(f"/context/curricula/{zweites}/archive")).status_code == 200
        r = await c.post(f"/context/curricula/{kopie}/publish")
        assert r.status_code == 200, r.text


async def test_nur_mit_recht_und_nur_veroeffentlichte(db):
    cid, _ = await import_curriculum_from_draft(db, zu_entwurf(_datei()).entwurf, "system")
    entwurf, _ = await import_curriculum_from_draft(db, zu_entwurf(_datei("E")).entwurf, ADMIN.sub, als_entwurf=True)
    async with _client(db, FREMD) as c:
        assert (await c.get(f"/context/curricula/{cid}/archive")).json()["darf_archivieren"] is False
        assert (await c.post(f"/context/curricula/{cid}/archive")).status_code == 403
    assert (await db.get(ContextNode, cid)).status == "active"
    async with _client(db) as c:
        assert (await c.post(f"/context/curricula/{entwurf}/archive")).status_code == 409


async def test_archiviertes_kommt_auf_keinem_weg_zurueck(db):
    """Schritt 5.1a (Jan, 08.12.): Die allgemeinen Wege setzten nur den einen Knoten zurück — ein
    Curriculum stand danach ohne Kapitel da. Gesperrt, auch für Admins und für einzelne Kapitel."""
    cid, _ = await import_curriculum_from_draft(db, zu_entwurf(_datei("Stoffe")).entwurf, "system")
    kapitel, _sequenzen = await _baum(db, cid)
    async with _client(db) as c:
        assert (await c.post(f"/context/curricula/{cid}/archive")).status_code == 200
        for nid in (cid, kapitel[0].id):
            for anfrage in (
                c.patch(f"/context/nodes/{nid}", json={"status": "active"}),
                c.post(f"/context/nodes/{nid}/reaktivieren"),
                c.patch(f"/context/nodes/{nid}/verwalten", json={"status": "active"}),
            ):
                r = await anfrage
                assert r.status_code == 409, r.text
                assert "nicht zurückholen" in r.json()["detail"]
    for nid in (cid, kapitel[0].id):
        node = await db.get(ContextNode, nid)
        await db.refresh(node)
        assert node.status == "archived"


async def test_aus_dem_archiv_entsteht_ein_neuer_entwurf(db):
    """Schritt 5.1b (Jan, 08.12., ersetzt E16): Ein archiviertes Curriculum kommt nicht zurück, dient
    aber als Vorlage für einen Entwurf. Der ersetzt beim Veröffentlichen das geltende Curriculum."""
    from datetime import datetime, timedelta, timezone

    alt, _ = await import_curriculum_from_draft(db, zu_entwurf(_datei("Stoffe", "Reaktionen", "Früher")).entwurf,
                                                "system")
    kapitel, _ = await _baum(db, alt)
    # Ein Kapitel, das schon vorher einzeln archiviert war, gehört nicht in die Kopie.
    frueher = next(k for k in kapitel if k.title == "Früher")
    frueher.status, frueher.archived_at = "archived", datetime.now(timezone.utc) - timedelta(days=30)
    await db.flush()
    # Das geltende Curriculum derselben Stufe (von Hand aktiv, wie oben).
    neu_gilt, _ = await import_curriculum_from_draft(db, zu_entwurf(_datei("Stoffe")).entwurf, "zweit",
                                                     als_entwurf=True)
    async with _client(db) as c:
        assert (await c.post(f"/context/curricula/{alt}/archive")).status_code == 200
    for node in [await db.get(ContextNode, neu_gilt), *sum(await _baum(db, neu_gilt), [])]:
        node.status = "active"
    await db.flush()

    async with _client(db, FREMD) as c:
        assert (await c.post(f"/context/curricula/{alt}/copy")).status_code == 403
    async with _client(db) as c:
        r = await c.post(f"/context/curricula/{alt}/copy")
        assert r.status_code == 201, r.text
        entwurf = uuid.UUID(r.json()["id"])
        zweit = await c.post(f"/context/curricula/{alt}/copy")
        assert zweit.status_code == 409 and zweit.json()["detail"]["entwurf_id"] == str(entwurf)
        # Die Liste der archivierten in der Curricula-Übersicht nennt den offenen Entwurf.
        fach = (await db.get(ContextNode, alt)).subject_id
        liste = (await c.get(f"/context/curricula/by-subject/{fach}/archived")).json()
        assert [(x["id"], x["entwurf_id"]) for x in liste] == [(str(alt), str(entwurf))]
    async with _client(db, FREMD) as c:
        # Wer nicht kopieren darf, bekommt keine Liste — lesen lässt sich Archiviertes ohnehin nicht.
        assert (await c.get(f"/context/curricula/by-subject/{fach}/archived")).json() == []

    e = await db.get(ContextNode, entwurf)
    assert e.status == "draft" and e.owner_pseudonym == ADMIN.sub
    assert e.metadata_["aus_archiv"] == str(alt) and "kopie_von" not in e.metadata_
    e_kapitel, e_sequenzen = await _baum(db, entwurf)
    assert sorted(k.title for k in e_kapitel) == ["Reaktionen", "Stoffe"]
    assert len(e_sequenzen) == 2
    assert all(k.status == "draft" and "kopie_von" not in (k.metadata_ or {}) for k in e_kapitel)
    original = await db.get(ContextNode, alt)
    await db.refresh(original)
    assert original.status == "archived"

    async with _client(db) as c:
        r = await c.post(f"/context/curricula/{entwurf}/publish")
        assert r.status_code == 409 and r.json()["detail"]["grund"] == "gleiche_stufe"
        r = await c.post(f"/context/curricula/{entwurf}/publish", params={"ersetzen": str(neu_gilt)})
        assert r.status_code == 200, r.text
    gilt = await db.get(ContextNode, neu_gilt)
    await db.refresh(gilt)
    await db.refresh(e)
    assert gilt.status == "archived" and e.status == "active"
    # Das Kapitel gleichen Titels hat sein Vorbild im ersetzten Curriculum gefunden.
    stoffe_gilt = next(k for k in (await _baum(db, neu_gilt))[0] if k.title == "Stoffe")
    stoffe_neu = next(k for k in e_kapitel if k.title == "Stoffe")
    await db.refresh(stoffe_neu)
    assert stoffe_neu.metadata_["kopie_von"] == str(stoffe_gilt.id)


async def test_einzeln_archivieren_ist_gesperrt(db):
    """Schritt 5.1c (Jan, 08.12.): Die allgemeinen Wege archivierten nur den einen Knoten — der Rest
    des Baums blieb aktiv und kam seit 5.1a nicht zurück. Einziger Weg: `POST /curricula/{id}/archive`."""
    cid, _ = await import_curriculum_from_draft(db, zu_entwurf(_datei("Stoffe")).entwurf, "system")
    kapitel, sequenzen = await _baum(db, cid)
    async with _client(db) as c:
        for nid in (cid, kapitel[0].id, sequenzen[0].id):
            for anfrage in (
                c.patch(f"/context/nodes/{nid}", json={"status": "archived"}),
                c.patch(f"/context/nodes/{nid}/verwalten", json={"status": "archived"}),
            ):
                r = await anfrage
                assert r.status_code == 409, r.text
                assert "als Ganzes" in r.json()["detail"]
        for node in [await db.get(ContextNode, cid), *kapitel, *sequenzen]:
            await db.refresh(node)
            assert node.status == "active"
        assert (await c.post(f"/context/curricula/{cid}/archive")).status_code == 200
