"""Gespeicherte Zuordnung Stundenplan-Lerngruppe → eigene Unterrichtsgruppe (Alembic 0127).

Was die Datenbank und die Endpunkte zusagen:

* Je Lehrkraft und Kennung höchstens eine Zuordnung; erneutes Speichern ersetzt sie.
* Nur **eigene** Unterrichtsgruppen mit passendem Fach lassen sich zuordnen (404 sonst).
* Aufheben entfernt genau diese Zuordnung.
* Löscht man die Unterrichtsgruppe, verschwindet die Zuordnung mit ihr (CASCADE).
"""
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

GRUPPE = 990030
FREMDE_GRUPPE = 990031
FACH = 990032
LEHRKRAFT = "zuord-test-lehrkraft"
KOLLEGIN = "zuord-test-kollegin"
KENNUNG = "M 5C"


@pytest.fixture(scope="module")
def sync_conn(db_url, run_migrations):
    import psycopg2

    conn = psycopg2.connect(db_url.replace("postgresql+asyncpg://", "postgresql://"))
    yield conn
    conn.close()


def _raeumen(conn):
    conn.rollback()
    with conn.cursor() as cur:
        cur.execute("DELETE FROM calendar_group_mapping WHERE pseudonym IN (%s, %s)",
                    (LEHRKRAFT, KOLLEGIN))
        cur.execute("DELETE FROM group_memberships WHERE group_id IN (%s, %s)",
                    (GRUPPE, FREMDE_GRUPPE))
        cur.execute("DELETE FROM groups WHERE id IN (%s, %s)", (GRUPPE, FREMDE_GRUPPE))
        cur.execute("DELETE FROM subjects WHERE id = %s", (FACH,))
    conn.commit()


@pytest.fixture(autouse=True)
def umgebung(sync_conn):
    _raeumen(sync_conn)
    with sync_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO subjects (id, slug, name, fach_code) VALUES (%s,'zuordnung-test','Zuordnungstest','ZT')",
            (FACH,),
        )
        for gid, slug, pseudo in ((GRUPPE, "zuordnung-eigen", LEHRKRAFT),
                                  (FREMDE_GRUPPE, "zuordnung-fremd", KOLLEGIN)):
            cur.execute(
                "INSERT INTO groups (id, name, slug, type, subject_id)"
                " VALUES (%s,%s,%s,'teaching_group',%s)",
                (gid, slug, slug, FACH),
            )
            cur.execute(
                "INSERT INTO group_memberships (group_id, pseudonym, role_in_group, herkunft)"
                " VALUES (%s,%s,'teacher','manuell')",
                (gid, pseudo),
            )
    sync_conn.commit()
    yield
    _raeumen(sync_conn)


def _anzahl(conn, pseudonym=LEHRKRAFT):
    conn.rollback()
    with conn.cursor() as cur:
        cur.execute(
            "SELECT count(*), max(group_id) FROM calendar_group_mapping WHERE pseudonym = %s",
            (pseudonym,),
        )
        return cur.fetchone()


def _ich(pseudonym=LEHRKRAFT):
    return SimpleNamespace(sub=pseudonym)


@pytest.fixture
def factory(async_engine):
    return async_sessionmaker(async_engine, class_=AsyncSession, expire_on_commit=False)


@pytest.mark.asyncio
async def test_speichern_legt_die_zuordnung_an_und_ersetzt_sie(sync_conn, factory):
    from app.calendar.router import GruppenZuordnung, gruppe_zuordnen
    from app.calendar.groups import gespeicherte_zuordnung

    async with factory() as db:
        await gruppe_zuordnen(
            GruppenZuordnung(lerngruppe=KENNUNG, group_id=GRUPPE, subject_id=FACH),
            db, user=None, _current=_ich(),
        )
    assert _anzahl(sync_conn) == (1, GRUPPE)

    # Zweimal speichern ergibt weiterhin eine Zeile.
    async with factory() as db:
        await gruppe_zuordnen(
            GruppenZuordnung(lerngruppe=KENNUNG, group_id=GRUPPE, subject_id=FACH),
            db, user=None, _current=_ich(),
        )
        assert await gespeicherte_zuordnung(db, LEHRKRAFT) == {KENNUNG: GRUPPE}
    assert _anzahl(sync_conn) == (1, GRUPPE)


@pytest.mark.asyncio
async def test_fremde_gruppe_und_falsches_fach_werden_abgewiesen(sync_conn, factory):
    from app.calendar.router import GruppenZuordnung, gruppe_zuordnen

    async with factory() as db:
        with pytest.raises(HTTPException) as fremd:
            await gruppe_zuordnen(
                GruppenZuordnung(lerngruppe=KENNUNG, group_id=FREMDE_GRUPPE, subject_id=FACH),
                db, user=None, _current=_ich(),
            )
        assert fremd.value.status_code == 404
        with pytest.raises(HTTPException) as fach:
            await gruppe_zuordnen(
                GruppenZuordnung(lerngruppe=KENNUNG, group_id=GRUPPE, subject_id=FACH + 1),
                db, user=None, _current=_ich(),
            )
        assert fach.value.status_code == 404
    assert _anzahl(sync_conn) == (0, None)


@pytest.mark.asyncio
async def test_aufheben_entfernt_nur_diese_zuordnung(sync_conn, factory):
    from app.calendar.router import GruppenZuordnung, gruppe_zuordnen, gruppe_zuordnung_aufheben

    async with factory() as db:
        await gruppe_zuordnen(
            GruppenZuordnung(lerngruppe=KENNUNG, group_id=GRUPPE, subject_id=FACH),
            db, user=None, _current=_ich(),
        )
    async with factory() as db:
        ergebnis = await gruppe_zuordnung_aufheben(KENNUNG, db, user=None, _current=_ich())
    assert ergebnis == {"ok": True, "entfernt": 1}
    assert _anzahl(sync_conn) == (0, None)


@pytest.mark.asyncio
async def test_loeschen_der_gruppe_nimmt_die_zuordnung_mit(sync_conn, factory):
    from app.calendar.router import GruppenZuordnung, gruppe_zuordnen

    async with factory() as db:
        await gruppe_zuordnen(
            GruppenZuordnung(lerngruppe=KENNUNG, group_id=GRUPPE, subject_id=FACH),
            db, user=None, _current=_ich(),
        )
    sync_conn.rollback()
    with sync_conn.cursor() as cur:
        cur.execute("DELETE FROM group_memberships WHERE group_id = %s", (GRUPPE,))
        cur.execute("DELETE FROM groups WHERE id = %s", (GRUPPE,))
    sync_conn.commit()
    assert _anzahl(sync_conn) == (0, None)


def test_eindeutig_je_lehrkraft_und_kennung(sync_conn):
    import psycopg2

    with sync_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO calendar_group_mapping (pseudonym, lerngruppen_kennung, group_id)"
            " VALUES (%s,%s,%s)",
            (LEHRKRAFT, KENNUNG, GRUPPE),
        )
    sync_conn.commit()
    with pytest.raises(psycopg2.errors.UniqueViolation):
        with sync_conn.cursor() as cur:
            cur.execute(
                "INSERT INTO calendar_group_mapping (pseudonym, lerngruppen_kennung, group_id)"
                " VALUES (%s,%s,%s)",
                (LEHRKRAFT, KENNUNG, GRUPPE),
            )
    sync_conn.rollback()
