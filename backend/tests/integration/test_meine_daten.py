"""„Meine Daten“ (0.72, Päckchen BP, F6–F8): Übersicht aus der Tabelle der Pseudonym-Spalten.

Über die echte App: Die Fixture `jwt_service` legt beim Ausstellen das Konto an, Daten kommen
über eine eigene Verbindung mit Commit dazu (die App liest in eigenen Sitzungen).
"""
import time

import psycopg2
import pytest

from app.auth.vorschau import Vorschau
from app.datenschutz.pseudonymspalten import SPALTEN

ICH = "meine-daten-pseudo"
FREMD = "meine-daten-fremd"


@pytest.fixture
def bestand(db_url, run_migrations):
    sync_url = db_url.replace("postgresql+asyncpg://", "postgresql://")
    conn = psycopg2.connect(sync_url)
    with conn.cursor() as cur:
        for p in (ICH, FREMD):
            cur.execute("DELETE FROM conversations WHERE pseudonym = %s", (p,))
            cur.execute("DELETE FROM user_preferences WHERE pseudonym = %s", (p,))
        for p, n in ((ICH, 2), (FREMD, 5)):
            for _ in range(n):
                cur.execute(
                    "INSERT INTO conversations (pseudonym, model_used, last_message_at) "
                    "VALUES (%s, 'chat-standard', now())", (p,))
        cur.execute("INSERT INTO user_preferences (pseudonym, preferences) VALUES (%s, '{}')", (ICH,))
    conn.commit()
    yield
    with conn.cursor() as cur:
        for p in (ICH, FREMD):
            cur.execute("DELETE FROM conversations WHERE pseudonym = %s", (p,))
            cur.execute("DELETE FROM user_preferences WHERE pseudonym = %s", (p,))
    conn.commit()
    conn.close()


def _kopf(jwt_service, **kw):
    token, _ = jwt_service.issue(ICH, ["student"], "8", **kw)
    return {"Cookie": f"session={token}"}


async def test_jede_spalte_erscheint_und_zaehlt_nur_eigene(test_client, jwt_service, bestand):
    antwort = await test_client.get("/datenschutz/meine-daten", headers=_kopf(jwt_service))
    assert antwort.status_code == 200, antwort.text
    daten = antwort.json()

    schluessel = {e["schluessel"] for e in daten["eigene"] + daten["spuren"]}
    assert schluessel == set(SPALTEN)

    je = {e["schluessel"]: e for e in daten["eigene"]}
    assert je["conversations.pseudonym"]["anzahl"] == 2      # nicht die 5 der anderen Person
    assert je["conversations.pseudonym"]["von"] is not None
    assert je["user_preferences.pseudonym"]["anzahl"] == 1
    assert je["pseudonym_audit.pseudonym"]["anzahl"] == 1    # das Konto selbst
    assert all(e["frist"] for e in daten["eigene"] + daten["spuren"])
    assert daten["ausserhalb"]


async def test_spuren_stehen_getrennt(test_client, jwt_service, bestand):
    daten = (await test_client.get("/datenschutz/meine-daten", headers=_kopf(jwt_service))).json()
    spuren = {e["schluessel"] for e in daten["spuren"]}
    assert "budget_grants.erstellt_von" in spuren
    assert "conversations.pseudonym" not in spuren


async def test_in_der_vorschau_gesperrt(test_client, jwt_service, bestand):
    jetzt = int(time.time())
    vorschau = Vorschau(echte_rollen=["teacher"], beginn=jetzt, sitzung_ablauf=jetzt + 3600)
    antwort = await test_client.get("/datenschutz/meine-daten", headers=_kopf(jwt_service, preview=vorschau))
    assert antwort.status_code == 403


async def test_ohne_anmeldung_kein_zugang(test_client):
    assert (await test_client.get("/datenschutz/meine-daten")).status_code == 401
