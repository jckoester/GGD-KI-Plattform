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


# ── apply_sync: die Verknüpfung wird geschrieben (Päckchen F, Schritt 2) ─────

from datetime import timedelta  # noqa: E402

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker  # noqa: E402

from app.calendar.sync import NeuerSlot, SlotChange, SyncPlan, apply_sync  # noqa: E402

DIENSTAG = DATUM + timedelta(days=1)


def _slot_an(sync_conn, datum, stunde, kategorie="unterricht"):
    sid = uuid.uuid4()
    sync_conn.rollback()
    with sync_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO lesson_slots (id, group_id, date, start_period, periods,"
            " halbjahr, kategorie, source) VALUES (%s,%s,%s,%s,1,2,%s,'import')",
            (str(sid), GRUPPE, datum, stunde, kategorie),
        )
    sync_conn.commit()
    return sid


def _id_an(sync_conn, datum, stunde):
    (zeile,) = _lese_alle(
        sync_conn,
        "SELECT id FROM lesson_slots WHERE group_id = %s AND date = %s AND start_period = %s",
        GRUPPE, datum, stunde,
    )
    return zeile[0]


def _lese_alle(conn, sql, *werte):
    conn.rollback()
    with conn.cursor() as cur:
        cur.execute(sql, werte)
        return cur.fetchall()


def _aenderung(slot_id, **kw):
    return SlotChange(
        slot_id=slot_id, group_id=GRUPPE, datum=DATUM, start_period=3,
        von_kategorie=kw.pop("von", "unterricht"), nach_kategorie=kw.pop("nach", "verlegt"),
        anpassung_noetig=False, notiz=None, external_uid="v1", **kw,
    )


