"""Ablaufdatum für Stunden und Einheiten von vor dem 04.09.2026 nachziehen (Päckchen Q, F11).

Seit 04.09.2026 setzt die `before_insert`-Regel (`app/context/ablauf.py`) beim Anlegen das
Schuljahresende. Was davor entstand, hat kein `valid_until`, wird nie archiviert und bliebe nach
dem Wechsel aktiv: in „Planung“, im Chat, in der Suche. Einmalig, mit Probelauf, keine Migration.

**Welches Schuljahr?** Das, in dem der Knoten angelegt wurde. Eine Einheit trägt es seit jeher in
`metadata.schuljahr` (`schuljahr_des_knotens`), das gewinnt. Die Stunde trägt keins; für sie
zählt das Anlagedatum. Für die Kursstufe gilt ebenso das Anlagejahr (F11 mit F2 = einjähriger
Planer).

Das Ende liegt für Knoten früherer Jahre in der Vergangenheit. Der nächste nächtliche Lauf
archiviert sie dann. Das ist gewollt; der Bericht weist sie gesondert aus.

Nur aktive Knoten. Ein gesetztes Datum bleibt unangetastet, wie bei der Regel. `updated_at`
bleibt stehen (`ohne_aenderungsstempel`): Das nachgetragene Datum ändert den Inhalt nicht.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.context.taxonomy import SCHULJAHRESENDE_CONTENT_TYPES
from app.db.models import ContextNode, ohne_aenderungsstempel
from app.groups.aktualitaet import schuljahr_des_knotens
from app.planning.calendar import kalender_fuer, schuljahr_eines_tages

#: Die fünf Arten, die die Vorgabe am 22.12.2026 verloren (F11) — nur zur Auskunft im Bericht.
FRUEHER_SCHULJAHRESENDE = ("lernplan", "schuelertext", "schuelerpraesentation", "strukturierung",
                           "feedback_text")


@dataclass
class Bericht:
    gesetzt: Counter = field(default_factory=Counter)        # (Art, Schuljahr) → Anzahl
    sofort_ab: Counter = field(default_factory=Counter)      # davon mit Ende ≤ heute, je Art
    ohne_kalender: Counter = field(default_factory=Counter)  # (Art, Schuljahr) ohne bekannten Kalender
    fruehere_mit_datum: Counter = field(default_factory=Counter)  # die fünf Arten, Datum schon gesetzt

    @property
    def anzahl(self) -> int:
        return sum(self.gesetzt.values())


def schuljahr_von(metadata_schuljahr: str | None, angelegt: date) -> str:
    """Das Schuljahr eines Knotens: das genannte, sonst das des Anlagetags."""
    return metadata_schuljahr or schuljahr_eines_tages(angelegt)


async def nachziehen(db: AsyncSession, *, dry_run: bool, heute: date | None = None) -> Bericht:
    heute = heute or date.today()
    bericht = Bericht()

    zeilen = (await db.execute(
        select(ContextNode.id, ContextNode.content_type, ContextNode.created_at,
               schuljahr_des_knotens().label("schuljahr"))
        .where(
            ContextNode.content_type.in_(SCHULJAHRESENDE_CONTENT_TYPES),
            ContextNode.valid_until.is_(None),
            ContextNode.status == "active",
        )
    )).all()

    je_ende: dict[date, list] = {}
    for knoten_id, art, angelegt, genannt in zeilen:
        # `astimezone()`: Das Anlagedatum ist ein Kalendertag der Schule (wie in `ist_aktuell`).
        jahr = schuljahr_von(genannt, angelegt.astimezone().date())
        kalender = kalender_fuer(jahr)
        if kalender is None:
            bericht.ohne_kalender[(art, jahr)] += 1
            continue
        bericht.gesetzt[(art, jahr)] += 1
        if kalender.ende <= heute:
            bericht.sofort_ab[art] += 1
        je_ende.setdefault(kalender.ende, []).append(knoten_id)

    fruehere = (await db.execute(
        select(ContextNode.content_type, ContextNode.id)
        .where(
            ContextNode.content_type.in_(FRUEHER_SCHULJAHRESENDE),
            ContextNode.valid_until.is_not(None),
            ContextNode.status == "active",
        )
    )).all()
    for art, _ in fruehere:
        bericht.fruehere_mit_datum[art] += 1

    if not dry_run:
        for ende, ids in je_ende.items():
            await db.execute(
                update(ContextNode)
                .where(ContextNode.id.in_(ids), ContextNode.valid_until.is_(None))
                .values(valid_until=ende, **ohne_aenderungsstempel())
            )
        await db.commit()
    return bericht
