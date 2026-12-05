"""Wochenstatistik des Budgets: Verbrauch je Woche und Gruppe, ohne Pseudonym (Päckchen AI).

**Warum es sie gibt.** `/budget` las Hochrechnung und Verlauf aus `messages.cost_usd`. Die
Nachrichten verschwinden aber mit den Chats (93 Tage nach der letzten Nachricht) und mit den
Konten (90 Tage ohne Login). Ab Mitte Dezember fielen so die ersten Schulwochen still aus der
Rechnung, und die Hochrechnung sänke. Diese Tabelle hält die Wochensummen fest, **solange die
Nachrichten noch vollständig sind**.

**Wann geschrieben wird.** Der Montagslauf (`scripts/weekly_budget_accrual.py`) schließt die
letzten `NACHLAUF_WOCHEN` Wochen ab — mehr als eine, weil Kosten im Hintergrund nachgetragen
werden (`chat/kosten_nachtrag.py`) und ein ausgefallener Lauf nachgeholt werden soll. Einmalig
rückwirkend: `scripts/budget_wochenstatistik.py --ab <Schuljahresbeginn>`.

**Nie kleiner.** Ein erneuter Abschluss nimmt je Woche und Gruppe den **größeren** Wert. Weniger
kann nur herauskommen, weil inzwischen Nachrichten gelöscht wurden — verbraucht wurde das Geld
trotzdem. Nachträge dagegen erhöhen den Wert und kommen so herein.

Kein Personenbezug: Gruppe ist die Stufe bzw. „Lehrkräfte“, nie ein Pseudonym.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import BudgetWoche

#: So viele Wochen schließt der Montagslauf jedes Mal (erneut) ab. Vier decken Nachträge und
#: einen ausgefallenen Lauf; weiter zurück sind die Nachrichten womöglich schon gelöscht.
NACHLAUF_WOCHEN = 4

_GRUPPE = """
    CASE
        WHEN pa.pseudonym IS NULL THEN 'unbekannt'
        WHEN pa.role = 'teacher' THEN 'lehrkraefte'
        WHEN pa.grade IS NOT NULL THEN 'stufe_' || pa.grade
        ELSE 'unbekannt'
    END
"""

_ABFRAGE = text(f"""
    SELECT (DATE_TRUNC('week', m.created_at AT TIME ZONE 'Europe/Berlin'))::date AS montag,
           {_GRUPPE} AS gruppe,
           COALESCE(SUM(m.cost_usd), 0)::float AS summe,
           COUNT(*)::int AS anzahl
    FROM messages m
    JOIN conversations c ON c.id = m.conversation_id
    LEFT JOIN pseudonym_audit pa ON pa.pseudonym = c.pseudonym
    WHERE m.cost_usd IS NOT NULL
      AND m.created_at >= (CAST(:von AS timestamp) AT TIME ZONE 'Europe/Berlin')
      AND m.created_at <  (CAST(:bis AS timestamp) AT TIME ZONE 'Europe/Berlin')
    GROUP BY 1, 2