async def test_apply_verknuepft_den_ursprung_mit_dem_angelegten_ziel(sync_conn, async_engine):
    ursprung = _slot_an(sync_conn, DATUM, 3)
    plan = SyncPlan(
        changes=[_aenderung(ursprung, verlegt_nach=(GRUPPE, DIENSTAG, 6))],
        anzulegende=[NeuerSlot(group_id=GRUPPE, datum=DIENSTAG, start_period=6,
                               kategorie="unterricht", notiz=None, external_uid="v1")],
    )
    factory = async_sessionmaker(async_engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as db:
        await apply_sync(db, plan)

    (kat, verweis) = _lese_alle(
        sync_conn, "SELECT kategorie, verlegt_auf_slot_id FROM lesson_slots WHERE id = %s",
        str(ursprung),
    )[0]
    assert kat == "verlegt"
    assert str(verweis) == str(_id_an(sync_conn, DIENSTAG, 6))


async def test_apply_verknuepft_einen_neu_angelegten_ursprung(sync_conn, async_engine):
    ziel = _slot_an(sync_conn, DIENSTAG, 6)
    plan = SyncPlan(
        anzulegende=[NeuerSlot(group_id=GRUPPE, datum=DATUM, start_period=3,
                               kategorie="verlegt", notiz=None, external_uid="v1",
                               verlegt_nach=(GRUPPE, DIENSTAG, 6))],
    )
    factory = async_sessionmaker(async_engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as db:
        await apply_sync(db, plan)

    (verweis,) = _lese_alle(
        sync_conn,
        "SELECT verlegt_auf_slot_id FROM lesson_slots WHERE group_id = %s AND date = %s"
        " AND start_period = 3",
        GRUPPE, DATUM,
    )[0]
    assert str(verweis) == str(ziel)


async def test_rueckname_loest_den_verweis(sync_conn, async_engine):
    ziel = _slot_an(sync_conn, DIENSTAG, 6)
    ursprung = _slot_an(sync_conn, DATUM, 3, kategorie="verlegt")
    sync_conn.rollback()
    with sync_conn.cursor() as cur:
        cur.execute("UPDATE lesson_slots SET verlegt_auf_slot_id = %s WHERE id = %s",
                    (str(ziel), str(ursprung)))
    sync_conn.commit()

    plan = SyncPlan(changes=[_aenderung(ursprung, von="verlegt", nach="unterricht",
                                        loese_verlegung=True)])
    factory = async_sessionmaker(async_engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as db:
        await apply_sync(db, plan)

    (kat, verweis) = _lese_alle(
        sync_conn, "SELECT kategorie, verlegt_auf_slot_id FROM lesson_slots WHERE id = %s",
        str(ursprung),
    )[0]
    assert (kat, verweis) == ("unterricht", None)


# ── Stornierte Verlegung: Was mit dem Zieltermin geschieht (Päckchen F, Schritt 7) ──────────

def _verlegt(sync_conn, *, ziel_source="import", ziel_thema=None, geprueft=False):
    """Ursprung (verlegt) und Ziel, verknüpft. Gibt (ursprung, ziel) zurück."""
    ziel = _slot_an(sync_conn, DIENSTAG, 6)
    ursprung = _slot_an(sync_conn, DATUM, 3, kategorie="verlegt")
    sync_conn.rollback()
    with sync_conn.cursor() as cur:
        cur.execute("UPDATE lesson_slots SET source = %s, thema = %s WHERE id = %s",
                    (ziel_source, ziel_thema, str(ziel)))
        cur.execute("UPDATE lesson_slots SET verlegt_auf_slot_id = %s, verlegung_geprueft = %s"
                    " WHERE id = %s", (str(ziel), geprueft, str(ursprung)))
    sync_conn.commit()
    return ursprung, ziel


async def _storniere(async_engine, ursprung, *weitere):
    plan = SyncPlan(changes=[_aenderung(ursprung, von="verlegt", nach="unterricht",
                                        loese_verlegung=True), *weitere])
    factory = async_sessionmaker(async_engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as db:
        await apply_sync(db, plan)


def _ziel(sync_conn, ziel):
    return _lese_alle(
        sync_conn, "SELECT anpassung_noetig, source, thema FROM lesson_slots WHERE id = %s",
        str(ziel),
    )


def _zurueck_von(sync_conn, ziel):
    (wert,) = _lese_alle(
        sync_conn, "SELECT zurueckgenommen_von_slot_id FROM lesson_slots WHERE id = %s", str(ziel),
    )[0]
    return wert


async def test_stornierung_entfernt_den_leeren_zieltermin(sync_conn, async_engine):
    ursprung, ziel = _verlegt(sync_conn)
    await _storniere(async_engine, ursprung)
    assert _ziel(sync_conn, ziel) == []


async def test_stornierung_meldet_einen_zieltermin_mit_inhalt(sync_conn, async_engine):
    # Häufiger Fall: Ziel war ein Musterslot, die Lehrkraft hat den Inhalt schon verschoben.
    # Die Herkunft bleibt: An ihr erkennt der Hinweis, ob der Termin eine echte Stunde ist.
    # Der Ursprung steht am Ziel, damit der Stoff zurückfindet (Nachtrag 18.12.).
    ursprung, ziel = _verlegt(sync_conn, ziel_source="pattern", ziel_thema="Redoxreihe")
    await _storniere(async_engine, ursprung)
    assert _ziel(sync_conn, ziel) == [(True, "pattern", "Redoxreihe")]
    assert str(_zurueck_von(sync_conn, ziel)) == str(ursprung)


async def test_stornierung_laesst_einen_leeren_musterslot_stehen(sync_conn, async_engine):
    ursprung, ziel = _verlegt(sync_conn, ziel_source="pattern")
    await _storniere(async_engine, ursprung)
    assert _ziel(sync_conn, ziel) == [(False, "pattern", None)]
    assert _zurueck_von(sync_conn, ziel) is None


async def test_stornierung_laesst_ein_ziel_stehen_auf_das_noch_ein_termin_zeigt(sync_conn, async_engine):
    ursprung, ziel = _verlegt(sync_conn)
    anderer = _slot_an(sync_conn, DATUM, 5, kategorie="verlegt")
    sync_conn.rollback()
    with sync_conn.cursor() as cur:
        cur.execute("UPDATE lesson_slots SET verlegt_auf_slot_id = %s WHERE id = %s",
                    (str(ziel), str(anderer)))
    sync_conn.commit()
    await _storniere(async_engine, ursprung)
    assert len(_ziel(sync_conn, ziel)) == 1


async def test_stornierung_laesst_ein_ziel_stehen_das_der_plan_selbst_aendert(sync_conn, async_engine):
    ursprung, ziel = _verlegt(sync_conn)
    await _storniere(async_engine, ursprung, _aenderung(ziel, von="unterricht", nach="ausfall"))
    assert len(_ziel(sync_conn, ziel)) == 1


async def test_stornierung_setzt_die_pruefung_am_ursprung_zurueck(sync_conn, async_engine):
    ursprung, _ = _verlegt(sync_conn, geprueft=True)
    await _storniere(async_engine, ursprung)
    (geprueft,) = _lese_alle(
        sync_conn, "SELECT verlegung_geprueft FROM lesson_slots WHERE id = %s", str(ursprung),
    )[0]
    assert geprueft is False


async def test_neue_verlegung_auf_das_ziel_hebt_die_ruecknahme_auf(sync_conn, async_engine):
    ursprung, ziel = _verlegt(sync_conn, ziel_thema="Redoxreihe")
    await _storniere(async_engine, ursprung)
    assert _zurueck_von(sync_conn, ziel) is not None

    # Der Stundenplan verlegt erneut auf denselben Termin.
    plan = SyncPlan(changes=[_aenderung(ursprung, von="unterricht", nach="verlegt",
                                        verlegt_nach=(GRUPPE, DIENSTAG, 6))])
    factory = async_sessionmaker(async_engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as db:
        await apply_sync(db, plan)
    assert _zurueck_von(sync_conn, ziel) is None
