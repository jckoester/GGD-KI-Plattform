"""Ein Konto löschen — mit allem, was zum Pseudonym gehört (ADR-003 Teil 6, Päckchen U und BP).

Bis 0.71 stand die Löschung inline im Cron-Lauf `cleanup_inactive_accounts`. Seit Päckchen BP
braucht sie ein zweiter Weg: der Widerspruch, der beim Login sofort löscht. Beide rufen diese
Funktionen. Was je Pseudonym-Spalte geschieht, hält der Wächter
`tests/unit/test_pseudonym_deletion_coverage.py` fest, und zwar an `loesche_konto_lokal`.

Zwei Teile, weil sie verschieden scheitern dürfen:

* `loesche_konto_beim_proxy`: Nutzer, Endnutzer:in und Key beim LiteLLM-Proxy. Ein Fehlschlag
  hält die lokale Löschung **nicht** auf; er wird nur gemeldet.
* `loesche_konto_lokal`: alle Zeilen in einer verschachtelten Transaktion. Den Commit macht die
  aufrufende Stelle; danach räumt sie die zurückgegebenen Dateien von der Platte.
"""
import logging
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.artifacts.store import collect_pseudonym_artifact_paths
from app.chat.image_store import collect_conversation_image_paths, collect_pseudonym_image_paths
from app.db.models import (
    Assistant,
    AuditLog,
    Artifact,
    BudgetAccrual,
    BudgetGrant,
    CalendarGroupMapping,
    CalendarSyncStatus,
    ContextNode,
    Conversation,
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
    BetreiberKonfiguration,
    SiteConfig,
    SlotPlanSnapshot,
    TeacherGroupExclusion,
    UserPreference,
)

logger = logging.getLogger(__name__)


@dataclass
class ProxyLoeschung:
    """Ergebnis beim Proxy: True = gelöscht, False = fehlgeschlagen, None = nichts zu tun."""

    nutzer: bool
    endnutzer: bool
    key: bool | None


async def loesche_konto_beim_proxy(client, pseudonym: str, litellm_key: str | None) -> ProxyLoeschung:
    """Nutzer, Endnutzer:in und Virtual Key beim LiteLLM-Proxy löschen; Fehler nur melden."""
    try:
        await client.delete_user(pseudonym)
        nutzer = True
    except Exception as exc:
        nutzer = False
        logger.warning(
            "LiteLLM-User konnte nicht gelöscht werden pseudonym=%s error=%s", pseudonym, exc
        )

    # Die Endnutzer:in des Proxys (Ausgaben je Feld `user`) — `/user/delete` nimmt sie
    # nicht mit (Päckchen U, F8′). Ein Fehlschlag hält die lokale Löschung nicht auf,
    # wie beim Nutzer oben.
    try:
        await client.delete_customer(pseudonym)
        endnutzer = True
    except Exception as exc:
        endnutzer = False
        logger.warning(
            "LiteLLM-Endnutzer:in konnte nicht gelöscht werden pseudonym=%s error=%s",
            pseudonym,
            exc,
        )

    key = None
    if litellm_key:
        try:
            await client.delete_key(litellm_key)
            key = True
        except Exception as exc:
            key = False
            logger.warning(
                "LiteLLM-Key konnte nicht gelöscht werden pseudonym=%s error=%s", pseudonym, exc
            )
    return ProxyLoeschung(nutzer=nutzer, endnutzer=endnutzer, key=key)


