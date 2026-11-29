"""Einen Chat auf Wunsch löschen — gemeinsam für die Route und das Nachholen (0.73, BQ).

ADR-008 Teil 7: Konversationen mit einem nicht verworfenen Krisen-Hinweis werden nicht hart
gelöscht, sondern nur für die Nutzerin ausgeblendet (sonst ginge der Hinweis per Cascade mit).
Der Unterschied wird ihr bewusst nicht mitgeteilt.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.chat.image_store import collect_conversation_image_paths, unlink_paths
from app.db.models import Conversation, ConversationFlag


async def hat_offenen_hinweis(db: AsyncSession, conversation_id) -> bool:
    return await db.scalar(
        select(ConversationFlag.id)
        .where(
            ConversationFlag.conversation_id == conversation_id,
            ConversationFlag.status != "dismissed",
        )
        .limit(1)
    ) is not None


async def chat_auf_wunsch_loeschen(db: AsyncSession, conversation: Conversation) -> str:
    """Löscht oder blendet aus und committet. → ``"geloescht"`` oder ``"ausgeblendet"``."""
    if await hat_offenen_hinweis(db, conversation.id):
        conversation.hidden_by_user = True
        await db.commit()
        return "ausgeblendet"

    # Bilder vor dem Löschen aufsammeln (die Zeilen gehen per FK-Cascade mit; die Dateien nach
    # erfolgreichem Commit von der Platte räumen).
    image_paths = await collect_conversation_image_paths(db, [conversation.id])
    await db.delete(conversation)
    await db.commit()
    unlink_paths(image_paths)
    return "geloescht"
