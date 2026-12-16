"""Verlegung: Verknüpfung Ursprung → Ziel und Kategorie `verlegt` (Alembic 0126).

Was die Datenbank selbst zusagt: `verlegt` ist eine gültige Kategorie, unbekannte Werte
werden abgewiesen, und wird der Zieltermin gelöscht, verliert der Ursprung nur den
Verweis — er verschwindet nicht und wechselt nicht still die Kategorie.
"""
import uuid
from datetime import date

import psycopg2
import pytest

GRUPPE = 990010
DATUM = date(2026, 3, 2)


@pytest.fixture(scope="module")
def sync_conn(db_url, run_migrations):
    conn = psycopg2.connect(db_url.replace("postgresql+asyncpg://", "postgresql://"))
    yield conn
    conn.close()


@pytest.fixture(autouse=True)
def gruppe(sync_conn):
    def raeumen():
        sync_conn.rollback()
        with sync_conn.cursor() as cur:
            cur.execute("DELETE FROM lesson_slots WHERE group_id = %s", (GRUPPE,))
            cur.execute("DELETE FROM groups WHERE id = %s", (GRUPPE,))
        sync_conn.commit()

    raeumen()
    with sync_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO groups (id, name, slug, type)"
            " VALUES (%s,'Verlegungs-Testgruppe','verlegung-test','teaching_group')",
            (GRUPPE,),
        )
    sync_conn.commit()
    yield
    raeumen()


def _slot(sync_conn, *, kategorie="unterricht", verlegt_auf=None):
    sid = uuid.uuid4()
    sync_conn.rollback()
    with sync_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO lesson_slots (id, group_id, date, start_period, periods,"
            " halbjahr, kategorie, source, verlegt_auf_slot_id)"
            " VALUES (%s,%s,%s,1,1,2,%s,'import',%s)",
            (str(sid), GRUPPE, DATUM, kategorie, verlegt_auf),
        )
    sync_conn.commit()
    return sid


def _lese(sync_conn, sid):
    sync_conn.rollback()
    with sync_conn.cursor() as cur:
        cur.execute(
            "SELECT kategorie, verlegt_auf_slot_id FROM lesson_slots WHERE id = %s", (str(sid),)
        )
        return cur.fetchone()


def test_kategorie_verlegt_ist_gueltig(sync_conn):
    sid = _slot(sync_conn, kategorie="verlegt")
    assert _lese(sync_conn, sid)[0] == "verlegt"


def test_unbekannte_kategorie_wird_abgewiesen(sync_conn):
    with pytest.raises(psycopg2.errors.CheckViolation):
        _slot(sync_conn, kategorie="quatsch")
    sync_conn.rollback()


def test_verweis_zeigt_auf_den_zieltermin(sync_conn):
    ziel = _slot(sync_conn)
    ursprung = _slot(sync_conn, kategorie="verlegt", verlegt_auf=ziel)
    kategorie, verweis = _lese(sync_conn, ursprung)
    assert kategorie == "verlegt"
    assert str(verweis) == str(ziel)


def test_loeschen_des_ziels_laesst_ursprung_stehen(sync_conn):
    ziel = _slot(sync_conn)
    ursprung = _slot(sync_conn, kategorie="verlegt", verlegt_auf=ziel)
    sync_conn.rollback()
    with sync_conn.cursor() as cur:
        cur.execute("DELETE FROM lesson_slots WHERE id = %s", (str(ziel),))
    sync_conn.commit()
    kategorie, verweis = _lese(sync_conn, ursprung)
    assert kategorie == "verlegt"
    assert verweis is None


def test_verweis_auf_unbekannten_termin_wird_abgewiesen(sync_conn):
    with pytest.raises(psycopg2.errors.ForeignKeyViolation):
        _slot(sync_conn, kategorie="verlegt", verlegt_auf=uuid.uuid4())
    sync_conn.rollback()
