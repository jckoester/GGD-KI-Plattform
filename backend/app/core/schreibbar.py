"""Kann die Anwendung dort schreiben, wo sie zur Laufzeit schreibt? (0.15.1, Stufe B Schritt 7)

Geprüft werden die Ablagen unter `data/` (erzeugte Bilder, Werkstatt, Export-Vorlagen,
Löschprotokoll). Sie legen ihr Verzeichnis beim ersten Schreiben selbst an; fehlt es noch,
wird der nächste vorhandene Vorfahr geprüft — dort entstünde es.

`config/` gehört nicht mehr dazu: Budget-Stufen und Schuljahre liegen seit Stufe B in der
Datenbank (`betreiber_konfiguration`). Das Backend schreibt dort nichts mehr, die Compose hängt
es schreibgeschützt ein.

Geprüft wird durch **Anlegen und Löschen einer Probedatei** — dasselbe, was nachher
geschieht. `os.access` beantwortet nur eine verwandte Frage: für die reale statt die
wirksame Nutzerkennung, und auf Netzlaufwerken mit Rechteabbildung mitunter falsch.

**Weich, nicht hart** — wie Mail und Systemkonto: Ein schreibgeschütztes `data/` meldet der
Start und die Status-Seite; der Chat hängt daran nicht, nur die betroffene Ablage.
"""
from __future__ import annotations

import logging
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

from app.core.befund import Befund
from app.core.paths import aufloesen

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Schreibziel:
    ordner: Path
    wozu: str


def grund(ordner: Path) -> str | None:
    """``None``, wenn sich in ``ordner`` schreiben lässt — sonst der Grund."""
    ziel = ordner
    while not ziel.exists():
        if ziel.parent == ziel:
            return "kein Teil des Pfads existiert"
        ziel = ziel.parent
    if not ziel.is_dir():
        return f"{ziel} ist kein Verzeichnis"
    try:
        fd, probe = tempfile.mkstemp(prefix=".schreibprobe-", dir=ziel)
        os.close(fd)
        os.unlink(probe)
    except OSError as exc:
        return exc.strerror or str(exc)
    return None


def daten_ziele() -> list[Schreibziel]:
    from app.config import settings

    return [
        Schreibziel(aufloesen(settings.image_storage_dir), "erzeugte Bilder"),
        Schreibziel(aufloesen(settings.artifact_storage_dir), "Werkstatt"),
        Schreibziel(aufloesen(settings.export_template_dir), "Export-Vorlagen"),
        Schreibziel(aufloesen(settings.loeschprotokoll_dir), "Löschprotokoll"),
    ]


def schreib_befunde() -> list[Befund]:
    """Ziele, in die nicht geschrieben werden kann — für die Status-Seite (BY, Stufe A).

    Anders als `pruefe_beim_start` schreibt das nichts ins Log; die Prüfung ist dieselbe.
    """
    out: list[Befund] = []
    for ziel in daten_ziele():
        ursache = grund(ziel.ordner)
        if ursache is not None:
            out.append(Befund(str(ziel.ordner), "nicht schreibbar", ziel.wozu,
                              f"Änderungen lassen sich hier nicht speichern ({ursache})."))
    return out


def pruefe_beim_start() -> list[Schreibziel]:
    """Protokolliert jedes Verzeichnis, in das nicht geschrieben werden kann.

    Gibt die betroffenen Ziele zurück (für Tests). Mehrere Ziele im selben Verzeichnis
    erscheinen in **einer** Zeile.
    """
    nach_ordner: dict[Path, list[str]] = {}
    for ziel in daten_ziele():
        nach_ordner.setdefault(ziel.ordner, []).append(ziel.wozu)

    betroffen: list[Schreibziel] = []
    for ordner, wozu in nach_ordner.items():
        ursache = grund(ordner)
        if ursache is None:
            continue
        betroffen.extend(Schreibziel(ordner, w) for w in wozu)
        logger.warning(
            "Nicht schreibbar: %s (%s). Betroffen: %s. Abhilfe: Verzeichnis ohne „:ro“ "
            "einhängen bzw. dem Backend Schreibrechte geben.",
            ordner, ursache, ", ".join(wozu),
        )
    return betroffen
