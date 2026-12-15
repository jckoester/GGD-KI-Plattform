#!/usr/bin/env python3
"""
Prüft die Betriebswerte gegen die Anforderungen des Sicherheits-Audits.

Der Audit ist im Code abgearbeitet; offen bleiben Werte, die nur auf der Produktion
gesetzt werden können — und mehrere davon fallen **still** aus: `ALLOWED_HOSTS` auf `*`
heißt Host-Schutz aus, ein unpassendes `TRUSTED_PROXIES` heißt falsche IP im Audit-Log.
Diese Prüfung macht daraus eine Ausgabe.

Rein lokal: kein Netz, keine Datenbank, kein laufender Proxy. Läuft damit auch vor dem
ersten Start.

Verwendung:
    cd backend && python scripts/check_production.py
    docker compose exec backend python scripts/check_production.py

Exit-Code 0 = keine Fehler (Warnungen möglich), 1 = mindestens ein Fehler.

Die Modell- und Preisseite prüft `check_litellm_config.py` — beides zusammen ist die
Inbetriebnahme-Prüfung.
"""
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import settings
from app.core.production_check import (
    ERROR,
    INFO,
    NICHT_PRUEFBAR,
    WARNING,
    pruefe_betrieb,
    pruefe_produktion,
)

logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger(__name__)

_MARK = {ERROR: "FEHLER ", WARNING: "WARNUNG", INFO: "INFO   "}


def _auth_config():
    """auth.yaml laden — fehlt sie, ist das selbst ein Befund, kein Absturz."""
    try:
        from app.auth.config import load_auth_config

        return load_auth_config(settings.auth_config_path)
    except Exception as exc:  # noqa: BLE001 — jede Ursache ist hier gleich zu behandeln
        logger.info("WARNUNG  auth.yaml nicht lesbar (%s) — Auth-Prüfungen entfallen.", exc)
        return None


def _schuljahr():
    try:
        from app.planning.calendar import jahresdateien_laufend

        return jahresdateien_laufend()
    except Exception as exc:  # noqa: BLE001
        logger.info("WARNUNG  school_year.yaml nicht lesbar (%s) — Prüfung entfällt.", exc)
        return None


def _betrieb():
    """Läufe und Speicherplatz (0.76) — nur Dateien, keine Datenbank."""
    try:
        from app.betrieb.zustand import aktuell

        return aktuell()
    except Exception as exc:  # noqa: BLE001
        logger.info("WARNUNG  Zustand der Läufe nicht lesbar (%s).", exc)
        return None


def _altdateien() -> list[str]:
    """Schulentscheidungen, die als Datei noch neben `config/` liegen (ADR-018, Stufe B).

    Die Plattform liest sie nach der Übernahme nicht mehr; liegen sie noch da, ist das eine Altlast
    und keine Fehlkonfiguration — aber wer sie für wirksam hält, wird enttäuscht.
    """
    ordner = Path(__file__).resolve().parent.parent.parent / "config"
    if not ordner.is_dir():
        return []
    muster = ["budget_tiers.yaml", "school_year.yaml", "school_year_*.yaml", "*.bak*"]
    return sorted({p.name for m in muster for p in ordner.glob(m)
                   if p.name != "school_year.example.yaml"})


def main() -> None:
    logger.info("Betriebsprüfung — ENVIRONMENT=%s\n", settings.environment)

    befunde = pruefe_produktion(settings, _auth_config(), _schuljahr()) + pruefe_betrieb(_betrieb())
    altdateien = _altdateien()

    for level in (ERROR, WARNING, INFO):
        for befund in [b for b in befunde if b.level == level]:
            logger.info("%s  %s\n", _MARK[level], befund.message)

    if altdateien:
        logger.info("WARNUNG  Datei(en) neben config/, die die Plattform nicht mehr liest: %s. "
                    "Nach der Übernahme in die Datenbank können sie weg.\n", ", ".join(altdateien))

    fehler = sum(1 for b in befunde if b.level == ERROR)
    warnungen = sum(1 for b in befunde if b.level == WARNING)

    logger.info("Nicht prüfbar und deshalb von Hand zu bestätigen:")
    for satz in NICHT_PRUEFBAR:
        logger.info("  · %s", satz)
    logger.info("")

    if fehler:
        logger.error("%d Fehler, %d Warnung(en) — noch nicht betriebsbereit.", fehler, warnungen)
        sys.exit(1)
    if warnungen:
        logger.info("Keine Fehler, %d Warnung(en) — bitte einzeln bewerten.", warnungen)
    else:
        logger.info("Alle prüfbaren Betriebswerte gesetzt.")


if __name__ == "__main__":
    main()
