"""Schuljahr für Tests (BY, Stufe B, Schritt 5).

Das Schuljahr liegt seit Schritt 5 in der Datenbank, im Prozess als Zeile je Schuljahr. Die Tests
laden es hier aus den Jahresdateien unter `config/` (oder der Beispieldatei), wie sie es vorher aus
der Datei gelesen haben. Ohne diesen Helfer hätte jeder Test, der den Kalender braucht, eine leere
Schuljahr-Liste und bräche mit „Schuljahr nicht eingerichtet“ ab.
"""

from pathlib import Path

from app.core import betreiber_konfiguration as bk
from app.planning import calendar

REPO = Path(__file__).resolve().parents[2]


def _quellen() -> list[Path]:
    ordner = REPO / "config"
    dateien = sorted(p for p in ordner.glob("school_year*.yaml") if calendar._JAHRESDATEI.fullmatch(p.name))
    if dateien:
        return dateien
    return [ordner / "school_year.example.yaml"]


def schuljahr_in_den_prozess() -> None:
    """Die Kalender der Jahresdateien als Zeilen in den Prozess legen; der Stichtag bleibt Vorgabe."""
    bk.zuruecksetzen()
    for pfad in _quellen():
        if not pfad.is_file():
            continue
        try:
            cfg = calendar._lies(pfad)
        except ValueError:
            # Eine kaputte Jahresdatei wird im Betrieb übersprungen (wie früher bei `kalender_fuer`).
            continue
        bk._werte[f"schuljahr:{cfg.schuljahr}"] = cfg


def schuljahr_zuruecksetzen() -> None:
    bk.zuruecksetzen()
