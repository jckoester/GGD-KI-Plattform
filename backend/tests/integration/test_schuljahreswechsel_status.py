"""Zählungen für die Status-Seite zum Schuljahreswechsel (Päckchen Q, Schritt 4).

Gegen die Datenbank, weil die Zusagen im `WHERE` stecken: Konten nur mit Eintrag in
`pseudonym_audit`; Gruppen nur Unterrichtsgruppen mit Lehrkraft, Termine nur im Schuljahr.
Die Testdatenbank enthält Gruppen anderer Tests, deshalb wird der Zuwachs geprüft.
"""
from datetime import date

import psycopg2
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.betrieb.schuljahreswechsel import _gruppen, _konten
from app.planning.calendar import SchoolYearConfig
from tests.integration.conftest import TEACHER1_PSEUDO

J = SchoolYearConfig(schuljahr="2027/28", beginn=date(2027, 9, 13), ende=date(2028, 7, 26),
                     halbjahreswechsel=date(2028, 1, 31))
HEUTE = date(2027, 9, 20)
KONTEN = ("sjw-test-alt", "sjw-test-neu", "sjw-test-geloescht")
GRUPPEN = (990050, 990051, 990052)  # fertig · leer · ohne Lehrkraft


@pytest.fixture
def sync_conn(db_url, run_migrations):
    conn = psycopg2.connect(db_url.replace("postgresql+asyncpg://", "postgresql://"))

    def raeumen():
        conn.rollback()
        with conn.cursor() as cur:
            cur.execute("DELETE FROM budget_accrual WHERE pseudonym = ANY(%s)", (list(KONTEN),))
            cur.execute("DELETE FROM pseudonym_audit WHERE pseudonym = ANY(%s)", (list(KONTEN),))
            cur.execute("DELETE FROM lesson_slots WHERE group_id = ANY(%s)", (list(GRUPPEN),))
            cur.execute("DELETE FROM group_week_patterns WHERE group_id = ANY(%s)", (list(GRUPPEN),))
            cur.execute("DELETE FROM group_memberships WHERE group_id = ANY(%s)", (list(GRUPPEN),))
            cur.execute("DELETE FROM groups WHERE id = ANY(%s)", (list(GRUPPEN),))
        conn.commit()

    raeumen()
    yield conn
    raeumen()
    conn.close()


def _db(async_engine):
    return async_sessionmaker(async_engine, class_=AsyncSession, expire_on_commit=False)()


async def test_konten_alt_und_neu(sync_conn, async_engine):
    async with _db(async_engine) as db:
        alt0, neu0 = await _konten(db, J.schuljahr)
    with sync_conn.cursor() as cur:
        for p in KONTEN[:2]:
            cur.execute("INSERT INTO pseudonym_audit (pseudonym, role) VALUES (%s, 'student')", (p,))
        cur.execute("INSERT INTO budget_accrual (pseudonym, schuljahr, letzte_woche) VALUES"
                    " (%s,'2026/27',38), (%s,'2027/28',1), (%s,'2026/27',38)", KONTEN)
    sync_conn.commit()

    async with _db(async_engine) as db:
        alt, neu = await _konten(db, J.schuljahr)
    # Das gelöschte Konto (ohne pseudonym_audit) zählt nicht.
    assert (alt - alt0, neu - neu0) == (1, 1)


async def test_gruppen_ohne_muster_und_termine(sync_conn, async_engine):
    async with _db(async_engine) as db:
        g0, m0, t0 = await _gruppen(db, J, HEUTE)
    with sync_conn.cursor() as cur:
        for gid in GRUPPEN:
            cur.execute("INSERT INTO groups (id, name, slug, type) VALUES (%s,%s,%s,'teaching_group')",
                        (gid, f"sjw-{gid}", f"sjw-test-{gid}"))
        for gid in GRUPPEN[:2]:
            cur.execute("INSERT INTO group_memberships (group_id, pseudonym, role_in_group, herkunft)"
                        " VALUES (%s,%s,'teacher','eigen')", (gid, TEACHER1_PSEUDO))
        # Die fertige Gruppe: Muster und ein Termin im Jahr. Die leere: nur ein Termin im Vorjahr.
        cur.execute("INSERT INTO group_week_patterns (group_id, halbjahr, weekday, start_period, periods,"
                    " rhythmus) VALUES (%s,1,0,1,1,'woechentlich')", (GRUPPEN[0],))
        cur.execute("INSERT INTO lesson_slots (group_id, date, halbjahr) VALUES (%s,%s,1), (%s,%s,2)",
                    (GRUPPEN[0], date(2027, 9, 13), GRUPPEN[1], date(2027, 7, 5)))
    sync_conn.commit()

    async with _db(async_engine) as db:
        g, m, t = await _gruppen(db, J, HEUTE)
    assert (g - g0, m - m0, t - t0) == (2, 1, 1)
