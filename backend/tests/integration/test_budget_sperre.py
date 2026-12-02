"""Sperre je Pseudonym für Änderungen der Budget-Obergrenze (Päckchen AI, E24).

Zusagen:
- Die Sperre hält bis zum Ende der Transaktion und fällt mit Commit oder Rollback.
- Ein Zuschlag wartet, solange eine andere Transaktion (Montagslauf) dieselbe Person sperrt —
  er liest die Grenze am Proxy erst danach, also den neuen Wert.
- Andere Personen sind nicht betroffen.
"""
import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest
import pytest_asyncio
from sqlalchemy import delete, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.budget import sperre
from app.budget.zuschlag import buche_auf
from app.db.models import BudgetGrant

pytestmark = pytest.mark.asyncio

P = "sp-person"
ANDERE = "sp-andere"


@pytest_asyncio.fixture
async def fabrik(async_engine):
    f = async_sessionmaker(async_engine, class_=AsyncSession, expire_on_commit=False)
    yield f
    async with f() as db:
        await db.execute(delete(BudgetGrant).where(BudgetGrant.pseudonym.in_([P, ANDERE])))
        await db.commit()


async def _frei(db, pseudonym) -> bool:
    return bool(await db.scalar(
        text("SELECT pg_try_advisory_xact_lock(:k)"), {"k": sperre.schluessel(pseudonym)}
    ))


async def test_sperre_haelt_bis_zum_commit(fabrik):
    async with fabrik() as a, fabrik() as b:
        await sperre.sperre(a, P)
        assert not await _frei(b, P)
        assert await _frei(b, ANDERE), "andere Personen sind nicht betroffen"
        await b.rollback()
        await a.commit()
        assert await _frei(b, P)
        await b.rollback()


async def test_rollback_gibt_frei(fabrik):
    async with fabrik() as a, fabrik() as b:
        await sperre.sperre(a, P)
        await a.rollback()
        assert await _frei(b, P)
        await b.rollback()


async def test_zuschlag_wartet_auf_den_montagslauf_und_liest_danach(fabrik):
    """Der Montagslauf hält die Person, liest 1,0 und setzt 2,0. Ein gleichzeitiger
    Zuschlag darf die Grenze erst danach lesen — sonst setzte er 1,0 + 0,5 und die
    Aufstockung wäre weg (oder umgekehrt der Zuschlag)."""
    proxy = {"grenze": 1.0}

    def client():
        c = MagicMock()
        c.get_user = AsyncMock(side_effect=lambda p: {"max_budget": proxy["grenze"]})

        async def setzen(p, max_budget):
            proxy["grenze"] = max_budget

        c.update_user_budget = AsyncMock(side_effect=setzen)
        c.close = AsyncMock()
        return c

    async with fabrik() as lauf, fabrik() as klick:
        await sperre.sperre(lauf, P)
        gelesen = proxy["grenze"]

        zuschlag = asyncio.create_task(buche_auf(
            klick, pseudonyme=[P], betrag_usd=0.5, grund="Test",
            erstellt_von="test", schuljahr="2026/27", client_fabrik=client,
        ))
        await asyncio.sleep(0.3)
        assert not zuschlag.done(), "der Zuschlag muss auf die Sperre warten"

        proxy["grenze"] = gelesen + 1.0  # der Lauf setzt seine Aufstockung
        await lauf.commit()

        ergebnis = await asyncio.wait_for(zuschlag, timeout=5)
    assert ergebnis.gebucht == [P]
    assert proxy["grenze"] == pytest.approx(2.5), "Aufstockung und Zuschlag sind beide da"
