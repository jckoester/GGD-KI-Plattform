"""Nachschlag aus dem Schultopf — gegen die echte Datenbank (Päckchen AI, Teil A, Schritt 4).

Zusagen:
- Erst unter der Schwelle (15 % des Wochenbetrags), dann ein Wochenbetrag aus dem Topf.
- Höchstens einer je Woche, höchstens das Kontingent je Halbjahr; das neue Halbjahr zählt neu.
- Ohne Deckung im Topf keiner; Konten ohne Grenze keiner.
- Greift die Haushaltsbremse des Topfs, keiner (0.86); ohne Ansatz bremst nichts.
- Ein gebuchter Nachschlag steht am Proxy, in `budget_grants` (Art `nachschlag`), im Topf (negativ)
  und in der Wochenstatistik.
"""
from datetime import date, datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest
import pytest_asyncio
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.budget import nachschlag, topf
from app.db.models import BudgetAnsatz, BudgetGrant, BudgetTopf, BudgetWoche, PseudonymAudit
from app.planning.calendar import load_school_year

pytestmark = pytest.mark.asyncio

P = "ns-schuelerin"
L = "ns-lehrkraft"
HEUTE = date(2026, 12, 2)  # Mittwoch, 1. Halbjahr
MONTAG = date(2026, 11, 30)


@pytest_asyncio.fixture
async def fabrik(async_engine):
    f = async_sessionmaker(async_engine, class_=AsyncSession, expire_on_commit=False)

    async def aufraeumen():
        async with f() as db:
            await db.execute(delete(BudgetGrant).where(BudgetGrant.pseudonym.in_([P, L])))
            await db.execute(delete(BudgetTopf))
            await db.execute(delete(BudgetAnsatz).where(BudgetAnsatz.haushaltsjahr == 2027))
            await db.execute(delete(BudgetWoche).where(BudgetWoche.montag == MONTAG))
            await db.execute(delete(PseudonymAudit).where(PseudonymAudit.pseudonym.in_([P, L])))
            await db.commit()

    await aufraeumen()
    async with f() as db:
        db.add_all([
            PseudonymAudit(pseudonym=P, role="student", grade=9),
            PseudonymAudit(pseudonym=L, role="teacher", grade=None),
        ])
        await db.commit()
    yield f
    await aufraeumen()


def _proxy(grenze, spend):
    stand = {"max_budget": grenze, "spend": spend}

    def client():
        c = MagicMock()
        c.get_user = AsyncMock(side_effect=lambda p: dict(stand))

        async def setzen(p, max_budget):
            stand["max_budget"] = max_budget

        c.update_user_budget = AsyncMock(side_effect=setzen)
        c.close = AsyncMock()
        return c

    return client, stand


async def _reserve(f, betrag, wer="schueler"):
    async with f() as db:
        topf.buchen(db, schuljahr=load_school_year().schuljahr, topf=wer, art="reserve",
                    betrag_usd=betrag, grund="Test")
        await db.commit()


async def _hole(f, client, pseudonym=P, role="student", grade=9):
    async with f() as db:
        return await nachschlag.hole(
            db, pseudonym=pseudonym, role=role, roles=[role], grade=grade, eur_usd=1.0,
            cfg=load_school_year(), heute=HEUTE, client_fabrik=client,
        )


def _wochenbetrag():
    from app.budget.tiers import get_budget_for
    return get_budget_for(["student"], 9)


async def test_mit_genug_guthaben_keiner(fabrik):
    await _reserve(fabrik, 10.0)
    client, stand = _proxy(1.0, 0.0)
    e = await _hole(fabrik, client)
    assert not e.gebucht and e.lage.grund == "genug"
    assert stand["max_budget"] == 1.0


async def test_unter_der_schwelle_ein_wochenbetrag(fabrik):
    await _reserve(fabrik, 10.0)
    wb = _wochenbetrag()
    client, stand = _proxy(1.0, 1.0 - wb * 0.1)  # 10 % übrig, Schwelle 15 %
    e = await _hole(fabrik, client)
    assert e.gebucht
    assert stand["max_budget"] == pytest.approx(1.0 + wb)
    async with fabrik() as db:
        zeile = (await db.execute(select(BudgetGrant).where(BudgetGrant.pseudonym == P))).scalar_one()
        assert zeile.art == "nachschlag" and zeile.betrag_usd == pytest.approx(wb)
        assert await topf.stand(db, load_school_year().schuljahr, "schueler") == pytest.approx(10.0 - wb)
        woche = await db.get(BudgetWoche, (MONTAG, "stufe_9"))
        assert woche.nachschlaege == 1
    assert e.lage.genutzt == 1 and e.lage.diese_woche


async def test_einmal_je_woche(fabrik):
    await _reserve(fabrik, 10.0)
    client, stand = _proxy(1.0, 1.0)
    assert (await _hole(fabrik, client)).gebucht
    stand["spend"] = stand["max_budget"]  # wieder leer
    e = await _hole(fabrik, client)
    assert not e.gebucht and e.lage.grund == "diese_woche"


