"""Erinnerung an unerledigte Krisenfälle und die letzte Warnung vor der Obergrenze.

Läuft täglich (`scripts/crisis_reminders.py`). Zwei Anlässe, **eine** Sammelmail je
Lauf — nicht eine je Fall: Zwanzig Einzelmails an dasselbe Postfach sind keine
zwanzigfache Aufmerksamkeit, sondern gar keine.

**Empfänger (seit 0.85, Päckchen BV).** Offene Fälle und die letzte Warnung gehen an das
Krisenteam (`CRISIS_REVIEW_NOTIFY_TO`), offene Aufträge zur Identifizierung an die Admins
(`CRISIS_NOTIFY_TO`). Bis 0.84 gingen die Fälle an die Admins und wartende Anträge an
`review`.

**Die Kopplung an die Obergrenze.** Der Lauf setzt `last_reminder_at`, und nur ein
Flag mit diesem Vermerk verliert später seinen Schutz (`cleanup_service`). Läuft der
Lauf nicht, wird auch nichts gelöscht. Das ist die sichere Richtung: Ungefragt zu
löschen wäre der schlechtere Ausfall als zu lange aufzubewahren.

Der Vermerk wird auch dann gesetzt, wenn **kein** SMTP eingerichtet ist — der
Versand schreibt den Inhalt dann ins Log (`app/mail`). Sonst hinge die Löschfrist
an einer Einstellung, die mit ihr nichts zu tun hat.
"""
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import sqlalchemy as sa

from app.config import settings
from app.db.models import ConversationAccessRequest, ConversationFlag

logger = logging.getLogger(__name__)

OFFENE_STATI = ("open", "under_review")

# Nach der ersten Erinnerung höchstens wöchentlich erneut.
ERINNERUNGSABSTAND = timedelta(days=7)

BETREFF_ERINNERUNG = "Krisen-Hinweis: unerledigte Fälle"
BETREFF_WARNUNG = "Krisen-Hinweis: Fälle werden bald gelöscht"
BETREFF_AUFTRAEGE = "Krisenfall: Identifizierung steht aus"


@dataclass(frozen=True)
class Lage:
    """Was der Lauf vorgefunden hat — die Grundlage von Text und Protokoll."""

    faellig: int          # überfällig und erinnerungsreif
    offen_gesamt: int     # alle unerledigten
    aeltestes_tage: int | None
    vor_loeschung: int    # innerhalb der letzten Warnfrist
    loeschung_in_tagen: int
    # Aufträge zur Identifizierung (seit 0.85). Getrennt geführt, weil sie an ein
    # **anderes** Postfach gehen (die Admins) — siehe `lauf`.
    auftraege_faellig: int = 0        # überfällig und erinnerungsreif
    auftraege_gesamt: int = 0         # alle offenen
    auftraege_aeltestes_tage: int | None = None


def _flags_url() -> str:
    return f"{settings.frontend_origin.rstrip('/')}/flags"


def _review_url() -> str:
    return f"{settings.frontend_origin.rstrip('/')}/review"


def _alter_in_tagen(zeitpunkt: datetime | None, jetzt: datetime) -> int | None:
    """Alter in Tagen; naive Zeitstempel gelten als UTC.

    SQLite und ältere Bestandszeilen liefern gelegentlich `tzinfo=None`; ohne diese
    Angleichung wirft der Vergleich `TypeError` mitten im Cron-Lauf.
    """
    if zeitpunkt is None:
        return None
    if zeitpunkt.tzinfo is None:
        zeitpunkt = zeitpunkt.replace(tzinfo=timezone.utc)
    return (jetzt - zeitpunkt).days


def erinnerungstext(lage: Lage) -> str:
    """Wie die Benachrichtigung: nennt Zahlen und den Weg, sonst nichts."""
    zeilen = [
        f"In der KI-Plattform liegen {lage.offen_gesamt} unerledigte Hinweise aus der",
        "Krisenerkennung. Davon sind sie seit mehr als",
        f"{settings.crisis_reminder_days} Tagen unbearbeitet: {lage.faellig}.",
    ]
    if lage.aeltestes_tage is not None:
        zeilen.append(f"Ältester Fall: seit {lage.aeltestes_tage} Tagen.")
    zeilen += ["", f"Zur Übersicht: {_review_url()}", "",
               "Diese Nachricht nennt bewusst weder Person noch Kategorie noch Inhalt."]
    return "\n".join(zeilen)


