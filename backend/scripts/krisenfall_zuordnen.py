#!/usr/bin/env python3
"""
Krisenfall einer Person zuordnen (Päckchen BV, seit 0.85).

Nur mit einem **offenen Auftrag zur Identifizierung** des Krisenteams. Liest Kontonamen aus dem
Schulkonto von der Standardeingabe — einen je Zeile, von einem bis zu allen — und meldet nur den
einen, der zum Fall passt. Rechnet im Speicher; eine Liste „Name → Pseudonym“ entsteht nirgends.
Ins Audit-Log kommen Fall, Zeitpunkt, Anzahl der geprüften Namen und ob es einen Treffer gab —
kein Name. Den Auftrag erledigt das Skript nicht: Das meldest du in der Plattform unter
„Identifizierung“, wenn du den Namen an das Krisenteam weitergegeben hast.

Verwendung (auf dem Server, ohne Datei im Container):
    cat kontonamen.txt | docker compose exec -T backend \\
        python scripts/krisenfall_zuordnen.py --fall 3f9c2b81 --admin "a3f9 c2b8 1e04"

`--fall` ist die Fall-Nummer aus der Plattform, `--admin` deine Kennung aus dem Profil.
Ablauf und Nacharbeit: docs/admin/content-moderation.md, Abschnitt „Identifizierung“.

Rückgabewert: 0 Treffer, 1 kein Treffer, 2 Fehler.
"""
import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import settings
from app.crisis import identifizierung as ident
from app.db.session import AsyncSessionLocal


async def lauf(fall: str, admin: str, namen: list[str]) -> str | None:
    async with AsyncSessionLocal() as db:
        return await ident.zuordnen(db, fall, admin, namen, settings.school_secret)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0].strip())
    parser.add_argument("--fall", required=True, help="Fall-Nummer aus der Plattform")
    parser.add_argument("--admin", required=True, help="deine Kennung aus dem Profil")
    args = parser.parse_args()

    if sys.stdin.isatty():
        print("Die Kontonamen kommen über die Standardeingabe, einer je Zeile "
              "(etwa: cat kontonamen.txt | … krisenfall_zuordnen.py …).", file=sys.stderr)
        return 2
    namen = ident.kontonamen(sys.stdin)

    try:
        treffer = asyncio.run(lauf(args.fall, args.admin, namen))
    except ident.AuftragFehler as f:
        print(f"Abgebrochen: {f.meldung}", file=sys.stderr)
        return 2

    if treffer is None:
        print(f"Kein Treffer unter {len(namen)} Kontonamen.")
    else:
        print(f"Treffer: {treffer}")
    print("Danach: Liste der Kontonamen löschen, Ergebnis an das Krisenteam geben und den Auftrag "
          "in der Plattform unter „Identifizierung“ als erledigt melden.")
    return 0 if treffer else 1


if __name__ == "__main__":
    sys.exit(main())
