"""Sammelpunkt der Konfigurationsbefunde für die Status-Seite (BY, Stufe A).

Ruft jeden Wächter auf und liefert die Befunde als Daten. Der Log-Eintrag der Wächter
bleibt unverändert; dieser Sammelpunkt liest nur. Stürzt ein Wächter ab, wird das als
eigener Befund gemeldet — die Status-Seite bleibt benutzbar.
"""

from __future__ import annotations

import logging
from collections.abc import Callable

from app.core.befund import Befund

logger = logging.getLogger(__name__)


def _sammle(quelle: str, pruefung: Callable[[], list[Befund]], *, zaehlt: bool = False) -> list[Befund]:
    try:
        return pruefung()
    except Exception as fehler:  # noqa: BLE001 — ein kaputter Wächter darf die Seite nicht leeren
        logger.warning("Konfigurationsprüfung %s nicht möglich: %s", quelle, fehler)
        # Ein Sicherheitswächter, der nicht prüfen kann, lässt den Auslöser ungeprüft.
        return [Befund(datei=quelle, art="nicht prüfbar", name="",
                       folge=f"Die Prüfung ist fehlgeschlagen: {fehler}", zaehlt=zaehlt)]


def zaehlende(befunde: list[Befund]) -> list[Befund]:
    """Die Befunde, die als Problem zählen (F6). Der Rest steht nur auf der Seite."""
    return [b for b in befunde if b.zaehlt]


def befunde() -> list[Befund]:
    from app.core.schreibbar import schreib_befunde
    from app.crisis.config import vorlagen_befunde as krisen
    from app.pedagogy.hausversuche import vorlagen_befunde as hausversuche
    from app.ui.levels import ui_levels_befunde

    out: list[Befund] = []
    out += _sammle("crisis_triggers", krisen, zaehlt=True)
    out += _sammle("home_experiment_triggers", hausversuche, zaehlt=True)
    out += _sammle("ui_levels", ui_levels_befunde)
    out += _sammle("Schreibrechte", schreib_befunde)
    return out
