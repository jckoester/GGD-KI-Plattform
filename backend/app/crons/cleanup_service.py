import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from time import perf_counter
from uuid import UUID

from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    Conversation,
    ConversationFlag,
    PseudonymAudit,
)
from app.chat.image_store import collect_conversation_image_paths, unlink_paths
from app.config import settings
from app.datenschutz.kontoloeschung import loesche_konto_beim_proxy, loesche_konto_lokal
from app.litellm.client import LiteLLMClient

logger = logging.getLogger(__name__)

_ACCOUNT_RETENTION_DAYS = 90
_CONVERSATION_RETENTION_DAYS = 93
#: Vorschau-Chats (0.29, ADR-011 6.1): kürzer — sie sind Ausprobieren, kein Unterricht.
_PREVIEW_RETENTION_DAYS = 30
# Geflaggte Konversationen werden nach Resolution 180 Tage aufbewahrt (ADR-008 Teil 7);
# offene/in-Prüfung-Fälle gar nicht gelöscht, bis sie abgeschlossen sind.
_FLAG_RETENTION_DAYS = 180


def _protecting_flag_condition(now: datetime):
    """Bedingung auf ConversationFlag: schützt das Flag (noch) vor Löschung?

    Drei Lagen:

    * **offen / in Prüfung** — geschützt, aber seit 09/2026 **nicht mehr unbefristet**.
      Der Schutz endet nach `crisis_max_open_days` (Vorgabe 365) ab `flagged_at`.
      Vorher schützte ein Flag, das niemand bearbeitete, die Konversation für immer;
      genau das ließ 1.0-Kriterium 3 offen.
    * **abgeschlossen** — noch 180 Tage ab `resolved_at` (ADR-008 Teil 7); ohne
      `resolved_at` konservativ geschützt.

    ⚠️ **Der Schutz endet nur, wenn erinnert wurde.** `last_reminder_at IS NULL`
    heißt: Der Erinnerungslauf hat diesen Fall nie gesehen — dann wurde auch nie
    gewarnt, und es wird nicht gelöscht. Läuft der Lauf gar nicht, bleibt alles
    liegen. Das ist die sichere Richtung: Ungefragt zu löschen wäre der schlechtere
    Ausfall als zu lange aufzubewahren.
    """
    cutoff = now - timedelta(days=_FLAG_RETENTION_DAYS)
    offen_cutoff = now - timedelta(days=settings.crisis_max_open_days)
    return or_(
        and_(
            ConversationFlag.status.in_(("open", "under_review")),
            or_(
                ConversationFlag.flagged_at > offen_cutoff,
                ConversationFlag.last_reminder_at.is_(None),
            ),
        ),
        and_(
            ConversationFlag.status.in_(("resolved", "dismissed")),
            or_(
                ConversationFlag.resolved_at.is_(None),
                ConversationFlag.resolved_at > cutoff,
            ),
        ),
    )


def _crisis_protected_exists(now: datetime):
    """Korreliertes EXISTS auf die äußere Conversation: schützendes Flag vorhanden?"""
    return (
        select(ConversationFlag.id)
        .where(
            ConversationFlag.conversation_id == Conversation.id,
            _protecting_flag_condition(now),
        )
        .exists()
    )


@dataclass
class CleanupStats:
    found: int = 0
    deleted_local: int = 0
    litellm_delete_ok: int = 0
    litellm_delete_failed: int = 0
    litellm_key_delete_ok: int = 0
    litellm_key_delete_failed: int = 0
    litellm_customer_delete_ok: int = 0      # Päckchen U, F8′
    litellm_customer_delete_failed: int = 0
    skipped_protected: int = 0  # wegen Krisen-Aufbewahrung übersprungen
    errors: int = 0
    duration_ms: int = 0


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


