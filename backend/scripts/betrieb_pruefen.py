#!/usr/bin/env python3
"""
Täglicher Prüflauf des Betriebs (0.76): überfällige Läufe und knappen Speicherplatz per Mail
an `OPS_NOTIFY_TO` melden — je Befund höchstens einmal in 24 Stunden.

Gescheiterte Läufe meldet der Wrapper `cron_lauf.py` schon selbst; was hier noch einmal
auftaucht, fängt die Dämpfung ab. Endet mit 0, auch wenn es Probleme gibt: Die Prüfung ist
gelungen, nicht gescheitert.

Verwendung:
    python scripts/betrieb_pruefen.py
"""
import asyncio
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.betrieb.laeufe import status_verzeichnis
from app.betrieb.meldung import pruefe_und_melde
from app.betrieb.zustand import aktuell

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)


def main() -> int:
    zustand = aktuell()
    probleme = [f"{l.name}:{l.zustand}" for l in zustand.probleme]
    knapp = bool(zustand.speicher and zustand.speicher.knapp)
    versendet = asyncio.run(pruefe_und_melde(status_verzeichnis(), zustand))
    logger.info("betrieb_pruefen probleme=%d speicher_knapp=%s mail=%s %s",
                len(probleme), knapp, versendet, " ".join(probleme))
    return 0


if __name__ == "__main__":
    sys.exit(main())
