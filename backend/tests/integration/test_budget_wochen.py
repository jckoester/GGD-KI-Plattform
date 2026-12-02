"""Wochenstatistik des Budgets — gegen die echte Datenbank (Päckchen AI, Teil A, Schritt 1).

Zusagen:
- Der Verbrauch landet je Woche (Montag, Ortszeit) und Gruppe (Stufe, Lehrkräfte, unbekannt).
- Ein erneuter Abschluss verkleinert nie — gelöschte Chats nehmen der Statistik nichts weg,
  Nachträge kommen dazu.
- `/budget` (`_wochenverbrauch`) behält den Verbrauch einer Woche, deren Chats gelöscht sind.
- Systemkosten werden je Tag **und Zweck** gezählt.
"""
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

import pytest
from sqlalchemy import delete, select, text

from app.api.admin.budgets import _wochenverbrauch
from app.budget import wochenstatistik
from app.db.models import BudgetWoche, Conversation, Message, PseudonymAudit, SystemSpend
from app.litellm import systemkonto

pytestmark = pytest.mark.asyncio

MONTAG = datetime(2026, 11, 16).date()  # ein Montag


async def _person(db, pseudonym: str, role: str, grade):
    db.add(PseudonymAudit(pseudonym=pseudonym, role=role, grade=grade))
    await db.flush()


async def _nachricht(db, pseudonym: str, wann: datetime, kosten: float) -> Message:
    conv = Conversation(pseudonym=pseudonym, model_used="chat-standard")
    db.add(conv)
    await db.flush()
    m = Message(conversation_id=conv.id, role="assistant", content="…",
                cost_usd=kosten, created_at=wann)
    db.add(m)
    await db.flush()
    return m


async def _zeilen(db) -> dict[str, tuple[float, int]]:
    rows = (await db.execute(
        select(BudgetWoche).where(BudgetWoche.montag == MONTAG)
    )).scalars().all()
    return {r.gruppe: (float(r.verbrauch_usd), r.nachrichten) for r in rows}


def _mittwoch(stunde: int = 10) -> datetime:
    d = MONTAG + timedelta(days=2)
    return datetime(d.year, d.month, d.day, stunde, tzinfo=timezone.utc)


async def test_verbrauch_je_gruppe(db_session):
    await _person(db_session, "wo-s9", "student", 9)
    await _person(db_session, "wo-l", "teacher", None)
    await _nachricht(db_session, "wo-s9", _mittwoch(), 0.10)
    await _nachricht(db_session, "wo-s9", _mittwoch(11), 0.05)
    await _nachricht(db_session, "wo-l", _mittwoch(), 0.40)
    await _nachricht(db_session, "wo-weg", _mittwoch(), 0.02)  # Konto schon gelöscht

    await wochenstatistik.abschliessen(db_session, MONTAG, MONTAG + timedelta(days=6))
    z = await _zeilen(db_session)
    assert z["stufe_9"] == (pytest.approx(0.15), 2)
    assert z["lehrkraefte"] == (pytest.approx(0.40), 1)
    assert z["unbekannt"] == (pytest.approx(0.02), 1)


async def test_montag_frueh_zaehlt_zur_neuen_woche_auch_in_utc_sitzung(db_session):
    await db_session.execute(text("SET LOCAL TIME ZONE 'UTC'"))
    await _person(db_session, "wo-s5", "student", 5)
    # Montag 00:30 Ortszeit (Winterzeit) = Sonntag 23:30 UTC
    sonntag_utc = datetime(MONTAG.year, MONTAG.month, MONTAG.day, tzinfo=timezone.utc) - timedelta(minutes=30)
    await _nachricht(db_session, "wo-s5", sonntag_utc, 0.07)
    await wochenstatistik.abschliessen(db_session, MONTAG, MONTAG)
    assert (await _zeilen(db_session))["stufe_5"][0] == pytest.approx(0.07)


async def test_erneuter_abschluss_verkleinert_nie_und_nimmt_nachtraege_auf(db_session):
    await _person(db_session, "wo-s7", "student", 7)
    m = await _nachricht(db_session, "wo-s7", _mittwoch(), 0.10)
    await _nachricht(db_session, "wo-s7", _mittwoch(12), 0.20)
    await wochenstatistik.abschliessen(db_session, MONTAG, MONTAG)

    # Ein Chat wird gelöscht …
    await db_session.execute(delete(Message).where(Message.id == m.id))
    await wochenstatistik.abschliessen(db_session, MONTAG, MONTAG)
    assert (await _zeilen(db_session))["stufe_7"] == (pytest.approx(0.30), 2)

    # … und ein Nachtrag kommt dazu.
    await _nachricht(db_session, "wo-s7", _mittwoch(13), 0.50)
    await wochenstatistik.abschliessen(db_session, MONTAG, MONTAG)
    assert (await _zeilen(db_session))["stufe_7"][0] == pytest.approx(0.70)


async def test_nur_die_angefragten_wochen(db_session):
    await _person(db_session, "wo-s8", "student", 8)
    await _nachricht(db_session, "wo-s8", _mittwoch() + timedelta(days=7), 1.0)
    await wochenstatistik.abschliessen(db_session, MONTAG, MONTAG)
    assert "stufe_8" not in await _zeilen(db_session)


async def test_budget_seite_behaelt_geloeschte_wochen(db_session):
    await _person(db_session, "wo-s6", "student", 6)
    m = await _nachricht(db_session, "wo-s6", _mittwoch(), 0.33)
    await wochenstatistik.abschliessen(db_session, MONTAG, MONTAG)
    await db_session.execute(delete(Message).where(Message.id == m.id))

    je_woche = await _wochenverbrauch(db_session, MONTAG - timedelta(days=7), 1.0)
    assert je_woche[MONTAG] == pytest.approx(0.33)


async def test_systemkosten_je_zweck(db_session, async_engine):
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    fabrik = async_sessionmaker(async_engine, class_=AsyncSession, expire_on_commit=False)
    antwort = MagicMock()
    antwort.headers = {systemkonto.KOSTENKOPF: "0.001"}
    try:
        await systemkonto.verbuche(antwort, zweck="aufgabe", sitzungen=fabrik)
        await systemkonto.verbuche(antwort, zweck="aufgabe", sitzungen=fabrik)
        await systemkonto.verbuche(antwort, zweck="einbettung", sitzungen=fabrik)
        await systemkonto.verbuche(antwort, zweck="tippfehler", sitzungen=fabrik)
        async with fabrik() as db:
            rows = (await db.execute(select(SystemSpend))).scalars().all()
            je = {r.zweck: (r.anfragen, r.kosten_usd) for r in rows}
        assert je["aufgabe"][0] == 2
        assert je["einbettung"][0] == 1
        assert je["unbekannt"][0] == 1
        # Die Summe zählt alle Zwecke
        async with fabrik() as db:
            betrag, anfragen = await systemkonto.summe(db, datetime.now(systemkonto.BERLIN).date())
        assert anfragen == 4
    finally:
        async with fabrik() as db:
            await db.execute(delete(SystemSpend))
            await db.commit()
