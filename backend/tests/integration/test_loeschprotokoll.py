"""Löschprotokoll an echten Löschwegen (0.73, Päckchen BQ, F4–F5)."""
from datetime import date, datetime, timedelta, timezone
from uuid import uuid4

import psycopg2
import pytest
import sqlalchemy as sa

from app.auth import tokens as token_dienst
from app.datenschutz import loeschprotokoll
from app.db.models import PersonalAccessToken

ICH = "lp-pseudo"
FREMD = "lp-fremd"


def _verbinden(db_url):
    return psycopg2.connect(db_url.replace("postgresql+asyncpg://", "postgresql://"))


@pytest.fixture
def chats(db_url, run_migrations):
    conn = _verbinden(db_url)
    with conn.cursor() as cur:
        ids = {}
        for name in ("frei", "geschuetzt"):
            cur.execute(
                "INSERT INTO conversations (pseudonym, model_used, last_message_at, title) "
                "VALUES (%s, 'chat-standard', now(), %s) RETURNING id", (ICH, name))
            ids[name] = str(cur.fetchone()[0])
        cur.execute(
            "INSERT INTO conversation_flags (conversation_id, flag_source, flag_category, severity, status) "
            "VALUES (%s, 'auto_crisis', 'suizidalitaet', 'alert', 'open')", (ids["geschuetzt"],))
    conn.commit()
    yield ids
    with conn.cursor() as cur:
        cur.execute("DELETE FROM conversations WHERE pseudonym = %s", (ICH,))
    conn.commit()
    conn.close()


def _kopf(jwt_service):
    token, _ = jwt_service.issue(ICH, ["student"], "8")
    return {"Cookie": f"session={token}"}


def _heute() -> list[dict]:
    return loeschprotokoll.lies(date.today() - timedelta(days=1))


async def test_geloeschter_und_ausgeblendeter_chat_stehen_im_protokoll(test_client, jwt_service, chats):
    kopf = _kopf(jwt_service)
    for name in ("frei", "geschuetzt"):
        antwort = await test_client.delete(f"/conversations/{chats[name]}", headers=kopf)
        assert antwort.status_code == 204, antwort.text
    assert [(e["art"], e["kennung"]) for e in _heute()] == [
        ("chat", chats["frei"]), ("chat", chats["geschuetzt"]),
    ]


async def test_fremder_chat_kommt_nicht_ins_protokoll(test_client, jwt_service, chats):
    token, _ = jwt_service.issue(FREMD, ["student"], "8")
    antwort = await test_client.delete(f"/conversations/{chats['frei']}",
                                       headers={"Cookie": f"session={token}"})
    assert antwort.status_code == 403
    assert _heute() == []


async def test_inhalte_loeschen_steht_mit_pseudonym_im_protokoll(test_client, jwt_service, chats):
    antwort = await test_client.post("/datenschutz/inhalte-loeschen", json={"bestaetigung": "löschen"},
                                     headers=_kopf(jwt_service))
    assert antwort.status_code == 200, antwort.text
    assert [(e["art"], e.get("pseudonym")) for e in _heute()] == [("inhalte", ICH)]


@pytest.fixture
async def zugaenge(async_engine, run_migrations):
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    factory = async_sessionmaker(async_engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as db:
        jetzt = datetime.now(timezone.utc)
        zeilen = {p: PersonalAccessToken(pseudonym=p, name="Test", token_hash=f"h-{uuid4()}",
                                         scopes=["mcp"], expires_at=jetzt + timedelta(days=1))
                  for p in (ICH, FREMD)}
        db.add_all(zeilen.values())
        await db.commit()
        yield db, {p: z.id for p, z in zeilen.items()}
        await db.execute(sa.delete(PersonalAccessToken).where(PersonalAccessToken.pseudonym.in_([ICH, FREMD])))
        await db.commit()


async def test_widerruf_nur_des_eigenen_zugangs_steht_im_protokoll(zugaenge):
    db, ids = zugaenge
    assert not await token_dienst.widerrufe(db, ids[FREMD], ICH)   # fremd: nichts, kein Vermerk
    assert await token_dienst.widerrufe(db, ids[ICH], ICH)
    assert not await token_dienst.widerrufe(db, ids[ICH], ICH)     # schon widerrufen: kein zweiter
    assert [(e["art"], e["kennung"]) for e in _heute()] == [("zugang", str(ids[ICH]))]


async def test_abmelden_steht_als_sitzung_im_protokoll(test_client, jwt_service, run_migrations, db_url):
    token, _ = jwt_service.issue(ICH, ["student"], "8")
    payload = jwt_service.verify(token)
    antwort = await test_client.post("/auth/logout", headers={"Cookie": f"session={token}"})
    assert antwort.status_code == 200, antwort.text
    [eintrag] = _heute()
    assert (eintrag["art"], eintrag["kennung"], eintrag["pseudonym"]) == ("sitzung", payload.jti, ICH)
    assert datetime.fromisoformat(eintrag["bis"]) == datetime.fromtimestamp(payload.exp, timezone.utc)
    conn = _verbinden(db_url)
    with conn.cursor() as cur:
        cur.execute("DELETE FROM jwt_revocations WHERE jti = %s", (payload.jti,))
    conn.commit()
    conn.close()
