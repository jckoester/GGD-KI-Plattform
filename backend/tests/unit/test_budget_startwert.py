"""Startwert beim Jahreswechsel: Verbrauch seit Schuljahresbeginn (Q, F3)."""
from datetime import date
from unittest.mock import AsyncMock, patch

import pytest

from app.budget import startwert

BEGINN = date(2027, 9, 13)


@pytest.mark.asyncio
async def test_je_konto_das_groessere_der_beiden_quellen():
    """SpendLogs fehlen nach der Aufbewahrungsfrist, Nachrichten fehlen mit gelöschten Chats."""
    client = AsyncMock()
    client.get_spend_by_user = AsyncMock(return_value={"a": 2.0, "b": 0.5, "c": 1.0})
    with patch.object(startwert, "aus_nachrichten", AsyncMock(return_value={"a": 1.0, "b": 0.8, "d": 0.3})):
        werte = await startwert.startwerte(None, client, BEGINN, date(2027, 10, 1))

    assert werte.quelle == startwert.SPENDLOGS
    assert werte.je_konto == {"a": 2.0, "b": 0.8, "c": 1.0, "d": 0.3}
    assert werte.von("unbekannt") == 0.0
    # Heute eingeschlossen: LiteLLM vergleicht `startTime <= end_date 00:00`.
    assert client.get_spend_by_user.await_args.args == (BEGINN, date(2027, 10, 2))


@pytest.mark.asyncio
async def test_ohne_litellm_die_nachrichten():
    client = AsyncMock()
    client.get_spend_by_user = AsyncMock(side_effect=RuntimeError("502"))
    with patch.object(startwert, "aus_nachrichten", AsyncMock(return_value={"a": 1.0})):
        werte = await startwert.startwerte(None, client, BEGINN, date(2027, 10, 1))

    assert werte.quelle == startwert.NACHRICHTEN
    assert werte.je_konto == {"a": 1.0}
