"""Sperre je Pseudonym für alles, was die Budget-Obergrenze am Proxy anhebt (Päckchen AI, E24).

**Das Problem.** Montagslauf, Zuschlag und Nachschlag lesen erst ``max_budget`` vom Proxy und
setzen dann einen neuen Wert. Laufen zwei davon für dieselbe Person gleichzeitig, gewinnt der
spätere Schreiber und der andere Betrag ist weg — die Zeile in ``budget_grants`` stünde da,
das Geld am Proxy nicht. Beim Montagslauf und einem Klick auf „Nachschlag“ ist das kein
theoretischer Fall: Der Lauf braucht für alle Konten Minuten.

**Die Lösung.** Eine PostgreSQL-Advisory-Sperre **auf Transaktionsebene**
(``pg_advisory_xact_lock``) je Pseudonym, genommen vor dem Lesen am Proxy. Sie fällt mit
Commit oder Rollback von selbst — eine Sperre auf Sitzungsebene könnte nach einem Commit auf
einer anderen Pool-Verbindung freigegeben werden sollen und bliebe hängen.

**Folge für Aufrufer:** Wer sperrt, muss **bald committen**. Der Montagslauf committet deshalb
je Person, nicht erst am Ende — sonst wartete ein Nachschlag auf den ganzen Lauf.
Mehrere Pseudonyme immer **sortiert** sperren (``sperre_alle``), sonst droht ein Deadlock.
"""

from __future__ import annotations

import hashlib

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


def schluessel(pseudonym: str) -> int:
    """Stabiler 64-Bit-Schlüssel. Eigener Namensraum, damit andere Advisory-Sperren nicht kollidieren."""
    digest = hashlib.sha256(f"budget:{pseudonym}".encode()).digest()
    return int.from_bytes(digest[:8], "big", signed=True)


async def sperre(db: AsyncSession, pseudonym: str) -> None:
    """Wartet, bis die Person frei ist, und hält sie bis zum Ende der Transaktion."""
    await db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": schluessel(pseudonym)})


async def sperre_alle(db: AsyncSession, pseudonyme: list[str]) -> None:
    """Mehrere Personen, in fester Reihenfolge (nach Schlüssel) — kein Deadlock."""
    for k in sorted({schluessel(p) for p in pseudonyme}):
        await db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": k})


async def sperre_topf(db: AsyncSession, topf: str) -> None:
    """Ein Topf auf einmal: Zwei gleichzeitige Nachschläge verschiedener Personen dürfen den
    Topf nicht gemeinsam überziehen. Immer **nach** der Personensperre nehmen."""
    digest = hashlib.sha256(f"budget-topf:{topf}".encode()).digest()
    await db.execute(
        text("SELECT pg_advisory_xact_lock(:k)"),
        {"k": int.from_bytes(digest[:8], "big", signed=True)},
    )