async def cleanup_inactive_accounts(
    db: AsyncSession,
    *,
    now: datetime | None = None,
    limit: int = 500,
    dry_run: bool = False,
) -> CleanupStats:
    stats = CleanupStats()
    started = perf_counter()
    current_time = now or _utc_now()
    cutoff = current_time - timedelta(days=_ACCOUNT_RETENTION_DAYS)

    logger.info(
        "cleanup_inactive_accounts gestartet cutoff=%s limit=%d dry_run=%s",
        cutoff.isoformat(),
        limit,
        dry_run,
    )

    if dry_run:
        count_result = await db.execute(
            select(func.count()).select_from(PseudonymAudit).where(PseudonymAudit.last_login_at < cutoff)
        )
        stats.found = int(count_result.scalar_one() or 0)
        stats.duration_ms = int((perf_counter() - started) * 1000)
        return stats

    client = LiteLLMClient()
    failed_pseudonyms: set[str] = set()
    protected_pseudonyms: set[str] = set()
    try:
        while True:
            query = (
                select(PseudonymAudit)
                .where(PseudonymAudit.last_login_at < cutoff)
                .order_by(PseudonymAudit.last_login_at.asc())
                .limit(limit)
            )
            excluded = failed_pseudonyms | protected_pseudonyms
            if excluded:
                query = query.where(~PseudonymAudit.pseudonym.in_(excluded))

            result = await db.execute(query)
            audit_entries = list(result.scalars().all())
            if not audit_entries:
                break

            stats.found += len(audit_entries)

            for audit_entry in audit_entries:
                pseudonym = audit_entry.pseudonym

                # Krisen-Aufbewahrung überschreibt die Inaktivitäts-Löschung: hat dieser
                # Account eine geschützte (geflaggte, nicht abgelaufene) Konversation,
                # wird der gesamte Account übersprungen, bis die Aufbewahrung endet.
                protected = await db.scalar(
                    select(ConversationFlag.id)
                    .join(Conversation, ConversationFlag.conversation_id == Conversation.id)
                    .where(
                        Conversation.pseudonym == pseudonym,
                        _protecting_flag_condition(current_time),
                    )
                    .limit(1)
                )
                if protected is not None:
                    stats.skipped_protected += 1
                    protected_pseudonyms.add(pseudonym)
                    continue

                proxy = await loesche_konto_beim_proxy(client, pseudonym, audit_entry.litellm_key)
                if proxy.nutzer:
                    stats.litellm_delete_ok += 1
                else:
                    stats.litellm_delete_failed += 1
                if proxy.endnutzer:
                    stats.litellm_customer_delete_ok += 1
                else:
                    stats.litellm_customer_delete_failed += 1
                if proxy.key is True:
                    stats.litellm_key_delete_ok += 1
                elif proxy.key is False:
                    stats.litellm_key_delete_failed += 1

                try:
                    pfade = await loesche_konto_lokal(db, pseudonym)
                    await db.commit()
                    unlink_paths(pfade)
                    stats.deleted_local += 1
                except Exception:
                    await db.rollback()
                    stats.errors += 1
                    failed_pseudonyms.add(pseudonym)
                    logger.exception(
                        "Lokale Löschung fehlgeschlagen pseudonym=%s", pseudonym
                    )
    finally:
        await client.close()
        stats.duration_ms = int((perf_counter() - started) * 1000)

    logger.info(
        "cleanup_inactive_accounts fertig found=%d deleted_local=%d litellm_ok=%d litellm_failed=%d "
        "key_delete_ok=%d key_delete_failed=%d skipped_protected=%d errors=%d duration_ms=%d",
        stats.found,
        stats.deleted_local,
        stats.litellm_delete_ok,
        stats.litellm_delete_failed,
        stats.litellm_key_delete_ok,
        stats.litellm_key_delete_failed,
        stats.skipped_protected,
        stats.errors,
        stats.duration_ms,
    )
    return stats


async def cleanup_stale_conversations(
    db: AsyncSession,
    *,
    now: datetime | None = None,
    limit: int = 500,
    dry_run: bool = False,
) -> CleanupStats:
    stats = CleanupStats()
    started = perf_counter()
    current_time = now or _utc_now()
    cutoff = current_time - timedelta(days=_CONVERSATION_RETENTION_DAYS)
    activity_ts = func.coalesce(Conversation.last_message_at, Conversation.created_at)
    cutoff_vorschau = current_time - timedelta(days=_PREVIEW_RETENTION_DAYS)
    faellig = or_(
        activity_ts < cutoff,
        and_(Conversation.preview_context.is_not(None), activity_ts < cutoff_vorschau),
    )

    logger.info(
        "cleanup_stale_conversations gestartet cutoff=%s limit=%d dry_run=%s",
        cutoff.isoformat(),
        limit,
        dry_run,
    )

    # Krisen-geschützte Konversationen (offenes/aufzubewahrendes Flag) nie löschen.
    protected = _crisis_protected_exists(current_time)

    if dry_run:
        count_result = await db.execute(
            select(func.count())
            .select_from(Conversation)
            .where(faellig, ~protected)
        )
        stats.found = int(count_result.scalar_one() or 0)
        stats.duration_ms = int((perf_counter() - started) * 1000)
        return stats

    while True:
        result = await db.execute(
            select(Conversation.id)
            .where(faellig, ~protected)
            .order_by(activity_ts.asc())
            .limit(limit)
        )
        ids: list[UUID] = list(result.scalars().all())
        if not ids:
            break

        stats.found += len(ids)
        image_paths = await collect_conversation_image_paths(db, ids)
        try:
            async with db.begin_nested():
                await db.execute(delete(Conversation).where(Conversation.id.in_(ids)))
            await db.commit()
            unlink_paths(image_paths)
            stats.deleted_local += len(ids)
        except Exception:
            await db.rollback()
            stats.errors += 1
            logger.exception(
                "Batch-Löschung für Konversationen fehlgeschlagen batch_size=%d",
                len(ids),
            )
            break

    stats.duration_ms = int((perf_counter() - started) * 1000)
    logger.info(
        "cleanup_stale_conversations fertig found=%d deleted_local=%d errors=%d duration_ms=%d",
        stats.found,
        stats.deleted_local,
        stats.errors,
        stats.duration_ms,
    )
    return stats
