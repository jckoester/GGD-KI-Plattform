#!/usr/bin/env python3
"""
Ablaufdatum für Unterrichtsstunden und -einheiten ohne `valid_until` nachziehen (Päckchen Q, F11).

Einmalig, vor dem ersten Schuljahreswechsel nach dem Update. Gesetzt wird das Ende des
Schuljahrs, in dem der Knoten angelegt wurde. Knoten früherer Jahre archiviert danach der
nächste nächtliche Lauf (`node_lifecycle.py`). Regeln in `app/context/ablauf_nachziehen.py`.

Verwendung (aus `backend/`):
    python scripts/ablauf_nachziehen.py --dry-run
    python scripts/ablauf_nachziehen.py

Erst den Probelauf ansehen. Exit-Code 0 = durchgelaufen, 1 = Fehler.
"""
import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import app.planning.calendar  # noqa: F401 — registriert den Kalender vor dem Laden der Konfiguration
from app.context.ablauf_nachziehen import nachziehen
from app.core.audit import audit_getrennt
from app.core.betreiber_konfiguration import mit_konfiguration
from app.db.session import AsyncSessionLocal


async def run(*, dry_run: bool) -> int:
    async with AsyncSessionLocal() as db:
        bericht = await nachziehen(db, dry_run=dry_run)

    kopf = "PROBELAUF — nichts geändert" if dry_run else "Nachgezogen"
    print(f"{kopf}: {bericht.anzahl} Knoten bekommen ein Ablaufdatum")
    for (art, jahr), n in sorted(bericht.gesetzt.items()):
        print(f"  {art:<20} {jahr}  {n}")
    if bericht.sofort_ab:
        print("Davon mit Ende in der Vergangenheit (archiviert der nächste nächtliche Lauf):")
        for art, n in sorted(bericht.sofort_ab.items()):
            print(f"  {art:<20} {n}")
    if bericht.ohne_kalender:
        print("Ohne Kalender des Schuljahrs, bleiben ohne Datum (Jahr auf der Ferienseite anlegen):")
        for (art, jahr), n in sorted(bericht.ohne_kalender.items()):
            print(f"  {art:<20} {jahr}  {n}")
    if bericht.fruehere_mit_datum:
        print("Zur Auskunft: Arten ohne Vorgabe seit 22.12.2026, mit gesetztem Datum (unverändert):")
        for art, n in sorted(bericht.fruehere_mit_datum.items()):
            print(f"  {art:<20} {n}")
    if not dry_run:
        await audit_getrennt(
            "system", "ablauf_nachgezogen",
            daten={"gesetzt": bericht.anzahl, "sofort_ab": sum(bericht.sofort_ab.values()),
                   "ohne_kalender": sum(bericht.ohne_kalender.values())},
        )
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Ablaufdatum für Stunden und Einheiten nachziehen")
    parser.add_argument("--dry-run", action="store_true", help="Nur zeigen, nichts ändern")
    args = parser.parse_args()
    try:
        sys.exit(asyncio.run(mit_konfiguration(run(dry_run=args.dry_run))))
    except Exception as exc:  # noqa: BLE001 — Skript: Meldung statt Traceback-Wand
        print(f"Fehler: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
