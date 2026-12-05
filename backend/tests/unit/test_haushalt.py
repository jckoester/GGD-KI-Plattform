"""Haushaltsjahr und Haushaltsansatz — reine Rechnung (Päckchen AI, Teil B, Schritt 1).

Zusagen:
- Dezember zählt zum folgenden Haushaltsjahr (E26).
- Eintragen lassen sich nur das laufende und das nächste Jahr (E35).
- Der Vorschlag für den Systemposten kommt aus `system_anteil` (E22), Vorgabe 15 %.
- Die Grundlage des Vorschlags gewichtet die Wochenbeträge mit den Konten.
"""
from datetime import date

import pytest

from app.api.admin.budgets import GradeInfo, _grundlage
from app.budget import haushalt, tiers


@pytest.mark.parametrize("tag, jahr", [
    (date(2026, 11, 30), 2026),
    (date(2026, 12, 1), 2027),
    (date(2026, 12, 31), 2027),
    (date(2027, 1, 1), 2027),
    (date(2027, 11, 30), 2027),
])
def test_haushaltsjahr(tag, jahr):
    assert haushalt.haushaltsjahr(tag) == jahr


def test_zeitraum_dezember_bis_november():
    assert haushalt.zeitraum(2027) == (date(2026, 12, 1), date(2027, 11, 30))


@pytest.mark.parametrize("jahr, erwartet", [(2026, False), (2027, True), (2028, True), (2029, False)])
def test_bearbeitbar_laufendes_und_naechstes(jahr, erwartet):
    assert haushalt.bearbeitbar(jahr, date(2026, 12, 5)) is erwartet


def test_summe_gerundet():
    assert haushalt.Ansatz(100.10, 20.20, 15.03).summe_eur == 135.33


@pytest.fixture
def tiers_aus(monkeypatch):
    def _setzen(daten):
        monkeypatch.setattr(tiers, "_load_budget_tiers", lambda: daten)
    return _setzen


@pytest.mark.parametrize("wert, erwartet", [
    (None, 0.15), (0.2, 0.2), (0, 0.0), ("viel", 0.15), (1.5, 0.15), (-0.1, 0.15),
])
def test_system_anteil(tiers_aus, wert, erwartet):
    tiers_aus({} if wert is None else {"system_anteil": wert})
    assert tiers.system_anteil() == erwartet


def _zeile(grade, betrag, konten):
    return GradeInfo(key=f"k{grade}", label="x", grade=grade, max_budget_eur=betrag,
                     user_count=konten)


def test_grundlage_gewichtet_mit_konten(monkeypatch):
    monkeypatch.setattr("app.api.admin.budgets.anzahl_unterrichtswochen", lambda: 40)
    monkeypatch.setattr("app.api.admin.budgets.system_anteil", lambda: 0.15)
    g = _grundlage([_zeile(5, 0.04, 300), _zeile(12, 0.14, 100), _zeile(None, 1.0, 70)])
    assert g.schueler_wochenbetrag_eur == pytest.approx(0.065)
    assert g.schueler_konten == 400
    assert (g.lehrkraefte_wochenbetrag_eur, g.lehrkraefte_konten) == (1.0, 70)
    assert g.unterrichtswochen == 40
    assert g.system_anteil == 0.15


def test_grundlage_ohne_konten_einfacher_mittelwert(monkeypatch):
    monkeypatch.setattr("app.api.admin.budgets.anzahl_unterrichtswochen", lambda: 40)
    g = _grundlage([_zeile(5, 0.04, 0), _zeile(12, 0.14, 0), _zeile(None, 1.0, 0)])
    assert g.schueler_wochenbetrag_eur == pytest.approx(0.09)


def test_grundlage_ohne_kalender(monkeypatch):
    def _kaputt():
        raise FileNotFoundError("school_year.yaml")
    monkeypatch.setattr("app.api.admin.budgets.anzahl_unterrichtswochen", _kaputt)
    assert _grundlage([_zeile(None, 1.0, 1)]).unterrichtswochen is None
