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


# ── Termine beim Beenden und Zurücknehmen (Schritt 4) ────────────────────────

import uuid  # noqa: E402

from app.planning.snapshots import create_snapshot  # noqa: E402


async def _termin(engine, gid, tag, *, sp=1, periods=1, thema=None, stunde=None, vorlaeufig=False, halbjahr=2):
    fabrik = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    sid = uuid.uuid4()
    async with fabrik() as s:
        await s.execute(text(
            "INSERT INTO lesson_slots (id, group_id, date, start_period, periods, halbjahr, kategorie, "
            "thema, stunde_node_id, vorlaeufig, pinned) "
            "VALUES (:id, :g, :d, :sp, :pp, :hj, 'unterricht', :t, :st, :v, :p)"),
            {"id": sid, "g": gid, "d": tag, "sp": sp, "pp": periods, "hj": halbjahr, "t": thema,
             "st": stunde, "v": vorlaeufig, "p": thema == "Klassenarbeit"})
        await s.commit()
    return str(sid)


async def _knoten(engine, gid):
    fabrik = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    kid = uuid.uuid4()
    async with fabrik() as s:
        await s.execute(text(
            "INSERT INTO context_nodes (id, category, content_type, title, owner_pseudonym, read_scope, "
            "write_scope, read_scope_group_id, write_scope_group_id) VALUES (:id, 'artifact', "
            "'unterrichtsstunde', 'BT-Stunde', :o, 'group', 'group', :g, :g)"),
            {"id": kid, "o": TEACHER1_PSEUDO, "g": gid})
        await s.commit()
    return str(kid)


async def _termine(engine, gid):
    fabrik = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with fabrik() as s:
        return [dict(z._mapping) for z in (await s.execute(text(
            "SELECT id::text AS id, date, start_period, periods, thema, stunde_node_id::text AS stunde, "
            "vorlaeufig, pinned, source FROM lesson_slots WHERE group_id = :g ORDER BY date, start_period"),
            {"g": gid})).all()]


@pytest_asyncio.fixture
async def aufraeumen(async_engine, gruppe):
    yield
    fabrik = async_sessionmaker(async_engine, class_=AsyncSession, expire_on_commit=False)
    async with fabrik() as s:
        for tabelle in ("lesson_slots", "slot_plan_snapshots"):
            await s.execute(text(f"DELETE FROM {tabelle} WHERE group_id = :g"), {"g": gruppe})
        await s.execute(text("DELETE FROM context_nodes WHERE write_scope_group_id = :g"), {"g": gruppe})
        await s.commit()


async def test_beenden_entfernt_nur_termine_danach(test_client, auth_headers, async_engine, gruppe, aufraeumen):
    cfg = load_school_year()
    ende = cfg.halbjahreswechsel - timedelta(days=1)
    vorher = await _termin(async_engine, gruppe, ende, halbjahr=1, thema="bleibt")
    stunde = await _knoten(async_engine, gruppe)
    await _termin(async_engine, gruppe, cfg.halbjahreswechsel, thema="weg", stunde=stunde, vorlaeufig=True)

    resp = await test_client.patch(_pfad(gruppe), json={"endet_am": ende.isoformat()}, headers=auth_headers)

    assert resp.status_code == 200, resp.text
    assert resp.json()["termine_entfernt"] == 1
    assert [t["id"] for t in await _termine(async_engine, gruppe)] == [vorher]
    # Der Stundenentwurf ist ein eigener Knoten und bleibt.
    fabrik = async_sessionmaker(async_engine, class_=AsyncSession, expire_on_commit=False)
    async with fabrik() as s:
        assert (await s.execute(text("SELECT count(*) FROM context_nodes WHERE id = :k"), {"k": stunde})).scalar_one() == 1