async def loesche_konto_lokal(
    db: AsyncSession, pseudonym: str, *, krisenschutz_zum: datetime | None = None,
) -> list:
    """Alle Zeilen zum Pseudonym löschen oder anonymisieren — ohne Commit.

    Läuft in `db.begin_nested()`; scheitert eine Anweisung, fällt der ganze Block. Zurück
    kommen die Dateipfade (erzeugte Bilder, Werkstatt), die **nach** dem Commit zu entfernen
    sind (`unlink_paths`). Vorher wären sie bei einem Rollback verloren.

    **`krisenschutz_zum`** (Widerspruch, Päckchen BP F3 b): Konversationen mit einem Flag, das
    zu diesem Zeitpunkt noch schützt, bleiben stehen, alles andere geht. Sie behalten ihr
    Pseudonym, bis `cleanup_stale_conversations` sie nach Ende des Schutzes löscht. Der
    Cron-Lauf braucht das nicht: Er überspringt ein geschütztes Konto ganz.
    """
    if krisenschutz_zum is not None:
        # Spät importiert: `cleanup_service` importiert dieses Modul.
        from app.crons.cleanup_service import _crisis_protected_exists

        ohne_schutz = (await db.execute(
            select(Conversation.id).where(
                Conversation.pseudonym == pseudonym, ~_crisis_protected_exists(krisenschutz_zum)
            )
        )).scalars().all()
        image_paths = await collect_conversation_image_paths(db, list(ohne_schutz))
        konversationen = Conversation.id.in_(ohne_schutz)
    else:
        # Bilddateien dieses Pseudonyms vor dem Row-Delete aufsammeln, nach
        # erfolgreichem Commit von Disk räumen (die Rows gehen per Cascade mit
        # den Konversationen).
        image_paths = await collect_pseudonym_image_paths(db, pseudonym)
        konversationen = Conversation.pseudonym == pseudonym
    # Dasselbe für die Bibliothek — dort liegen die Bytes ebenfalls auf
    # Disk, ohne Cascade, das sie mitnähme.
    artifact_paths = await collect_pseudonym_artifact_paths(db, pseudonym)
    # Atomare lokale Löschung pro Pseudonym.
    async with db.begin_nested():
        await db.execute(delete(Conversation).where(konversationen))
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
        # Bestätigte Zuordnungen Stundenplan → Unterrichtsgruppe (Päckchen F, Schritt 3).
        await db.execute(
            delete(CalendarGroupMapping).where(
                CalendarGroupMapping.pseudonym == pseudonym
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
        await db.execute(
            update(BetreiberKonfiguration)
            .where(BetreiberKonfiguration.updated_by == pseudonym)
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
    return [*image_paths, *artifact_paths]


@dataclass
class InhalteGeloescht:
    """Was „Alle meine Inhalte löschen“ entfernt hat (Zeilen je Art), und die Dateien dazu."""

    chats: int
    chats_aufbewahrt: int
    werkstatt: int
    bausteine: int
    assistenten: int
    zugaenge: int
    pfade: list


async def loesche_inhalte(
    db: AsyncSession, pseudonym: str, *, krisenschutz_zum: datetime,
) -> InhalteGeloescht:
    """„Alle meine Inhalte löschen“ (0.72, Päckchen BP, F2 b) — ohne Commit.

    **Konto und Budget bleiben**, sonst entstünde beim nächsten Login ein neues Konto mit frischem
    Budget. Ebenso Gruppenmitgliedschaften (kommen aus dem Schulkonto), Rückmeldungen (Befunde
    über die Software), das Audit-Log und alle Spuren in Daten anderer.

    Gelöscht werden: Chats (außer solchen mit noch schützendem Krisen-Flag), Werkstatt,
    Einstellungen samt Stundenplan-Kürzel und Abgleichsstand, ausgeblendete Gruppen, der
    persönliche Lernzustand, **private** Bausteine und Assistenten, Zugänge für KI-Programme.

    **Nur Privates** bei Bausteinen und Assistenten: Geteiltes (auch die eigene Planung, die für
    die Lehrkräfte der Gruppe freigegeben ist) bleibt mit der Person als Eigentümerin. Anders als
    bei der Kontolöschung wird hier nichts anonymisiert, sonst verlöre sie die Bearbeitung ihrer
    eigenen Planung. Einzeln löschen kann sie Geteiltes wie bisher.

    Die Einstellungen gehen **ganz**, auch der Stand der Einrichtung (Jan, 29.11.2026): Das Löschen
    ist eine (fast) vollständige Zurücksetzung, die Einrichtung beginnt danach von vorn.
    """
    from app.crons.cleanup_service import _crisis_protected_exists

    alle = (await db.execute(
        select(Conversation.id).where(Conversation.pseudonym == pseudonym)
    )).scalars().all()
    ohne_schutz = (await db.execute(
        select(Conversation.id).where(
            Conversation.pseudonym == pseudonym, ~_crisis_protected_exists(krisenschutz_zum)
        )
    )).scalars().all()
    bilder = await collect_conversation_image_paths(db, list(ohne_schutz))
    werkstatt_pfade = await collect_pseudonym_artifact_paths(db, pseudonym)

    async with db.begin_nested():
        await db.execute(delete(Conversation).where(Conversation.id.in_(ohne_schutz)))
        werkstatt = (await db.execute(
            delete(Artifact).where(Artifact.owner_pseudonym == pseudonym)
        )).rowcount or 0

        await db.execute(delete(UserPreference).where(UserPreference.pseudonym == pseudonym))
        await db.execute(delete(CalendarSyncStatus).where(CalendarSyncStatus.pseudonym == pseudonym))
        await db.execute(
            delete(CalendarGroupMapping).where(CalendarGroupMapping.pseudonym == pseudonym)
        )
        await db.execute(
            delete(TeacherGroupExclusion).where(TeacherGroupExclusion.pseudonym == pseudonym)
        )
        await db.execute(delete(NodeEngagement).where(NodeEngagement.pseudonym == pseudonym))

        bausteine = (await db.execute(
            delete(ContextNode).where(
                ContextNode.owner_pseudonym == pseudonym, ContextNode.read_scope == "private"
            )
        )).rowcount or 0
        privat = (await db.execute(
            select(Assistant.id).where(Assistant.created_by == pseudonym, Assistant.scope == "private")
        )).scalars().all()
        for assistant_id in privat:
            # Aus den Rückfall-Listen der anderen nehmen, wie bei der Kontolöschung.
            await db.execute(
                update(Assistant)
                .where(Assistant.fallbacks.any(assistant_id))
                .values(fallbacks=func.array_remove(Assistant.fallbacks, assistant_id))
            )
        if privat:
            await db.execute(delete(Assistant).where(Assistant.id.in_(privat)))

        zugaenge = (await db.execute(
            delete(PersonalAccessToken).where(PersonalAccessToken.pseudonym == pseudonym)
        )).rowcount or 0
        await db.execute(delete(OAuthCode).where(OAuthCode.pseudonym == pseudonym))

    return InhalteGeloescht(
        chats=len(ohne_schutz), chats_aufbewahrt=len(alle) - len(ohne_schutz),
        werkstatt=werkstatt, bausteine=bausteine, assistenten=len(privat), zugaenge=zugaenge,
        pfade=[*bilder, *werkstatt_pfade],
    )
