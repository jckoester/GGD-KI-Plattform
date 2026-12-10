"""Verlorene Buchungen der Systemkosten (Plan Chat-DB-Verbindungen, F4; 10.12.2026).

`app.litellm.systemkonto.verbuche` wirft nie: Eine Suche soll nicht an ihrer eigenen Abrechnung
scheitern. Scheitert die Buchung aber, fehlt der Betrag in `system_spend` — bis 10.12.2026 stand
das nur im Log. Die Lastprobe zeigte, dass es unter Last vorkommt (Pool erschöpft, 25 Buchungen
verloren). Jetzt hinterlässt jeder Verlust eine Spur im Statusverzeichnis, und der Betrieb zeigt
sie als Problem: im System-Status, in der Zahl an „Betrieb“ und in der täglichen Mail.

Eine Datei statt einer Tabelle, aus demselben Grund wie die Statusdateien der Läufe: Der Verlust
entsteht meist, *weil* die Datenbank nicht antwortet. Gezählt wird je Zeitraum — ein Verlust mehr
als `FENSTER` nach dem letzten beginnt einen neuen, und nach `FENSTER` ohne Verlust ist das Problem
von selbst vorbei. Nur Anzahl, Summe und Zeitpunkte, keine Personen.
"""
from __future__ import annotations

import json
import logging
import os
import tempfile
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

DATEI = "_systemkosten_verloren.json"
#: So lange gilt ein Verlust als Problem, und so lange zählt ein weiterer zum selben Zeitraum.
FENSTER = timedelta(days=7)


@dataclass
class Verlust:
    anzahl: int
    betrag_usd: float
    erster: datetime
    letzter: datetime

    @property
    def problem(self) -> bool:
        return self.anzahl > 0


def _verzeichnis() -> Path:
    from app.betrieb.laeufe import status_verzeichnis

    return status_verzeichnis()


def _lies_roh(datei: Path) -> Optional[dict]:
    try:
        return json.loads(datei.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def vermerke(betrag_usd: float, *, verzeichnis: Path | None = None, jetzt: datetime | None = None) -> None:
    """Einen verlorenen Betrag festhalten. Wirft nie — wie die Buchung selbst."""
    try:
        verzeichnis = verzeichnis or _verzeichnis()
        jetzt = jetzt or datetime.now(timezone.utc)
        datei = verzeichnis / DATEI
        alt = _lies_roh(datei)
        if alt and jetzt - datetime.fromisoformat(alt["letzter"]) <= FENSTER:
            neu = {"anzahl": int(alt["anzahl"]) + 1, "betrag_usd": float(alt["betrag_usd"]) + betrag_usd,
                   "erster": alt["erster"], "letzter": jetzt.isoformat()}
        else:
            neu = {"anzahl": 1, "betrag_usd": betrag_usd, "erster": jetzt.isoformat(), "letzter": jetzt.isoformat()}
        verzeichnis.mkdir(parents=True, exist_ok=True)
        # Erst vollständig schreiben, dann umbenennen — ein halber Stand wäre unlesbar.
        fd, tmp = tempfile.mkstemp(dir=verzeichnis, prefix=".systemkosten-")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(neu, f)
        os.replace(tmp, datei)
    except Exception:
        logger.exception("Verlorene Systemkosten nicht vermerkt (%s USD)", betrag_usd)


def lies(verzeichnis: Path, jetzt: datetime | None = None) -> Optional[Verlust]:
    """Der Verlust des laufenden Zeitraums, oder None (keiner, oder länger als `FENSTER` her)."""
    d = _lies_roh(verzeichnis / DATEI)
    if not d:
        return None
    try:
        v = Verlust(anzahl=int(d["anzahl"]), betrag_usd=float(d["betrag_usd"]),
                    erster=datetime.fromisoformat(d["erster"]), letzter=datetime.fromisoformat(d["letzter"]))
    except (KeyError, ValueError, TypeError):
        return None
    if (jetzt or datetime.now(timezone.utc)) - v.letzter > FENSTER:
        return None
    return v


def mailabsatz(v: Verlust) -> list[str]:
    """Absatz für die Betriebsmail — nur Summen."""
    zeit = v.letzter.astimezone().strftime("%d.%m.%Y %H:%M")
    return [
        f"Systemkosten: {v.anzahl} Buchung{'en' if v.anzahl != 1 else ''} gingen verloren, zusammen "
        + f"{v.betrag_usd:.4f}".replace(".", ",") + f" USD (zuletzt {zeit}).",
        "  Meist war die Datenbank überlastet. Im Log des Backends: „Systemkosten nicht verbucht“.",
        "",
    ]
