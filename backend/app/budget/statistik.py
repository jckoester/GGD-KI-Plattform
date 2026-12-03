"""Persönliche Verbrauchsstatistik im Profil (Päckchen AI, E29).

**Nur aus den eigenen Chats** (`messages.cost_usd`), keine neue Zählung je Person: Was mit
einem Chat gelöscht wird, fehlt hier — gewollt, die Statistik soll nichts aufbewahren, was die
Person selbst gelöscht hat. Den Unterschied zeigt die Summe des Schuljahres: Der Proxy kennt den
ganzen Verbrauch (`spend`, seit dem Jahreswechsel im Montagslauf), die Chats nur den Teil, der
noch da ist. Die Differenz heißt in der Oberfläche „nicht mehr in deinen Chats“.

Keine Vergleiche mit anderen, alle Rollen. Schreibt nichts.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Optional

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.budget.wochenstatistik import montag_von
from app.planning.calendar import SchoolYearConfig

#: So viele Wochen zeigt der Verlauf höchstens (ein Vierteljahr).
WOCHEN = 13

_JE_WOCHE = text("""
    SELECT (DATE_TRUNC('week', m.created_at AT TIME ZONE 'Europe/Berlin'))::date AS montag,
           SUM(m.cost_usd)::float, COUNT(*)::int
    FROM messages m JOIN conversations c ON c.id = m.conversation_id
    WHERE c.pseudonym = :p AND m.cost_usd IS NOT NULL
      AND m.created_at >= (CAST(:von AS timestamp) AT TIME ZONE 'Europe/Berlin')
    GROUP BY 1
""")

_JE_MODELL = text("""
    SELECT COALESCE(m.model, c.model_used) AS modell, SUM(m.cost_usd)::float, COUNT(*)::int
    FROM messages m JOIN conversations c ON c.id = m.conversation_id
    WHERE c.pseudonym = :p AND m.cost_usd IS NOT NULL
      AND m.created_at >= (CAST(:von AS timestamp) AT TIME ZONE 'Europe/Berlin')
    GROUP BY 1 ORDER BY 2 DESC
""")

_JE_ASSISTENT = text("""
    SELECT a.name, SUM(m.cost_usd)::float, COUNT(*)::int
    FROM messages m JOIN conversations c ON c.id = m.conversation_id
    LEFT JOIN assistants a ON a.id = COALESCE(m.assistant_id, c.assistant_id)
    WHERE c.pseudonym = :p AND m.cost_usd IS NOT NULL
      AND m.created_at >= (CAST(:von AS timestamp) AT TIME ZONE 'Europe/Berlin')
    GROUP BY 1 ORDER BY 2 DESC
""")


def _ab(tag: date) -> datetime:
    """Naive Ortszeit für die Abfrage — asyncpg nimmt für `timestamp` keinen Text."""
    return datetime.combine(tag, time())


def _zeilen(rows, schluessel: str) -> list[dict]:
    return [
        {schluessel: name, "verbrauch_usd": round(betrag or 0.0, 6), "nachrichten": n}
        for name, betrag, n in rows
    ]


async def eigene(
    db: AsyncSession, *, pseudonym: str, cfg: SchoolYearConfig, heute: date,
    proxy_spend_usd: Optional[float],
) -> dict:
    """Verlauf (bis 13 Wochen), Tabellen je Modell und Assistent, Summe des Schuljahres."""
    beginn = cfg.beginn
    erster = max(montag_von(beginn), montag_von(heute) - timedelta(weeks=WOCHEN - 1))
    p = {"p": pseudonym}

    je_woche = {
        montag: (betrag or 0.0, n)
        for montag, betrag, n in (await db.execute(_JE_WOCHE, {**p, "von": _ab(erster)})).all()
    }
    wochen = []
    montag = erster
    while montag <= montag_von(heute):
        betrag, n = je_woche.get(montag, (0.0, 0))
        wochen.append({"montag": montag.isoformat(), "verbrauch_usd": round(betrag, 6),
                       "nachrichten": n})
        montag += timedelta(weeks=1)

    seit = {**p, "von": _ab(beginn)}
    je_modell = _zeilen((await db.execute(_JE_MODELL, seit)).all(), "modell")
    je_assistent = _zeilen((await db.execute(_JE_ASSISTENT, seit)).all(), "assistent")
    in_chats = round(sum(z["verbrauch_usd"] for z in je_modell), 6)

    # Nur, wenn der Proxy mehr kennt als die Chats. Weniger kommt vor, wenn der Jahreswechsel
    # im Montagslauf erst nach Schuljahresbeginn lief — dann sagt die Differenz nichts.
    geloescht = None
    if proxy_spend_usd is not None and proxy_spend_usd > in_chats:
        geloescht = round(proxy_spend_usd - in_chats, 6)

    return {
        "wochen": wochen,
        "je_modell": je_modell,
        "je_assistent": je_assistent,
        "schuljahr": {
            "beginn": beginn.isoformat(),
            "verbrauch_usd": proxy_spend_usd,
            "in_chats_usd": in_chats,
            "nicht_mehr_in_chats_usd": geloescht,
        },
    }
