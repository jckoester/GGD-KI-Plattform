"""Haushaltsjahr-Sicht — gegen die echte Datenbank (Päckchen AI, Teil B, Schritt 2).

Zusagen:
- Verbrauch je Topf zählt nur Wochen, deren Montag im Haushaltsjahr liegt; je Woche und
  Gruppe gilt der größere Wert aus Statistik und Nachrichten.
- Systemkosten zählen tageweise, je Zweck.
- Hochrechnung, Zusage und Höchstfall; Warnung, wenn die Hochrechnung den Ansatz übersteigt.
"""
from datetime import date, datetime, timedelta, timezone

import pytest
import pytest_asyncio

from app.api.admin import budgets
from app.api.admin.budgets import haushaltsjahr_sicht
from app.auth.jwt import JwtPayload
from app.budget import haushalt
from app.budget.schulwochen import Unterrichtswoche
from app.db.models import (
    BudgetAnsatz, BudgetWoche, Conversation, Message, PseudonymAudit, SystemSpend,
)

pytestmark = pytest.mark.asyncio

ADMIN = JwtPayload(sub="admin-1", roles=["admin"], grade=None, jti="j", iat=1, exp=9999999999)
HEUTE = date(2026, 12, 16)  # dritte Woche des Haushaltsjahres 2027


class _Datum(date):
    @classmethod
    def today(cls):
        return HEUTE


def _woche(i, montag):
    return Unterrichtswoche(index=i, montag=montag, tage=5)


# Zehn Unterrichtswochen: 7.12., 14.12. (vergangen), dann acht im neuen Jahr
MONTAGE = [date(2026, 12, 7), date(2026, 12, 14)] + [date(2027, 1, 11) + timedelta(weeks=i) for i in range(8)]


@pytest_asyncio.fixture
async def db(db_session, monkeypatch):
    monkeypatch.setattr(budgets, "date", _Datum)
    wochen = lambda: [_woche(i, m) for i, m in enumerate(MONTAGE, 1)]  # noqa: E731
    monkeypatch.setattr(budgets, "unterrichtswochen", wochen)
    monkeypatch.setattr("app.budget.schulwochen.unterrichtswochen", wochen)
    monkeypatch.setattr("app.budget.tiers.system_anteil", lambda: 0.1)

    async def _wochensumme(_db):
        return {"schueler": 5.0, "lehrkraefte": 10.0}
    monkeypatch.setattr(haushalt, "wochensumme_je_topf", _wochensumme)
    monkeypatch.setattr(budgets, "vorsprung_wochen", lambda: 5)
    monkeypatch.setattr(budgets, "system_anteil", lambda: 0.1)

    async def _kurs(_db):
        return 1.0
    monkeypatch.setattr(budgets, "get_current_rate", _kurs)

    async def _zeilen(_db):
        return [
            budgets.GradeInfo(key="s7", label="7", grade=7, max_budget_eur=0.05, user_count=100),
            budgets.GradeInfo(key="l", label="L", grade=None, max_budget_eur=1.0, user_count=10),
        ]
    monkeypatch.setattr(budgets, "_stufenzeilen", _zeilen)
    return db_session


async def _nachricht(db, pseudonym, wann, kosten):
    conv = Conversation(pseudonym=pseudonym, model_used="m")
    db.add(conv)
    await db.flush()
    db.add(Message(conversation_id=conv.id, role="assistant", content="x", cost_usd=kosten,
                   created_at=wann))
    await db.flush()


async def test_verbrauch_je_topf_grenzen_und_maximum(db):
    db.add(PseudonymAudit(pseudonym="s1", role="student", grade=7))
    db.add(PseudonymAudit(pseudonym="l1", role="teacher"))
    await db.flush()
    # Woche vom 30.11.2026 gehört noch zu 2026 — zählt nicht
    await _nachricht(db, "s1", datetime(2026, 12, 2, 10, tzinfo=timezone.utc), 5.0)
    # Woche vom 07.12.: Nachrichten 1,0, Statistik 3,0 → 3,0
    await _nachricht(db, "s1", datetime(2026, 12, 8, 10, tzinfo=timezone.utc), 1.0)
    db.add(BudgetWoche(montag=date(2026, 12, 7), gruppe="stufe_7", verbrauch_usd=3.0))
    # Woche vom 14.12.: nur Nachricht, Lehrkraft
    await _nachricht(db, "l1", datetime(2026, 12, 15, 10, tzinfo=timezone.utc), 2.0)
    await db.flush()
    assert await haushalt.verbrauch_je_topf(db, 2027) == {"schueler": 3.0, "lehrkraefte": 2.0}