async def test_kontingent_je_halbjahr_und_neues_halbjahr_zaehlt_neu(fabrik):
    await _reserve(fabrik, 10.0)
    cfg = load_school_year()
    async with fabrik() as db:
        for tag in (5, 12, 19, 26):  # Oktober, je eine Woche
            db.add(BudgetGrant(pseudonym=P, schuljahr=cfg.schuljahr, betrag_usd=0.06,
                               grund="t", art="nachschlag",
                               erstellt_am=datetime(2026, 10, tag, 10, tzinfo=timezone.utc)))
        db.add(BudgetGrant(pseudonym=P, schuljahr=cfg.schuljahr, betrag_usd=0.06, grund="t",
                           art="nachschlag", erstellt_am=datetime(2026, 11, 2, 10, tzinfo=timezone.utc)))
        # Ein Zuschlag der Verwaltung zählt nicht
        db.add(BudgetGrant(pseudonym=P, schuljahr=cfg.schuljahr, betrag_usd=1.0, grund="t"))
        await db.commit()
    client, _ = _proxy(1.0, 1.0)
    e = await _hole(fabrik, client)
    assert not e.gebucht and e.lage.grund == "kontingent" and e.lage.genutzt == 5

    async with fabrik() as db:
        im_februar = await nachschlag.lage(
            db, pseudonym=P, role="student", roles=["student"], grade=9,
            user_info={"max_budget": 1.0, "spend": 1.0}, eur_usd=1.0, cfg=cfg,
            heute=date(2027, 2, 10),
        )
    assert im_februar.genutzt == 0 and im_februar.moeglich


async def test_ohne_deckung_im_topf_keiner(fabrik):
    await _reserve(fabrik, _wochenbetrag() / 2)
    client, stand = _proxy(1.0, 1.0)
    e = await _hole(fabrik, client)
    assert not e.gebucht and e.lage.grund == "topf_leer" and e.lage.topf == "leer"
    assert stand["max_budget"] == 1.0


async def test_der_lehrkraefte_topf_hilft_schuelerinnen_nicht(fabrik):
    await _reserve(fabrik, 100.0, wer="lehrkraefte")
    client, _ = _proxy(1.0, 1.0)
    e = await _hole(fabrik, client)
    assert e.lage.grund == "topf_leer"


async def test_unbegrenzt_keiner(fabrik):
    await _reserve(fabrik, 10.0)
    client, _ = _proxy(None, 5.0)
    e = await _hole(fabrik, client)
    assert not e.gebucht and e.lage.grund == "unbegrenzt"


async def test_proxy_weg_bucht_nichts(fabrik):
    await _reserve(fabrik, 10.0)
    client, _ = _proxy(1.0, 1.0)

    def kaputt():
        c = client()
        c.update_user_budget = AsyncMock(side_effect=RuntimeError("weg"))
        return c

    e = await _hole(fabrik, kaputt)
    assert not e.gebucht and e.lage.grund == "proxy"
    async with fabrik() as db:
        assert (await db.execute(select(BudgetGrant).where(BudgetGrant.pseudonym == P))).first() is None
        assert await topf.stand(db, load_school_year().schuljahr, "schueler") == pytest.approx(10.0)


async def test_nachschlag_hebt_den_deckel_der_aufstockung(fabrik):
    """Wie ein Zuschlag — sonst wäre er eine Vorauszahlung der nächsten Wochen."""
    from app.budget.accrual import zuschlag_usd

    await _reserve(fabrik, 10.0)
    client, _ = _proxy(1.0, 1.0)
    assert (await _hole(fabrik, client)).gebucht
    async with fabrik() as db:
        assert await zuschlag_usd(db, P, load_school_year().schuljahr) == pytest.approx(_wochenbetrag())


def test_topf_stufe():
    assert nachschlag.topf_stufe(0.05, 0.06, 0.06) == "leer"
    assert nachschlag.topf_stufe(0.5, 0.06, 0.06) == "knapp"   # < 10 × 0,06
    assert nachschlag.topf_stufe(0.6, 0.06, 0.06) == "gut"
    assert nachschlag.topf_stufe(5.0, 0.06, None) == "gut"


async def test_anzeige_trennt_zuschlag_und_nachschlag(fabrik):
    """Der Deckel zählt beide Arten; die Zeile „als Zuschlag“ im Profil nur die Zuschläge."""
    from app.budget.accrual import zuschlag_usd

    jahr = load_school_year().schuljahr
    async with fabrik() as db:
        db.add_all([
            BudgetGrant(pseudonym=P, schuljahr=jahr, betrag_usd=1.0, grund="t"),
            BudgetGrant(pseudonym=P, schuljahr=jahr, betrag_usd=0.06, grund="t", art="nachschlag"),
        ])
        await db.commit()
        assert await zuschlag_usd(db, P, jahr) == pytest.approx(1.06)
        assert await zuschlag_usd(db, P, jahr, art="zuschlag") == pytest.approx(1.0)


async def _ansatz(f, schueler, system=0.0, lehrkraefte=1000.0):
    async with f() as db:
        db.add(BudgetAnsatz(haushaltsjahr=2027, schueler_eur=schueler,
                            lehrkraefte_eur=lehrkraefte, system_eur=system))
        await db.commit()


async def test_haushaltsbremse_pausiert_nachschlaege(fabrik):
    await _reserve(fabrik, 10.0)
    await _ansatz(fabrik, schueler=0.01)  # reicht nicht einmal für die ausstehenden Sockel
    client, stand = _proxy(1.0, 1.0)
    e = await _hole(fabrik, client)
    assert not e.gebucht and e.lage.grund == "haushalt"
    assert "pausiert" in e.lage.als_dict()["grund_text"]
    assert stand["max_budget"] == 1.0


async def test_ausreichender_ansatz_bremst_nicht(fabrik):
    await _reserve(fabrik, 10.0)
    await _ansatz(fabrik, schueler=1_000_000.0, system=150_000.0)
    client, _ = _proxy(1.0, 1.0)
    assert (await _hole(fabrik, client)).gebucht


async def test_bremse_je_topf(fabrik):
    """Ein knapper Lehrkräfte-Posten bremst die Schüler:innen nicht (E31)."""
    await _reserve(fabrik, 10.0)
    await _ansatz(fabrik, schueler=1_000_000.0, system=0.0, lehrkraefte=0.0)
    client, _ = _proxy(1.0, 1.0)
    assert (await _hole(fabrik, client)).gebucht
