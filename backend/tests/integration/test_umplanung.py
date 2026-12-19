"""Umplanung über die Planungs-Endpunkte (Plan Stundenplan-Abgleich, Schritt 4).

Was die Endpunkte zusagen:

* Ausfall wirkt nur in **eigenen** Unterrichtsgruppen (404 für fremde Gruppen und fremde
  Termine, 403 für eine bekannte fremde Gruppe).
* Verlegungen und zusätzliche Stunden kommen nur aus dem Stundenplan-Import; von Hand
  eingetragen werden sie nicht mehr.
* Von Hand eingetragene Ausfälle tragen `source='manual'`, damit der Abgleich sie nur meldet.
* Den Inhalt einer verlegten Stunde verschiebt `inhalt-verschieben` auf einen leeren Termin.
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
    ursprung = _slot(sync_conn, thema="Prozentrechnung", source="import")
    ziel = _slot(sync_conn, datum=DATUM + timedelta(days=2), sp=3, source="import")
    _verlegung_importiert(sync_conn, ursprung, ziel)

    resp = await test_client.post(
        f"/planning/slots/{ursprung}/inhalt-verschieben",
        json={"to_slot_id": str(ziel)},
        headers=auth_lehrkraft,
    )
    assert resp.status_code == 200, resp.text

    _, _, anpassung, _, _, _, _ = _lese(sync_conn, ursprung)
    assert anpassung is False
    assert _leses_thema(sync_conn, ursprung) is None
    assert _leses_thema(sync_conn, ziel) == "Prozentrechnung"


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


def _verlegung_importiert(conn, ursprung, ziel):
    """Eine Verlegung so anlegen, wie der Stundenplan-Import sie hinterlässt."""
    conn.rollback()
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE lesson_slots SET kategorie='verlegt', verlegt_auf_slot_id=%s WHERE id=%s",
            (str(ziel), str(ursprung)),
        )
    conn.commit()


def _leses_thema(conn, sid):
    conn.rollback()
    with conn.cursor() as cur:
        cur.execute("SELECT thema FROM lesson_slots WHERE id = %s", (str(sid),))
        return cur.fetchone()[0]


async def test_verlegung_offen_bleibt_bis_zur_pruefung_durch_die_lehrkraft(
    test_client, auth_lehrkraft, sync_conn
):
    # Der Hinweis gilt für Verlegungen aus dem Stundenplan (source='import'); von Hand
    # eingetragene gibt es nicht mehr.
    ursprung = _slot(sync_conn, thema="Mittelwert", sp=7, source="import")
    ziel = _slot(sync_conn, sp=7, datum=DATUM + timedelta(days=3), source="import")
    _verlegung_importiert(sync_conn, ursprung, ziel)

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


# ── Zurückgenommene Verlegung: Stoff zurück (Nachtrag 18.12., aus der Browserprüfung) ──────


def _zurueckgenommen(conn, *, ziel_source="import", ursprung_thema=None):
    """Stand nach dem Abgleich: Ursprung wieder Unterricht, Stoff am Ziel. (ursprung, ziel)"""
    ursprung = _slot(conn, sp=4, thema=ursprung_thema, source="import")
    ziel = _slot(conn, sp=4, datum=DATUM + timedelta(days=1), thema="Satz des Pythagoras",
                 source=ziel_source)
    conn.rollback()
    with conn.cursor() as cur:
        cur.execute("UPDATE lesson_slots SET zurueckgenommen_von_slot_id = %s,"
                    " anpassung_noetig = true WHERE id = %s", (str(ursprung), str(ziel)))
    conn.commit()
    return ursprung, ziel


async def _hinweise_an(test_client, auth, sid):
    r = await test_client.get(f"/planning/groups/{GRUPPE}/stundenplan-hinweise", headers=auth)
    assert r.status_code == 200, r.text
    return [h for h in r.json() if str(h["slot_id"]) == str(sid)]


async def test_zurueckgenommene_verlegung_schiebt_den_stoff_zurueck_und_raeumt_auf(
    test_client, auth_lehrkraft, sync_conn
):
    ursprung, ziel = _zurueckgenommen(sync_conn)
    (h,) = await _hinweise_an(test_client, auth_lehrkraft, ziel)
    assert h["art"] == "verlegung_zurueckgenommen"
    assert str(h["ziel_id"]) == str(ursprung)
    assert (h["zurueck_moeglich"], h["bleiben_moeglich"]) == (True, False)

    resp = await test_client.post(f"/planning/slots/{ziel}/inhalt-zurueckschieben",
                                  headers=auth_lehrkraft)
    assert resp.status_code == 200, resp.text
    assert resp.json()["geloescht"] is True
    assert _leses_thema(sync_conn, ursprung) == "Satz des Pythagoras"
    assert _lese(sync_conn, ziel) is None


async def test_rueckgaengig_nach_dem_zurueckschieben_verliert_keinen_stoff(
    test_client, auth_lehrkraft, sync_conn
):
    # Der gelöschte Zieltermin ließe sich nicht wiederherstellen; ein Rückgängig, das den
    # Ursprung auf den Stand davor setzt, leerte ihn — der Stoff wäre weg.
    ursprung, ziel = _zurueckgenommen(sync_conn)
    await test_client.post(f"/planning/slots/{ziel}/inhalt-zurueckschieben", headers=auth_lehrkraft)
    sync_conn.rollback()
    with sync_conn.cursor() as cur:
        cur.execute("SELECT id FROM slot_plan_snapshots WHERE group_id = %s"
                    " ORDER BY created_at DESC LIMIT 1", (GRUPPE,))
        (snap,) = cur.fetchone()
    resp = await test_client.post(f"/planning/snapshots/{snap}/restore", headers=auth_lehrkraft)
    assert resp.status_code == 200, resp.text
    assert _leses_thema(sync_conn, ursprung) == "Satz des Pythagoras"


async def test_zurueckschieben_auf_eine_musterstunde_laesst_das_ziel_stehen(
    test_client, auth_lehrkraft, sync_conn
):
    ursprung, ziel = _zurueckgenommen(sync_conn, ziel_source="pattern")
    (h,) = await _hinweise_an(test_client, auth_lehrkraft, ziel)
    assert h["bleiben_moeglich"] is True

    resp = await test_client.post(f"/planning/slots/{ziel}/inhalt-zurueckschieben",
                                  headers=auth_lehrkraft)
    assert resp.status_code == 200, resp.text
    assert resp.json()["geloescht"] is False
    assert _leses_thema(sync_conn, ursprung) == "Satz des Pythagoras"
    assert _leses_thema(sync_conn, ziel) is None
    assert await _hinweise_an(test_client, auth_lehrkraft, ziel) == []


async def test_belegter_ursprung_nimmt_den_stoff_nicht_zurueck(
    test_client, auth_lehrkraft, sync_conn
):
    ursprung, ziel = _zurueckgenommen(sync_conn, ursprung_thema="Neues Thema")
    (h,) = await _hinweise_an(test_client, auth_lehrkraft, ziel)
    assert h["zurueck_moeglich"] is False

    resp = await test_client.post(f"/planning/slots/{ziel}/inhalt-zurueckschieben",
                                  headers=auth_lehrkraft)
    assert resp.status_code == 409, resp.text
    assert _leses_thema(sync_conn, ursprung) == "Neues Thema"
    assert _leses_thema(sync_conn, ziel) == "Satz des Pythagoras"


async def test_geprueft_bleibt_hier_nimmt_den_hinweis_weg(
    test_client, auth_lehrkraft, sync_conn
):
    _, ziel = _zurueckgenommen(sync_conn, ziel_source="pattern")
    resp = await test_client.post(f"/planning/slots/{ziel}/ruecknahme-geprueft",
                                  headers=auth_lehrkraft)
    assert resp.status_code == 200, resp.text
    assert await _hinweise_an(test_client, auth_lehrkraft, ziel) == []
    assert _leses_thema(sync_conn, ziel) == "Satz des Pythagoras"
    assert _lese(sync_conn, ziel)[2] is False  # anpassung_noetig


async def test_ohne_ruecknahme_gibt_es_nichts_zurueckzuschieben(
    test_client, auth_lehrkraft, sync_conn
):
    sid = _slot(sync_conn, sp=8, thema="Irgendwas")
    for pfad in ("inhalt-zurueckschieben", "ruecknahme-geprueft"):
        resp = await test_client.post(f"/planning/slots/{sid}/{pfad}", headers=auth_lehrkraft)
        assert resp.status_code == 409, resp.text


async def test_fremder_termin_bleibt_unberuehrt(test_client, auth_lehrkraft, sync_conn):
    ursprung = _slot(sync_conn, gid=FREMDE_GRUPPE, sp=4)
    ziel = _slot(sync_conn, gid=FREMDE_GRUPPE, sp=5, thema="Fremd")
    sync_conn.rollback()
    with sync_conn.cursor() as cur:
        cur.execute("UPDATE lesson_slots SET zurueckgenommen_von_slot_id = %s WHERE id = %s",
                    (str(ursprung), str(ziel)))
    sync_conn.commit()
    resp = await test_client.post(f"/planning/slots/{ziel}/inhalt-zurueckschieben",
                                  headers=auth_lehrkraft)
    assert resp.status_code == 404, resp.text
    assert _leses_thema(sync_conn, ziel) == "Fremd"
