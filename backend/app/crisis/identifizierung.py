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


# ---------- Zuordnung (Skript `scripts/krisenfall_zuordnen.py`) ----------

#: Kennung wie im Profil und beim Budget-Zuschlag: die ersten 12 Zeichen des Pseudonyms.
KENNUNG_LAENGE = 12


def kontonamen(zeilen) -> list[str]:
    """Kontonamen aus der Eingabe: eine je Zeile, leere Zeilen und `#…` übersprungen."""
    return [z.strip() for z in zeilen if z.strip() and not z.lstrip().startswith("#")]


def suche_treffer(ziel_pseudonym: str, namen: list[str], school_secret: str) -> str | None:
    """Der Kontoname, dessen Pseudonym das gesuchte ist — oder None.

    Rechnet nur im Speicher und gibt **nur** den Treffer zurück: Eine Liste „Name → Pseudonym“
    entsteht nirgends (Entscheidung A, ADR-008 Nachtrag 05.12.2026). Geprüft wird der Name wie
    eingegeben und kleingeschrieben — das Schulkonto liefert Kontonamen klein, ein Export
    vielleicht nicht.
    """
    import hmac

    from app.auth.pseudonym import pseudonymize

    for name in namen:
        for variante in dict.fromkeys((name, name.lower())):
            if hmac.compare_digest(pseudonymize(variante, school_secret), ziel_pseudonym):
                return variante
    return None


async def admin_zur_kennung(db: AsyncSession, kennung: str) -> str:
    """Kennung (12 Zeichen, wie im Profil) → Pseudonym eines Admins. Wirft `AuftragFehler`."""
    from app.db.models import PseudonymAudit

    kennung = "".join(kennung.split()).lower()
    if len(kennung) < KENNUNG_LAENGE or any(z not in "0123456789abcdef" for z in kennung):
        raise AuftragFehler(422, f"Eine Kennung hat {KENNUNG_LAENGE} Zeichen aus 0–9 und a–f.")
    treffer = (
        await db.execute(
            select(PseudonymAudit).where(PseudonymAudit.pseudonym.startswith(kennung)).limit(2)
        )
    ).scalars().all()
    if len(treffer) != 1:
        raise AuftragFehler(404 if not treffer else 409,
                            "Diese Kennung ist nicht bekannt." if not treffer
                            else "Diese Kennung ist nicht eindeutig — bitte mehr Zeichen angeben.")
    person = treffer[0]
    if "admin" not in (person.roles or [person.role]):
        raise AuftragFehler(403, "Diese Kennung gehört keinem Admin.")
    return person.pseudonym


async def zuordnen(
    db: AsyncSession, nummer: str, kennung: str, namen: list[str], school_secret: str
) -> str | None:
    """Prüft die Kontonamen gegen das Pseudonym eines Falls mit offenem Auftrag.

    Reihenfolge: Auftrag offen → Kennung gehört einem Admin → F10 → rechnen. Erst danach steht
    fest, dass geprüft werden darf. Schreibt `crisis_identification_checked` (Anzahl, Treffer
    ja/nein — **kein Name**) und gibt den passenden Kontonamen oder None zurück. Den Auftrag
    erledigt das nicht: Das meldet der Admin in der Plattform, wenn er den Namen weitergegeben hat.
    """
    from app.core.audit import audit
    from app.db.models import Conversation

    req = await finde_offenen_auftrag(db, nummer)
    admin = await admin_zur_kennung(db, kennung)
    pruefe_person(req, admin)
    if not namen:
        raise AuftragFehler(422, "Keine Kontonamen bekommen.")
    conv = await db.get(Conversation, req.conversation_id)
    if conv is None:
        raise AuftragFehler(404, "Die Konversation des Falls gibt es nicht mehr.")

    treffer = suche_treffer(conv.pseudonym, namen, school_secret)
    await audit(db, "moderation", "crisis_identification_checked", akteur=admin, rolle="admin",
                ziel=("flag", req.flag_id),
                daten={"antrag_id": str(req.id), "anzahl_geprueft": len(namen),
                       "treffer": treffer is not None})
    await db.commit()
    return treffer
