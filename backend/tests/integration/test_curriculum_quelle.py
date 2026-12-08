"""Quelle eines Curriculums bearbeiten (Hilfe-Durchsicht Teil D, Schritt 5.4; F6, Jan 07.12.2026).

Frei änderbar wie der Titel, über `PATCH /curricula/{id}`; leer entfernt sie. Gleiche Rechte wie der
Titel — bei veröffentlichten Curricula das Bearbeiten-Recht. Erfordert TEST_DATABASE_URL.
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
from app.db.models import ContextNode
from app.db.session import get_db

pytestmark = pytest.mark.asyncio

BP_ID = "BP2016BW_ALLG_GYM_CH_QUELLE"
ADMIN = JwtPayload(sub="qu-admin", roles=["admin", "teacher"], grade=None, jti="j", iat=0, exp=9999999999)
FREMD = JwtPayload(sub="qu-fremd", roles=["teacher"], grade=None, jti="j", iat=0, exp=9999999999)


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
        subject_id=subject_id, metadata_={"bp_id": BP_ID, "bp_version": "2016.QU"}))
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


def _datei():
    return {"schule": "", "fach_code": "CH", "fach": "Chemie", "schulart": "Gymnasium", "jahrgangsstufe": "8",
            "bp_id": BP_ID, "bp_version": "2016.QU",
            "kapitel": [{"titel": "Stoffe", "reihenfolge": 1, "std": 4, "lernsequenzen": [
                {"bp_titel": "LS", "reihenfolge": 1, "eintraege": [{"konkretisierung": "x"}]}]}]}


async def test_quelle_setzen_aendern_entfernen(db):
    cid, _ = await import_curriculum_from_draft(db, zu_entwurf(_datei()).entwurf, "system")   # veröffentlicht
    async with _client(db) as c:
        r = await c.patch(f"/context/curricula/{cid}", json={"quelle": "  Beispielcurriculum ZSL  "})
        assert r.status_code == 200, r.text
        assert r.json()["metadata"]["quelle"] == "Beispielcurriculum ZSL"
        # Andere Kopfdaten bleiben unberührt.
        assert r.json()["metadata"]["jahrgangsstufe"] == "8"
        r = await c.patch(f"/context/curricula/{cid}", json={"title": "Neu"})
        assert r.json()["metadata"]["quelle"] == "Beispielcurriculum ZSL"
        r = await c.patch(f"/context/curricula/{cid}", json={"quelle": ""})
        assert r.status_code == 200 and "quelle" not in r.json()["metadata"]
        assert (await c.patch(f"/context/curricula/{cid}", json={"quelle": "x" * 501})).status_code == 422


async def test_quelle_nur_mit_recht(db):
    cid, _ = await import_curriculum_from_draft(db, zu_entwurf(_datei()).entwurf, "system")
    async with _client(db, FREMD) as c:
        assert (await c.patch(f"/context/curricula/{cid}", json={"quelle": "fremd"})).status_code == 403
    node = await db.get(ContextNode, cid)
    await db.refresh(node)
    assert "quelle" not in (node.metadata_ or {})
