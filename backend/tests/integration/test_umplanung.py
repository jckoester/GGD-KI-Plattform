"""Umplanung über die Planungs-Endpunkte (Plan Stundenplan-Abgleich, Schritt 4).

Was die Endpunkte zusagen:

* Ausfall, Verlegung und zusätzlicher Termin wirken nur in **eigenen** Unterrichtsgruppen
  (404 für fremde Gruppen und fremde Termine, 403 für eine bekannte fremde Gruppe).
* Eine Verlegung setzt den Ursprung auf `verlegt` mit Verweis auf den Zieltermin, ohne
  Umplanungsbedarf; der Inhalt wandert nicht mit.
* Von Hand eingetragene Fakten tragen `source='manual'`, damit der Abgleich sie nur meldet.
* Vor jeder Änderung liegt ein Snapshot der Gruppe.
"""
from datetime import date, timedelta
from uuid import uuid4

import psycopg2
import pytest

LEHRKRAFT = "umplanung-test-lehrkraft"
FREMD = "umplanung-test-fremd"
GRUPPE = 990050
FREMDE_GRUPPE = 990051
DATUM = date(2027, 3, 10)


@pytest.fixture(scope="module")
def sync_conn(db_url, run_migrations):
    conn = psycopg2.connect(db_url.replace("postgresql+asyncpg://", "postgresql://"))
    yield conn
    conn.close()


@pytest.fixture
def auth_lehrkraft(jwt_service):
    token, _ = jwt_service.issue(pseudonym=LEHRKRAFT, roles=["teacher"], grade=None)
    return {"Cookie": f"session={token}"}


def _raeumen(conn):
    conn.rollback()
    with conn.cursor() as cur:
        cur.execute("DELETE FROM lesson_slots WHERE group_id IN (%s, %s)",
                    (GRUPPE, FREMDE_GRUPPE))
        cur.execute("DELETE FROM slot_plan_snapshots WHERE group_id IN (%s, %s)",
                    (GRUPPE, FREMDE_GRUPPE))
        cur.execute("DELETE FROM group_memberships WHERE group_id IN (%s, %s)",
                    (GRUPPE, FREMDE_GRUPPE))
        cur.execute("DELETE FROM groups WHERE id IN (%s, %s)", (GRUPPE, FREMDE_GRUPPE))
    conn.commit()


@pytest.fixture(autouse=True)
def gruppen(sync_conn):
    _raeumen(sync_conn)
    with sync_conn.cursor() as cur:
        for gid, slug, pseudo in ((GRUPPE, "umplanung-eigen", LEHRKRAFT),
                                  (FREMDE_GRUPPE, "umplanung-fremd", FREMD)):
            cur.execute(
                "INSERT INTO groups (id, name, slug, type) VALUES (%s,%s,%s,'teaching_group')",
                (gid, slug, slug),
            )
            cur.execute(
                "INSERT INTO group_memberships (group_id, pseudonym, role_in_group, herkunft)"
                " VALUES (%s,%s,'teacher','eigen')",
                (gid, pseudo),
            )
    sync_conn.commit()
    yield
    _raeumen(sync_conn)


def _slot(conn, *, gid=GRUPPE, datum=DATUM, sp=2, kategorie="unterricht",
          thema=None, source="pattern"):
    sid = uuid4()
    conn.rollback()
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO lesson_slots (id, group_id, date, start_period, periods, halbjahr,"
            " kategorie, thema, source) VALUES (%s,%s,%s,%s,1,1,%s,%s,%s)",
            (str(sid), gid, datum, sp, kategorie, thema, source),
        )
    conn.commit()
    return sid


def _lese(conn, sid):
    conn.rollback()
    with conn.cursor() as cur:
        cur.execute(
            "SELECT kategorie, source, anpassung_noetig, verlegt_auf_slot_id, note,"
            " start_period, date FROM lesson_slots WHERE id = %s",
            (str(sid),),
        )
        return cur.fetchone()


