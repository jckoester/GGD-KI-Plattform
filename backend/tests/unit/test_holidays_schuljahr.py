"""Ferienseite und Schuljahr in der Datenbank (BY, Stufe B, Schritt 5): Stichtag, Anlegen, Speichern.

Die Quelle (WebUntis) ist hier nicht im Spiel; die Datenbank auch nicht — `speichern` ist gemockt.
"""

from datetime import date
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.auth.dependencies import get_current_user
from app.auth.jwt import JwtPayload
from app.core import betreiber_konfiguration as bk
from app.db.session import get_db
from app.api.admin.holidays import router as holidays_router
from app.planning import calendar as kal


def _admin() -> JwtPayload:
    return JwtPayload(sub="p-1", roles=["admin"], grade=None, jti="j-1", iat=1, exp=9999999999)


def _app() -> TestClient:
    app = FastAPI()
    app.include_router(holidays_router)

    async def fake_user():
        return _admin()

    async def fake_db():
        yield AsyncMock()

    app.dependency_overrides[get_current_user] = fake_user
    app.dependency_overrides[get_db] = fake_db
    return TestClient(app)


@pytest.fixture
def zwei_jahre():
    bk.zuruecksetzen()
    bk._werte["schuljahr:2026/27"] = kal.SchoolYearConfig(
        schuljahr="2026/27", beginn=date(2026, 9, 14), ende=date(2027, 7, 28),
        halbjahreswechsel=date(2027, 2, 1))
    bk._werte["schuljahr:2027/28"] = kal.SchoolYearConfig(
        schuljahr="2027/28", beginn=date(2027, 9, 13), ende=date(2028, 7, 26),
        halbjahreswechsel=date(2028, 1, 31))
    yield
    bk.zuruecksetzen()


def test_stichtag_nach_schulbeginn_wird_abgelehnt(zwei_jahre):
    # 2026/27 beginnt am 14.09.2026; ein Stichtag am 20.09. läge danach.
    with patch("app.api.admin.holidays.speichern", new=AsyncMock()) as speichern:
        antwort = _app().put("/holidays/stichtag", json={"stichtag": "09-20"})
    assert antwort.status_code == 422
    assert "2026/27" in antwort.json()["detail"]
    speichern.assert_not_awaited()


def test_gueltiger_stichtag_wird_gespeichert(zwei_jahre):
    with patch("app.api.admin.holidays.speichern", new=AsyncMock()) as speichern:
        antwort = _app().put("/holidays/stichtag", json={"stichtag": "08-15"})
    assert antwort.status_code == 200
    speichern.assert_awaited_once()
    assert speichern.await_args.args[2].stichtag == "08-15"


@pytest.mark.parametrize("stichtag", ["02-30", "8-1", "tag"])
def test_unmoegliche_stichtage_422(zwei_jahre, stichtag):
    antwort = _app().put("/holidays/stichtag", json={"stichtag": stichtag})
    assert antwort.status_code == 422


def test_kommendes_schuljahr_nicht_doppelt_anlegen(zwei_jahre):
    with patch("app.api.admin.holidays.is_configured", return_value=True):
        antwort = _app().post("/holidays/next-year", json={"halbjahreswechsel": "2028-01-31"})
    assert antwort.status_code == 409
    assert "2027/28" in antwort.json()["detail"]


def test_ohne_quelle_kein_anlegen(zwei_jahre):
    with patch("app.api.admin.holidays.is_configured", return_value=False):
        antwort = _app().post("/holidays/next-year", json={"halbjahreswechsel": "2028-01-31"})
    assert antwort.status_code == 409
