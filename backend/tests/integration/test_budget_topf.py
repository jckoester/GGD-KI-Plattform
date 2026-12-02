"""Schultopf — gegen die echte Datenbank (Päckchen AI, Teil A, Schritt 3).

Zusagen:
- Verfall steht als eine Zeile je Woche und Topf da und wird aufaddiert.
- Der Stand zählt nur das eigene Schuljahr und den eigenen Topf.
- Reserve hinein, Nachschlag heraus — mit Vorzeichenprüfung.
- Die Wochenstatistik addiert Verfall je Gruppe.
"""
from datetime import date

import pytest
from sqlalchemy import func, select

from app.budget import topf, wochenstatistik
from app.db.models import BudgetTopf, BudgetWoche

pytestmark = pytest.mark.asyncio

JAHR = "2026/27"
MONTAG = date(2026, 11, 16)


async def test_verfall_addiert_auf_eine_zeile_je_woche(db_session):
    for betrag in (0.10, 0.25, 0.05):
        await topf.verfall_buchen(db_session, schuljahr=JAHR, topf="schueler",
                                  montag=MONTAG, betrag_usd=betrag)
    await topf.verfall_buchen(db_session, schuljahr=JAHR, topf="schueler",
                              montag=date(2026, 11, 23), betrag_usd=1.0)
    await topf.verfall_buchen(db_session, schuljahr=JAHR, topf="schueler",
                              montag=MONTAG, betrag_usd=0.0)  # nichts
    zeilen = (await db_session.execute(
        select(BudgetTopf).where(BudgetTopf.art == "verfall", BudgetTopf.montag == MONTAG)
    )).scalars().all()
    assert len(zeilen) == 1
    assert float(zeilen[0].betrag_usd) == pytest.approx(0.40)
    assert await topf.stand(db_session, JAHR, "schueler") == pytest.approx(1.40)


async def test_stand_je_topf_und_schuljahr(db_session):
    topf.buchen(db_session, schuljahr=JAHR, topf="schueler", art="reserve", betrag_usd=10.0, grund="t")
    topf.buchen(db_session, schuljahr=JAHR, topf="lehrkraefte", art="reserve", betrag_usd=50.0, grund="t")
    topf.buchen(db_session, schuljahr="2025/26", topf="schueler", art="reserve", betrag_usd=99.0, grund="t")
    topf.buchen(db_session, schuljahr=JAHR, topf="schueler", art="nachschlag", betrag_usd=-0.04)
    await db_session.flush()
    assert await topf.stand(db_session, JAHR, "schueler") == pytest.approx(9.96)
    assert await topf.stand(db_session, JAHR, "lehrkraefte") == pytest.approx(50.0)


async def test_vorzeichen_werden_geprueft(db_session):
    with pytest.raises(ValueError):
        topf.buchen(db_session, schuljahr=JAHR, topf="schueler", art="nachschlag", betrag_usd=0.04)
    with pytest.raises(ValueError):
        topf.buchen(db_session, schuljahr=JAHR, topf="schueler", art="reserve", betrag_usd=-1.0)
    with pytest.raises(ValueError):
        topf.buchen(db_session, schuljahr=JAHR, topf="eltern", art="reserve", betrag_usd=1.0)
    with pytest.raises(ValueError):
        topf.buchen(db_session, schuljahr=JAHR, topf="schueler", art="verfall", betrag_usd=1.0)


async def test_wochenstatistik_addiert_verfall_je_gruppe(db_session):
    await wochenstatistik.verfall_addieren(db_session, MONTAG, "stufe_9", 0.06)
    await wochenstatistik.verfall_addieren(db_session, MONTAG, "stufe_9", 0.06)
    await wochenstatistik.verfall_addieren(db_session, MONTAG, "lehrkraefte", 1.0)
    rows = {r.gruppe: float(r.verfall_usd) for r in (await db_session.execute(
        select(BudgetWoche).where(BudgetWoche.montag == MONTAG))).scalars()}
    assert rows["stufe_9"] == pytest.approx(0.12)
    assert rows["lehrkraefte"] == pytest.approx(1.0)


def test_topf_von():
    assert topf.topf_von("teacher") == "lehrkraefte"
    assert topf.topf_von("student") == "schueler"
