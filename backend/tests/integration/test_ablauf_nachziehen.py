"""Ablaufdatum nachziehen (Päckchen Q, Schritt 5, F11).

Gegen die Datenbank, weil die Zusagen im `WHERE` und im `UPDATE` stecken: nur aktive Stunden und
Einheiten ohne Datum; das Schuljahr aus `metadata.schuljahr`, sonst aus dem Anlagetag; `updated_at`
bleibt stehen. Die Knoten entstehen per SQL — so greift die `before_insert`-Regel nicht, wie bei
dem Bestand von vor dem 04.09.2026.
"""
import json
from datetime import date, datetime, timezone

import psycopg2
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.context import ablauf_nachziehen as an
from app.planning.calendar import SchoolYearConfig

EIGNER = "ablauf-nachziehen-test"
J25 = SchoolYearConfig(schuljahr="2025/26", beginn=date(2025, 9, 15), ende=date(2026, 7, 29),
                       halbjahreswechsel=date(2026, 2, 2))
J26 = SchoolYearConfig(schuljahr="2026/27", beginn=date(2026, 9, 14), ende=date(2027, 7, 28),
                       halbjahreswechsel=date(2027, 2, 1))
KALENDER = {"2025/26": J25, "2026/27": J26}
HEUTE = date(2026, 12, 22)
ALT = datetime(2020, 1, 1, tzinfo=timezone.utc)


@pytest.fixture
def sync_conn(db_url, run_migrations):
    conn = psycopg2.connect(db_url.replace("postgresql+asyncpg://", "postgresql://"))

    def raeumen():
        conn.rollback()
        with conn.cursor() as cur:
            cur.execute("DELETE FROM context_nodes WHERE owner_pseudonym = %s", (EIGNER,))
        conn.commit()

    raeumen()
    yield conn
    raeumen()
    conn.close()


@pytest.fixture(autouse=True)
def kalender(monkeypatch):
    monkeypatch.setattr(an, "kalender_fuer", KALENDER.get)
    monkeypatch.setattr(an, "schuljahr_eines_tages", lambda d: next(
        (c.schuljahr for c in KALENDER.values() if c.beginn <= d <= c.ende),
        f"{d.year if d.month >= 8 else d.year - 1}/{(d.year + (1 if d.month >= 8 else 0)) % 100:02d}"))


def _knoten(conn, titel, art, *, angelegt, metadata=None, valid_until=None, status="active"):
    kategorie = "artifact"
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO context_nodes (category, content_type, title, metadata, read_scope, write_scope,"
            " owner_pseudonym, status, valid_until, created_at, updated_at)"
            " VALUES (%s,%s,%s,%s::jsonb,'private','private',%s,%s,%s,%s,%s) RETURNING id",
            (kategorie, art, titel, json.dumps(metadata or {}), EIGNER, status, valid_until, angelegt, ALT),
        )
        knoten_id = cur.fetchone()[0]
    conn.commit()
    return knoten_id


def _stand(conn, knoten_id):
    with conn.cursor() as cur:
        cur.execute("SELECT valid_until, updated_at FROM context_nodes WHERE id = %s", (knoten_id,))
        return cur.fetchone()


async def test_zieht_nach_und_laesst_den_rest_stehen(sync_conn, async_engine):
    lokal = datetime.now().astimezone().tzinfo
    einheit = _knoten(sync_conn, "Einheit", "unterrichtseinheit",
                      angelegt=datetime(2026, 8, 20, tzinfo=lokal), metadata={"schuljahr": "2025/26"})
    stunde = _knoten(sync_conn, "Stunde", "unterrichtsstunde", angelegt=datetime(2026, 9, 20, tzinfo=lokal))
    sommer = _knoten(sync_conn, "Stunde Sommer", "unterrichtsstunde",
                     angelegt=datetime(2026, 8, 10, tzinfo=lokal))
    eigenes = _knoten(sync_conn, "Eigenes Datum", "unterrichtsstunde",
                      angelegt=datetime(2026, 9, 20, tzinfo=lokal), valid_until=date(2030, 1, 1))
    archiviert = _knoten(sync_conn, "Archiviert", "unterrichtsstunde",
                         angelegt=datetime(2026, 9, 20, tzinfo=lokal), status="archived")
    ohne_jahr = _knoten(sync_conn, "Alt", "unterrichtsstunde", angelegt=datetime(2023, 10, 1, tzinfo=lokal))
    gliederung = _knoten(sync_conn, "Gliederung", "strukturierung",
                         angelegt=datetime(2026, 9, 20, tzinfo=lokal), valid_until=date(2027, 7, 28))

    factory = async_sessionmaker(async_engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as db:
        probe = await an.nachziehen(db, dry_run=True, heute=HEUTE)
    assert _stand(sync_conn, stunde)[0] is None  # Probelauf ändert nichts
    assert probe.gesetzt[("unterrichtseinheit", "2025/26")] >= 1
    assert probe.ohne_kalender[("unterrichtsstunde", "2023/24")] >= 1
    assert probe.fruehere_mit_datum["strukturierung"] >= 1

    async with factory() as db:
        await an.nachziehen(db, dry_run=False, heute=HEUTE)

    # Metadata gewinnt über den Anlagetag; der Sommer zählt zum kommenden Jahr.
    assert _stand(sync_conn, einheit)[0] == J25.ende
    assert _stand(sync_conn, stunde)[0] == J26.ende
    assert _stand(sync_conn, sommer)[0] == J26.ende
    # Gesetztes Datum, archivierter Knoten, unbekanntes Jahr und die fünf Arten bleiben.
    assert _stand(sync_conn, eigenes)[0] == date(2030, 1, 1)
    assert _stand(sync_conn, archiviert)[0] is None
    assert _stand(sync_conn, ohne_jahr)[0] is None
    assert _stand(sync_conn, gliederung)[0] == date(2027, 7, 28)
    # Kein Änderungsstempel.
    assert _stand(sync_conn, stunde)[1] == ALT
