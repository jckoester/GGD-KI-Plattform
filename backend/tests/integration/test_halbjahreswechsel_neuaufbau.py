"""BT Schritt 2 — der Neuaufbau rutscht nicht mehr hinter die Platzhalter des Abgleichs.

Das Szenario zum Halbjahreswechsel: Das 2. Halbjahr steht vorläufig auf dem alten Raster
(montags) und trägt Planung. Der neue Stundenplan legt den Unterricht auf den Dienstag; der
Abgleich hat dort für die ersten Wochen leere Termine angelegt. Bis BT überlebten sie den
Neuaufbau, belegten die ersten Dienstage, und die Planung begann erst danach.
"""
import uuid
from datetime import timedelta

import psycopg2
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.planning.calendar import is_schoolday, load_school_year
from app.planning.slot_generator import generate_slots
from tests.integration.conftest import TEACHER1_PSEUDO

GRUPPE = 990730


@pytest.fixture(scope="module")
def conn(db_url, run_migrations):
    c = psycopg2.connect(db_url.replace("postgresql+asyncpg://", "postgresql://"))
    yield c
    c.close()


def _sql(conn, sql, *werte, holen=False):
    conn.rollback()
    with conn.cursor() as cur:
        cur.execute(sql, werte)
        zeilen = cur.fetchall() if holen else None
    conn.commit()
    return zeilen


@pytest.fixture(autouse=True)
def gruppe(conn):
    def raeumen():
        for tabelle in ("parked_lesson_content", "lesson_slots", "slot_plan_snapshots",
                        "group_week_patterns", "group_memberships"):
            _sql(conn, f"DELETE FROM {tabelle} WHERE group_id = %s", GRUPPE)
        _sql(conn, "DELETE FROM groups WHERE id = %s", GRUPPE)

    raeumen()
    _sql(conn, "INSERT INTO groups (id, name, slug, type) VALUES (%s, 'BT-Neuaufbau', 'bt-neuaufbau', 'teaching_group')", GRUPPE)
    _sql(conn, "INSERT INTO group_memberships (group_id, pseudonym, role_in_group, herkunft) VALUES (%s, %s, 'teacher', 'eigen')",
         GRUPPE, TEACHER1_PSEUDO)
    yield
    raeumen()


@pytest.fixture
def sitzung(async_engine):
    return async_sessionmaker(async_engine, class_=AsyncSession, expire_on_commit=False)


def _dienstage(cfg, anzahl):
    tag = cfg.halbjahreswechsel
    while tag.weekday() != 1:
        tag += timedelta(days=1)
    tage = []
    while len(tage) < anzahl:
        if is_schoolday(tag, cfg):
            tage.append(tag)
        tag += timedelta(days=7)
    return tage


async def _vorlaeufig_mit_planung(conn, sitzung):
    """HJ1-Muster montags, daraus das 2. Halbjahr vorläufig — die ersten drei mit Thema."""
    _sql(conn, "INSERT INTO group_week_patterns (group_id, halbjahr, weekday, start_period, periods) VALUES (%s, 1, 0, 1, 1)", GRUPPE)
    async with sitzung() as db:
        await generate_slots(db, GRUPPE, 2, vorlaeufig=True)
    ids = _sql(conn, "SELECT id FROM lesson_slots WHERE group_id = %s AND halbjahr = 2 ORDER BY date LIMIT 3", GRUPPE, holen=True)
    for i, (sid,) in enumerate(ids, start=1):
        _sql(conn, "UPDATE lesson_slots SET thema = %s WHERE id = %s", f"T{i}", sid)


def _import_slot(conn, tag, *, thema=None, note=None):
    _sql(conn,
         "INSERT INTO lesson_slots (id, group_id, date, start_period, periods, halbjahr, kategorie, source, thema, note)"
         " VALUES (%s, %s, %s, 2, 1, 2, 'unterricht', 'import', %s, %s)",
         str(uuid.uuid4()), GRUPPE, tag, thema, note)


async def _neu_erzeugen(conn, sitzung):
    _sql(conn, "INSERT INTO group_week_patterns (group_id, halbjahr, weekday, start_period, periods) VALUES (%s, 2, 1, 2, 1)", GRUPPE)
    async with sitzung() as db:
        return await generate_slots(db, GRUPPE, 2, regenerate=True, created_by=TEACHER1_PSEUDO)


def _themen(conn):
    return _sql(conn, "SELECT date, thema, source FROM lesson_slots WHERE group_id = %s AND halbjahr = 2 ORDER BY date, start_period",
                GRUPPE, holen=True)


@pytest.mark.asyncio
async def test_leere_platzhalter_blockieren_den_neuaufbau_nicht(conn, sitzung):
    cfg = load_school_year()
    await _vorlaeufig_mit_planung(conn, sitzung)
    erste = _dienstage(cfg, 3)
    _import_slot(conn, erste[0], note="[Stundenplan] Vertreten durch XY")
    _import_slot(conn, erste[1])

    stats = await _neu_erzeugen(conn, sitzung)

    zeilen = _themen(conn)
    assert [z[1] for z in zeilen[:3]] == ["T1", "T2", "T3"]
    assert [z[0] for z in zeilen[:3]] == erste
    assert not [z for z in zeilen if z[2] == "import"]
    assert stats.geparkt == 0
    # Nur ein Termin je Dienstag — keine Dublette aus Platzhalter und Muster.
    assert len({z[0] for z in zeilen}) == len(zeilen)


@pytest.mark.asyncio
async def test_platzhalter_mit_inhalt_bleibt_stehen(conn, sitzung):
    """Gegenprobe: Hat die Lehrkraft etwas auf den Import-Termin gelegt, bleibt er, wo er ist."""
    cfg = load_school_year()
    await _vorlaeufig_mit_planung(conn, sitzung)
    erste = _dienstage(cfg, 2)
    _import_slot(conn, erste[0], thema="Eigenes")

    await _neu_erzeugen(conn, sitzung)

    zeilen = _themen(conn)
    assert zeilen[0][1:] == ("Eigenes", "import")
    assert [z[1] for z in zeilen[1:4]] == ["T1", "T2", "T3"]


@pytest.mark.asyncio
async def test_platzhalter_mit_eigener_notiz_bleibt_stehen(conn, sitzung):
    cfg = load_school_year()
    await _vorlaeufig_mit_planung(conn, sitzung)
    erste = _dienstage(cfg, 1)
    _import_slot(conn, erste[0], note="Raum tauschen\n[Stundenplan] Vertreten durch XY")

    await _neu_erzeugen(conn, sitzung)

    zeilen = _themen(conn)
    assert zeilen[0][2] == "import"
    assert zeilen[1][1] == "T1"
