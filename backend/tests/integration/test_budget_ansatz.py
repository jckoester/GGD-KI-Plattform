"""Haushaltsansatz — gegen die echte Datenbank (Päckchen AI, Teil B, Schritt 1).

Zusagen:
- Ein Eintrag je Haushaltsjahr; Ändern überschreibt, das Audit-Log hält vorher/nachher fest.
- Vergangene Jahre sind gesperrt (409) und bleiben als Archiv sichtbar (E35).
- Die Liste zeigt nächstes und laufendes Jahr immer, auch ohne Eintrag.
"""
from datetime import date

import pytest
import pytest_asyncio
from fastapi import HTTPException
from sqlalchemy import select

from app.api.admin import budgets
from app.api.admin.budgets import AnsatzEintrag, ansatz_lesen, ansatz_setzen
from app.auth.jwt import JwtPayload
from app.budget import haushalt
from app.db.models import AuditLog, BudgetAnsatz

pytestmark = pytest.mark.asyncio

ADMIN = JwtPayload(sub="admin-1", roles=["admin"], grade=None, jti="j", iat=1, exp=9999999999)
HEUTE = date(2026, 12, 5)  # laufendes Haushaltsjahr 2027


class _Datum(date):
    @classmethod
    def today(cls):
        return HEUTE


@pytest_asyncio.fixture
async def db(db_session, monkeypatch):
    async def _flush():
        await db_session.flush()
    monkeypatch.setattr(db_session, "commit", _flush)
    monkeypatch.setattr(budgets, "date", _Datum)
    from app.budget.schulwochen import Unterrichtswoche
    monkeypatch.setattr(budgets, "unterrichtswochen", lambda: [
        Unterrichtswoche(index=1, montag=date(2026, 9, 14), tage=5),
        Unterrichtswoche(index=2, montag=date(2027, 1, 11), tage=5),
    ])
    return db_session


async def _setzen(db, jahr, s=1000.0, l=500.0, sy=150.0):
    return await ansatz_setzen(jahr=jahr, body=AnsatzEintrag(schueler_eur=s, lehrkraefte_eur=l,
                                                             system_eur=sy),
                               current_user=ADMIN, db=db)


async def test_eintragen_und_aendern_mit_audit(db):
    erst = await _setzen(db, 2027)
    assert erst.eingetragen and erst.bearbeitbar
    assert erst.summe_eur == 1650.0
    assert (erst.von, erst.bis) == (date(2026, 12, 1), date(2027, 11, 30))

    zweit = await _setzen(db, 2027, s=1200.0)
    assert zweit.schueler_eur == 1200.0
    assert (await db.execute(select(BudgetAnsatz))).scalars().all().__len__() == 1

    eintraege = (await db.execute(
        select(AuditLog).where(AuditLog.event_type == "budget_plan_changed")
        .order_by(AuditLog.id)
    )).scalars().all()
    assert len(eintraege) == 2
    assert eintraege[0].payload["vorher_eur"] is None
    assert eintraege[1].payload["vorher_eur"]["schueler"] == 1000.0
    assert eintraege[1].payload["nachher_eur"]["schueler"] == 1200.0
    assert eintraege[1].target_id == "2027"


async def test_naechstes_jahr_eintragbar(db):
    assert (await _setzen(db, 2028)).bearbeitbar


@pytest.mark.parametrize("jahr", [2026, 2029])
async def test_andere_jahre_409(db, jahr):
    with pytest.raises(HTTPException) as exc:
        await _setzen(db, jahr)
    assert exc.value.status_code == 409


async def test_liste_mit_archiv(db):
    db.add(BudgetAnsatz(haushaltsjahr=2026, schueler_eur=800, lehrkraefte_eur=400, system_eur=0))
    await db.flush()
    await _setzen(db, 2027)
    antwort = await ansatz_lesen(_=ADMIN, db=db)
    assert antwort.laufendes_jahr == 2027
    assert [(j.haushaltsjahr, j.eingetragen, j.bearbeitbar) for j in antwort.jahre] == [
        (2028, False, True), (2027, True, True), (2026, True, False),
    ]
    assert 0 <= antwort.system_anteil <= 1
    assert all(j.unterrichtswochen == 2 for j in antwort.jahre)


async def test_negativer_posten_wird_abgelehnt(db):
    with pytest.raises(ValueError):
        await haushalt.setzen(db, 2027, haushalt.Ansatz(-1, 0, 0), heute=HEUTE)


# ---------- Planung fürs nächste Haushaltsjahr (E40) ----------

from app.api.admin.budgets import PlanungEintrag, planung_speichern  # noqa: E402

PLAN = PlanungEintrag(betraege={"jahrgang-5": 0.05, "lehrkraefte": 1.2},
                      personen={"jahrgang-5": 90})


async def test_planung_speichern_und_lesen(db):
    await _setzen(db, 2028)
    j = await planung_speichern(jahr=2028, body=PLAN, _=ADMIN, db=db)
    assert j.planung == {"betraege": {"jahrgang-5": 0.05, "lehrkraefte": 1.2},
                         "personen": {"jahrgang-5": 90}}
    # Ein späteres Ändern des Ansatzes lässt die Planung stehen
    await _setzen(db, 2028, s=2000.0)
    antwort = await ansatz_lesen(_=ADMIN, db=db)
    assert next(x for x in antwort.jahre if x.haushaltsjahr == 2028).planung is not None


async def test_planung_ohne_ansatz_409(db):
    with pytest.raises(HTTPException) as exc:
        await planung_speichern(jahr=2028, body=PLAN, _=ADMIN, db=db)
    assert exc.value.status_code == 409


async def test_planung_nur_fuers_naechste_jahr(db):
    await _setzen(db, 2027)
    with pytest.raises(HTTPException) as exc:
        await planung_speichern(jahr=2027, body=PLAN, _=ADMIN, db=db)
    assert exc.value.status_code == 409


@pytest.mark.parametrize("koerper", [
    {"betraege": {"jahrgang-99": 0.1}},
    {"betraege": {"jahrgang-5": 0}},
    {"betraege": {"jahrgang-5": 0.1}, "personen": {"jahrgang-5": -1}},
])
def test_planung_unsinn(koerper):
    with pytest.raises(ValueError):
        PlanungEintrag(**koerper)
