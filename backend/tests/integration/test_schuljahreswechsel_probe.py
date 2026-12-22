"""Probe des Schuljahreswechsels 2026/27 → 2027/28 mit gestelltem Datum (Päckchen Q, Schritt 7).

Die Schritte 1–6 haben ihre Teile je für sich geprüft. Hier läuft der Wechsel einmal am Stück
durch, mit echten Kalendern und den Tagen, an denen die Schule ihn erlebt:

    15.06.2027  Checkliste erscheint, Kalender 2027/28 steht
    28./29.07.  letzter Schultag 2026/27, Nacht danach: Planung ins Archiv
    20.08.      Sommer nach dem Stichtag: kein Fehler, Montagslauf teilt nichts zu
    13.09.      erster Schultag 2027/28
    22.09.      Montagslauf zu spät: Wechsel mit Startwert und zwei nachgebuchten Wochen

Eine Kursstufengruppe (ohne Klasse) läuft über beide Jahre, eine Gruppe mit Klasse endet mit dem
ersten. Gegen die Testdatenbank; die Kalender stehen nur im Prozess, nicht in der Datenbank.
"""
from datetime import date

import psycopg2
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core import betreiber_konfiguration as bk
from app.planning.calendar import SchoolYearConfig
from tests.integration.conftest import TEACHER1_PSEUDO

J26 = SchoolYearConfig(schuljahr="2026/27", beginn=date(2026, 9, 14), ende=date(2027, 7, 28),
                       halbjahreswechsel=date(2027, 2, 1))
J27 = SchoolYearConfig(schuljahr="2027/28", beginn=date(2027, 9, 13), ende=date(2028, 7, 26),
                       halbjahreswechsel=date(2028, 1, 31))
KURS, KLASSENGRUPPE, KLASSE = 990060, 990061, 990062
KONTO = "sjw-probe-konto"
GRUPPEN = (KURS, KLASSENGRUPPE, KLASSE)


@pytest.fixture(autouse=True)
def kalender(monkeypatch):
    """Nur die beiden Jahre der Probe, Stichtag 08-01 (Vorgabe)."""
    werte = {k: v for k, v in bk._werte.items() if not k.startswith("schuljahr:") and k != "school_year"}
    werte |= {"schuljahr:2026/27": J26, "schuljahr:2027/28": J27}
    monkeypatch.setattr(bk, "_werte", werte)


@pytest.fixture
def sync_conn(db_url, run_migrations):
    conn = psycopg2.connect(db_url.replace("postgresql+asyncpg://", "postgresql://"))

    def raeumen():
        conn.rollback()
        with conn.cursor() as cur:
            cur.execute("DELETE FROM budget_accrual WHERE pseudonym = %s", (KONTO,))
            cur.execute("DELETE FROM pseudonym_audit WHERE pseudonym = %s", (KONTO,))
            cur.execute("DELETE FROM context_nodes WHERE write_scope_group_id = ANY(%s)", (list(GRUPPEN),))
            cur.execute("DELETE FROM lesson_slots WHERE group_id = ANY(%s)", (list(GRUPPEN),))
            cur.execute("DELETE FROM group_week_patterns WHERE group_id = ANY(%s)", (list(GRUPPEN),))
            cur.execute("DELETE FROM group_memberships WHERE group_id = ANY(%s)", (list(GRUPPEN),))
            cur.execute("DELETE FROM groups WHERE id = ANY(%s)", (list(GRUPPEN),))
        conn.commit()

    raeumen()
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO groups (id, name, slug, type, created_at) VALUES"
            " (%s,'ch-tl-abi28','sjw-probe-kurs','teaching_group','2026-09-01'),"
            " (%s,'m-8a','sjw-probe-klassengruppe','teaching_group','2026-09-01'),"
            " (%s,'8a','sjw-probe-klasse','school_class','2026-09-01')",
            GRUPPEN,
        )
        cur.execute("INSERT INTO group_source_classes (group_id, class_group_id) VALUES (%s,%s)",
                    (KLASSENGRUPPE, KLASSE))
        for gid in (KURS, KLASSENGRUPPE):
            cur.execute("INSERT INTO group_memberships (group_id, pseudonym, role_in_group, herkunft)"
                        " VALUES (%s,%s,'teacher','eigen')", (gid, TEACHER1_PSEUDO))
        cur.execute("INSERT INTO group_week_patterns (group_id, halbjahr, weekday, start_period, periods,"
                    " rhythmus) VALUES (%s,1,0,1,1,'woechentlich')", (KURS,))
    conn.commit()
    yield conn
    raeumen()
    conn.close()


