"""Haushaltsjahr und Haushaltsansatz — reine Rechnung (Päckchen AI, Teil B, Schritt 1).

Zusagen:
- Dezember zählt zum folgenden Haushaltsjahr (E26).
- Eintragen lassen sich nur das laufende und das nächste Jahr (E35).
- Der Vorschlag für den Systemposten kommt aus `system_anteil` (E22), Vorgabe 15 %.
"""
from datetime import date

import pytest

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


# ---------- Haushaltsjahr-Sicht (Schritt 2) ----------


def test_schablone_legt_wochen_ins_haushaltsjahr():
    # Schuljahr 2026/27: September und Dezember 2026, Februar 2027
    montage = [date(2026, 9, 14), date(2026, 12, 7), date(2027, 2, 1)]
    sch = haushalt.schablone(montage, 2027)
    assert sch.montage == (date(2026, 12, 7), date(2027, 2, 1), date(2027, 9, 14))
    assert sch.geschaetzt == 1  # der September ist verschoben
    assert sch.gesamt == 3
    assert sch.vergangen(date(2026, 12, 9)) == 1
    assert sch.vergangen(date(2026, 12, 6)) == 0


def test_schablone_fuer_ein_kuenftiges_jahr_ist_ganz_geschaetzt():
    sch = haushalt.schablone([date(2026, 12, 7), date(2027, 2, 1)], 2028)
    assert sch.montage == (date(2027, 12, 7), date(2028, 2, 1))
    assert sch.geschaetzt == 2
    assert sch.vergangen(date(2026, 12, 9)) == 0


def test_wochenbereich_nach_montagen():
    # 01.12.2026 ist ein Dienstag → erste Woche beginnt am 07.12.; 30.11.2027 ist ein Dienstag
    assert haushalt.wochenbereich(2027) == (date(2026, 12, 7), date(2027, 12, 6))
    # 01.12.2025 ist ein Montag
    assert haushalt.wochenbereich(2026)[0] == date(2025, 12, 1)


@pytest.mark.parametrize("gruppe, topf", [
    ("lehrkraefte", "lehrkraefte"), ("stufe_7", "schueler"), ("unbekannt", "schueler"),
])
def test_topf_der_gruppe(gruppe, topf):
    assert haushalt.topf_der_gruppe(gruppe) == topf


# ---------- Haushaltsbremse (Schritt 3) ----------


def _lagen(ansatz, verbrauch=None, system=0.0, wochensumme=None, rest=10, anteil=0.15):
    return haushalt.bremslagen_rechnen(
        ansatz=ansatz, verbrauch_eur=verbrauch or {}, system_eur=system,
        wochensumme_eur=wochensumme or {"schueler": 0.0, "lehrkraefte": 0.0},
        wochen_rest=rest, anteil=anteil,
    )


def test_ohne_ansatz_bremst_nichts():
    lagen = _lagen(None)
    assert all(not b.eingetragen and b.spielraum_eur is None for b in lagen.values())
    assert not lagen["schueler"].bremst(5.0)


def test_schueler_gegen_posten_plus_system_mit_zuschlag():
    a = haushalt.Ansatz(schueler_eur=1000, lehrkraefte_eur=500, system_eur=150)
    lagen = _lagen(a, verbrauch={"schueler": 400.0, "lehrkraefte": 100.0}, system=50.0,
                   wochensumme={"schueler": 20.0, "lehrkraefte": 30.0}, rest=20)
    s = lagen["schueler"]
    assert s.posten_eur == 1150
    assert s.verbraucht_eur == 450.0
    assert s.ausstehend_eur == 460.0  # 20 € × 20 Wochen × 1,15
    assert s.spielraum_eur == 240.0
    assert not s.bremst(0.1) and s.bremst(240.01)
    l = lagen["lehrkraefte"]
    assert (l.posten_eur, l.ausstehend_eur, l.spielraum_eur) == (500, 600.0, -200.0)
    assert l.bremst() and l.bremst(1.0)


def test_genau_null_spielraum_bremst():
    a = haushalt.Ansatz(100, 0, 0)
    assert _lagen(a, verbrauch={"schueler": 100.0}, anteil=0.0)["schueler"].bremst()


@pytest.mark.parametrize("wert, erwartet", [(None, 3), (5, 5), (-1, 0), ("x", 3)])
def test_reserve_wochen(tiers_aus, wert, erwartet):
    tiers_aus({} if wert is None else {"reserve_wochen": wert})
    assert tiers.reserve_wochen() == erwartet
