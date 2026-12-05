"""Haushaltsjahr und Haushaltsansatz (Päckchen AI, Teil B; E26, E27, E35).

**Haushaltsjahr (E26).** Das im Dezember zugewiesene Budget gilt für das folgende Kalenderjahr;
im Dezember wird das neue geplant und das alte noch abgerechnet. Verbrauch von Dezember bis
November zählt deshalb gegen den Ansatz des *folgenden* Kalenderjahres: Haushaltsjahr 2027 =
01.12.2026 bis 30.11.2027.

**Ansatz (E27).** Ein Eintrag je Haushaltsjahr mit drei Posten in Euro (Schüler:innen,
Lehrkräfte, System). Bearbeitbar sind das laufende und das nächste Haushaltsjahr (E35); ältere
Einträge sind das Archiv und werden nie überschrieben.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import BudgetAnsatz

POSTEN = ("schueler", "lehrkraefte", "system")


def haushaltsjahr(tag: date) -> int:
    """Das Haushaltsjahr, gegen das der Verbrauch an diesem Tag zählt."""
    return tag.year + 1 if tag.month == 12 else tag.year


def zeitraum(jahr: int) -> tuple[date, date]:
    """Erster und letzter Tag (einschließlich) des Haushaltsjahres."""
    return date(jahr - 1, 12, 1), date(jahr, 11, 30)


def bearbeitbar(jahr: int, heute: date) -> bool:
    """Laufendes und nächstes Haushaltsjahr lassen sich eintragen (E35)."""
    laufend = haushaltsjahr(heute)
    return jahr in (laufend, laufend + 1)


class NichtBearbeitbar(ValueError):
    """Das Haushaltsjahr ist vergangen (Archiv) oder liegt zu weit voraus."""


@dataclass(frozen=True)
class Ansatz:
    schueler_eur: float
    lehrkraefte_eur: float
    system_eur: float

    @property
    def summe_eur(self) -> float:
        return round(self.schueler_eur + self.lehrkraefte_eur + self.system_eur, 2)

    @classmethod
    def aus_zeile(cls, zeile: BudgetAnsatz) -> "Ansatz":
        return cls(float(zeile.schueler_eur), float(zeile.lehrkraefte_eur),
                   float(zeile.system_eur))


async def alle(db: AsyncSession) -> dict[int, BudgetAnsatz]:
    """Alle eingetragenen Ansätze, nach Haushaltsjahr."""
    zeilen = (await db.execute(select(BudgetAnsatz))).scalars().all()
    return {z.haushaltsjahr: z for z in zeilen}


async def lesen(db: AsyncSession, jahr: int) -> Optional[Ansatz]:
    zeile = await db.get(BudgetAnsatz, jahr)
    return Ansatz.aus_zeile(zeile) if zeile else None


async def setzen(
    db: AsyncSession, jahr: int, neu: Ansatz, *, heute: Optional[date] = None
) -> Optional[Ansatz]:
    """Trägt den Ansatz ein oder ändert ihn. Gibt den vorigen Stand zurück (für das Audit-Log).

    Committet nicht. Wirft ``NichtBearbeitbar`` für Jahre außerhalb von E35 und ``ValueError``
    für negative Posten.
    """
    if not bearbeitbar(jahr, heute or date.today()):
        raise NichtBearbeitbar(
            f"Das Haushaltsjahr {jahr} lässt sich nicht mehr ändern — eintragen lassen sich "
            "nur das laufende und das nächste."
        )
    if min(neu.schueler_eur, neu.lehrkraefte_eur, neu.system_eur) < 0:
        raise ValueError("Ein Posten darf nicht negativ sein.")
    zeile = await db.get(BudgetAnsatz, jahr)
    alt = Ansatz.aus_zeile(zeile) if zeile else None
    if zeile is None:
        zeile = BudgetAnsatz(haushaltsjahr=jahr)
        db.add(zeile)
    zeile.schueler_eur = round(neu.schueler_eur, 2)
    zeile.lehrkraefte_eur = round(neu.lehrkraefte_eur, 2)
    zeile.system_eur = round(neu.system_eur, 2)
    if alt is not None:
        zeile.geaendert_am = func.now()
    return alt
