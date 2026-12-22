"""Ein Kursstufenkurs über zwei Schuljahre (Päckchen Q, Schritt 1, F1 (a)).

Ein Kursstufenkurs behält seine Gruppe über J1 und J2. `lesson_slots` trägt nur `halbjahr`
(1/2), kein Schuljahr. Bis Q hieß das im zweiten Jahr:

- Termine erzeugen: 409, weil die Prüfung die Termine des ersten Jahres zählte.
- „Neu aufbauen“: löschte die Mustertermine des ersten Jahres und hängte ihre Stunden um.
- Übersicht: zeigte beide Jahre gemischt.

Gegen die Datenbank, weil die Zusage im `WHERE` steckt.
"""
import time
import uuid
from datetime import date, timedelta

import psycopg2
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.auth.vorschau import Vorschau
from app.planning.calendar import SchoolYearConfig, load_school_year
from app.planning.slot_generator import generate_slots
from tests.integration.conftest import TEACHER1_PSEUDO

GRUPPE = 990040


def _jahr(schuljahr: str, montag: date) -> SchoolYearConfig:
    """Ein Mini-Schuljahr: eine Unterrichtswoche je Halbjahr."""
    return SchoolYearConfig(
        schuljahr=schuljahr,
        beginn=montag,
        ende=montag + timedelta(days=11),
        halbjahreswechsel=montag + timedelta(days=7),
        ferien=[],
        feiertage=[],
        unterrichtsfreie_tage=[],
    )


J1 = _jahr("2026/27", date(2026, 1, 5))
J2 = _jahr("2027/28", date(2027, 1, 4))


@pytest.fixture(scope="module")
def sync_conn(db_url, run_migrations):
    conn = psycopg2.connect(db_url.replace("postgresql+asyncpg://", "postgresql://"))
    yield conn
    conn.close()


@pytest.fixture(autouse=True)
def bestand(sync_conn):
    """Eine Kursstufengruppe mit Lehrkraft und einem Wochenmuster (Montag, 1. Stunde)."""
    def raeumen():
        sync_conn.rollback()
        with sync_conn.cursor() as cur:
            cur.execute("DELETE FROM lesson_slots WHERE group_id = %s", (GRUPPE,))
            cur.execute("DELETE FROM context_nodes WHERE write_scope_group_id = %s", (GRUPPE,))
            cur.execute("DELETE FROM slot_plan_snapshots WHERE group_id = %s", (GRUPPE,))
            cur.execute("DELETE FROM group_week_patterns WHERE group_id = %s", (GRUPPE,))
            cur.execute("DELETE FROM group_memberships WHERE group_id = %s", (GRUPPE,))
            cur.execute("DELETE FROM groups WHERE id = %s", (GRUPPE,))
        sync_conn.commit()

    raeumen()
    with sync_conn.cursor() as cur:
        cur.execute(
            "INSERT INTO groups (id, name, slug, type)"
            " VALUES (%s,'ch-tl-abi28','kursstufe-zwei-jahre-test','teaching_group')",
            (GRUPPE,),
        )
        cur.execute(
            "INSERT INTO group_memberships (group_id, pseudonym, role_in_group, herkunft)"
            " VALUES (%s,%s,'teacher','eigen')",
            (GRUPPE, TEACHER1_PSEUDO),
        )
        cur.execute(
            "INSERT INTO group_week_patterns (group_id, halbjahr, weekday, start_period,"
            " periods, rhythmus) VALUES (%s,1,0,1,1,'woechentlich')",
            (GRUPPE,),
        )
    sync_conn.commit()
    yield
    raeumen()


def _slots(conn):
    conn.rollback()
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id::text, date, thema FROM lesson_slots WHERE group_id = %s"
            " ORDER BY date, start_period",
            (GRUPPE,),
        )
        return cur.fetchall()


