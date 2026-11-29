"""Widerspruch: Bestand löschen, geschützte Krisen-Konversationen behalten (0.72, Päckchen BP).

Gegen die echte Test-DB mit commit→flush-Patch, wie `test_crisis_retention.py`. Der Proxy ist
ein Mock; das Audit-Log wird abgefangen, um zu prüfen, dass kein Pseudonym darin steht.
"""
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

import pytest_asyncio
from sqlalchemy import select

from app.datenschutz.widerspruch import widerspruch_vollziehen
from app.db.models import Conversation, ConversationFlag, Message, PseudonymAudit, UserPreference

JETZT = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
PSEUDO = "widerspruch-pseudo"


@pytest_asyncio.fixture
async def db(db_session, monkeypatch):
    async def _flush():
        await db_session.flush()

    monkeypatch.setattr(db_session, "commit", _flush)
    return db_session


async def _konto(db):
    db.add(PseudonymAudit(pseudonym=PSEUDO, role="student", grade=8, litellm_key="sk-test"))
    db.add(UserPreference(pseudonym=PSEUDO, preferences={"theme": "dark"}))
    await db.flush()


async def _chat(db, *, flag=None):
    conv = Conversation(pseudonym=PSEUDO, model_used="chat-standard", last_message_at=JETZT)
    db.add(conv)
    await db.flush()
    db.add(Message(conversation_id=conv.id, role="user", content="…"))
    if flag:
        db.add(ConversationFlag(
            conversation_id=conv.id, flag_source="auto_crisis", flag_category="suizidalitaet",
            severity="alert", status=flag, flagged_at=JETZT - timedelta(days=3),
        ))
    await db.flush()
    return conv.id


async def _vollziehen(db):
    client = AsyncMock()
    with patch("app.core.audit.audit_getrennt", new_callable=AsyncMock) as audit:
        war_da = await widerspruch_vollziehen(db, PSEUDO, jetzt=JETZT, client=client)
    return war_da, client, audit


async def test_bestand_geht_geschuetzter_krisenchat_bleibt(db):
    await _konto(db)
    frei = await _chat(db)
    geschuetzt = await _chat(db, flag="open")

    war_da, client, _ = await _vollziehen(db)

    assert war_da is True
    assert await db.get(PseudonymAudit, PSEUDO) is None
    assert await db.get(UserPreference, PSEUDO) is None
    uebrig = set((await db.execute(
        select(Conversation.id).where(Conversation.pseudonym == PSEUDO)
    )).scalars().all())
    assert uebrig == {geschuetzt}
    assert frei not in uebrig
    client.delete_user.assert_awaited_once_with(PSEUDO)
    client.delete_key.assert_awaited_once_with("sk-test")


async def test_audit_ohne_pseudonym(db):
    await _konto(db)

    _, _, audit = await _vollziehen(db)

    audit.assert_awaited_once()
    args, kwargs = audit.await_args
    assert args[:2] == ("auth", "account_objection")
    assert "akteur" not in kwargs
    assert PSEUDO not in repr(kwargs)
    assert kwargs["daten"] == {"konto_vorhanden": True}


async def test_ohne_konto_nur_der_vermerk(db):
    war_da, client, audit = await _vollziehen(db)

    assert war_da is False
    client.delete_user.assert_not_called()
    assert audit.await_args.kwargs["daten"] == {"konto_vorhanden": False}


async def test_alte_sitzung_endet(db):
    """Nach dem Widerspruch gilt eine Sitzung auf einem anderen Gerät nicht mehr."""
    # Der echte Dienst, nicht die Fixture: Die legt beim Ausstellen ein Konto in einer eigenen
    # Verbindung an — hier steht es schon, ungespeichert, in der Testtransaktion.
    from app.auth.dependencies import get_jwt_service

    jwt_service = get_jwt_service()
    await _konto(db)
    token, _ = jwt_service.issue(PSEUDO, ["student"], "8")
    assert await jwt_service.is_revoked(db, jwt_service.verify(token)) is False
    payload = jwt_service.verify(token)
    await _vollziehen(db)

    assert await jwt_service.is_revoked(db, payload) is True
