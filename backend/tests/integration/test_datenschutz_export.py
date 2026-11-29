"""Export „Meine Daten“ als JSON (0.72, Päckchen BP, Schritt 6) über die echte App."""
import json
import time

import psycopg2
import pytest

from app.auth.vorschau import Vorschau

ICH = "export-pseudo"
FREMD = "export-fremd"


@pytest.fixture
def bestand(db_url, run_migrations):
    conn = psycopg2.connect(db_url.replace("postgresql+asyncpg://", "postgresql://"))
    with conn.cursor() as cur:
        ids = {}
        for p in (ICH, FREMD):
            cur.execute(
                "INSERT INTO conversations (pseudonym, model_used, last_message_at, title) "
                "VALUES (%s, 'chat-standard', now(), %s) RETURNING id", (p, f"Chat von {p}"))
            ids[p] = cur.fetchone()[0]
            cur.execute(
                "INSERT INTO messages (conversation_id, role, content) VALUES (%s, 'user', %s)",
                (ids[p], f"Frage von {p}"))
        cur.execute(
            "INSERT INTO conversation_flags (conversation_id, flag_source, flag_category, severity, status) "
            "VALUES (%s, 'auto_crisis', 'suizidalitaet', 'alert', 'open')", (ids[ICH],))
    conn.commit()
    yield ids
    with conn.cursor() as cur:
        cur.execute("DELETE FROM conversations WHERE pseudonym IN (%s, %s)", (ICH, FREMD))
        cur.execute("UPDATE pseudonym_audit SET litellm_key = NULL WHERE pseudonym = %s", (ICH,))
    conn.commit()
    conn.close()


def _kopf(jwt_service, **kw):
    token, _ = jwt_service.issue(ICH, ["student"], "8", **kw)
    return {"Cookie": f"session={token}"}


async def test_export_enthaelt_eigenes_und_nichts_fremdes(test_client, jwt_service, bestand, db_url):
    kopf = _kopf(jwt_service)
    conn = psycopg2.connect(db_url.replace("postgresql+asyncpg://", "postgresql://"))
    with conn.cursor() as cur:
        cur.execute("UPDATE pseudonym_audit SET litellm_key = 'sk-geheim' WHERE pseudonym = %s", (ICH,))
    conn.commit()
    conn.close()

    antwort = await test_client.get("/datenschutz/meine-daten/export", headers=kopf)
    assert antwort.status_code == 200, antwort.text
    assert "attachment" in antwort.headers["content-disposition"]
    assert "meine-daten-" in antwort.headers["content-disposition"]

    text = antwort.text
    daten = json.loads(text)["daten"]
    assert [z["title"] for z in daten["conversations"]["zeilen"]] == [f"Chat von {ICH}"]
    assert [z["content"] for z in daten["messages"]["zeilen"]] == [f"Frage von {ICH}"]
    assert "sk-geheim" not in text                       # Schlüssel beim Proxy
    assert FREMD not in text                             # nichts von anderen
    assert "suizidalitaet" not in text                   # E2: keine Krisen-Flags
    assert "conversation_flags" not in daten
    assert "litellm_key" not in daten["pseudonym_audit"]["zeilen"][0]


async def test_export_in_der_vorschau_gesperrt(test_client, jwt_service, bestand):
    jetzt = int(time.time())
    vorschau = Vorschau(echte_rollen=["teacher"], beginn=jetzt, sitzung_ablauf=jetzt + 3600)
    antwort = await test_client.get("/datenschutz/meine-daten/export",
                                    headers=_kopf(jwt_service, preview=vorschau))
    assert antwort.status_code == 403


async def test_arten_ohne_eintraege_fehlen(test_client, jwt_service, bestand):
    """Jan, 29.11.2026: Eine Schülerin sieht keine Arten, die sie nicht betreffen können."""
    export = (await test_client.get("/datenschutz/meine-daten/export", headers=_kopf(jwt_service))).json()
    assert all(s["anzahl"] > 0 for s in export["spuren_in_daten_anderer"])
    assert all(teil["zeilen"] for teil in export["daten"].values())
    texte = json.dumps(export, ensure_ascii=False)
    assert "Krisenfall" not in texte and "Texte der Plattform" not in texte
