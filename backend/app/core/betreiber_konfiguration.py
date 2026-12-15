"""Betreiber-Konfiguration in der Datenbank (BY, Stufe B, Schritt 3 und 5).

Die Schulentscheidungen (Budget-Stufen, Schuljahre) liegen in der Tabelle
`betreiber_konfiguration`, nicht mehr in Dateien unter `config/`. Dieses Modul hält sie:

- **Lesen** ist synchron aus dem Prozess (`wert`, `alle`). Die Lader im Code sind synchron, die
  Datenbank ist asynchron; deshalb wird beim Start geladen und nach jedem Speichern neu.
  Das gilt nur für **einen** Backend-Prozess (BY, Entscheidung 15.12.2026). Cron-Skripte
  laden zu Beginn ihres Laufs (`mit_konfiguration`).
- **Übernahme** einer Datei: genau einmal, nur wenn für die Zeile noch keine existiert
  (Plan F3 a). Danach ist die Datei wirkungslos. Eine Zeile gewinnt immer gegen die Datei.
- **Familien** (Schritt 5): Ein Bereich mit `familie=True` hat eine Zeile je Schlüssel, etwa je
  Schuljahr (`schuljahr:2026/27`). Übernommen wird jede Datei, die er über `dateien` nennt.
- **Schreiben** (`speichern`): Zeile, Audit-Eintrag und Commit in **einer** Transaktion
  (ADR-010 §2.5), danach der Wert im Prozess.

Registriert werden die Bereiche von dem Modul, das sie nutzt: `app.budget.konfiguration`
(`budget_tiers`), `app.planning.calendar` (`school_year` und `schuljahr:…`).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Awaitable, Literal, TypeVar

import yaml
from pydantic import BaseModel, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import audit
from app.db.models import BetreiberKonfiguration

logger = logging.getLogger(__name__)

Uebernahme = Literal["vorhanden", "uebernommen", "keine_datei", "kaputt"]
T = TypeVar("T")


@dataclass(frozen=True)
class Bereich:
    name: str                                    # Schlüssel der Zeile, bei Familien das Präfix
    modell: type[BaseModel]                      # Prüfung beim Lesen, Übernehmen und Speichern
    datei: Callable[[], Path] | None = None      # Altdatei für die einmalige Übernahme
    familie: bool = False                        # eine Zeile je Schlüssel: „name:schluessel“
    dateien: Callable[[], list[Path]] | None = None   # Familie: alle Altdateien
    schluessel: Callable[[BaseModel], str] | None = None  # Familie: Schlüssel aus dem Wert


REGISTER: dict[str, Bereich] = {}
_werte: dict[str, BaseModel] = {}


def registriere(bereich: Bereich) -> None:
    REGISTER[bereich.name] = bereich


def _bereich_zu(zeilenname: str) -> Bereich | None:
    if zeilenname in REGISTER and not REGISTER[zeilenname].familie:
        return REGISTER[zeilenname]
    praefix = zeilenname.split(":", 1)[0]
    bereich = REGISTER.get(praefix)
    return bereich if bereich is not None and bereich.familie else None


def _zeilenname(bereich: Bereich, werte: BaseModel) -> str:
    if not bereich.familie:
        return bereich.name
    if bereich.schluessel is None:
        raise ValueError(f"Familie {bereich.name!r} ohne Schlüssel")
    return f"{bereich.name}:{bereich.schluessel(werte)}"


def wert(name: str) -> BaseModel | None:
    """Der geprüfte Wert im Prozess — synchron. `None`, solange keine Zeile geladen ist."""
    return _werte.get(name)


def alle(familie: str) -> dict[str, BaseModel]:
    """Alle Werte einer Familie, nach Schlüssel. Leer, wenn keine geladen ist."""
    praefix = f"{familie}:"
    return {name[len(praefix):]: w for name, w in _werte.items() if name.startswith(praefix)}


def _pruefe(bereich: Bereich, inhalt: dict) -> BaseModel:
    return bereich.modell.model_validate(inhalt)


async def laden(db: AsyncSession) -> None:
    """Alle Zeilen der registrierten Bereiche in den Prozess holen.

    Eine kaputte Zeile wird gemeldet und übersprungen; sie verhindert den Start nicht.
    """
    zeilen = (await db.execute(select(BetreiberKonfiguration))).scalars().all()
    for zeile in zeilen:
        bereich = _bereich_zu(zeile.bereich)
        if bereich is None:
            continue
        try:
            _werte[zeile.bereich] = _pruefe(bereich, zeile.inhalt)
        except ValidationError as fehler:
            _werte.pop(zeile.bereich, None)
            logger.error("Betreiber-Konfiguration %r in der Datenbank ist ungültig: %s",
                         zeile.bereich, fehler)


def _lies(bereich: Bereich, pfad: Path) -> BaseModel | None:
    """Die Datei prüfen. `None`, wenn sie nicht lesbar oder ungültig ist."""
    try:
        daten = yaml.safe_load(pfad.read_text(encoding="utf-8")) or {}
        return _pruefe(bereich, daten)
    except (OSError, yaml.YAMLError, ValidationError) as fehler:
        logger.warning(
            "Betreiber-Konfiguration %r: %s ist nicht übernehmbar (%s). Die Plattform läuft "
            "mit den Standardwerten weiter; die Datei bleibt unberührt.",
            bereich.name, pfad.name, fehler,
        )
        return None


async def _einmal(db: AsyncSession, zeilenname: str, werte: BaseModel, quelle: str) -> Uebernahme:
    """Eine Zeile aus einer Datei anlegen, wenn es sie noch nicht gibt."""
    if await db.get(BetreiberKonfiguration, zeilenname) is not None:
        return "vorhanden"
    db.add(BetreiberKonfiguration(bereich=zeilenname, inhalt=werte.model_dump(mode="json"),
                                  updated_by=None))
    await audit(db, "admin", "konfiguration_uebernommen", ziel=("bereich", zeilenname),
                daten={"quelle": quelle})
    try:
        await db.commit()
    except IntegrityError:
        # Backend und Cron starten nahezu gleichzeitig: Wer zuerst committet, übernimmt.
        await db.rollback()
        return "vorhanden"
    _werte[zeilenname] = werte
    return "uebernommen"


async def uebernehmen(db: AsyncSession, bereich: Bereich) -> Uebernahme:
    """Die Datei eines einfachen Bereichs einmal übernehmen. Gibt es schon eine Zeile, bleibt
    die Datei unberührt."""
    if bereich.familie or bereich.datei is None:
        raise ValueError(f"{bereich.name!r} ist keine einfache Datei-Übernahme")
    pfad = bereich.datei()
    if await db.get(BetreiberKonfiguration, bereich.name) is not None:
        return "vorhanden"
    if not pfad.is_file():
        return "keine_datei"
    werte = _lies(bereich, pfad)
    if werte is None:
        return "kaputt"
    return await _einmal(db, bereich.name, werte, pfad.name)


async def uebernehmen_familie(db: AsyncSession, bereich: Bereich) -> dict[str, Uebernahme]:
    """Jede Datei der Familie einmal übernehmen. Schlüssel des Ergebnisses: Dateiname."""
    ergebnis: dict[str, Uebernahme] = {}
    if bereich.dateien is None or bereich.schluessel is None:
        return ergebnis
    for pfad in bereich.dateien():
        werte = _lies(bereich, pfad)
        if werte is None:
            ergebnis[pfad.name] = "kaputt"
            continue
        ergebnis[pfad.name] = await _einmal(db, _zeilenname(bereich, werte), werte, pfad.name)
    return ergebnis


async def speichern(db: AsyncSession, bereich: Bereich, werte: BaseModel,
                    *, akteur: str | None) -> None:
    """Zeile schreiben, Audit-Eintrag in derselben Transaktion, dann den Wert im Prozess setzen."""
    geprueft = _pruefe(bereich, werte.model_dump(mode="json"))
    zeilenname = _zeilenname(bereich, geprueft)
    zeile = await db.get(BetreiberKonfiguration, zeilenname)
    if zeile is None:
        zeile = BetreiberKonfiguration(bereich=zeilenname)
        db.add(zeile)
    zeile.inhalt = geprueft.model_dump(mode="json")
    zeile.updated_by = akteur
    await audit(db, "admin", "konfiguration_geaendert", akteur=akteur,
                ziel=("bereich", zeilenname), daten={})
    await db.commit()
    _werte[zeilenname] = geprueft


async def beim_start(fabrik, *, uebernehmen_erlaubt: bool = True) -> dict[str, Uebernahme]:
    """Startschritt: übernehmen, was noch übernommen werden muss, dann alles laden.

    `uebernehmen_erlaubt=False` lädt nur (für Prüfskripte, die nichts schreiben sollen).
    """
    ergebnis: dict[str, Uebernahme] = {}
    async with fabrik() as db:
        if uebernehmen_erlaubt:
            for bereich in REGISTER.values():
                if bereich.familie:
                    for datei, status in (await uebernehmen_familie(db, bereich)).items():
                        ergebnis[f"{bereich.name}:{datei}"] = status
                elif bereich.datei is not None:
                    ergebnis[bereich.name] = await uebernehmen(db, bereich)
        await laden(db)
    return ergebnis


async def mit_konfiguration(lauf: Awaitable[T], fabrik=None, *, uebernehmen_erlaubt: bool = True) -> T:
    """Für Skripte: erst die Konfiguration laden, dann den Lauf ausführen — in einer
    Event-Schleife, damit die Verbindungen des Pools dort bleiben."""
    if fabrik is None:
        from app.db.session import AsyncSessionLocal as fabrik  # noqa: N814
    await beim_start(fabrik, uebernehmen_erlaubt=uebernehmen_erlaubt)
    return await lauf


def laden_vor_skript(*, uebernehmen_erlaubt: bool = True) -> None:
    """Für Skripte mit synchronem Ablauf: die Konfiguration vor dem Lauf laden.

    Eigene Engine und eigene Event-Schleife, die danach geschlossen werden. So bleiben die
    Verbindungen des Hauptpools unberührt, den der Lauf selbst später benutzt.
    """
    from sqlalchemy.ext.asyncio import AsyncSession as _Sitzung, async_sessionmaker, create_async_engine

    from app.config import settings

    async def _lauf() -> None:
        engine = create_async_engine(settings.database_url)
        try:
            fabrik = async_sessionmaker(engine, class_=_Sitzung, expire_on_commit=False)
            await beim_start(fabrik, uebernehmen_erlaubt=uebernehmen_erlaubt)
        finally:
            await engine.dispose()

    import asyncio

    asyncio.run(_lauf())


def zuruecksetzen() -> None:
    """Nur für Tests: Prozesszustand leeren."""
    _werte.clear()