def _db(async_engine):
    return async_sessionmaker(async_engine, class_=AsyncSession, expire_on_commit=False)()


def _planung(conn, art, titel, schuljahr, valid_until):
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO context_nodes (category, content_type, title, metadata, read_scope,"
            " read_scope_group_id, write_scope, write_scope_group_id, owner_pseudonym, status, valid_until)"
            " VALUES ('artifact',%s,%s,%s::jsonb,'group_teachers',%s,'group_teachers',%s,%s,'active',%s)"
            " RETURNING id",
            (art, titel, f'{{"schuljahr": "{schuljahr}"}}', KURS, KURS, TEACHER1_PSEUDO, valid_until),
        )
        knoten = cur.fetchone()[0]
    conn.commit()
    return knoten


def _status(conn, knoten):
    conn.rollback()
    with conn.cursor() as cur:
        cur.execute("SELECT status FROM context_nodes WHERE id = %s", (knoten,))
        return cur.fetchone()[0]


# ── Status-Seite ────────────────────────────────────────────────────────────────


async def test_status_vom_juni_bis_september(sync_conn, async_engine):
    from app.betrieb.schuljahreswechsel import erheben

    with sync_conn.cursor() as cur:
        cur.execute("INSERT INTO pseudonym_audit (pseudonym, role) VALUES (%s,'student')", (KONTO,))
        cur.execute("INSERT INTO budget_accrual (pseudonym, schuljahr, letzte_woche) VALUES (%s,'2026/27',38)",
                    (KONTO,))
    sync_conn.commit()

    async with _db(async_engine) as db:
        juni, liste_juni = await erheben(db, date(2027, 6, 15))
        sommer, liste_sommer = await erheben(db, date(2027, 8, 20))
        montag, _ = await erheben(db, date(2027, 9, 13))
        spaet, liste_spaet = await erheben(db, date(2027, 9, 22))

    # Juni: Beide Jahre stehen, nichts zählt; die Checkliste zeigt den Kalender des neuen Jahres.
    assert [b for b in juni if b.zaehlt] == []
    punkte = {p.schluessel: p for p in liste_juni.punkte}
    assert liste_juni.schuljahr == "2027/28" and punkte["kalender"].zustand == "ok"
    assert punkte["montagslauf"].zustand == "wartet"
    assert not any(b.art == "fehlt" for b in juni)

    # Sommer nach dem Stichtag: 2027/28 läuft, kein Problem; der Montagslauf wartet auf den 13.09.
    assert [b for b in sommer if b.zaehlt] == []
    assert {p.schluessel: p for p in liste_sommer.punkte}["montagslauf"].text.endswith("13.09.2027.")

    # Am ersten Schultag selbst noch kein Befund, danach „Wechsel ausstehend“.
    assert not any(b.art == "Wechsel ausstehend" for b in montag)
    [ausstehend] = [b for b in spaet if b.art == "Wechsel ausstehend"]
    assert ausstehend.zaehlt
    assert {p.schluessel: p for p in liste_spaet.punkte}["montagslauf"].zustand == "offen"


# ── Montagslauf ─────────────────────────────────────────────────────────────────


