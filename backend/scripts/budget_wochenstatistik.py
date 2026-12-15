#!/usr/bin/env python3
"""
Wochenstatistik des Budgets rückwirkend befüllen (Päckchen AI, Teil A).

Im Regelbetrieb schließt der Montagslauf die letzten Wochen selbst ab. Dieses Skript braucht
es **einmal**, nach der Migration 0119: Es schreibt die Wochen seit Schuljahresbeginn aus den
Nachrichten fest — solange die Chats der ersten Wochen noch nicht gelöscht sind (93 Tage nach
der letzten Nachricht; im Schuljahr 2026/27 ab etwa 16.12.2026).

Gefahrlos wiederholbar: Je Woche und Gruppe gilt der größere Wert, es wird nie verkleinert.

Verwendung:
    python scripts/budget_wochenstatistik.py                 # ab Schuljahresbeginn bis heute
    python scripts/budget_wochenstatistik.py --ab 2026-09-14 --bis 2026-12-06
    python scripts/budget_wochenstatistik.py --dry-run       # nur zählen
"""
import argparse
import asyncio
import logging
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.betreiber_konfiguration import laden_vor_skript
from app.budget import wochenstatistik
from app.db.session import AsyncSessionLocal
from app.planning.calendar import load_school_year

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)


async def run(ab: date, bis: date, dry_run: bool) -> None:
    async with AsyncSessionLocal() as db:
        zeilen = await wochenstatistik.abschliessen(db, ab, bis)
        if dry_run:
            await db.rollback()
        else:
            await db.commit()
        je_woche = await wochenstatistik.verbrauch_je_woche(db, ab)
    logger.info(
        "%s: %d Zeilen (Woche × Gruppe) von %s bis %s; Wochen in der Statistik: %d",
        "dry-run, nichts geschrieben" if dry_run else "geschrieben",
        zeilen, ab, bis, len(je_woche),
    )


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--ab", type=date.fromisoformat, default=None,
                   help="erster Tag (Default: Schuljahresbeginn aus school_year.yaml)")
    p.add_argument("--bis", type=date.fromisoformat, default=None, help="letzter Tag (Default: heute)")
    p.add_argument("--dry-run", action="store_true", help="nur rechnen, nichts schreiben")
    args = p.parse_args()
    asyncio.run(run(
        args.ab or load_school_year().beginn,
        args.bis or date.today(),
        args.dry_run,
    ))


if __name__ == "__main__":
    laden_vor_skript()
    main()
