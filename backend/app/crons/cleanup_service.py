import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from time import perf_counter
from uuid import UUID

from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    Assistant,
    AuditLog,
    Artifact,
    BudgetAccrual,
    BudgetGrant,
    CalendarSyncStatus,
    ContextNode,
    Conversation,
    ConversationFlag,
    CurriculumSnapshot,
    Feedback,
    GroupJoinCode,
    GroupMembership,
    SsoGroupOffer,
    JwtRevocation,
    NodeEngagement,
    OAuthCode,
    PersonalAccessToken,
    PseudonymAudit,
    SiteConfig,
    SlotPlanSnapshot,
    TeacherGroupExclusion,
    UserPreference,
)
from app.artifacts.store import collect_pseudonym_artifact_paths
from app.chat.image_store import (
    collect_conversation_image_paths,
    collect_pseudonym_image_paths,
    unlink_paths,
)
from app.config import settings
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

                try:
                    await client.delete_user(pseudonym)
                    stats.litellm_delete_ok += 1
                except Exception as exc:
                    stats.litellm_delete_failed += 1
                    logger.warning(
                        "LiteLLM-User konnte nicht gelöscht werden pseudonym=%s error=%s",
                        pseudonym,
                        exc,
                    )

                # Die Endnutzer:in des Proxys (Ausgaben je Feld `user`) — `/user/delete` nimmt sie
                # nicht mit (Päckchen U, F8′). Ein Fehlschlag hält die lokale Löschung nicht auf,
                # wie beim Nutzer oben.
                try:
                    await client.delete_customer(pseudonym)
                    stats.litellm_customer_delete_ok += 1
                except Exception as exc:
                    stats.litellm_customer_delete_failed += 1
                    logger.warning(
                        "LiteLLM-Endnutzer:in konnte nicht gelöscht werden pseudonym=%s error=%s",
                        pseudonym,
                        exc,
                    )

                # Virtual Key löschen falls vorhanden
                if audit_entry.litellm_key:
                    try:
                        await client.delete_key(audit_entry.litellm_key)
                        stats.litellm_key_delete_ok += 1
                    except Exception as exc:
                        stats.litellm_key_delete_failed += 1
                        logger.warning(
                            "LiteLLM-Key konnte nicht gelöscht werden pseudonym=%s error=%s",
                            pseudonym,
                            exc,
                        )

                # Bilddateien dieses Pseudonyms vor dem Row-Delete aufsammeln, nach
                # erfolgreichem Commit von Disk räumen (die Rows gehen per Cascade mit
                # den Konversationen).
                image_paths = await collect_pseudonym_image_paths(db, pseudonym)
                # Dasselbe für die Bibliothek — dort liegen die Bytes ebenfalls auf
                # Disk, ohne Cascade, das sie mitnähme.
                artifact_paths = await collect_pseudonym_artifact_paths(db, pseudonym)
                try:
                    # Atomare lokale Löschung pro Pseudonym.
                    async with db.begin_nested():
                        await db.execute(
                            delete(Conversation).where(Conversation.pseudonym == pseudonym)
                        )
                        # Enthält u. a. das Stundenplan-Kürzel (UP-8): das einzige
                        # Personenmerkmal der Kalenderanbindung, das die Schule speichert.
                        await db.execute(
                            delete(UserPreference).where(UserPreference.pseudonym == pseudonym)
                        )
                        # Abrufstatus des Stundenplan-Abgleichs (UP-8, Schritt 10a).
                        # Eigene Tabelle, kein FK auf pseudonym_audit — ohne diese Zeile
                        # bliebe je verlassenem Konto ein Pseudonym mit Zeitstempeln
                        # zurück, den nichts mehr aufräumt.
                        await db.execute(
                            delete(CalendarSyncStatus).where(
                                CalendarSyncStatus.pseudonym == pseudonym
                            )
                        )
                        # Merkposten der wöchentlichen Budget-Zuteilung. Reine
                        # Buchführung ohne Fremdbezug — sie hat ohne Konto keinen Zweck.
                        await db.execute(
                            delete(BudgetAccrual).where(BudgetAccrual.pseudonym == pseudonym)
                        )
                        # Zuschläge von Hand (0.12). Sie sind zugleich Protokoll — aber
                        # eines über ein Konto, das es nicht mehr gibt, und ohne Konto
                        # haben sie keinen Zweck. Kein FK auf pseudonym_audit, deshalb
                        # hier ausdrücklich; sonst bliebe das Pseudonym zurück.
                        await db.execute(
                            delete(BudgetGrant).where(BudgetGrant.pseudonym == pseudonym)
                        )
                        # Wer einen Zuschlag **vergeben** hat (Päckchen U, F2). Die Zeile
                        # gehört der Empfänger:in und bleibt; die Spur der Vergabe steht im
                        # Audit-Log mit eigener Frist (`budget_grant`, Kategorie `admin`).
                        await db.execute(
                            update(BudgetGrant)
                            .where(BudgetGrant.erstellt_von == pseudonym)
                            .values(erstellt_von=None)
                        )
                        # ── Assistenten (Päckchen U, F1; ADR-011 §4.3, vereinfacht) ──
                        #
                        # Dieselbe Regel wie bei den Bausteinen: Was nur für die Lehrkraft
                        # selbst freigegeben war (`scope = private`), konnte nie jemand anders
                        # nutzen — es geht mit dem Konto. Ihre Chats sind ohnehin weg; Bezüge in
                        # fremden Zeilen setzt die Datenbank auf NULL. Geteiltes bleibt und läuft
                        # weiter, nur ohne Eigentümer:in: „verwaist“ heißt `created_by IS NULL`,
                        # bearbeiten können es dann nur Admins (`/assistants/manage`).
                        privat = (await db.execute(
                            select(Assistant.id).where(
                                Assistant.created_by == pseudonym, Assistant.scope == "private"
                            )
                        )).scalars().all()
                        for assistant_id in privat:
                            # Aus den Rückfall-Listen der anderen nehmen — ein Array kennt keinen
                            # Fremdschlüssel (wie `api/assistants.delete_assistant`).
                            await db.execute(
                                update(Assistant)
                                .where(Assistant.fallbacks.any(assistant_id))
                                .values(fallbacks=func.array_remove(Assistant.fallbacks, assistant_id))
                            )
                        if privat:
                            await db.execute(delete(Assistant).where(Assistant.id.in_(privat)))
                        await db.execute(
                            update(Assistant)
                            .where(Assistant.created_by == pseudonym)
                            .values(created_by=None)
                        )
                        await db.execute(
                            update(Assistant)
                            .where(Assistant.updated_by_pseudonym == pseudonym)
                            .values(updated_by_pseudonym=None)
                        )
                        # ── Stände für „Rückgängig“ und Site-Texte (Päckchen U, F3/F4) ──
                        #
                        # Der Stand bleibt — er gehört zur Gruppe bzw. zum Curriculum, nicht zur
                        # Person, die ihn ausgelöst hat. Wer einen Site-Text geändert hat, steht
                        # im Audit-Log (`admin` behält das Pseudonym, ADR-010 §2.5).
                        await db.execute(
                            update(SlotPlanSnapshot)
                            .where(SlotPlanSnapshot.created_by == pseudonym)
                            .values(created_by=None)
                        )
                        await db.execute(
                            update(CurriculumSnapshot)
                            .where(CurriculumSnapshot.created_by == pseudonym)
                            .values(created_by=None)
                        )
                        await db.execute(
                            update(SiteConfig)
                            .where(SiteConfig.updated_by == pseudonym)
                            .values(updated_by=None)
                        )
                        # ── Eigene Wissensbausteine (M2, Entscheidung 07.09.2026) ──
                        #
                        # Getrennt nach `read_scope`, nicht nach Eigentum: Das
                        # Pseudonym steht auf Privatem **und** auf Geteiltem.
                        #
                        # `private` konnte nie jemand anders sehen — Löschen
                        # zerstört dort nichts Gemeinsames. Alles Übrige bleibt
                        # stehen und verliert nur den Namen: Ein Arbeitsblatt, das
                        # eine Klasse liest, oder ein Methodenblatt der Fachschaft
                        # verschwinden zu lassen, risse in fremde Planungen Löcher,
                        # die niemand mehr erklären kann. Das Arbeitsergebnis
                        # gehört der Schule, der Personenbezug nicht.
                        #
                        # ⚠️ Anonymisierte Knoten mit `write_scope = private` haben
                        # danach **keine Eigentümerin mehr** — nur Admins können sie
                        # noch ändern (`_check_write_permission`). Das ist bewusst
                        # so: Der `write_scope` bleibt unangetastet, weil ihn
                        # anzuheben eine stille Rechteausweitung wäre. Verwaiste
                        # Knoten sichtbar zu machen ist Sache der Oberfläche
                        # (Todo: Filter „verwaist" in /knowledge).
                        await db.execute(
                            delete(ContextNode).where(
                                ContextNode.owner_pseudonym == pseudonym,
                                ContextNode.read_scope == "private",
                            )
                        )
                        await db.execute(
                            update(ContextNode)
                            .where(ContextNode.owner_pseudonym == pseudonym)
                            .values(owner_pseudonym=None)
                        )
                        # ── Bibliothek (Entscheidung 08.09.2026) ──────────────
                        #
                        # Artefakte haben zwar eine eigene Frist (`expires_at`),
                        # aber die Bibliothek ist **strikt privat**: `list_artifacts`
                        # filtert auf die Eigentümerin, `GET /artifacts/{id}` weist
                        # Fremde mit 403 ab. Damit fällt sie unter dieselbe Regel wie
                        # ein privater Baustein — was nie jemand anders sehen konnte,
                        # geht mit dem Konto. Bis hierher überlebten Artefakte das
                        # Konto samt Pseudonym bis zum Fristende, bei Lehrkräften
                        # zwei Jahre.
                        #
                        # ⚠️ Ein übernommener Baustein (`metadata.source_artifact_id`,
                        # AP8) verweist danach auf ein Artefakt, das es nicht mehr
                        # gibt. Das ist der vorgesehene Zustand: Die Herkunft ist eine
                        # Notiz, kein Fremdschlüssel — siehe `uebernahme.py`.
                        await db.execute(
                            delete(Artifact).where(Artifact.owner_pseudonym == pseudonym)
                        )
                        # ── Lernzustand (Entscheidung 08.09.2026) ─────────────
                        #
                        # Je Knoten „eingeführt/kennt/beherrscht/tut sich schwer".
                        # Heute schreibt der einzige Erzeuger (`complete_review`) nur
                        # die **Gruppen**-Zeile; die Personenspalte ist in der Praxis
                        # leer. Die Regel steht trotzdem schon hier — sie soll gelten,
                        # bevor es die Daten gibt, nicht danach.
                        await db.execute(
                            delete(NodeEngagement).where(
                                NodeEngagement.pseudonym == pseudonym
                            )
                        )
                        # ── Audit-Log (0.28, ADR-010 §2.5, Entscheidung 01.11.2026) ──
                        #
                        # Die Revisionsspur bleibt bis zum Ende ihrer Frist (§2.3) — das
                        # ist ihr Zweck. Ausnahme `auth` und `moderation`: Dort ist der
                        # Akteur meist eine Schüler:in, und die Frist sichert keine
                        # Revision von Verwaltungsakten. Das Pseudonym wird NULL, die
                        # Rolle bleibt (unterscheidet es von Systemereignissen ohne
                        # Akteur). `admin`-Ereignisse behalten es — Akteur ist dort eine
                        # Lehrkraft oder ein Admin, und genau das soll nachvollziehbar
                        # bleiben. Der Trigger lässt die Änderung nur mit der
                        # Sitzungsvariablen zu, und nur für diese eine Anweisung.
                        await db.execute(select(func.set_config("audit.aufraeumen", "on", True)))
                        await db.execute(
                            update(AuditLog)
                            .where(
                                AuditLog.actor_pseudonym == pseudonym,
                                AuditLog.category.in_(("auth", "moderation")),
                            )
                            .values(actor_pseudonym=None)
                        )
                        await db.execute(select(func.set_config("audit.aufraeumen", "off", True)))
                        # ── Gruppenmitgliedschaften (Entscheidung 08.09.2026) ──
                        #
                        # `sync_groups` schreibt sie **beim Login** fort. Wer die
                        # Schule verlässt, loggt sich nie wieder ein — die
                        # Synchronisierung fasst also strukturell genau die Zeilen
                        # nicht an, um die es geht. Ohne diese Zeile bleiben
                        # Ehemalige Mitglied ihrer Klassen und Kurse, und
                        # Gruppenlisten und Zählungen sind falsch.
                        await db.execute(
                            delete(GroupMembership).where(
                                GroupMembership.pseudonym == pseudonym
                            )
                        )
                        # Welche Klassen-/Fach-Kombination eine Lehrkraft ausgeblendet
                        # hat — rein persönliche Ansichtseinstellung ohne Fremdbezug,
                        # dieselbe Kategorie wie `user_preferences`.
                        # Angebote für neue SSO-Unterrichtsgruppen (Alembic 0071).
                        # **Gelöscht, nicht genullt:** Ein Angebot ohne Empfängerin ist
                        # nichts — es fragt niemanden mehr.
                        await db.execute(
                            delete(SsoGroupOffer).where(
                                SsoGroupOffer.pseudonym == pseudonym
                            )
                        )
                        await db.execute(
                            delete(TeacherGroupExclusion).where(
                                TeacherGroupExclusion.pseudonym == pseudonym
                            )
                        )
                        # ── Rückmeldungen (ADR-020, ADR-011 §6.2) ─────────────
                        #
                        # Die einzige Tabelle hier, die ihre Zeilen **behält**. Eine
                        # Fehlermeldung ist ein Befund über die Software, kein
                        # Kontodatum; sie zu löschen, weil die meldende Person die
                        # Schule verlassen hat, nähme der Sichtung die Vorgeschichte
                        # einer Regression. Der Personenbezug geht trotzdem: Pseudonym
                        # **und** die freiwillige Kontaktangabe — die einzige Spalte im
                        # System, die einen Klarnamen tragen kann.
                        #
                        # ⚠️ Damit verschwindet der Eintrag auch aus „Meine Meldungen".
                        # Das ist der vorgesehene Zustand: Der Rückweg läuft über das
                        # Pseudonym, und das gibt es nicht mehr.
                        await db.execute(
                            update(Feedback)
                            .where(Feedback.pseudonym == pseudonym)
                            .values(pseudonym=None, contact=None)
                        )
                        # ── Beitrittscodes (AP4) ──────────────────────────────
                        #
                        # Der Code gehört der **Gruppe**, nicht der Lehrkraft, die ihn
                        # ausgegeben hat: Er berechtigt zum Beitritt und trägt kein
                        # Merkmal der Person, die ihn einlöst. Verlässt die ausgebende
                        # Lehrkraft die Schule, fällt deshalb nur ihr Pseudonym — der
                        # Code bleibt gültig, bis er abläuft oder widerrufen wird.
                        #
                        # Ihn mitzulöschen wäre die falsche Richtung: Eine Gruppe
                        # verlöre mitten im Schuljahr ihren Zugangsweg, weil jemand
                        # anderes gegangen ist.
                        await db.execute(
                            update(GroupJoinCode)
                            .where(GroupJoinCode.erstellt_von_pseudonym == pseudonym)
                            .values(erstellt_von_pseudonym=None)
                        )
                        # Zugangstoken zuerst: Sie sind lebende Zugänge. Bliebe eines
                        # stehen, während `pseudonym_audit` fällt, verlöre es zwar seine
                        # Rollen und damit seine Wirkung — aber ein gültiger Schlüssel zu
                        # einem gelöschten Konto hat in der Tabelle nichts verloren.
                        # Seit 0.55 (AX) auch OAuth-Verbindungen — ihre `oauth_tokens` gehen per
                        # Cascade mit. Offene Autorisierungscodes tragen das Pseudonym selbst.
                        await db.execute(
                            delete(PersonalAccessToken).where(
                                PersonalAccessToken.pseudonym == pseudonym
                            )
                        )
                        await db.execute(delete(OAuthCode).where(OAuthCode.pseudonym == pseudonym))
                        await db.execute(
                            delete(JwtRevocation).where(JwtRevocation.pseudonym == pseudonym)
                        )
                        await db.execute(
                            delete(PseudonymAudit).where(PseudonymAudit.pseudonym == pseudonym)
                        )
                    await db.commit()
                    unlink_paths(image_paths)
                    unlink_paths(artifact_paths)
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
