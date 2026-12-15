"""Betreiber-Konfiguration in der Datenbank (BY, Stufe B, Schritt 3).

Die Schulentscheidungen (Budget-Stufen, Ferienkalender) liegen in der Tabelle
`betreiber_konfiguration`, nicht mehr in Dateien unter `config/`. Dieses Modul hält sie:

- **Lesen** ist synchron aus dem Prozess (`wert`). Die Lader im Code sind synchron, die
  Datenbank ist asynchron; deshalb wird beim Start geladen und nach jedem Speichern neu.
  Das gilt nur für **einen** Backend-Prozess (BY, Entscheidung 15.12.2026).
- **Übernahme** einer Datei: genau einmal, nur wenn für den Bereich noch keine Zeile existiert
  (Plan F3 a). Danach ist die Datei wirkungslos. Eine Zeile gewinnt immer gegen die Datei.
- **Schreiben** (`speichern`): Zeile, Audit-Eintrag und Commit in **einer** Transaktion
  (ADR-010 §2.5), danach der Wert im Prozess.

Die Bereiche registriert erst der Schritt, der sie nutzt (Schritt 4: `budget_tiers`,
Schritt 5: `school_year`). Dieses Modul kennt nur den Mechanismus.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import audit
from app.db.models import BetreiberKonfiguration

logger = logging.getLogger(__name__)

Uebernahme = Literal["vorhanden", "uebernommen", "keine_datei", "kaputt"]


@dataclass(frozen=True)
class Bereich:
    name: str                  # Schlüssel der Zeile, z. B. "budget_tiers"
    modell: type[BaseModel]    # Prüfung beim Lesen, Übernehmen und Speichern
    datei: Callable[[], Path]  # Altdatei für die einmalige Übernahme


REGISTER: dict[str, Bereich] = {}
_werte: dict[str, BaseModel] = {}


def registriere(bereich: Bereich) -> None:
    REGISTER[bereich.name] = bereich


def wert(name: str) -> BaseModel | None:
    """Der geprüfte Wert im Prozess — synchron. `None`, solange keine Zeile geladen ist."""
    return _werte.get(name)


def _pruefe(bereich: Bereich, inhalt: dict) -> BaseModel:
    return bereich.modell.model_validate(inhalt)


async def laden(db: AsyncSession) -> None:
    """Alle Zeilen der registrierten Bereiche in den Prozess holen.

    Eine kaputte Zeile wird gemeldet und übersprungen; sie verhindert den Start nicht.
    """
    zeilen = (await db.execute(select(BetreiberKonfiguration))).scalars().all()
    for zeile in zeilen:
        bereich = REGISTER.get(zeile.bereich)
        if bereich is None:
            continue
        try:
            _werte[bereich.name] = _pruefe(bereich, zeile.inhalt)
        except ValidationError as fehler:
            _werte.pop(bereich.name, None)
            logger.error("Betreiber-Konfiguration %r in der Datenbank ist ungültig: %s",
                         bereich.name, fehler)


async def uebernehmen(db: AsyncSession, bereich: Bereich) -> Uebernahme:
    """Die Datei des Bereichs einmal in die Datenbank übernehmen.

    Liefert, was geschehen ist. Gibt es schon eine Zeile, bleibt die Datei unberührt.
    """
    vorhanden = await db.get(BetreiberKonfiguration, bereich.name)
    if vorhanden is not None:
        return "vorhanden"
    pfad = bereich.datei()
    if not pfad.is_file():
        return "keine_datei"
    try:
        daten = yaml.safe_load(pfad.read_text(encoding="utf-8")) or {}
        werte = _pruefe(bereich, daten)
    except (OSError, yaml.YAMLError, ValidationError) as fehler:
        logger.warning(
            "Betreiber-Konfiguration %r: %s ist nicht übernehmbar (%s). Die Plattform läuft "
            "mit den Standardwerten weiter; die Datei bleibt unberührt.",
            bereich.name, pfad.name, fehler,
        )
        return "kaputt"
    db.add(BetreiberKonfiguration(bereich=bereich.name, inhalt=werte.model_dump(mode="json"),
                                  updated_by=None))
    await audit(db, "admin", "konfiguration_uebernommen", ziel=("bereich", bereich.name),
                daten={"quelle": pfad.name})
    try:
        await db.commit()
    except IntegrityError:
        # Backend und Cron starten nahezu gleichzeitig: Wer zuerst committet, übernimmt.
        await db.rollback()
        return "vorhanden"
    _werte[bereich.name] = werte
    return "uebernommen"


async def speichern(db: AsyncSession, bereich: Bereich, werte: BaseModel,
                    *, akteur: str | None) -> None:
    """Zeile schreiben, Audit-Eintrag in derselben Transaktion, dann den Wert im Prozess setzen."""
    geprueft = _pruefe(bereich, werte.model_dump(mode="json"))
    zeile = await db.get(BetreiberKonfiguration, bereich.name)
    if zeile is None:
        zeile = BetreiberKonfiguration(bereich=bereich.name)
        db.add(zeile)
    zeile.inhalt = geprueft.model_dump(mode="json")
    zeile.updated_by = akteur
    await audit(db, "admin", "konfiguration_geaendert", akteur=akteur,
                ziel=("bereich", bereich.name), daten={})
    await db.commit()
    _werte[bereich.name] = geprueft


async def beim_start(fabrik) -> dict[str, Uebernahme]:
    """Startschritt: übernehmen, was noch übernommen werden muss, dann alles laden."""
    ergebnis: dict[str, Uebernahme] = {}
    async with fabrik() as db:
        for bereich in REGISTER.values():
            ergebnis[bereich.name] = await uebernehmen(db, bereich)
        await laden(db)
    return ergebnis


def zuruecksetzen() -> None:
    """Nur für Tests: Prozesszustand leeren."""
    _werte.clear()