def _snapshots(conn, gid):
    conn.rollback()
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM slot_plan_snapshots WHERE group_id = %s", (gid,))
        return cur.fetchone()[0]


async def test_ausfall_von_hand_bekommt_source_manual(
    test_client, auth_lehrkraft, sync_conn
):
    sid = _slot(sync_conn, thema="Titration")
    before = _snapshots(sync_conn, GRUPPE)
    resp = await test_client.post(
        "/planning/absences",
        json={"datum": DATUM.isoformat(), "reichweite": "gruppe", "group_id": GRUPPE,
              "notiz": "Fortbildung"},
        headers=auth_lehrkraft,
    )
    assert resp.status_code == 201, resp.text
    assert resp.json() == {"betroffen": 1, "slot_ids": [str(sid)], "mit_inhalt": 1}

    kategorie, source, anpassung, _, note, _, _ = _lese(sync_conn, sid)
    assert (kategorie, source, anpassung) == ("ausfall", "manual", True)
    assert note == "Fortbildung"
    assert _snapshots(sync_conn, GRUPPE) == before + 1


async def test_verlegung_legt_leeren_zieltermin_an_und_verknuepft(
    test_client, auth_lehrkraft, sync_conn
):
    ursprung = _slot(sync_conn, thema="Bruchrechnung")
    ziel_datum = DATUM + timedelta(days=1)
    resp = await test_client.post(
        "/planning/transfers",
        json={"ursprung_id": str(ursprung), "ziel_datum": ziel_datum.isoformat(),
              "ziel_start_period": 4, "notiz": "Klassenfahrt-Vorbereitung"},
        headers=auth_lehrkraft,
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["ziel_neu"] is True

    kategorie, source, anpassung, verweis, note, _, _ = _lese(sync_conn, ursprung)
    assert (kategorie, source, anpassung) == ("verlegt", "manual", False)
    assert str(verweis) == body["ziel_id"]
    assert note == "Klassenfahrt-Vorbereitung"

    ziel = _lese(sync_conn, body["ziel_id"])
    assert ziel[0] == "unterricht"
    assert ziel[1] == "manual"
    assert ziel[5] == 4 and ziel[6] == ziel_datum


async def test_verlegung_auf_leeren_bestehenden_termin_nutzt_ihn(
    test_client, auth_lehrkraft, sync_conn
):
    ursprung = _slot(sync_conn)
    ziel = _slot(sync_conn, datum=DATUM + timedelta(days=2), sp=1, source="pattern")
    resp = await test_client.post(
        "/planning/transfers",
        json={"ursprung_id": str(ursprung), "ziel_datum": (DATUM + timedelta(days=2)).isoformat(),
              "ziel_start_period": 1},
        headers=auth_lehrkraft,
    )
    assert resp.status_code == 201, resp.text
    assert resp.json() == {"ursprung_id": str(ursprung), "ziel_id": str(ziel), "ziel_neu": False}
    assert str(_lese(sync_conn, ursprung)[3]) == str(ziel)


async def test_verlegung_auf_belegten_termin_wird_abgewiesen(
    test_client, auth_lehrkraft, sync_conn
):
    ursprung = _slot(sync_conn)
    _slot(sync_conn, datum=DATUM + timedelta(days=2), sp=1, thema="Schon geplant")
    resp = await test_client.post(
        "/planning/transfers",
        json={"ursprung_id": str(ursprung), "ziel_datum": (DATUM + timedelta(days=2)).isoformat(),
              "ziel_start_period": 1},
        headers=auth_lehrkraft,
    )
    assert resp.status_code == 409, resp.text
    assert _lese(sync_conn, ursprung)[0] == "unterricht"


async def test_verlegung_einer_ausgefallenen_stunde_wird_abgewiesen(
    test_client, auth_lehrkraft, sync_conn
):
    ursprung = _slot(sync_conn, kategorie="ausfall")
    resp = await test_client.post(
        "/planning/transfers",
        json={"ursprung_id": str(ursprung), "ziel_datum": (DATUM + timedelta(days=1)).isoformat(),
              "ziel_start_period": 1},
        headers=auth_lehrkraft,
    )
    assert resp.status_code == 409, resp.text


async def test_verlegung_fremder_termin_ist_nicht_gefunden(
    test_client, auth_lehrkraft, sync_conn
):
    fremd = _slot(sync_conn, gid=FREMDE_GRUPPE)
    resp = await test_client.post(
        "/planning/transfers",
        json={"ursprung_id": str(fremd), "ziel_datum": (DATUM + timedelta(days=1)).isoformat(),
              "ziel_start_period": 1},
        headers=auth_lehrkraft,
    )
    assert resp.status_code == 404, resp.text
    assert _lese(sync_conn, fremd)[0] == "unterricht"


async def test_zusatztermin_anlegen_und_doppelt_abweisen(
    test_client, auth_lehrkraft, sync_conn
):
    body = {"group_id": GRUPPE, "datum": DATUM.isoformat(), "start_period": 5,
            "notiz": "Vertretung"}
    resp = await test_client.post("/planning/extra-slots", json=body, headers=auth_lehrkraft)
    assert resp.status_code == 201, resp.text
    kategorie, source, _, _, note, sp, datum = _lese(sync_conn, resp.json()["slot_id"])
    assert (kategorie, source, note, sp, datum) == ("unterricht", "manual", "Vertretung", 5, DATUM)

    zweimal = await test_client.post("/planning/extra-slots", json=body, headers=auth_lehrkraft)
    assert zweimal.status_code == 409, zweimal.text


async def test_zusatztermin_in_fremder_gruppe_ist_verboten(
    test_client, auth_lehrkraft, sync_conn
):
    resp = await test_client.post(
        "/planning/extra-slots",
        json={"group_id": FREMDE_GRUPPE, "datum": DATUM.isoformat(), "start_period": 1},
        headers=auth_lehrkraft,
    )
    assert resp.status_code == 403, resp.text


async def test_ausfall_zuruecknehmen_nach_handeintrag(
    test_client, auth_lehrkraft, sync_conn
):
    sid = _slot(sync_conn, thema="Titration")
    await test_client.post(
        "/planning/absences",
        json={"datum": DATUM.isoformat(), "reichweite": "gruppe", "group_id": GRUPPE},
        headers=auth_lehrkraft,
    )
    weg = await test_client.delete(
        f"/planning/absences?datum={DATUM.isoformat()}&reichweite=gruppe&group_id={GRUPPE}",
        headers=auth_lehrkraft,
    )
    assert weg.status_code == 200, weg.text
    assert weg.json()["betroffen"] == 1
    kategorie, _, anpassung, _, _, _, _ = _lese(sync_conn, sid)
    assert (kategorie, anpassung) == ("unterricht", False)


async def test_stundenplan_hinweise_nur_fuer_eigene_gruppen(
    test_client, auth_lehrkraft, sync_conn, jwt_service
):
    """Der Hinweis aus dem Abgleich erscheint der Lehrkraft der Gruppe — einer fremden nicht."""
    sid = _slot(sync_conn, kategorie="ausfall", thema="Titration", source="import")
    with sync_conn.cursor() as cur:
        cur.execute("UPDATE lesson_slots SET anpassung_noetig = true WHERE id = %s", (str(sid),))
    sync_conn.commit()

    resp = await test_client.get(f"/planning/groups/{GRUPPE}/stundenplan-hinweise",
                                 headers=auth_lehrkraft)
    assert resp.status_code == 200, resp.text
    assert [h["art"] for h in resp.json()] == ["ausfall_offen"]
    assert resp.json()[0]["slot_id"] == str(sid)

    token, _ = jwt_service.issue(pseudonym=FREMD, roles=["teacher"], grade=None)
    fremd = await test_client.get(f"/planning/groups/{GRUPPE}/stundenplan-hinweise",
                                  headers={"Cookie": f"session={token}"})
    assert fremd.status_code == 403, fremd.text


async def test_verlegten_inhalt_ohne_assistent_verschieben(
    test_client, auth_lehrkraft, sync_conn
):
    ursprung = _slot(sync_conn, thema="Prozentrechnung")
    ziel_datum = DATUM + timedelta(days=2)
    resp = await test_client.post(
        "/planning/transfers",
        json={"ursprung_id": str(ursprung), "ziel_datum": ziel_datum.isoformat(),
              "ziel_start_period": 3},
        headers=auth_lehrkraft,
    )
    assert resp.status_code == 201, resp.text
    ziel_id = resp.json()["ziel_id"]

    resp = await test_client.post(
        f"/planning/slots/{ursprung}/inhalt-verschieben",
        json={"to_slot_id": ziel_id},
        headers=auth_lehrkraft,
    )
    assert resp.status_code == 200, resp.text

    _, _, anpassung, _, _, _, _ = _lese(sync_conn, ursprung)
    assert anpassung is False
    thema_ursprung = _leses_thema(sync_conn, ursprung)
    thema_ziel = _leses_thema(sync_conn, ziel_id)
    assert thema_ursprung is None
    assert thema_ziel == "Prozentrechnung"


async def test_verschieben_auf_belegten_termin_wird_abgewiesen(
    test_client, auth_lehrkraft, sync_conn
):
    ursprung = _slot(sync_conn, thema="Dreisatz", sp=5)
    belegt = _slot(sync_conn, thema="Anderes", sp=6)
    resp = await test_client.post(
        f"/planning/slots/{ursprung}/inhalt-verschieben",
        json={"to_slot_id": str(belegt)},
        headers=auth_lehrkraft,
    )
    assert resp.status_code == 409, resp.text
    assert _leses_thema(sync_conn, ursprung) == "Dreisatz"
    assert _leses_thema(sync_conn, belegt) == "Anderes"


def _leses_thema(conn, sid):
    conn.rollback()
    with conn.cursor() as cur:
        cur.execute("SELECT thema FROM lesson_slots WHERE id = %s", (str(sid),))
        return cur.fetchone()[0]


async def test_verlegung_offen_bleibt_bis_zur_pruefung_durch_die_lehrkraft(
    test_client, auth_lehrkraft, sync_conn
):
    # Der Hinweis gilt für Verlegungen aus dem Stundenplan (source='import'); von Hand
    # eingetragene stehen nicht in der Liste. Darum hier eine importierte Verlegung.
    ursprung = _slot(sync_conn, thema="Mittelwert", sp=7, source="import")
    ziel = _slot(sync_conn, sp=7, datum=DATUM + timedelta(days=3), source="import")
    conn = sync_conn
    conn.rollback()
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE lesson_slots SET kategorie='verlegt', verlegt_auf_slot_id=%s WHERE id=%s",
            (str(ziel), str(ursprung)),
        )
    conn.commit()

    async def offene_arten():
        r = await test_client.get(f"/planning/groups/{GRUPPE}/stundenplan-hinweise",
                                  headers=auth_lehrkraft)
        assert r.status_code == 200, r.text
        return [h["art"] for h in r.json() if str(h["slot_id"]) == str(ursprung)]

    assert await offene_arten() == ["verlegung_offen"]

    resp = await test_client.patch(
        f"/planning/slots/{ursprung}",
        json={"verlegung_geprueft": True},
        headers=auth_lehrkraft,
    )
    assert resp.status_code == 200, resp.text
    assert await offene_arten() == []

    # Quittieren ist keine Verschiebung: der Inhalt bleibt am Ursprung.
    assert _leses_thema(sync_conn, ursprung) == "Mittelwert"
