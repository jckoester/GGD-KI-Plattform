"""Jugendschutz-Filter im Betrieb (0.76): Regel, Zahl, Mail, Prüfung, Endpunkt."""
import asyncio
import json
from datetime import datetime, timedelta, timezone

import pytest

from app.betrieb import meldung
from app.betrieb.guardrail import GuardrailZustand, bewerte
from app.betrieb.zustand import Betriebszustand
from app.config import settings
from app.core.production_check import INFO, WARNING, pruefe_betrieb
from app.mail import Versandergebnis

JETZT = datetime(2026, 12, 2, 6, 30, tzinfo=timezone.utc)


def _bericht(tmp_path, *, vor_h=1.0, healthy=True, checked_at="auto"):
    pfad = tmp_path / "guardrail_health.json"
    zeit = (JETZT - timedelta(hours=vor_h)).isoformat() if checked_at == "auto" else checked_at
    pfad.write_text(json.dumps({"classifier_model": "m", "checked_at": zeit, "total": 200,
                                "counters": {"primary_ok": 180, "failed_open": 20},
                                "failure_rate": 0.1, "healthy": healthy}))
    return pfad


@pytest.mark.parametrize("kw, zustand", [
    (dict(), "ok"),
    (dict(healthy=False), "gestoert"),
    (dict(vor_h=25), "veraltet"),
    (dict(vor_h=25, healthy=False), "veraltet"),          # veraltet geht vor
    (dict(checked_at=None), "veraltet"),
])
def test_regel(tmp_path, kw, zustand):
    z = bewerte(_bericht(tmp_path, **kw), JETZT, 24)
    assert z.zustand == zustand
    assert z.problem is (zustand != "ok")


def test_kein_bericht_ist_kein_problem(tmp_path):
    for pfad in (tmp_path / "fehlt.json", tmp_path / "kaputt.json"):
        if pfad.name == "kaputt.json":
            pfad.write_text("{kaputt")
        z = bewerte(pfad, JETZT, 24)
        assert z.zustand == "kein_bericht" and not z.problem and z.hinweis


def _betrieb(guardrail):
    return Betriebszustand(laeufe=[], speicher=None, verzeichnis_fehlt=False, guardrail=guardrail)


def test_zaehlt_in_den_problemen():
    assert _betrieb(GuardrailZustand("gestoert")).anzahl_probleme == 1
    assert not _betrieb(GuardrailZustand("veraltet")).in_ordnung
    assert _betrieb(GuardrailZustand("kein_bericht")).in_ordnung
    assert _betrieb(None).in_ordnung


class Postfach:
    def __init__(self):
        self.mails = []

    async def __call__(self, betreff, text, an):
        self.mails.append((betreff, text, an))
        return Versandergebnis(True)


def test_tagesmail_nennt_den_filter_einmal_am_tag(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "ops_notify_to", ["it@schule.example"])
    postfach = Postfach()
    z = _betrieb(GuardrailZustand("gestoert", failure_rate=0.125))
    assert asyncio.run(meldung.pruefe_und_melde(tmp_path, z, jetzt=JETZT, sender=postfach))
    betreff, text, _ = postfach.mails[0]
    assert betreff == "KI-Client: Betrieb — Jugendschutz-Filter gestört"
    assert "12,5 % der geprüften Antworten ohne Urteil" in text
    assert not asyncio.run(meldung.pruefe_und_melde(tmp_path, z, jetzt=JETZT + timedelta(hours=3),
                                                    sender=postfach))
    # Ein anderer Zustand ist ein anderer Befund.
    assert asyncio.run(meldung.pruefe_und_melde(tmp_path, _betrieb(GuardrailZustand("veraltet")),
                                                jetzt=JETZT + timedelta(hours=3), sender=postfach))
    assert postfach.mails[1][0] == "KI-Client: Betrieb — Jugendschutz-Filter ohne Bericht"


def test_check_production():
    assert [b.level for b in pruefe_betrieb(_betrieb(GuardrailZustand("veraltet", hinweis="alt")))] == [WARNING]
    assert [b.level for b in pruefe_betrieb(_betrieb(GuardrailZustand("gestoert")))] == [WARNING]
    assert [b.level for b in pruefe_betrieb(_betrieb(GuardrailZustand("kein_bericht", hinweis="x")))] == [INFO]
    assert pruefe_betrieb(_betrieb(GuardrailZustand("ok"))) == []


def test_endpunkt_liefert_den_filter(tmp_path, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.api.admin.betrieb import router
    from app.auth.dependencies import get_current_user
    from app.auth.jwt import JwtPayload

    jetzt = datetime.now(timezone.utc)
    pfad = tmp_path / "g.json"
    pfad.write_text(json.dumps({"checked_at": (jetzt - timedelta(hours=30)).isoformat(), "healthy": True}))
    monkeypatch.setattr(settings, "guardrail_health_file", str(pfad))
    monkeypatch.setattr(settings, "cron_status_dir", str(tmp_path / "status"))
    app = FastAPI()
    app.include_router(router)

    async def admin():
        return JwtPayload(sub="p", roles=["admin"], grade=None, jti="j", iat=1, exp=9999999999)

    async def keine_db():
        yield None

    from app.db.session import get_db

    app.dependency_overrides[get_current_user] = admin
    app.dependency_overrides[get_db] = keine_db
    daten = TestClient(app).get("/betrieb").json()
    assert daten["guardrail"]["zustand"] == "veraltet"
    assert daten["probleme"] >= 1 and daten["in_ordnung"] is False