def warnungstext(lage: Lage) -> str:
    """Die letzte Warnung. Sie nennt die Folge, weil sie sonst keine Warnung ist."""
    return "\n".join([
        f"{lage.vor_loeschung} unerledigte Hinweise aus der Krisenerkennung erreichen",
        f"in den nächsten {lage.loeschung_in_tagen} Tagen die Aufbewahrungsgrenze von",
        f"{settings.crisis_max_open_days} Tagen.",
        "",
        "Danach werden die zugehörigen Konversationen wie jede andere gelöscht —",
        "eine Einsicht ist dann nicht mehr möglich.",
        "",
        f"Zur Übersicht: {_review_url()}",
    ])


def auftragserinnerungstext(lage: Lage) -> str:
    """Die Mahnung an die Admins: offene Aufträge zur Identifizierung.

    Nennt Zahlen und den Weg, sonst nichts — keine Fall-Nummer, kein Pseudonym.
    """
    zeilen = [
        f"In der KI-Plattform sind {lage.auftraege_gesamt} Aufträge des Krisenteams zur",
        "Identifizierung einer Person offen. Davon liegen seit mehr als",
        f"{settings.crisis_reminder_days} Tagen unbearbeitet: {lage.auftraege_faellig}.",
    ]
    if lage.auftraege_aeltestes_tage is not None:
        zeilen.append(f"Ältester Auftrag: seit {lage.auftraege_aeltestes_tage} Tagen.")
    zeilen += [
        "",
        "Solange ein Auftrag offen ist, kann das Krisenteam den Fall nicht abschließen.",
        "",
        f"Zur Übersicht: {_flags_url()}",
    ]
    return "\n".join(zeilen)


def _offen():
    return ConversationFlag.status.in_(OFFENE_STATI)


def _auftrag_offen():
    from app.crisis.identifizierung import offen

    return offen()


async def lage_ermitteln(db, jetzt: datetime) -> Lage:
    faellig_ab = jetzt - timedelta(days=settings.crisis_reminder_days)
    erinnert_vor = jetzt - ERINNERUNGSABSTAND
    warnung_ab = jetzt - timedelta(
        days=settings.crisis_max_open_days - settings.crisis_final_warning_days
    )

    faellig = await db.scalar(
        sa.select(sa.func.count()).select_from(ConversationFlag).where(
            _offen(),
            ConversationFlag.flagged_at < faellig_ab,
            sa.or_(
                ConversationFlag.last_reminder_at.is_(None),
                ConversationFlag.last_reminder_at < erinnert_vor,
            ),
        )
    )
    offen_gesamt = await db.scalar(
        sa.select(sa.func.count()).select_from(ConversationFlag).where(_offen())
    )
    aeltestes = await db.scalar(
        sa.select(sa.func.min(ConversationFlag.flagged_at)).where(_offen())
    )
    vor_loeschung = await db.scalar(
        sa.select(sa.func.count()).select_from(ConversationFlag).where(
            _offen(), ConversationFlag.flagged_at < warnung_ab
        )
    )

    # ── Aufträge zur Identifizierung, dieselbe Frist, eigener Vermerk ──────────
    auftraege_faellig = await db.scalar(
        sa.select(sa.func.count()).select_from(ConversationAccessRequest).where(
            *_auftrag_offen(),
            ConversationAccessRequest.identification_requested_at < faellig_ab,
            sa.or_(
                ConversationAccessRequest.last_reminder_at.is_(None),
                ConversationAccessRequest.last_reminder_at < erinnert_vor,
            ),
        )
    )
    auftraege_gesamt = await db.scalar(
        sa.select(sa.func.count()).select_from(ConversationAccessRequest).where(*_auftrag_offen())
    )
    aeltester_auftrag = await db.scalar(
        sa.select(sa.func.min(ConversationAccessRequest.identification_requested_at))
        .where(*_auftrag_offen())
    )

    return Lage(
        faellig=int(faellig or 0),
        offen_gesamt=int(offen_gesamt or 0),
        aeltestes_tage=_alter_in_tagen(aeltestes, jetzt),
        vor_loeschung=int(vor_loeschung or 0),
        loeschung_in_tagen=settings.crisis_final_warning_days,
        auftraege_faellig=int(auftraege_faellig or 0),
        auftraege_gesamt=int(auftraege_gesamt or 0),
        auftraege_aeltestes_tage=_alter_in_tagen(aeltester_auftrag, jetzt),
    )


