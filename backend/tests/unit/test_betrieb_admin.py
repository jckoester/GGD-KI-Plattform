"""`GET /admin/betrieb` (0.76): nur für Admins, liefert Läufe und Speicherplatz."""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.admin.betrieb import router
from app.auth.dependencies import get_current_user
from app.auth.jwt import JwtPayload
from app.betrieb.laeufe import LAEUFE, schreibe_status
from app.config import settings


def _client(rollen: list[str]) -> TestClient:
    app = FastAPI()
    app.include_router(router)

    async def nutzer():
        return JwtPayload(sub="p", roles=rollen, grade=None, jti="j", iat=1, exp=9999999999)

    app.dependency_overrides[get_current_user] = nutzer
    return TestClient(app)


@pytest.fixture
def status(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "cron_status_dir", str(tmp_path))
    return tmp_path


def test_nur_fuer_admins(status):
    assert _client(["teacher"]).get("/betrieb").status_code == 403


def test_liefert_laeufe_und_speicher(status):
    jetzt = datetime.now(timezone.utc)
    schreibe_status(status, "cleanup_oauth", beginn=jetzt - timedelta(hours=1), ende=jetzt,
                    exit_code=0, ausgabe=["ok"])
    schreibe_status(status, "cleanup_feedback", beginn=jetzt - timedelta(hours=1), ende=jetzt,
                    exit_code=1, ausgabe=["Boom"])
    daten = _client(["teacher", "admin"]).get("/betrieb").json()

    nach = {l["name"]: l for l in daten["laeufe"]}
    assert list(nach) == [l.name for l in LAEUFE]
    assert nach["cleanup_oauth"]["zustand"] == "ok"
    assert nach["cleanup_feedback"] | {"beginn": None, "ende": None} == {
        "name": "cleanup_feedback", "was": nach["cleanup_feedback"]["was"], "takt": "taeglich",
        "zustand": "fehler", "beginn": None, "ende": None, "exit_code": 1, "ausgabe": ["Boom"]}
    assert daten["in_ordnung"] is False and daten["verzeichnis_fehlt"] is False
    assert daten["probleme"] >= 1
    s = daten["speicher"]
    assert s["gesamt"] > 0 and s["warn_prozent"] == settings.disk_warn_percent


def test_verlorene_buchungen(status):
    """Seit 10.12.2026 (Plan Chat-DB-Verbindungen, F4): ohne Verlust nichts, mit Verlust ein Problem."""
    from app.betrieb import buchungen

    assert _client(["admin"]).get("/betrieb").json()["buchungen"] is None
    vorher = _client(["admin"]).get("/betrieb").json()["probleme"]
    buchungen.vermerke(0.0005, verzeichnis=status)
    daten = _client(["admin"]).get("/betrieb").json()
    assert daten["buchungen"]["anzahl"] == 1 and daten["buchungen"]["betrag_usd"] == pytest.approx(0.0005)
    assert daten["probleme"] == vorher + 1
