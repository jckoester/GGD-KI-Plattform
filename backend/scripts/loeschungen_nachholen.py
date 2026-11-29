#!/usr/bin/env python3
"""
Holt nach dem Zurückspielen einer Datenbank-Sicherung die Löschungen nach, die seit dem Auszug
geschehen sind (0.73, Päckchen BQ, F6) — aus dem Löschprotokoll unter `data/loeschprotokoll`.
Danach startet es die Aufräumläufe einmal, damit auch Abgelaufenes sofort geht.

`--seit` ist der Zeitpunkt des zurückgespielten Auszugs, in Ortszeit. Er steht im Dateinamen:
`ggd_ki-2026-11-29_0130.dump` → `--seit 2026-11-29_0130` (oder `2026-11-29T01:30`).

Verwendung (im Cron-Container, erst trocken):
    docker compose exec cron python /app/scripts/loeschungen_nachholen.py --seit 2026-11-29_0130 --trocken
    docker compose exec cron python /app/scripts/loeschungen_nachholen.py --seit 2026-11-29_0130

Mehrfach aufrufen schadet nicht: Was schon weg ist, wird übersprungen.
"""
import argparse
import asyncio
import logging
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

SKRIPTE = Path(__file__).resolve().parent
sys.path.insert(0, str(SKRIPTE.parent))

from app.datenschutz.nachholen import FEHLER, NICHTS, OFFEN, nachholen  # noqa: E402
from app.db.session import AsyncSessionLocal  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

#: Aufräumläufe mit Frist, die nach dem Zurückspielen sofort laufen sollen (alle kennen --dry-run).
AUFRAEUMLAEUFE = (
    "cleanup_inactive_accounts.py",
    "cleanup_stale_conversations.py",
    "cleanup_feedback.py",
    "cleanup_audit_log.py",
    "cleanup_oauth.py",
    "cleanup_generated_images.py",
    "cleanup_artifacts.py",
)


def zeitpunkt(text: str) -> datetime:
    """`2026-11-29_0130` (aus dem Dateinamen) oder ISO; ohne Zone gilt die Ortszeit."""
    if m := re.fullmatch(r"(\d{4}-\d{2}-\d{2})_(\d{2})(\d{2})", text.strip()):
        text = f"{m[1]}T{m[2]}:{m[3]}"
    try:
        wert = datetime.fromisoformat(text.strip())
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"Kein Zeitpunkt: {text!r} (erwartet 2026-11-29_0130)") from exc
    return wert if wert.tzinfo else wert.astimezone()


async def _nachholen(seit: datetime, trocken: bool) -> int:
    async with AsyncSessionLocal() as db:
        ergebnis = await nachholen(db, seit, trocken=trocken)
    vorsilbe = "[TROCKEN] " if trocken else ""
    if not ergebnis.zahlen:
        logger.info("%sKeine Vermerke seit %s.", vorsilbe, seit.isoformat())
    for art, z in sorted(ergebnis.zahlen.items()):
        logger.info("%s%-12s %s=%d %s=%d %s=%d", vorsilbe, art,
                    "wuerde_nachgeholt" if trocken else "nachgeholt", z[OFFEN], "schon_erledigt", z[NICHTS],
                    "fehler", z[FEHLER])
    return 1 if ergebnis.fehler else 0


def _aufraeumen(trocken: bool) -> int:
    fehler = 0
    for skript in AUFRAEUMLAEUFE:
        befehl = [sys.executable, str(SKRIPTE / skript), *(["--dry-run"] if trocken else [])]
        logger.info("Aufräumlauf: %s", " ".join(befehl[1:]))
        if subprocess.run(befehl).returncode != 0:
            logger.error("Aufräumlauf %s gescheitert", skript)
            fehler = 1
    return fehler


def main() -> None:
    parser = argparse.ArgumentParser(description="Löschungen seit einem Auszug nachholen")
    parser.add_argument("--seit", type=zeitpunkt, required=True,
                        help="Zeitpunkt des zurückgespielten Auszugs, z. B. 2026-11-29_0130")
    parser.add_argument("--trocken", action="store_true", help="Nur zählen, nichts ändern")
    parser.add_argument("--ohne-aufraeumlaeufe", action="store_true",
                        help="Die Aufräumläufe danach nicht starten")
    args = parser.parse_args()

    logger.info("Nachholen seit %s%s", args.seit.isoformat(), " (trocken)" if args.trocken else "")
    code = asyncio.run(_nachholen(args.seit, args.trocken))
    if not args.ohne_aufraeumlaeufe:
        code = max(code, _aufraeumen(args.trocken))
    sys.exit(code)


if __name__ == "__main__":
    main()
