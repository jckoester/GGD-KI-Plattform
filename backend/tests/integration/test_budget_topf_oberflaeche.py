"""Schultopf auf /budget: Reserve und Korrektur (Päckchen AI, Teil B, Schritt 4).

Zusagen:
- Reserve und Korrektur landen als Buchung im Topf des laufenden Schuljahres, in Euro
  eingegeben, in der Währung des Proxys gebucht.
- Korrekturen dürfen negativ sein, Reserven nicht; 0 € bucht nichts.
- Das Audit-Log hält die Handlung fest, ohne den Freitext.
- Die Übersicht nennt Stand und Summen je Art.
"""
import pytest
import pytest_asyncio
from sqlalchemy import select

from app.api.admin import budgets
from app.api.admin.budgets import TopfEintrag, topf_buchen, topf_lesen
from app.auth.jwt import JwtPayload
from app.budget import topf
from app.db.models import AuditLog, BudgetTopf
from app.planning.calendar import load_school_year

pytestmark = pytest.mark.asyncio

ADMIN = JwtPayload(sub="admin-1", roles=["admin"], grade=None, jti="j", iat=1, exp=9999999999)


@pytest_asyncio.fixture
async def db(db_session, monkeypatch):
    async def _flush():
        await db_session.flush()
    monkeypatch.setattr(db_session, "commit", _flush)

    async def _kurs(_db):
        return 1.1  # 1 € = 1,1 Proxy-Einheiten
    monkeypatch.setattr(budgets, "get_current_rate", _kurs)
    return db_session


async def test_reserve_und_korrektur(db):
    await topf_buchen(body=TopfEintrag(topf="schueler", art="reserve", betrag_eur=100,
                                       grund="Haushalt 2027"), current_user=ADMIN, db=db)
    antwort = await topf_buchen(body=TopfEintrag(topf="schueler", art="korrektur", betrag_eur=-10,
                                                 grund="Fehlbuchung"), current_user=ADMIN, db=db)
    zeilen = (await db.execute(select(BudgetTopf).order_by(BudgetTopf.id))).scalars().all()
    assert [(z.art, float(z.betrag_usd)) for z in zeilen] == [("reserve", 110.0), ("korrektur", -11.0)]
    assert zeilen[0].schuljahr == load_school_year().schuljahr

    s = next(t for t in antwort.toepfe if t.topf == "schueler")
    assert s.stand_eur == 90.0
    assert s.summen_eur["reserve"] == 100.0 and s.summen_eur["korrektur"] == -10.0
    assert [b["art"] for b in antwort.buchungen] == ["korrektur", "reserve"]

    eintraege = (await db.execute(
        select(AuditLog).where(AuditLog.event_type == "budget_pot_booked")
    )).scalars().all()
    assert len(eintraege) == 2
    assert "grund" not in eintraege[0].payload
    assert eintraege[0].target_id == "schueler"


async def test_uebersicht_mit_verfall_und_nachschlag(db):
    jahr = load_school_year().schuljahr
    topf.buchen(db, schuljahr=jahr, topf="lehrkraefte", art="reserve", betrag_usd=22.0, grund="t")
    topf.buchen(db, schuljahr=jahr, topf="lehrkraefte", art="nachschlag", betrag_usd=-1.1)
    await db.flush()
    antwort = await topf_lesen(_=ADMIN, db=db)
    lk = next(t for t in antwort.toepfe if t.topf == "lehrkraefte")
    assert lk.stand_eur == 19.0
    assert lk.summen_eur["nachschlag"] == -1.0 and lk.summen_eur["verfall"] == 0.0
    assert antwort.reserve_wochen >= 0


@pytest.mark.parametrize("koerper", [
    {"topf": "schueler", "art": "reserve", "betrag_eur": -5, "grund": "abc"},
    {"topf": "schueler", "art": "korrektur", "betrag_eur": 0, "grund": "abc"},
    {"topf": "schueler", "art": "verfall", "betrag_eur": 5, "grund": "abc"},
    {"topf": "schueler", "art": "reserve", "betrag_eur": 5, "grund": "x"},
])
def test_unsinn(koerper):
    with pytest.raises(ValueError):
        TopfEintrag(**koerper)
