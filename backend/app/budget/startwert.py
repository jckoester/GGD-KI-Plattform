"""Der Verbrauch seit Schuljahresbeginn — Startwert beim Jahreswechsel (Päckchen Q, F3).

Der erste Montagslauf eines Schuljahrs setzt den Verbrauchszähler am Proxy neu. Bis Q setzte
er ihn auf 0. Kam der Lauf erst Wochen nach Schulbeginn, verfiel damit alles, was seitdem
verbraucht wurde. Jetzt setzt er ihn auf den Verbrauch seit `cfg.beginn`.

**Zwei Quellen, beide nur Untergrenzen** (Entscheidung Jan 22.12.2026: SpendLogs, Rückfall
Nachrichten):

- **SpendLogs von LiteLLM**: jede Anfrage, auch Titel, Begriffe und Bilder. LiteLLM löscht sie
  aber nach der Aufbewahrungsfrist (93 Tage, `maximum_spend_logs_retention_period`).
- **`messages.cost_usd`**: nur Chat-Antworten, und ein gelöschter Chat nimmt seine Kosten mit.

Je Konto gilt das **Größere** der beiden. Ist die Abfrage bei LiteLLM nicht möglich, bleiben die
Nachrichten — der Lauf bricht deshalb nicht ab.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Conversation, Message

logger = logging.getLogger(__name__)

SPENDLOGS = "litellm"
NACHRICHTEN = "nachrichten"


@dataclass
class Startwerte:
    #: Verbrauch seit Schuljahresbeginn je Pseudonym (USD).
    je_konto: dict[str, float]
    #: `litellm` (SpendLogs, mindestens die Nachrichten) oder `nachrichten` (Rückfall).
    quelle: str

    def von(self, pseudonym: str) -> float:
        return self.je_konto.get(pseudonym, 0.0)


async def aus_nachrichten(db: AsyncSession, beginn: date) -> dict[str, float]:
    """Summe `messages.cost_usd` je Pseudonym seit `beginn` (lokale Mitternacht)."""
    ab = datetime.combine(beginn, time.min).astimezone()
    zeilen = await db.execute(
        sa.select(Conversation.pseudonym, sa.func.coalesce(sa.func.sum(Message.cost_usd), 0))
        .join(Conversation, Conversation.id == Message.conversation_id)
        .where(Message.created_at >= ab, Message.cost_usd.is_not(None))
        .group_by(Conversation.pseudonym)
    )
    return {p: float(s) for p, s in zeilen.all() if s}


async def startwerte(db: AsyncSession, client, beginn: date, heute: date) -> Startwerte:
    """Der Verbrauch seit `beginn` je Konto — siehe Moduldoku."""
    nachrichten = await aus_nachrichten(db, beginn)
    try:
        spendlogs = await client.get_spend_by_user(beginn, heute + timedelta(days=1))
    except Exception:
        logger.exception(
            "Startwert: SpendLogs nicht lesbar — es gelten die Kosten der Nachrichten "
            "(ohne gelöschte Chats, Titel und Begriffe)."
        )
        return Startwerte(nachrichten, NACHRICHTEN)
    konten = set(nachrichten) | set(spendlogs)
    return Startwerte(
        {p: max(nachrichten.get(p, 0.0), spendlogs.get(p, 0.0)) for p in konten},
        SPENDLOGS,
    )
