"""„Alle meine Inhalte löschen“ (0.72, Päckchen BP, F2 b, F8) über die echte App.

Konto und Budget bleiben, geschützte Krisen-Chats bleiben, Geteiltes bleibt mit Eigentümerin.
Daten kommen über eine eigene Verbindung mit Commit dazu, weil die App in eigenen Sitzungen liest.
"""
import json
import time

import psycopg2
import pytest

from app.auth.vorschau import Vorschau

ICH = "inhalte-loeschen-pseudo"


@pytest.fixture
def verbindung(db_url, run_migrations):
    conn = psycopg2.connect(db_url.replace("postgresql+asyncpg://", "postgresql://"))
    yield conn
    with conn.cursor() as cur:
        cur.execute("DELETE FROM conversations WHERE pseudonym = %s", (ICH,))
        cur.execute("DELETE FROM user_preferences WHERE pseudonym = %s", (ICH,))
        cur.execute("DELETE FROM context_nodes WHERE owner_pseudonym = %s", (ICH,))
        cur.execute("DELETE FROM budget_accrual WHERE pseudonym = %s", (ICH,))
    conn.commit()
    conn.close()


@pytest.fixture
def bestand(verbindung):
    ids = {}
    with verbindung.cursor() as cur:
        for name in ("frei", "geschuetzt"):
            cur.execute(
                "INSERT INTO conversations (pseudonym, model_used, last_message_at) "
                "VALUES (%s, 'chat-standard', now()) RETURNING id", (ICH,))
            ids[name] = cur.fetchone()[0]
        cur.execute(
            "INSERT INTO conversation_flags (conversation_id, flag_source, flag_category, severity, status) "
            "VALUES (%s, 'auto_crisis', 'suizidalitaet', 'alert', 'open')", (ids["geschuetzt"],))
        cur.execute(
            "INSERT INTO user_preferences (pseudonym, preferences) VALUES (%s, %s)",
            (ICH, json.dumps({"theme": "dark", "einrichtung": {"fertig": True}})))
        for scope, name in (("private", "privat"), ("school", "geteilt")):
            cur.execute(
                "INSERT INTO context_nodes (category, content_type, title, owner_pseudonym, read_scope, write_scope) "
                "VALUES ('knowledge', 'notiz', %s, %s, %s, %s) RETURNING id", (name, ICH, scope, scope))
            ids[name] = cur.fetchone()[0]
        cur.execute(
            "INSERT INTO budget_accrual (pseudonym, schuljahr, letzte_woche) VALUES (%s, '2026/27', 10)", (ICH,))
    verbindung.commit()
    return ids


def _kopf(jwt_service, **kw):
    token, _ = jwt_service.issue(ICH, ["teacher"], None, **kw)
    return {"Cookie": f"session={token}"}


def _eine(verbindung, sql, *werte):
    with verbindung.cursor() as cur:
        cur.execute(sql, werte)
        return cur.fetchall()


async def test_inhalte_gehen_konto_und_budget_bleiben(test_client, jwt_service, bestand, verbindung):
    antwort = await test_client.post("/datenschutz/inhalte-loeschen", headers=_kopf(jwt_service),
                                     json={"bestaetigung": "Löschen"})
    assert antwort.status_code == 200, antwort.text
    zahlen = antwort.json()
    assert zahlen["chats"] == 1 and zahlen["chats_aufbewahrt"] == 1
    assert zahlen["bausteine"] == 1

    verbindung.rollback()  # frischer Blick auf die Daten
    chats = {r[0] for r in _eine(verbindung, "SELECT id FROM conversations WHERE pseudonym = %s", ICH)}
    assert chats == {bestand["geschuetzt"]}
    knoten = {r[0] for r in _eine(verbindung, "SELECT title FROM context_nodes WHERE owner_pseudonym = %s", ICH)}
    assert knoten == {"geteilt"}
    einstellungen = _eine(verbindung, "SELECT preferences FROM user_preferences WHERE pseudonym = %s", ICH)
    assert einstellungen == []  # ganz, auch der Stand der Einrichtung (Jan, 29.11.2026)
    assert _eine(verbindung, "SELECT 1 FROM pseudonym_audit WHERE pseudonym = %s", ICH)
    assert _eine(verbindung, "SELECT 1 FROM budget_accrual WHERE pseudonym = %s", ICH)


async def test_ohne_das_wort_passiert_nichts(test_client, jwt_service, bestand, verbindung):
    antwort = await test_client.post("/datenschutz/inhalte-loeschen", headers=_kopf(jwt_service),
                                     json={"bestaetigung": "ja"})
    assert antwort.status_code == 422
    verbindung.rollback()
    assert len(_eine(verbindung, "SELECT id FROM conversations WHERE pseudonym = %s", ICH)) == 2


async def test_in_der_vorschau_gesperrt(test_client, jwt_service, bestand, verbindung):
    jetzt = int(time.time())
    vorschau = Vorschau(echte_rollen=["teacher"], beginn=jetzt, sitzung_ablauf=jetzt + 3600)
    antwort = await test_client.post("/datenschutz/inhalte-loeschen",
                                     headers=_kopf(jwt_service, preview=vorschau),
                                     json={"bestaetigung": "löschen"})
    assert antwort.status_code == 403
    verbindung.rollback()
    assert len(_eine(verbindung, "SELECT id FROM conversations WHERE pseudonym = %s", ICH)) == 2
