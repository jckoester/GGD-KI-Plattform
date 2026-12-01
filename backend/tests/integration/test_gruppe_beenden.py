"""BT Schritt 3 — eine Unterrichtsgruppe zum Halbjahr beenden (`PATCH /groups/teaching/{id}/ende`)."""
from datetime import timedelta

import pytest
import pytest_asyncio
from sqlalchemy import delete, insert, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.models import Group, GroupMembership
from app.planning.calendar import load_school_year
from tests.integration.conftest import TEACHER1_PSEUDO

pytestmark = pytest.mark.asyncio


@pytest_asyncio.fixture
async def gruppe(async_engine):
    factory = async_sessionmaker(async_engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as s:
        gid = (await s.execute(text(
            "INSERT INTO groups (name, slug, type, sso_group_id) "
            "VALUES ('bt-ende', 'bt-ende', 'teaching_group', 'unterricht.bt-ende') RETURNING id"
        ))).scalar_one()
        await s.execute(insert(GroupMembership).values(
            group_id=gid, pseudonym=TEACHER1_PSEUDO, role_in_group="teacher"))
        await s.commit()
    yield gid
    async with factory() as s:
        await s.execute(delete(GroupMembership).where(GroupMembership.group_id == gid))
        await s.execute(delete(Group).where(Group.id == gid))
        await s.commit()


def _pfad(gid):
    return f"/groups/teaching/{gid}/ende"


async def _meine(client, headers):
    resp = await client.get("/groups/me", headers=headers)
    assert resp.status_code == 200, resp.text
    return {g["id"]: g for g in resp.json()["items"]}


async def test_ende_in_der_zukunft_laesst_die_gruppe_aktuell(test_client, auth_headers, gruppe):
    """Beenden geht schon vor dem Wechsel — bis dahin läuft alles wie gewohnt."""
    cfg = load_school_year()
    resp = await test_client.patch(_pfad(gruppe), json={"endet_am": cfg.ende.isoformat()}, headers=auth_headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["endet_am"] == cfg.ende.isoformat()
    g = (await _meine(test_client, auth_headers))[gruppe]
    assert g["endet_am"] == cfg.ende.isoformat()
    assert g["aktuell"] is True


async def test_vergangenes_ende_macht_sie_frueher_auch_mit_schulkonto(test_client, auth_headers, gruppe):
    cfg = load_school_year()
    resp = await test_client.patch(_pfad(gruppe), json={"endet_am": cfg.beginn.isoformat()}, headers=auth_headers)
    assert resp.status_code == 200, resp.text
    assert (await _meine(test_client, auth_headers))[gruppe]["aktuell"] is False


async def test_zuruecknehmen(test_client, auth_headers, gruppe):
    cfg = load_school_year()
    await test_client.patch(_pfad(gruppe), json={"endet_am": cfg.beginn.isoformat()}, headers=auth_headers)
    resp = await test_client.patch(_pfad(gruppe), json={"endet_am": None}, headers=auth_headers)
    assert resp.status_code == 200, resp.text
    g = (await _meine(test_client, auth_headers))[gruppe]
    assert g["endet_am"] is None
    assert g["aktuell"] is True


async def test_ausserhalb_des_schuljahres_gibt_422(test_client, auth_headers, gruppe):
    cfg = load_school_year()
    zu_spaet = (cfg.ende + timedelta(days=1)).isoformat()
    resp = await test_client.patch(_pfad(gruppe), json={"endet_am": zu_spaet}, headers=auth_headers)
    assert resp.status_code == 422


async def test_fremde_lehrkraft_gibt_403(test_client, auth_headers_teacher2, gruppe):
    cfg = load_school_year()
    resp = await test_client.patch(_pfad(gruppe), json={"endet_am": cfg.ende.isoformat()},
                                   headers=auth_headers_teacher2)
    assert resp.status_code == 403