def _slot(conn, datum, *, thema=None, halbjahr=1):
    conn.rollback()
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO lesson_slots (id, group_id, date, start_period, periods, halbjahr,"
            " kategorie, source, thema) VALUES (%s,%s,%s,1,1,%s,'unterricht','pattern',%s)",
            (str(uuid.uuid4()), GRUPPE, datum, halbjahr, thema),
        )
    conn.commit()


@pytest.fixture
def erzeuge(async_engine):
    async def _lauf(cfg, **kw):
        factory = async_sessionmaker(async_engine, class_=AsyncSession, expire_on_commit=False)
        async with factory() as db:
            return await generate_slots(db, GRUPPE, 1, cfg=cfg, **kw)

    return _lauf


class TestTermineJeSchuljahr:
    async def test_zweites_jahr_erzeugt_ohne_409(self, sync_conn, erzeuge):
        await erzeuge(J1)
        stats = await erzeuge(J2)

        assert stats.created == 1
        daten = [z[1] for z in _slots(sync_conn)]
        assert daten == [J1.beginn, J2.beginn]

    async def test_neuaufbau_im_zweiten_jahr_laesst_das_erste_stehen(self, sync_conn, erzeuge):
        # Im ersten Jahr geplant: Der Termin trägt ein Thema.
        _slot(sync_conn, J1.beginn, thema="Redoxreaktionen")
        await erzeuge(J2)
        vorher = {z[0]: z for z in _slots(sync_conn) if z[1] == J1.beginn}

        stats = await erzeuge(J2, regenerate=True)

        nachher = {z[0]: z for z in _slots(sync_conn) if z[1] == J1.beginn}
        assert nachher == vorher, "Der Termin des ersten Jahres darf sich nicht ändern"
        assert stats.umgehaengt == 0
        # Und das Thema ist nicht auf das zweite Jahr gewandert.
        assert [z[2] for z in _slots(sync_conn) if z[1] == J2.beginn] == [None]

    async def test_vorschau_des_neuaufbaus_zaehlt_nur_das_jahr(self, sync_conn, erzeuge):
        _slot(sync_conn, J1.beginn, thema="Redoxreaktionen")
        await erzeuge(J2)

        stats = await erzeuge(J2, regenerate=True, dry_run=True)

        assert stats.umgehaengt == 0
        assert stats.verschont == 0


class TestUebersicht:
    async def test_zeigt_nur_das_laufende_schuljahr(self, sync_conn, test_client, auth_headers):
        cfg = load_school_year()
        vorjahr = cfg.beginn - timedelta(days=364)  # derselbe Wochentag ein Jahr früher
        _slot(sync_conn, vorjahr, thema="aus J1")
        _slot(sync_conn, cfg.beginn, thema="aus J2")

        resp = await test_client.get(f"/planning/groups/{GRUPPE}/overview", headers=auth_headers)

        assert resp.status_code == 200, resp.text
        themen = [s["thema"] for s in resp.json()["slots"]]
        assert themen == ["aus J2"]
        assert resp.json()["balance"]["total_slots"] == 1

    async def test_jetzt_und_bilanz_ebenso(self, sync_conn, test_client, auth_headers):
        cfg = load_school_year()
        _slot(sync_conn, cfg.beginn - timedelta(days=364), thema="aus J1")

        bilanz = await test_client.get(f"/planning/groups/{GRUPPE}/balance", headers=auth_headers)
        jetzt = await test_client.get(f"/planning/groups/{GRUPPE}/jetzt", headers=auth_headers)

        assert bilanz.status_code == 200, bilanz.text
        assert bilanz.json()["total_slots"] == 0
        assert jetzt.status_code == 200, jetzt.text
        assert jetzt.json()["hat_plan"] is False


# ── Schritt 2: das erste Jahr in der Archivansicht ─────────────────────────────


