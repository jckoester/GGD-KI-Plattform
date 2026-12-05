"""Auftrag zur Identifizierung im Krisenfall (Päckchen BV, seit 0.85).

Das Krisenteam braucht die Person hinter einem Pseudonym und erteilt dem Admin einen Auftrag
(`app/api/review.py`). Der Admin ordnet mit `scripts/krisenfall_zuordnen.py` zu und meldet den
Auftrag hier als erledigt. Gespeichert wird nur wer, wann und ob es einen Treffer gab — **nie ein
Name**. Gemeinsam für Endpunkt und Skript, damit beide dieselben Regeln prüfen.

**F10:** Wer erledigt, hat den Auftrag nicht erteilt und den Fall nicht geöffnet — auch wenn
jemand `admin` und `review` zugleich ist. Die Datenbank prüft es noch einmal (CHECK).
"""

from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import ConversationAccessRequest, ConversationFlag

#: So viele Zeichen der Einsicht-ID zeigt die Oberfläche als Fall-Nummer. Mehr nimmt das Skript
#: auch, weniger nicht.
NUMMER_LAENGE = 8

ERGEBNISSE = ("treffer", "kein_treffer")


class AuftragFehler(Exception):
    """Regelverstoß mit lesbarer Meldung und HTTP-Status für den Endpunkt."""

    def __init__(self, status: int, meldung: str):
        super().__init__(meldung)
        self.status = status
        self.meldung = meldung


def fall_nummer(request_id: UUID) -> str:
    return str(request_id).replace("-", "")[:NUMMER_LAENGE]


def offen():
    """Bedingung: Auftrag erteilt, noch nicht erledigt."""
    return (
        ConversationAccessRequest.identification_requested_at.is_not(None),
        ConversationAccessRequest.identification_done_at.is_(None),
    )


async def offene_auftraege(db: AsyncSession) -> list[ConversationAccessRequest]:
    return list(
        (
            await db.execute(
                select(ConversationAccessRequest)
                .where(*offen())
                .order_by(ConversationAccessRequest.identification_requested_at)
            )
        ).scalars()
    )


async def finde_offenen_auftrag(db: AsyncSession, nummer: str) -> ConversationAccessRequest:
    """Fall-Nummer (oder volle ID) → der offene Auftrag. Wirft `AuftragFehler`."""
    nummer = "".join(nummer.split()).replace("-", "").lower()
    if len(nummer) < NUMMER_LAENGE or any(z not in "0123456789abcdef" for z in nummer):
        raise AuftragFehler(422, f"Eine Fall-Nummer hat mindestens {NUMMER_LAENGE} Zeichen aus 0–9 und a–f.")
    # Offene Aufträge sind wenige; der Vergleich mit dem Anfang der ID geht in Python.
    passend = [
        r for r in await offene_auftraege(db) if str(r.id).replace("-", "").startswith(nummer)
    ]
    if not passend:
        raise AuftragFehler(404, "Zu dieser Fall-Nummer gibt es keinen offenen Auftrag.")
    if len(passend) > 1:
        raise AuftragFehler(409, "Die Fall-Nummer ist nicht eindeutig — bitte mehr Zeichen angeben.")
    return passend[0]


def pruefe_person(req: ConversationAccessRequest, pseudonym: str) -> None:
    """F10: nicht die Person, die beauftragt oder geöffnet hat."""
    if pseudonym in (req.identification_requested_by_pseudonym, req.requested_by):
        raise AuftragFehler(
            403,
            "Diesen Auftrag erledigt eine andere Person: Du hast den Fall geöffnet oder den "
            "Auftrag erteilt.",
        )


async def erledige(
    db: AsyncSession, req: ConversationAccessRequest, pseudonym: str, ergebnis: str
) -> ConversationFlag | None:
    """Setzt den Auftrag auf erledigt. Prüft offen, Ergebnis und F10; schreibt nicht `commit`."""
    if ergebnis not in ERGEBNISSE:
        raise AuftragFehler(422, "Ergebnis ist `treffer` oder `kein_treffer`.")
    if req.identification_requested_at is None or req.identification_done_at is not None:
        raise AuftragFehler(409, "Für diese Einsicht ist kein Auftrag offen.")
    pruefe_person(req, pseudonym)
    req.identification_done_at = datetime.now(timezone.utc)
    req.identification_done_by_pseudonym = pseudonym
    req.identification_result = ergebnis
    return await db.get(ConversationFlag, req.flag_id)
