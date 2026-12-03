"""Persönliche Verbrauchsstatistik — gegen die echte Datenbank (Päckchen AI, Teil A, Schritt 6).

Zusagen:
- Nur die eigenen Chats; fremde zählen nicht.
- Verlauf: höchstens 13 Wochen, nicht vor Schuljahresbeginn, leere Wochen mit 0.
- Tabellen je Modell und Assistent über das Schuljahr; ohne Assistent heißt `None`.
- „Nicht mehr in deinen Chats“ = Proxy-Verbrauch − Chats, nur wenn der Proxy mehr kennt.
"""
from datetime import date, datetime, timezone

import pytest

from app.budget import statistik
from app.db.models import Assistant, Conversation, Message
from app.planning.calendar import load_school_year

pytestmark = pytest.mark.asyncio

ICH = "st-ich"
HEUTE = date(2026, 12, 2)  # Mittwoch


async def _nachricht(db, pseudonym, wann: datetime, kosten: float, modell="chat-standard",
                     assistent=None):
    conv = Conversation(pseudonym=pseudonym, model_used=modell,
                        assistant_id=assistent.id if assistent else None)
    db.add(conv)
    await db.flush()
    db.add(Message(conversation_id=conv.id, role="assistant", content="…", model=modell,
                   cost_usd=kosten, created_at=wann))
    await db.flush()


def _utc(tag: date, stunde=10) -> datetime:
    return datetime(tag.year, tag.month, tag.day, stunde, tzinfo=timezone.utc)


async def _eigene(db, spend=None):
    return await statistik.eigene(db, pseudonym=ICH, cfg=load_school_year(), heute=HEUTE,
                                  proxy_spend_usd=spend)


async def test_verlauf_tabellen_und_nur_eigene(db_session):
    a = Assistant(name="ST-Lernhilfe", system_prompt="P", model="chat-standard")
    db_session.add(a)
    await db_session.flush()
    await _nachricht(db_session, ICH, _utc(date(2026, 11, 30)), 0.10, assistent=a)
    await _nachricht(db_session, ICH, _utc(date(2026, 12, 1)), 0.05, modell="chat-komplex")
    await _nachricht(db_session, ICH, _utc(date(2026, 11, 17)), 0.02)
    await _nachricht(db_session, "st-andere", _utc(date(2026, 12, 1)), 9.0)

    s = await _eigene(db_session)
    w = {x["montag"]: x for x in s["wochen"]}
    # Schuljahresbeginn 14.09. → bis zum 02.12. erst 12 Wochen, nicht 13
    beginn = load_school_year().beginn
    erwartet = min(statistik.WOCHEN, (date(2026, 11, 30) - beginn).days // 7 + 1)
    assert len(s["wochen"]) == erwartet
    assert s["wochen"][-1]["montag"] == "2026-11-30"
    assert w["2026-11-30"]["verbrauch_usd"] == pytest.approx(0.15)
    assert w["2026-11-30"]["nachrichten"] == 2
    assert w["2026-11-16"]["verbrauch_usd"] == pytest.approx(0.02)
    assert w["2026-11-23"]["verbrauch_usd"] == 0

    modelle = {z["modell"]: z["verbrauch_usd"] for z in s["je_modell"]}
    assert modelle == {"chat-standard": pytest.approx(0.12), "chat-komplex": pytest.approx(0.05)}
    assistenten = {z["assistent"]: z["verbrauch_usd"] for z in s["je_assistent"]}
    assert assistenten == {"ST-Lernhilfe": pytest.approx(0.10), None: pytest.approx(0.07)}
    assert s["schuljahr"]["in_chats_usd"] == pytest.approx(0.17)


async def test_nicht_vor_schuljahresbeginn(db_session):
    cfg = load_school_year()
    s = await statistik.eigene(db_session, pseudonym=ICH, cfg=cfg,
                               heute=cfg.beginn, proxy_spend_usd=None)
    assert len(s["wochen"]) == 1


async def test_nicht_mehr_in_chats_nur_wenn_der_proxy_mehr_kennt(db_session):
    await _nachricht(db_session, ICH, _utc(date(2026, 12, 1)), 0.30)
    assert (await _eigene(db_session, spend=0.50))["schuljahr"]["nicht_mehr_in_chats_usd"] \
        == pytest.approx(0.20)
    assert (await _eigene(db_session, spend=0.10))["schuljahr"]["nicht_mehr_in_chats_usd"] is None
    assert (await _eigene(db_session))["schuljahr"]["verbrauch_usd"] is None