def _einheit(conn, titel, schuljahr, *, status):
    conn.rollback()
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO context_nodes (category, content_type, title, metadata, read_scope,"
            " read_scope_group_id, write_scope, write_scope_group_id, owner_pseudonym, status)"
            " VALUES ('artifact','unterrichtseinheit',%s,%s::jsonb,'group_teachers',%s,"
            " 'group_teachers',%s,%s,%s)",
            (titel, f'{{"schuljahr": "{schuljahr}"}}', GRUPPE, GRUPPE, TEACHER1_PSEUDO, status),
        )
    conn.commit()


def _vorjahr_von(cfg) -> str:
    anfang = int(cfg.schuljahr[:4]) - 1
    return f"{anfang}/{(anfang + 1) % 100:02d}"


class TestVorjahr:
    async def test_uebersicht_nennt_das_vorjahr(self, sync_conn, test_client, auth_headers):
        cfg = load_school_year()
        _slot(sync_conn, cfg.beginn - timedelta(days=364))

        ov = (await test_client.get(f"/planning/groups/{GRUPPE}/overview", headers=auth_headers)).json()

        assert ov["vorjahr"] == _vorjahr_von(cfg)

    async def test_ohne_fruehere_termine_kein_vorjahr(self, sync_conn, test_client, auth_headers):
        _slot(sync_conn, load_school_year().beginn)

        ov = (await test_client.get(f"/planning/groups/{GRUPPE}/overview", headers=auth_headers)).json()

        assert ov["vorjahr"] is None

    async def test_archiv_mit_jahresfilter(self, sync_conn, test_client, auth_headers):
        cfg = load_school_year()
        vorjahr = _vorjahr_von(cfg)
        _einheit(sync_conn, "Redox (J1)", vorjahr, status="archived")
        _einheit(sync_conn, "Organik (J2)", cfg.schuljahr, status="active")

        alle = await test_client.get(f"/planning/archive/groups/{GRUPPE}", headers=auth_headers)
        nur_j1 = await test_client.get(
            f"/planning/archive/groups/{GRUPPE}", params={"schuljahr": vorjahr}, headers=auth_headers,
        )

        assert alle.status_code == 200, alle.text
        assert {e["titel"] for e in alle.json()["einheiten"]} == {"Redox (J1)", "Organik (J2)"}
        assert [e["titel"] for e in nur_j1.json()["einheiten"]] == ["Redox (J1)"]
        assert nur_j1.json()["gruppe"]["zugang"] == "mitglied"

    async def test_fremde_lehrkraft_sieht_nichts(self, sync_conn, test_client, auth_headers_teacher2):
        _einheit(sync_conn, "Redox (J1)", _vorjahr_von(load_school_year()), status="archived")

        resp = await test_client.get(
            f"/planning/archive/groups/{GRUPPE}", params={"schuljahr": _vorjahr_von(load_school_year())},
            headers=auth_headers_teacher2,
        )

        assert resp.status_code == 404  # wie das Archiv sonst: kein Hinweis, ob es die Gruppe gibt

    async def test_vorschau_sieht_nichts(self, sync_conn, test_client, jwt_service):
        """In der Vorschau ist die Lehrkraft eine gedachte Schüler:in — das Archiv bleibt zu."""
        jetzt = int(time.time())
        token, _ = jwt_service.issue(
            pseudonym=TEACHER1_PSEUDO, roles=["student"], grade="11",
            preview=Vorschau(echte_rollen=["teacher"], beginn=jetzt, sitzung_ablauf=jetzt + 3600),
            exp=jetzt + 3600,
        )

        resp = await test_client.get(
            f"/planning/archive/groups/{GRUPPE}", params={"schuljahr": _vorjahr_von(load_school_year())},
            headers={"Cookie": f"session={token}"},
        )

        assert resp.status_code == 403

    async def test_unlesbares_schuljahr(self, test_client, auth_headers):
        resp = await test_client.get(
            f"/planning/archive/groups/{GRUPPE}", params={"schuljahr": "2026"}, headers=auth_headers,
        )
        assert resp.status_code == 422
