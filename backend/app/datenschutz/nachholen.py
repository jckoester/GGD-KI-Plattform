"""Löschungen nach dem Zurückspielen einer Sicherung nachholen (0.73, Päckchen BQ, F6).

Liest das Löschprotokoll (`loeschprotokoll.py`) ab dem Zeitpunkt des Auszugs und vollzieht jede
Zeile erneut — mit denselben Funktionen wie der ursprüngliche Weg. **Idempotent:** Was schon weg
ist, zählt als „nichts zu tun“. Mit ``trocken=True`` wird nur gezählt.

**Ab dem Zeitpunkt des Auszugs, nicht ab dem Tag.** „Alle meine Inhalte löschen“ um 00:30, Auszug
um 01:30: Ab dem Tag nachgeholt, löschte es auch, was die Person zwischen 00:30 und 01:30 neu
angelegt hat. Das Protokoll trägt die Zeit in UTC; ``seit`` muss eine Zeit mit Zone sein.

Nicht vermerkt wird beim Nachholen — die Zeilen stehen ja schon im Protokoll.
"""
from __future__ import annotations

import logging
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.datenschutz import loeschprotokoll
from app.db.models import (
    Artifact, Conversation, Feedback, JwtRevocation, PersonalAccessToken, PseudonymAudit,
)

logger = logging.getLogger(__name__)

OFFEN = "offen"            # war (wieder) da — nachgeholt, bzw. im Trockenlauf: würde nachgeholt
NICHTS = "nichts"          # schon weg oder schon wirksam
FEHLER = "fehler"


@dataclass
class Ergebnis:
    zahlen: dict[str, Counter] = field(default_factory=dict)

    def zaehle(self, art: str, ausgang: str) -> None:
        self.zahlen.setdefault(art, Counter())[ausgang] += 1

    @property
    def fehler(self) -> int:
        return sum(c[FEHLER] for c in self.zahlen.values())


def _zeit(text: str) -> datetime:
    return datetime.fromisoformat(text)


async def _inhalte(db, e, *, trocken, jetzt, client):
    from app.chat.image_store import unlink_paths
    from app.datenschutz.kontoloeschung import loesche_inhalte

    p = e["pseudonym"]
    da = await db.scalar(sa.select(sa.exists().where(Conversation.pseudonym == p))) or await db.scalar(
        sa.select(sa.exists().where(Artifact.owner_pseudonym == p)))
    if trocken:
        return OFFEN if da else NICHTS
    # Immer vollziehen: Einstellungen, private Bausteine, Zugänge … sind nicht alle in `da`.
    ergebnis = await loesche_inhalte(db, p, krisenschutz_zum=jetzt)
    await db.commit()
    unlink_paths(ergebnis.pfade)
    return OFFEN if da else NICHTS


async def _widerspruch(db, e, *, trocken, jetzt, client):
    from app.datenschutz.widerspruch import widerspruch_vollziehen

    if trocken:
        return OFFEN if await db.get(PseudonymAudit, e["pseudonym"]) is not None else NICHTS
    return OFFEN if await widerspruch_vollziehen(db, e["pseudonym"], jetzt=jetzt, client=client) else NICHTS


async def _chat(db, e, *, trocken, jetzt, client):
    from app.chat.loeschen import chat_auf_wunsch_loeschen

    chat = await db.get(Conversation, UUID(e["kennung"]))
    if chat is None or chat.hidden_by_user:
        return NICHTS
    if not trocken:
        await chat_auf_wunsch_loeschen(db, chat)
    return OFFEN


async def _produkt(db, e, *, trocken, jetzt, client):
    from app.artifacts import store

    produkt = await db.get(Artifact, UUID(e["kennung"]))
    if produkt is None:
        return NICHTS
    if not trocken:
        await store.delete_artifact(db, produkt)
    return OFFEN


async def _rueckmeldung(db, e, *, trocken, jetzt, client):
    eintrag = await db.get(Feedback, UUID(e["kennung"]))
    if eintrag is None:
        return NICHTS
    if not trocken:
        await db.delete(eintrag)
        await db.commit()
    return OFFEN


async def _zugang(db, e, *, trocken, jetzt, client):
    bedingung = sa.and_(PersonalAccessToken.id == UUID(e["kennung"]), PersonalAccessToken.revoked_at.is_(None))
    if trocken:
        return OFFEN if await db.scalar(sa.select(sa.exists().where(bedingung))) else NICHTS
    ergebnis = await db.execute(sa.update(PersonalAccessToken).where(bedingung).values(revoked_at=jetzt))
    await db.commit()
    return OFFEN if ergebnis.rowcount else NICHTS


async def _sitzung(db, e, *, trocken, jetzt, client):
    bis = _zeit(e["bis"])
    if bis <= jetzt or await db.get(JwtRevocation, e["kennung"]) is not None:
        return NICHTS      # abgelaufen gilt sie ohnehin nicht mehr
    if not trocken:
        await db.execute(pg_insert(JwtRevocation).values(
            jti=e["kennung"], pseudonym=e["pseudonym"], expires_at=bis, reason="nachgeholt",
        ).on_conflict_do_nothing(index_elements=["jti"]))
        await db.commit()
    return OFFEN


async def _sitzungen(db, e, *, trocken, jetzt, client):
    ab = _zeit(e["ab"])
    bedingung = sa.and_(
        PseudonymAudit.pseudonym == e["pseudonym"],
        sa.or_(PseudonymAudit.revoked_all_before.is_(None), PseudonymAudit.revoked_all_before < ab),
    )
    if trocken:
        return OFFEN if await db.scalar(sa.select(sa.exists().where(bedingung))) else NICHTS
    ergebnis = await db.execute(sa.update(PseudonymAudit).where(bedingung).values(revoked_all_before=ab))
    await db.commit()
    return OFFEN if ergebnis.rowcount else NICHTS


#: Je Art der Weg zurück. Der Wächter verlangt einen Eintrag für jede Art aus `ARTEN`.
WEGE = {
    "inhalte": _inhalte,
    "widerspruch": _widerspruch,
    "chat": _chat,
    "produkt": _produkt,
    "rueckmeldung": _rueckmeldung,
    "zugang": _zugang,
    "sitzung": _sitzung,
    "sitzungen": _sitzungen,
}


async def nachholen(
    db: AsyncSession, seit: datetime, *, trocken: bool = False, jetzt: datetime | None = None, client=None,
) -> Ergebnis:
    """Vollzieht alle Vermerke ab ``seit`` (Zeit mit Zone). Ein Fehler bricht nicht ab."""
    if seit.tzinfo is None:
        raise ValueError("seit braucht eine Zeitzone")
    jetzt = jetzt or datetime.now(timezone.utc)
    ergebnis = Ergebnis()
    for e in loeschprotokoll.lies(seit.astimezone(timezone.utc).date()):
        art = e.get("art", "?")
        try:
            if _zeit(e["zeit"]) < seit:
                continue
            ausgang = await WEGE[art](db, e, trocken=trocken, jetzt=jetzt, client=client)
        except Exception:
            await db.rollback()
            logger.exception("Nachholen: Vermerk %s vom %s gescheitert", art, e.get("zeit"))
            ausgang = FEHLER
        ergebnis.zaehle(art, ausgang)
    return ergebnis