async def test_montagslauf_sommer_und_spaeter_wechsel(sync_conn, async_engine):
    from app.budget.accrual import plane

    with sync_conn.cursor() as cur:
        cur.execute("INSERT INTO budget_accrual (pseudonym, schuljahr, letzte_woche) VALUES (%s,'2026/27',38)",
                    (KONTO,))
    sync_conn.commit()

    async def lauf(tag, cfg, startwert=None):
        async with _db(async_engine) as db:
            return await plane(db, KONTO, wochenbetrag_usd=1.0, aktuelle_grenze_usd=40.0,
                               verbrauch_usd=33.0, stichtag=tag, cfg=cfg, startwert_usd=startwert)

    # Die Montage vom 02.08. (erster nach dem letzten Schultag, schon 2027/28) bis 06.09.: Sommer.
    for tag, cfg in ((date(2027, 8, 2), J27), (date(2027, 8, 20), J27), (date(2027, 9, 6), J27)):
        z = await lauf(tag, cfg)
        assert not z.zu_tun and z.grund.startswith("Sommerferien"), (tag, z.grund)

    # Erster Lauf erst in der zweiten Unterrichtswoche: Wechsel, Verbrauch seit Schulbeginn, zwei Wochen.
    z = await lauf(date(2027, 9, 22), J27, startwert=0.30)
    assert z.jahreswechsel and z.gebuchte_wochen == 2
    assert z.verbrauch_neu_usd == pytest.approx(0.30)
    assert z.neue_grenze_usd == pytest.approx(2.0)  # zwei Wochenbeträge


# ── Lebenszyklus ────────────────────────────────────────────────────────────────


async def test_planung_des_alten_jahres_geht_nach_dem_letzten_schultag_ins_archiv(sync_conn, async_engine):
    from app.crons.node_lifecycle_service import archiviere_abgelaufene

    stunde = _planung(sync_conn, "unterrichtsstunde", "Redox 1", "2026/27", J26.ende)
    einheit = _planung(sync_conn, "unterrichtseinheit", "Redox", "2026/27", J26.ende)
    neu = _planung(sync_conn, "unterrichtseinheit", "Organik", "2027/28", J27.ende)

    async with _db(async_engine) as db:
        await archiviere_abgelaufene(db, heute=J26.ende)
        await db.commit()
    assert {_status(sync_conn, k) for k in (stunde, einheit, neu)} == {"active"}

    async with _db(async_engine) as db:
        await archiviere_abgelaufene(db, heute=date(2027, 7, 29))
        await db.commit()
    assert (_status(sync_conn, stunde), _status(sync_conn, einheit)) == ("archived", "archived")
    assert _status(sync_conn, neu) == "active"


# ── Gruppen, Muster und Termine ─────────────────────────────────────────────────


async def test_kursstufe_bleibt_klassengruppe_endet(sync_conn, async_engine):
    from app.betrieb.schuljahreswechsel import _gruppen
    from app.db.models import Group
    from app.groups.aktualitaet import gruppen_mit_beleg, gruppen_mit_quellklasse, ist_aktuell
    from app.planning.slot_generator import generate_slots

    heute = date(2027, 9, 20)
    async with _db(async_engine) as db:
        # Termine im ersten Jahr, dann im zweiten: kein 409, beide Jahre stehen nebeneinander.
        assert (await generate_slots(db, KURS, 1, cfg=J26)).created > 0
        vorher = (await generate_slots(db, KURS, 1, cfg=J27)).created
        assert vorher > 0
        # Neuaufbau im zweiten Jahr lässt das erste stehen.
        await generate_slots(db, KURS, 1, cfg=J27, regenerate=True)

    with sync_conn.cursor() as cur:
        cur.execute("SELECT count(*) FILTER (WHERE date <= %s), count(*) FILTER (WHERE date >= %s)"
                    " FROM lesson_slots WHERE group_id = %s", (J26.ende, J27.beginn, KURS))
        erstes, zweites = cur.fetchone()
    assert erstes > 0 and zweites == vorher

    async with _db(async_engine) as db:
        gruppen = {g.id: g for g in [await db.get(Group, KURS), await db.get(Group, KLASSENGRUPPE)]}
        beleg = await gruppen_mit_beleg(db, list(gruppen), J27)
        quellklasse = await gruppen_mit_quellklasse(db, list(gruppen))
        aktuell = {gid: ist_aktuell(g, beleg, J27, quellklasse, heute=heute) for gid, g in gruppen.items()}
        g, _, _ = await _gruppen(db, J27, heute)

    # Der Kurs ohne Klasse gehört zu 2027/28, die Gruppe der 8a aus 2026/27 nicht mehr.
    assert aktuell == {KURS: True, KLASSENGRUPPE: False}
    assert g >= 1  # der Kurs zählt in der Checkliste mit