""")


def montag_von(tag: date) -> date:
    return tag - timedelta(days=tag.weekday())


def gruppe_von(role: str | None, grade: int | None) -> str:
    """Dieselbe Zuordnung wie in der Abfrage — für Aufrufer, die eine Person vor sich haben."""
    if role is None:
        return "unbekannt"
    if role == "teacher":
        return "lehrkraefte"
    if grade is not None:
        return f"stufe_{grade}"
    return "unbekannt"


async def aus_nachrichten(db: AsyncSession, erster: date, nach_letztem: date):
    """Verbrauch je Woche und Gruppe aus den Nachrichten, Montag ``erster`` bis vor
    ``nach_letztem``. Zeilen mit ``montag``, ``gruppe``, ``summe``, ``anzahl``."""
    return (await db.execute(
        _ABFRAGE,
        # Naive Zeitpunkte (Mitternacht), in der Abfrage als Berliner Zeit gelesen.
        {"von": datetime.combine(erster, time()), "bis": datetime.combine(nach_letztem, time())},
    )).all()


async def abschliessen(db: AsyncSession, von: date, bis: date) -> int:
    """Schreibt den Verbrauch der Wochen von ``von`` bis ``bis`` (beide einschließlich, auf
    Montage gerundet) aus den Nachrichten fort. Gibt die Zahl der Zeilen zurück.

    Committet **nicht** — der Aufrufer entscheidet.
    """
    zeilen = await aus_nachrichten(db, montag_von(von), montag_von(bis) + timedelta(days=7))
    for z in zeilen:
        neu = insert(BudgetWoche).values(
            montag=z.montag, gruppe=z.gruppe, verbrauch_usd=z.summe, nachrichten=z.anzahl
        )
        neu = neu.on_conflict_do_update(
            index_elements=[BudgetWoche.montag, BudgetWoche.gruppe],
            set_={
                "verbrauch_usd": func.greatest(BudgetWoche.verbrauch_usd, neu.excluded.verbrauch_usd),
                "nachrichten": func.greatest(BudgetWoche.nachrichten, neu.excluded.nachrichten),
                "aktualisiert_am": func.now(),
            },
        )
        await db.execute(neu)
    return len(zeilen)


async def verbrauch_je_woche(db: AsyncSession, beginn: date) -> dict[date, float]:
    """Summe über alle Gruppen je Montag, ab der Woche von ``beginn``."""
    zeilen = (await db.execute(
        select(BudgetWoche.montag, func.sum(BudgetWoche.verbrauch_usd))
        .where(BudgetWoche.montag >= montag_von(beginn))
        .group_by(BudgetWoche.montag)
    )).all()
    return {montag: float(summe) for montag, summe in zeilen}


async def verbrauch_je_woche_und_gruppe(
    db: AsyncSession, erster: date, nach_letztem: date
) -> dict[tuple[date, str], float]:
    """Verbrauch je (Montag, Gruppe) aus Statistik **und** Nachrichten, je Zelle der größere
    Wert — dieselbe Regel wie `/budget` für die Summe je Woche."""
    zellen: dict[tuple[date, str], float] = {}
    for z in await aus_nachrichten(db, erster, nach_letztem):
        zellen[(z.montag, z.gruppe)] = z.summe
    statistik = (await db.execute(
        select(BudgetWoche.montag, BudgetWoche.gruppe, BudgetWoche.verbrauch_usd)
        .where(BudgetWoche.montag >= erster, BudgetWoche.montag < nach_letztem)
    )).all()
    for montag, gruppe, summe in statistik:
        zellen[(montag, gruppe)] = max(zellen.get((montag, gruppe), 0.0), float(summe))
    return zellen


async def verfall_addieren(db: AsyncSession, montag: date, gruppe: str, betrag_usd: float) -> None:
    """Addiert Verfall auf Woche und Gruppe (Montagslauf, je Person). Committet nicht."""
    if betrag_usd <= 0:
        return
    neu = insert(BudgetWoche).values(montag=montag, gruppe=gruppe, verfall_usd=betrag_usd)
    neu = neu.on_conflict_do_update(
        index_elements=[BudgetWoche.montag, BudgetWoche.gruppe],
        set_={
            "verfall_usd": BudgetWoche.verfall_usd + neu.excluded.verfall_usd,
            "aktualisiert_am": func.now(),
        },
    )
    await db.execute(neu)


async def nachschlag_addieren(db: AsyncSession, montag: date, gruppe: str, betrag_usd: float) -> None:
    """Zählt einen Nachschlag auf Woche und Gruppe. Committet nicht."""
    neu = insert(BudgetWoche).values(
        montag=montag, gruppe=gruppe, nachschlag_usd=betrag_usd, nachschlaege=1
    )
    neu = neu.on_conflict_do_update(
        index_elements=[BudgetWoche.montag, BudgetWoche.gruppe],
        set_={
            "nachschlag_usd": BudgetWoche.nachschlag_usd + neu.excluded.nachschlag_usd,
            "nachschlaege": BudgetWoche.nachschlaege + 1,
            "aktualisiert_am": func.now(),
        },
    )
    await db.execute(neu)
