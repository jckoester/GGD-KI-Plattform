"""Kalender je Schuljahr (BY, Stufe B, Schritt 5, F4 und F12).

Jedes Schuljahr ist eine Zeile in der Datenbank. Welches gilt, entscheidet der Stichtag: das
Schuljahr mit dem neuesten Stichtag, der nicht nach heute liegt. Vorgabe 1.8., je Schule einstellbar.
"""

from datetime import date

import pytest
from pydantic import ValidationError

from app.core import betreiber_konfiguration as bk
from app.planning import calendar as kal

ALT = kal.SchoolYearConfig(schuljahr="2025/26", beginn=date(2025, 9, 15), ende=date(2026, 7, 29),
                           halbjahreswechsel=date(2026, 2, 2))
LAUFEND = kal.SchoolYearConfig(schuljahr="2026/27", beginn=date(2026, 9, 14), ende=date(2027, 7, 28),
                               halbjahreswechsel=date(2027, 2, 1))
KOMMEND = kal.SchoolYearConfig(
    schuljahr="2027/28", beginn=date(2027, 9, 13), ende=date(2028, 7, 26),
    halbjahreswechsel=date(2028, 1, 31),
    ferien=[{"name": "Herbstferien", "von": date(2027, 11, 2), "bis": date(2027, 11, 5)}],
)


@pytest.fixture
def jahre():
    bk.zuruecksetzen()
    for cfg in (ALT, LAUFEND, KOMMEND):
        bk._werte[f"schuljahr:{cfg.schuljahr}"] = cfg
    yield
    bk.zuruecksetzen()


def test_schuljahr_format():
    assert kal.ist_schuljahr("2027/28") and kal.ist_schuljahr("2099/00")
    assert not kal.ist_schuljahr("2027/29") and not kal.ist_schuljahr("2027-28")
    assert not kal.ist_schuljahr(None) and not kal.ist_schuljahr("../x")
    assert kal.naechstes_schuljahr("2026/27") == "2027/28"
    assert kal.naechstes_schuljahr("2099/00") == "2100/01"


def test_am_31_07_gilt_noch_das_alte_jahr(jahre):
    assert kal.laufendes_schuljahr(heute=date(2027, 7, 31)).schuljahr == "2026/27"


def test_am_01_08_gilt_das_kommende_jahr(jahre):
    assert kal.laufendes_schuljahr(heute=date(2027, 8, 1)).schuljahr == "2027/28"


def test_am_stichtag_2026_wechselt_es_von_2025_auf_2026(jahre):
    assert kal.laufendes_schuljahr(heute=date(2026, 7, 31)).schuljahr == "2025/26"
    assert kal.laufendes_schuljahr(heute=date(2026, 8, 1)).schuljahr == "2026/27"


def test_load_school_year_ist_das_laufende(jahre, monkeypatch):
    monkeypatch.setattr(kal, "_heute", lambda: date(2026, 10, 1))
    assert kal.load_school_year().schuljahr == "2026/27"


def test_vergangenes_und_kommendes_bleiben_abrufbar(jahre):
    assert kal.kalender_fuer("2025/26") == ALT
    assert kal.kalender_fuer("2027/28").ferien[0].name == "Herbstferien"
    assert kal.kalender_fuer("2030/31") is None
    assert kal.kalender_fuer("../../etc") is None


def test_stichtag_ist_einstellbar(jahre):
    bk._werte["school_year"] = kal.Schuljahreinstellung(stichtag="09-01")
    assert kal.laufendes_schuljahr(heute=date(2026, 8, 15)).schuljahr == "2025/26"
    assert kal.laufendes_schuljahr(heute=date(2026, 9, 1)).schuljahr == "2026/27"


def test_nur_kommende_jahre_gelten_das_fruehste_mit_warnung(caplog):
    bk.zuruecksetzen()
    bk._werte["schuljahr:2027/28"] = KOMMEND
    kal._gewarnt.clear()
    assert kal.laufendes_schuljahr(heute=date(2026, 12, 15)).schuljahr == "2027/28"
    assert "Kein Schuljahr mit Stichtag" in caplog.text
    bk.zuruecksetzen()


def test_ohne_schuljahr_ist_es_nicht_eingerichtet():
    bk.zuruecksetzen()
    with pytest.raises(kal.KeinSchuljahr):
        kal.load_school_year()
    assert kal.kalender_fuer("2026/27") is None


@pytest.mark.parametrize("stichtag", ["02-30", "8-1", "08/01", "13-01", ""])
def test_unmoegliche_stichtage_werden_abgelehnt(stichtag):
    with pytest.raises(ValidationError):
        kal.Schuljahreinstellung(stichtag=stichtag)


def test_vorgabe_ist_der_erste_august():
    assert kal.Schuljahreinstellung().stichtag == "08-01"
