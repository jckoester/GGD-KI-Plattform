"""Eine neue Konversation wird vor dem Warten auf das Modell gespeichert (Plan Chat-DB-Verbindungen,
F1) — scheitert der Aufruf, bevor der Strom beginnt, löscht der Chat sie wieder.

Vorher verschwand sie mit dem Rollback; dafür hielt jeder neue Chat bis zum ersten Wort eine
Verbindung, und unter Last war der Pool nach 15 Chats erschöpft (Lastprobe 10.12.2026).
Erfordert TEST_DATABASE_URL.
"""
import uuid
from unittest.mock import patch

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.models import Conversation, Message, PseudonymAudit

pytestmark = pytest.mark.asyncio

ICH = f"verwerfen-{uuid.uuid4().hex[:8]}"


@pytest_asyncio.fixture
async def fabrik(async_engine):
    f = async_sessionmaker(async_engine, class_=AsyncSession, expire_on_commit=False)
    async with f() as db:
        db.add(PseudonymAudit(pseudonym=ICH, role="teacher", roles=["teacher"], litellm_key="sk-test"))
        await db.commit()
    yield f
    async with f() as db:
        for k in (await db.execute(select(Conversation).where(Conversation.pseudonym == ICH))).scalars():
            await db.delete(k)
        await db.delete(await db.get(PseudonymAudit, ICH))
        await db.commit()


def _kopf(jwt_service):
    token, _ = jwt_service.issue(pseudonym=ICH, roles=["teacher"], grade=None)
    return {"Cookie": f"session={token}"}


_echt_senden = httpx.AsyncClient.send


async def _modell_nicht_erreichbar(self, request, *args, **kwargs):
    """Nur der Chat-Aufruf scheitert; Freigaben, Modellinfo und Einbettungen laufen wie sonst."""
    if request.url.path.endswith("/chat/completions"):
        raise httpx.ConnectError("Proxy weg", request=request)
    return await _echt_senden(self, request, *args, **kwargs)


async def _anzahl(fabrik) -> int:
    async with fabrik() as db:
        return await db.scalar(select(func.count()).select_from(Conversation).where(Conversation.pseudonym == ICH))


async def test_neue_konversation_verschwindet_wenn_das_modell_scheitert(test_client, jwt_service, fabrik):
    with patch.object(httpx.AsyncClient, "send", _modell_nicht_erreichbar):
        r = await test_client.post("/chat", headers=_kopf(jwt_service),
                                   json={"messages": [{"role": "user", "content": "Hallo"}]})
    assert r.status_code == 502
    assert await _anzahl(fabrik) == 0


async def test_bestehende_konversation_bleibt(test_client, jwt_service, fabrik):
    async with fabrik() as db:
        k = Conversation(pseudonym=ICH, model_used="chat-standard", title="schon da")
        db.add(k)
        await db.flush()
        db.add(Message(conversation_id=k.id, role="user", content="vorher"))
        await db.commit()
    with patch.object(httpx.AsyncClient, "send", _modell_nicht_erreichbar):
        r = await test_client.post("/chat", headers=_kopf(jwt_service), json={
            "conversation_id": str(k.id),
            "messages": [{"role": "user", "content": "vorher"}, {"role": "assistant", "content": "a"},
                         {"role": "user", "content": "weiter"}]})
    assert r.status_code == 502
    assert await _anzahl(fabrik) == 1
