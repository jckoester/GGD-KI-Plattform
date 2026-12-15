"""Schuljahr in der Datenbank (BY, Stufe B, Schritt 5), gegen PostgreSQL.

Übernahme der Jahresdateien einmal · die Zeile gewinnt gegen die Datei · eine kaputte Datei
verhindert den Start nicht · der Cron sieht das laufende Jahr nach dem Laden.
"""

from datetime import date
from pathlib import Path

import pytest
import pytest_asyncio
from sqlalchemy import delete, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.budget.konfiguration import BEREICH as BUDGET
from app.core import betreiber_konfiguration as bk
from app.db.models import AuditLog, BetreiberKonfiguration
from app.planning import calendar as kal

LAUFEND = """schuljahr: "2026/27"
beginn: 2026-09-14
ende: 2027-07-28
halbjahreswechsel: 2027-02-01
"""
KOMMEND = """schuljahr: "2027/28"
beginn: 2027-09-13
ende: 2028-07-26
halbjahreswechsel: 2028-01-31
"""


@pytest_asyncio.fixture
async def fabrik(async_engine):
    return async_sessionmaker(async_engine, class_=AsyncSession, expire_on_commit=False)


@pytest_asyncio.fixture
async def ordner(fabrik, tmp_path, monkeypatch):
    monkeypatch.setattr(kal, "_DEFAULT_PATH", tmp_path / "school_year.yaml")
    await _aufraeumen(fabrik)
    bk.zuruecksetzen()
    yield tmp_path
    await _aufraeumen(fabrik)
    bk.zuruecksetzen()


async def _aufraeumen(fabrik) -> None:
    """Zeilen dieses Bereichs weg — auch die, die ein anderer Test über den Lebenszyklus des
    Anwendungs-Starts (Lifespan mit den echten Dateien) angelegt hat."""
    async with fabrik() as db:
        await db.execute(delete(BetreiberKonfiguration).where(
            BetreiberKonfiguration.bereich.like("schuljahr:%")
            | (BetreiberKonfiguration.bereich == "school_year")
            | (BetreiberKonfiguration.bereich == BUDGET.name)))
        await db.execute(text("SET LOCAL audit.aufraeumen = 'on'"))
        await db.execute(delete(AuditLog).where(AuditLog.category == "admin",
                                                AuditLog.event_type.like("konfiguration_%")))
        await db.commit()


def _budget_aus_dem_test(monkeypatch, tmp_path: Path) -> None:
    """Der Budget-Bereich soll aus dem echten `config/` nichts übernehmen: Pfad auf eine fehlende Datei."""
    from app.config import settings

    monkeypatch.setattr(settings, "budget_tiers_path", str(tmp_path / "keine_budget_tiers.yaml"))


async def test_jahresdateien_werden_einmal_uebernommen(fabrik, ordner, monkeypatch):
    _budget_aus_dem_test(monkeypatch, ordner)
    (ordner / "school_year.yaml").write_text(LAUFEND, encoding="utf-8")
    (ordner / "school_year_2027-28.yaml").write_text(KOMMEND, encoding="utf-8")

    ergebnis = await bk.beim_start(fabrik)
    assert ergebnis["schuljahr:school_year.yaml"] == "uebernommen"
    assert ergebnis["schuljahr:school_year_2027-28.yaml"] == "uebernommen"
    assert kal.kalender_fuer("2026/27").beginn == date(2026, 9, 14)
    assert kal.kalender_fuer("2027/28").halbjahreswechsel == date(2028, 1, 31)

    bk.zuruecksetzen()
    zweites = await bk.beim_start(fabrik)
    assert "uebernommen" not in zweites.values()


async def test_zeile_gewinnt_gegen_die_datei(fabrik, ordner, monkeypatch):
    _budget_aus_dem_test(monkeypatch, ordner)
    (ordner / "school_year.yaml").write_text(LAUFEND, encoding="utf-8")
    await bk.beim_start(fabrik)

    geaendert = kal.SchoolYearConfig(schuljahr="2026/27", beginn=date(2026, 9, 14),
                                     ende=date(2027, 7, 28), halbjahreswechsel=date(2027, 2, 8))
    async with fabrik() as db:
        await bk.speichern(db, kal.SCHULJAHR, geaendert, akteur="p-1")
    (ordner / "school_year.yaml").write_text(LAUFEND.replace("2027-02-01", "2027-02-15"), encoding="utf-8")

    bk.zuruecksetzen()
    await bk.beim_start(fabrik)
    assert kal.kalender_fuer("2026/27").halbjahreswechsel == date(2027, 2, 8)


async def test_kaputte_jahresdatei_verhindert_den_start_nicht(fabrik, ordner, monkeypatch):
    _budget_aus_dem_test(monkeypatch, ordner)
    (ordner / "school_year.yaml").write_text(LAUFEND, encoding="utf-8")
    # Halbjahreswechsel vor dem Schulbeginn: ungültig, wie das Dev-Beispiel 2027/28 war.
    (ordner / "school_year_2027-28.yaml").write_text(
        KOMMEND.replace("2028-01-31", "2027-01-31"), encoding="utf-8")

    ergebnis = await bk.beim_start(fabrik)
    assert ergebnis["schuljahr:school_year_2027-28.yaml"] == "kaputt"
    assert kal.kalender_fuer("2026/27") is not None
    assert kal.kalender_fuer("2027/28") is None


async def test_cron_sieht_das_laufende_jahr_nach_dem_laden(fabrik, ordner, monkeypatch):
    _budget_aus_dem_test(monkeypatch, ordner)
    (ordner / "school_year.yaml").write_text(LAUFEND, encoding="utf-8")
    (ordner / "school_year_2027-28.yaml").write_text(KOMMEND, encoding="utf-8")
    await bk.beim_start(fabrik)

    # Ein neuer Prozess kennt nichts, bis er lädt — dann das laufende Jahr nach Stichtag.
    bk.zuruecksetzen()
    with pytest.raises(kal.KeinSchuljahr):
        kal.load_school_year()
    await bk.beim_start(fabrik)
    assert kal.laufendes_schuljahr(heute=date(2027, 7, 31)).schuljahr == "2026/27"
    assert kal.laufendes_schuljahr(heute=date(2027, 8, 1)).schuljahr == "2027/28"
