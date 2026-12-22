"""Woher `check_production.py` das Schuljahr nimmt (Päckchen Q).

Seit Stufe B steht es in der Datenbank. Bis Q las die Prüfung nur die Jahresdateien in `config/`:
Hatte die Schule sie gelöscht, entfiel die Prüfung still; lagen alte, prüfte sie das falsche Jahr.
"""
import importlib.util
from datetime import date
from pathlib import Path

import pytest

from app.planning.calendar import KeinSchuljahr, SchoolYearConfig

J27 = SchoolYearConfig(schuljahr="2027/28", beginn=date(2027, 9, 13), ende=date(2028, 7, 26),
                       halbjahreswechsel=date(2028, 1, 31))
J25 = SchoolYearConfig(schuljahr="2025/26", beginn=date(2025, 9, 15), ende=date(2026, 7, 29),
                       halbjahreswechsel=date(2026, 2, 2))


@pytest.fixture
def skript():
    pfad = Path(__file__).resolve().parents[2] / "scripts" / "check_production.py"
    spec = importlib.util.spec_from_file_location("check_production_q", pfad)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


def test_schuljahr_aus_der_datenbank(skript, monkeypatch):
    monkeypatch.setattr(skript, "_aus_der_datenbank", lambda: (J27, "08-15"))
    monkeypatch.setattr("app.planning.calendar.jahresdateien_laufend", lambda: J25)

    assert skript._schuljahr() == (J27, "08-15")


def test_kein_schuljahr_in_der_datenbank_kein_rueckfall_auf_alte_dateien(skript, monkeypatch, caplog):
    caplog.set_level("INFO")
    def leer():
        raise KeinSchuljahr("leer")

    monkeypatch.setattr(skript, "_aus_der_datenbank", leer)
    monkeypatch.setattr("app.planning.calendar.jahresdateien_laufend", lambda: J25)

    assert skript._schuljahr() == (None, "08-01")
    assert "kein Schuljahr" in caplog.text


def test_ohne_datenbank_die_jahresdateien_mit_hinweis(skript, monkeypatch, caplog):
    caplog.set_level("INFO")
    def weg():
        raise ConnectionRefusedError()

    monkeypatch.setattr(skript, "_aus_der_datenbank", weg)
    monkeypatch.setattr("app.planning.calendar.jahresdateien_laufend", lambda: J25)

    assert skript._schuljahr() == (J25, "08-01")
    assert "nicht erreichbar" in caplog.text and "veraltet" in caplog.text


def test_ohne_datenbank_und_ohne_dateien_entfaellt_die_pruefung(skript, monkeypatch, caplog):
    caplog.set_level("INFO")
    def weg():
        raise OSError()

    monkeypatch.setattr(skript, "_aus_der_datenbank", weg)
    monkeypatch.setattr("app.planning.calendar.jahresdateien_laufend", lambda: None)

    assert skript._schuljahr() == (None, "08-01")
    assert "entfällt" in caplog.text


def test_stichtag_der_ferienseite_zaehlt():
    """Mit Stichtag 08-15 ist der 10.08. noch Sommer des alten Jahres, mit 08-01 schon ein Fehler."""
    from types import SimpleNamespace

    from app.core.production_check import ERROR, INFO, pruefe_produktion

    alt = SchoolYearConfig(schuljahr="2026/27", beginn=date(2026, 9, 14), ende=date(2027, 7, 28),
                           halbjahreswechsel=date(2027, 2, 1))
    settings = SimpleNamespace(environment="development")

    def stufen(stichtag):
        return [b.level for b in pruefe_produktion(settings, None, alt, heute=date(2027, 8, 10),
                                                   umgebung={}, stichtag=stichtag)
                if "Schuljahres" in b.message]

    assert stufen("08-15") == [INFO]
    assert stufen("08-01") == [ERROR]
