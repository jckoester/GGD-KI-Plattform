"""Der Schultopf: Buchführung der nicht garantierten Schicht (Päckchen AI, E1–E4).

Der **Sockel** (Wochenbetrag, `accrual.py`) ist die Zusage an die Person. Der **Topf** liegt
darüber: Was die Kappung abschneidet, fließt hinein (`verfall`), eine Reserve füllt ihn zu
Beginn (`reserve`), Nachschläge entnehmen daraus (`nachschlag`). Am Proxy ändert sich nichts —
durchgesetzt wird weiter `max_budget` je Person; der Topf ist reine Buchführung im Backend.

Zwei Töpfe (E3): `schueler` und `lehrkraefte`, sonst leerten Lehrkräfte mit ihrem vielfachen
Wochenbetrag den Schülertopf. Der Stand gilt je Schuljahr; mit dem Schuljahr verfällt er.

Keine Zeile trägt ein Pseudonym.
"""

from __future__ import annotations

from datetime import date
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import BudgetTopf

TOEPFE = ("schueler", "lehrkraefte")
ARTEN = ("reserve", "verfall", "nachschlag", "korrektur")


def topf_von(role: Optional[str]) -> str:
    """Primärrolle (`pseudonym_audit.role`, teacher > student) → Topf. Admins sind Lehrkräfte."""
    return "lehrkraefte" if role == "teacher" else "schueler"


async def stand(db: AsyncSession, schuljahr: str, topf: str) -> float:
    """Summe aller Buchungen des Schuljahres in diesem Topf, in der Währung des Proxys."""
    summe = await db.scalar(
        select(func.coalesce(func.sum(BudgetTopf.betrag_usd), 0)).where(
            BudgetTopf.schuljahr == schuljahr, BudgetTopf.topf == topf
        )
    )
    return float(summe or 0)


async def verfall_buchen(
    db: AsyncSession, *, schuljahr: str, topf: str, montag: date, betrag_usd: float
) -> None:
    """Addiert Verfall auf die Zeile der Woche. Committet nicht — gehört in die Transaktion
    des Merkpostens, sonst verlöre ein abgebrochener Lauf den Verfall oder buchte ihn doppelt."""
    if betrag_usd <= 0:
        return
    neu = insert(BudgetTopf).values(
        schuljahr=schuljahr, topf=topf, art="verfall", montag=montag, betrag_usd=betrag_usd
    )
    neu = neu.on_conflict_do_update(
        index_elements=[BudgetTopf.schuljahr, BudgetTopf.topf, BudgetTopf.montag],
        index_where=BudgetTopf.art == "verfall",
        set_={"betrag_usd": BudgetTopf.betrag_usd + neu.excluded.betrag_usd},
    )
    await db.execute(neu)


def buchen(
    db: AsyncSession, *, schuljahr: str, topf: str, art: str, betrag_usd: float,
    grund: Optional[str] = None, montag: Optional[date] = None,
) -> BudgetTopf:
    """Eine Einzelbuchung (Reserve, Korrektur, Nachschlag). Committet nicht.

    Vorzeichen: hinein positiv, heraus negativ. Ein Nachschlag ist also ``-betrag``.
    """
    if topf not in TOEPFE:
        raise ValueError(f"Unbekannter Topf {topf!r}")
    if art not in ARTEN or art == "verfall":
        raise ValueError(f"Art {art!r} wird hier nicht gebucht")
    if art == "reserve" and betrag_usd <= 0:
        raise ValueError("Eine Reserve muss größer als null sein.")
    if art == "nachschlag" and betrag_usd >= 0:
        raise ValueError("Ein Nachschlag entnimmt — der Betrag ist negativ.")
    zeile = BudgetTopf(
        schuljahr=schuljahr, topf=topf, art=art, betrag_usd=betrag_usd,
        grund=grund, montag=montag,
    )
    db.add(zeile)
    return zeile


async def summen_je_art(db: AsyncSession, schuljahr: str, topf: str) -> dict[str, float]:
    """Summe der Buchungen je Art im Schuljahr (Nachschläge negativ)."""
    zeilen = (await db.execute(
        select(BudgetTopf.art, func.sum(BudgetTopf.betrag_usd))
        .where(BudgetTopf.schuljahr == schuljahr, BudgetTopf.topf == topf)
        .group_by(BudgetTopf.art)
    )).all()
    summen = {art: 0.0 for art in ARTEN}
    summen.update({art: float(betrag or 0) for art, betrag in zeilen})
    return summen


async def letzte_buchungen(db: AsyncSession, schuljahr: str, anzahl: int = 10) -> list[BudgetTopf]:
    """Die letzten Reserve- und Korrekturbuchungen (von Hand), neueste zuerst."""
    return list((await db.execute(
        select(BudgetTopf)
        .where(BudgetTopf.schuljahr == schuljahr, BudgetTopf.art.in_(("reserve", "korrektur")))
        .order_by(BudgetTopf.erstellt_am.desc(), BudgetTopf.id.desc())
        .limit(anzahl)
    )).scalars().all())
