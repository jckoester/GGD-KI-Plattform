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


# ── Schuljahr direkt bearbeiten (Nachtrag 5a) ────────────────────────────────

def _jahr(**aenderungen) -> dict:
    basis = {
        "schuljahr": "2027/28", "beginn": "2027-09-13", "ende": "2028-07-26",
        "halbjahreswechsel": "2028-01-31", "ferien": [], "feiertage": [],
        "unterrichtsfreie_tage": [],
    }
    return {**basis, **aenderungen}


def test_direkt_speichern_braucht_keine_quelle(zwei_jahre):
    """Ohne Stundenplanquelle (is_configured False) geht das Speichern trotzdem."""
    with patch("app.api.admin.holidays.is_configured", return_value=False), \
            patch("app.api.admin.holidays.speichern", new=AsyncMock()) as speichern:
        antwort = _app().put("/holidays/schuljahre/2027/28", json=_jahr())
    assert antwort.status_code == 200
    speichern.assert_awaited_once()
    assert speichern.await_args.args[2].schuljahr == "2027/28"


def test_name_im_pfad_und_im_inhalt_muessen_passen(zwei_jahre):
    with patch("app.api.admin.holidays.speichern", new=AsyncMock()) as speichern:
        antwort = _app().put("/holidays/schuljahre/2028/29", json=_jahr())
    assert antwort.status_code == 422
    speichern.assert_not_awaited()


def test_kein_schuljahresname_422(zwei_jahre):
    antwort = _app().put("/holidays/schuljahre/2027-28", json=_jahr(schuljahr="2027-28"))
    assert antwort.status_code == 422


def test_reihenfolge_wird_geprueft(zwei_jahre):
    with patch("app.api.admin.holidays.speichern", new=AsyncMock()) as speichern:
        antwort = _app().put("/holidays/schuljahre/2027/28",
                             json=_jahr(halbjahreswechsel="2028-08-01"))
    assert antwort.status_code == 422
    speichern.assert_not_awaited()


def test_ferien_ausserhalb_des_schuljahres_werden_abgelehnt(zwei_jahre):
    ferien = [{"name": "Zu früh", "von": "2027-08-01", "bis": "2027-08-10"}]
    with patch("app.api.admin.holidays.speichern", new=AsyncMock()) as speichern:
        antwort = _app().put("/holidays/schuljahre/2027/28", json=_jahr(ferien=ferien))
    assert antwort.status_code == 422
    speichern.assert_not_awaited()


def test_liste_zeigt_alle_jahre_und_die_pflicht(zwei_jahre):
    antwort = _app().get("/holidays/schuljahre")
    assert antwort.status_code == 200
    daten = antwort.json()
    assert [j["schuljahr"] for j in daten["schuljahre"]] == ["2026/27", "2027/28"]
    assert daten["laufend"] == "2026/27"
    assert daten["pflicht"] == ["2026/27", "2027/28"]
    assert daten["fehlt"] == []


def test_fehlendes_kommendes_jahr_wird_als_pflicht_gemeldet():
    from app.core import betreiber_konfiguration as bk_

    bk_.zuruecksetzen()
    try:
        bk_._werte["schuljahr:2026/27"] = kal.SchoolYearConfig(
            schuljahr="2026/27", beginn=date(2026, 9, 14), ende=date(2027, 7, 28),
            halbjahreswechsel=date(2027, 2, 1))
        daten = _app().get("/holidays/schuljahre").json()
        assert daten["fehlt"] == ["2027/28"]
    finally:
        bk_.zuruecksetzen()


def test_vergangene_jahre_werden_nicht_gezeigt(zwei_jahre):
    bk._werte["schuljahr:2025/26"] = kal.SchoolYearConfig(
        schuljahr="2025/26", beginn=date(2025, 9, 15), ende=date(2026, 7, 29),
        halbjahreswechsel=date(2026, 2, 2))
    daten = _app().get("/holidays/schuljahre").json()
    assert [j["schuljahr"] for j in daten["schuljahre"]] == ["2026/27", "2027/28"]


def test_vergangenes_jahr_ist_nicht_bearbeitbar(zwei_jahre):
    bk._werte["schuljahr:2025/26"] = kal.SchoolYearConfig(
        schuljahr="2025/26", beginn=date(2025, 9, 15), ende=date(2026, 7, 29),
        halbjahreswechsel=date(2026, 2, 2))
    with patch("app.api.admin.holidays.speichern", new=AsyncMock()) as speichern:
        antwort = _app().put("/holidays/schuljahre/2025/26",
                             json=_jahr(schuljahr="2025/26", beginn="2025-09-15",
                                        ende="2026-07-29", halbjahreswechsel="2026-02-02"))
    assert antwort.status_code == 409
    speichern.assert_not_awaited()


def test_export_eines_schuljahrs_ist_wieder_lesbar(zwei_jahre):
    import yaml

    antwort = _app().get("/holidays/schuljahre/export", params={"schuljahr": "2027/28"})
    assert antwort.status_code == 200
    assert "attachment" in antwort.headers["content-disposition"]
    daten = yaml.safe_load(antwort.text)
    assert kal.SchoolYearConfig.model_validate(daten).schuljahr == "2027/28"


def test_export_unbekannten_jahres_404(zwei_jahre):
    assert _app().get("/holidays/schuljahre/export", params={"schuljahr": "2030/31"}).status_code == 404
    assert _app().get("/holidays/schuljahre/export", params={"schuljahr": "x"}).status_code == 404