async def test_ruecknahme_holt_die_termine_vollstaendig_zurueck(
        test_client, auth_headers, async_engine, gruppe, aufraeumen):
    cfg = load_school_year()
    ende = cfg.halbjahreswechsel - timedelta(days=1)
    stunde = await _knoten(async_engine, gruppe)
    doppel = await _termin(async_engine, gruppe, cfg.halbjahreswechsel, sp=3, periods=2,
                           thema="Thema", stunde=stunde, vorlaeufig=True)
    arbeit = await _termin(async_engine, gruppe, cfg.halbjahreswechsel + timedelta(days=7), thema="Klassenarbeit")
    vorher = await _termine(async_engine, gruppe)

    await test_client.patch(_pfad(gruppe), json={"endet_am": ende.isoformat()}, headers=auth_headers)
    resp = await test_client.patch(_pfad(gruppe), json={"endet_am": None}, headers=auth_headers)

    assert resp.status_code == 200, resp.text
    assert resp.json()["termine_zurueck"] == 2
    assert await _termine(async_engine, gruppe) == vorher
    assert {t["id"] for t in vorher} == {doppel, arbeit}


async def test_ruecknahme_legt_keine_dublette_an(test_client, auth_headers, async_engine, gruppe, aufraeumen):
    cfg = load_school_year()
    ende = cfg.halbjahreswechsel - timedelta(days=1)
    await _termin(async_engine, gruppe, cfg.halbjahreswechsel, sp=1, periods=2, thema="alt")

    await test_client.patch(_pfad(gruppe), json={"endet_am": ende.isoformat()}, headers=auth_headers)
    neu = await _termin(async_engine, gruppe, cfg.halbjahreswechsel, sp=2, thema="neu")
    resp = await test_client.patch(_pfad(gruppe), json={"endet_am": None}, headers=auth_headers)

    assert resp.json()["termine_zurueck"] == 0
    assert [t["id"] for t in await _termine(async_engine, gruppe)] == [neu]


async def test_geloeschter_entwurf_kommt_nicht_zurueck(test_client, auth_headers, async_engine, gruppe, aufraeumen):
    cfg = load_school_year()
    ende = cfg.halbjahreswechsel - timedelta(days=1)
    stunde = await _knoten(async_engine, gruppe)
    await _termin(async_engine, gruppe, cfg.halbjahreswechsel, thema="mit Entwurf", stunde=stunde)

    await test_client.patch(_pfad(gruppe), json={"endet_am": ende.isoformat()}, headers=auth_headers)
    fabrik = async_sessionmaker(async_engine, class_=AsyncSession, expire_on_commit=False)
    async with fabrik() as s:
        await s.execute(text("DELETE FROM context_nodes WHERE id = :k"), {"k": stunde})
        await s.commit()
    await test_client.patch(_pfad(gruppe), json={"endet_am": None}, headers=auth_headers)

    (termin,) = await _termine(async_engine, gruppe)
    assert termin["thema"] == "mit Entwurf"
    assert termin["stunde"] is None


async def test_verschobenes_ende_nimmt_erst_zurueck(test_client, auth_headers, async_engine, gruppe, aufraeumen):
    cfg = load_school_year()
    hw = cfg.halbjahreswechsel
    a = await _termin(async_engine, gruppe, hw, thema="a")
    await _termin(async_engine, gruppe, hw + timedelta(days=14), thema="b")

    await test_client.patch(_pfad(gruppe), json={"endet_am": (hw - timedelta(days=1)).isoformat()}, headers=auth_headers)
    resp = await test_client.patch(_pfad(gruppe), json={"endet_am": (hw + timedelta(days=7)).isoformat()},
                                   headers=auth_headers)

    assert resp.json()["termine_zurueck"] == 2
    assert resp.json()["termine_entfernt"] == 1
    assert [t["id"] for t in await _termine(async_engine, gruppe)] == [a]


async def test_sicherung_ueberlebt_das_aufraeumen_der_snapshots(
        test_client, auth_headers, async_engine, gruppe, aufraeumen):
    """Beendet wird oft Wochen vor dem Wechsel; bis dahin entstehen weiter Snapshots."""
    cfg = load_school_year()
    await _termin(async_engine, gruppe, cfg.halbjahreswechsel, thema="x")
    await test_client.patch(_pfad(gruppe), json={"endet_am": (cfg.halbjahreswechsel - timedelta(days=1)).isoformat()},
                            headers=auth_headers)
    fabrik = async_sessionmaker(async_engine, class_=AsyncSession, expire_on_commit=False)
    async with fabrik() as s:
        for _ in range(55):
            await create_snapshot(s, gruppe, reason="edit")

    resp = await test_client.patch(_pfad(gruppe), json={"endet_am": None}, headers=auth_headers)
    assert resp.json()["termine_zurueck"] == 1