async def _vermerke(db, jetzt: datetime) -> int:
    """`last_reminder_at` auf allen erinnerten Fällen setzen."""
    faellig_ab = jetzt - timedelta(days=settings.crisis_reminder_days)
    erinnert_vor = jetzt - ERINNERUNGSABSTAND
    ergebnis = await db.execute(
        sa.update(ConversationFlag)
        .where(
            _offen(),
            ConversationFlag.flagged_at < faellig_ab,
            sa.or_(
                ConversationFlag.last_reminder_at.is_(None),
                ConversationFlag.last_reminder_at < erinnert_vor,
            ),
        )
        .values(last_reminder_at=jetzt)
    )
    return ergebnis.rowcount or 0


async def _vermerke_auftraege(db, jetzt: datetime) -> int:
    """Dasselbe für die Aufträge — eigene Spalte, eigener Rhythmus (Migration 0060)."""
    faellig_ab = jetzt - timedelta(days=settings.crisis_reminder_days)
    erinnert_vor = jetzt - ERINNERUNGSABSTAND
    ergebnis = await db.execute(
        sa.update(ConversationAccessRequest)
        .where(
            *_auftrag_offen(),
            ConversationAccessRequest.identification_requested_at < faellig_ab,
            sa.or_(
                ConversationAccessRequest.last_reminder_at.is_(None),
                ConversationAccessRequest.last_reminder_at < erinnert_vor,
            ),
        )
        .values(last_reminder_at=jetzt)
    )
    return ergebnis.rowcount or 0


async def lauf(session_factory, *, sender=None, jetzt: datetime | None = None) -> Lage:
    """Ein Durchgang. Gibt die vorgefundene Lage zurück (für Protokoll und Tests)."""
    from app.mail import sende

    sender = sender or sende
    jetzt = jetzt or datetime.now(timezone.utc)
    # Seit 0.85: Fälle ans Krisenteam, Aufträge an die Admins (bis 0.84 umgekehrt).
    empfaenger = list(settings.crisis_review_notify_to)

    async with session_factory() as db:
        lage = await lage_ermitteln(db, jetzt)

        if lage.faellig:
            await sender(BETREFF_ERINNERUNG, erinnerungstext(lage), empfaenger)
            # **Nach** dem Versand vermerken, aber unabhängig von seinem Ausgang:
            # Der Vermerk startet die Löschfrist, und die darf nicht daran hängen,
            # ob ein Mailserver gerade erreichbar war.
            vermerkt = await _vermerke(db, jetzt)
            await db.commit()
            logger.info("Erinnerung an %d Fälle versendet, %d vermerkt.",
                        lage.faellig, vermerkt)

        if lage.vor_loeschung:
            await sender(BETREFF_WARNUNG, warnungstext(lage), empfaenger)
            logger.warning(
                "Letzte Warnung: %d Fälle erreichen in %d Tagen die Aufbewahrungsgrenze.",
                lage.vor_loeschung, lage.loeschung_in_tagen,
            )

        # ⚠️ **Eigene Mail an ein anderes Postfach.** Die Aufträge gehören den Admins,
        # nicht dem Krisenteam; ohne Zuordnung bleibt der Fall offen.
        if lage.auftraege_faellig:
            await sender(
                BETREFF_AUFTRAEGE,
                auftragserinnerungstext(lage),
                list(settings.crisis_notify_to),
            )
            # Wie oben: **nach** dem Versand, aber unabhängig von seinem Ausgang.
            vermerkt = await _vermerke_auftraege(db, jetzt)
            await db.commit()
            logger.info("Erinnerung an %d offene Aufträge versendet, %d vermerkt.",
                        lage.auftraege_faellig, vermerkt)

        if not lage.faellig and not lage.vor_loeschung and not lage.auftraege_faellig:
            logger.info(
                "Keine erinnerungsreifen Krisenfälle (%d Fälle offen, %d Aufträge offen).",
                lage.offen_gesamt, lage.auftraege_gesamt,
            )

    return lage
