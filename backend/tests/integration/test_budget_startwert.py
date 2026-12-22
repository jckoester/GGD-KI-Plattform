"""Rückfall für den Startwert: Kosten der Nachrichten seit Schuljahresbeginn (Q, F3).

Gegen die Datenbank, weil die Zusage im `WHERE` steckt: ab Beginn, je Pseudonym, ohne
Nachrichten ohne Kosten.
"""
import uuid
from datetime import date, datetime, time, timedelta

import psycopg2
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.budget.startwert import aus_nachrichten

ICH = "startwert-test-ich"
DU = "startwert-test-du"
BEGINN = date(2027, 9, 13)


@pytest.fixture
def sync_conn(db_url, run_migrations):
    conn = psycopg2.connect(db_url.replace("postgresql+asyncpg://", "postgresql://"))

    def raeumen():
        conn.rollback()
        with conn.cursor() as cur:
            cur.execute("DELETE FROM conversations WHERE pseudonym IN (%s, %s)", (ICH, DU))
        conn.commit()

    raeumen()
    yield conn
    raeumen()
    conn.close()


def _nachricht(conn, pseudonym, wann, kosten):
    cid = uuid.uuid4()
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO conversations (id, pseudonym, model_used, title) VALUES (%s,%s,'test','Q')",
            (str(cid), pseudonym),
        )
        cur.execute(
            "INSERT INTO messages (conversation_id, role, content, cost_usd, created_at)"
            " VALUES (%s,'assistant','…',%s,%s)",
            (str(cid), kosten, wann),
        )
    conn.commit()


async def test_summe_je_konto_ab_beginn(sync_conn, async_engine):
    lokal = datetime.now().astimezone().tzinfo
    am_beginn = datetime.combine(BEGINN, time(0, 30), tzinfo=lokal)
    _nachricht(sync_conn, ICH, am_beginn, 0.40)
    _nachricht(sync_conn, ICH, am_beginn + timedelta(days=3), 0.10)
    _nachricht(sync_conn, ICH, am_beginn - timedelta(days=1), 5.00)  # Vorjahr
    _nachricht(sync_conn, DU, am_beginn + timedelta(days=1), None)   # noch ohne Kosten

    factory = async_sessionmaker(async_engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as db:
        werte = await aus_nachrichten(db, BEGINN)

    assert werte.get(ICH) == pytest.approx(0.50)
    assert DU not in werte
