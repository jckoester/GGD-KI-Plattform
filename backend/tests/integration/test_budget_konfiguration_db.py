"""Budget-Stufen in der Datenbank (BY, Stufe B, Schritt 4), gegen PostgreSQL.

Der Cron ist ein eigener Prozess: Er sieht nur, was er beim Start aus der Datenbank lädt.
Der Test simuliert das mit `zuruecksetzen()` und `beim_start()`.
"""

from pathlib import Path

import pytest_asyncio
from sqlalchemy import delete, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.budget.konfiguration import BEREICH, BudgetTiers
from app.budget.tiers import get_budget_for
from app.config import settings
from app.core import betreiber_konfiguration as bk
from app.db.models import AuditLog, BetreiberKonfiguration


@pytest_asyncio.fixture
async def fabrik(async_engine):
    return async_sessionmaker(async_engine, class_=AsyncSession, expire_on_commit=False)


@pytest_asyncio.fixture
async def sauber(fabrik, tmp_path, monkeypatch):
    datei: Path = tmp_path / "budget_tiers.yaml"
    monkeypatch.setattr(settings, "budget_tiers_path", str(datei))
    bk.zuruecksetzen()
    yield fabrik, datei
    async with fabrik() as db:
        await db.execute(delete(BetreiberKonfiguration).where(BetreiberKonfiguration.bereich == BEREICH.name))
        await db.execute(text("SET LOCAL audit.aufraeumen = 'on'"))
        await db.execute(delete(AuditLog).where(AuditLog.category == "admin",
                                                AuditLog.event_type.like("konfiguration_%")))
        await db.commit()
    bk.zuruecksetzen()


async def test_gespeicherter_wert_ist_nach_neustart_der_wert_des_cron(sauber):
    fabrik, _ = sauber
    assert get_budget_for(["student"], 10) == 0.08  # Vorgabe, keine Zeile

    neu = BudgetTiers.model_validate({"grades": {10: {"wochenbudget_eur": 3.5}}})
    async with fabrik() as db:
        await bk.speichern(db, BEREICH, neu, akteur="p-1")
    assert get_budget_for(["student"], 10) == 3.5

    # Ein neuer Prozess (der Cron) kennt nur, was er lädt — JSON-Schlüssel sind dort Text.
    bk.zuruecksetzen()
    assert get_budget_for(["student"], 10) == 0.08
    await bk.beim_start(fabrik)
    assert get_budget_for(["student"], 10) == 3.5


async def test_datei_wird_einmal_uebernommen_und_die_zeile_gewinnt(sauber):
    fabrik, datei = sauber
    datei.write_text("grades:\n  10:\n    wochenbudget_eur: 1.25\n", encoding="utf-8")

    await bk.beim_start(fabrik)
    assert get_budget_for(["student"], 10) == 1.25

    # Die Datei wird danach nicht mehr gelesen: Eine Zeile gewinnt.
    neu = BudgetTiers.model_validate({"grades": {10: {"wochenbudget_eur": 2.0}}})
    async with fabrik() as db:
        await bk.speichern(db, BEREICH, neu, akteur="p-1")
    datei.write_text("grades:\n  10:\n    wochenbudget_eur: 9.9\n", encoding="utf-8")

    bk.zuruecksetzen()
    await bk.beim_start(fabrik)
    assert get_budget_for(["student"], 10) == 2.0