async def test_sicht_mit_ansatz(db):
    db.add(BudgetWoche(montag=date(2026, 12, 7), gruppe="stufe_7", verbrauch_usd=6.0))
    db.add(BudgetWoche(montag=date(2026, 12, 14), gruppe="lehrkraefte", verbrauch_usd=4.0))
    db.add(SystemSpend(tag=date(2026, 12, 1), zweck="aufgabe", kosten_usd=0.5, anfragen=10))
    db.add(SystemSpend(tag=date(2026, 11, 30), zweck="aufgabe", kosten_usd=9.0, anfragen=1))
    db.add(SystemSpend(tag=date(2026, 12, 3), zweck="einbettung", kosten_usd=0.1, anfragen=50))
    db.add(BudgetAnsatz(haushaltsjahr=2027, schueler_eur=40, lehrkraefte_eur=100, system_eur=2))
    await db.flush()

    s = await haushaltsjahr_sicht(jahr=None, _=ADMIN, db=db)
    assert s.haushaltsjahr == 2027 and s.eingetragen
    assert (s.wochen_vergangen, s.wochen_gesamt, s.wochen_geschaetzt) == (2, 10, 0)
    assert not s.belastbar
    p = {x.posten: x for x in s.posten}

    # Schüler:innen: 6 € in 2 Wochen → 30 € erwartet; Zusage 0,05 × 100 × 10 = 50, Höchstfall 75
    assert p["schueler"].verbraucht_eur == 6.0
    assert p["schueler"].erwartet_eur == 30.0
    assert (p["schueler"].zusage_eur, p["schueler"].hoechstfall_eur) == (50.0, 75.0)
    assert not p["schueler"].ueber_ansatz and p["schueler"].hoechstfall_ueber_ansatz

    # System: 0,6 € → 3 € erwartet > Ansatz 2 €
    assert p["system"].verbraucht_eur == 0.6
    assert p["system"].erwartet_eur == 3.0
    assert p["system"].ueber_ansatz
    assert p["system"].zusage_eur == 5.0  # 10 % der Schülerzusage

    assert p["summe"].ansatz_eur == 142.0
    assert p["summe"].verbraucht_eur == pytest.approx(10.6)
    assert [z.zweck for z in s.system_zwecke] == ["aufgabe", "einbettung"]
    assert s.system_zwecke[0].anfragen == 10

    # Bremse: Schüler:innen 40 + 2 = 42 € Posten, 6,6 € verbraucht, 5 € × 8 Wochen × 1,1 = 44 € offen
    b = {x.topf: x for x in s.bremse}
    assert b["schueler"].posten_eur == 42.0
    assert b["schueler"].verbraucht_eur == pytest.approx(6.6)
    assert b["schueler"].ausstehend_eur == 44.0
    assert b["schueler"].gebremst
    # Lehrkräfte: 100 € − 4 € − 80 € = 16 € Spielraum
    assert b["lehrkraefte"].spielraum_eur == 16.0 and not b["lehrkraefte"].gebremst


async def test_sicht_ohne_ansatz_und_fuer_naechstes_jahr(db):
    s = await haushaltsjahr_sicht(jahr=2028, _=ADMIN, db=db)
    assert not s.eingetragen
    assert s.wochen_vergangen == 0 and s.wochen_geschaetzt == 10
    assert all(p.ansatz_eur is None and p.erwartet_eur is None for p in s.posten)
    assert s.bremse == []  # nur fürs laufende Jahr


async def test_jahr_zu_weit_voraus_422(db):
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as exc:
        await haushaltsjahr_sicht(jahr=2029, _=ADMIN, db=db)
    assert exc.value.status_code == 422
