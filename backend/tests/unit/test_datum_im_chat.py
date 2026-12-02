"""Datum und Ferien im Systemtext jedes Chats (0.79).

Lauf 3 Lernen, S4: Ohne die Zeile sagt das Modell „Das heutige Datum kenne ich nicht“ und kann
die Tage bis zur Klassenarbeit nicht zählen. Die Plattform kennt beides — `school_year.yaml`.
"""

import os
from datetime import date

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://test:test@localhost/test")
os.environ.setdefault("SCHOOL_SECRET", "test-secret")
os.environ.setdefault("JWT_SECRET", "test-jwt")

from app.pedagogy.compose import compose_system_content, datum_hinweis
from app.pedagogy.config import load_pedagogy
from app.planning.calendar import SchoolYearConfig

KALENDER = SchoolYearConfig(
    schuljahr="2026/27",
    beginn=date(2026, 9, 14),
    ende=date(2027, 7, 28),
    halbjahreswechsel=date(2027, 2, 1),
    ferien=[
        # absichtlich nicht sortiert
        {"name": "Osterferien", "von": date(2027, 3, 24), "bis": date(2027, 4, 4)},
        {"name": "Weihnachtsferien", "von": date(2026, 12, 23), "bis": date(2027, 1, 10)},
    ],
)


def test_normaler_tag_nennt_wochentag_und_naechste_ferien():
    assert datum_hinweis(date(2026, 12, 2), KALENDER) == (
        "Heute ist Mittwoch, 2. Dezember 2026. "
        "Nächste Ferien: Weihnachtsferien vom 23.12.2026 bis 10.01.2027."
    )


def test_in_den_ferien_steht_bis_wann():
    assert datum_hinweis(date(2026, 12, 28), KALENDER) == (
        "Heute ist Montag, 28. Dezember 2026. Gerade sind Weihnachtsferien (bis 10.01.2027)."
    )


def test_letzter_ferientag_zaehlt_noch_zu_den_ferien():
    assert "Gerade sind Weihnachtsferien" in datum_hinweis(date(2027, 1, 10), KALENDER)
    assert "Nächste Ferien: Osterferien" in datum_hinweis(date(2027, 1, 11), KALENDER)


def test_ohne_weitere_ferien_der_letzte_schultag():
    """Die Sommerferien stehen erst im nächsten Kalender (F2 a)."""
    assert datum_hinweis(date(2027, 6, 1), KALENDER) == (
        "Heute ist Dienstag, 1. Juni 2027. Letzter Schultag: 28.07.2027."
    )


def test_nach_dem_schuljahr_nur_das_datum():
    assert datum_hinweis(date(2027, 8, 10), KALENDER) == "Heute ist Dienstag, 10. August 2027."


def test_ohne_kalender_nur_das_datum():
    """F3 a: Das Datum kennt die Plattform immer."""
    assert datum_hinweis(date(2027, 3, 1), None) == "Heute ist Montag, 1. März 2027."


def test_zeile_steht_fuer_alle_rollen_hinter_dem_fach():
    """F1 b: auch bei Lehrkräften — eine Angabe wie das Fach, keine Einschränkung."""
    zeile = datum_hinweis(date(2026, 12, 2), KALENDER)
    for schueler in (True, False):
        inhalt = compose_system_content(
            load_pedagogy(), student_treatment=schueler, context_str=None,
            assistant_system_prompt="PROMPT", fach="Chemie", datum=zeile,
        )
        assert zeile in inhalt
        assert inhalt.index("zum Fach Chemie") < inhalt.index(zeile) < inhalt.index("PROMPT")


def test_ohne_datum_keine_leere_zeile():
    ohne = compose_system_content(
        load_pedagogy(), student_treatment=True, context_str=None, assistant_system_prompt="P",
    )
    assert "Heute ist" not in ohne


def test_chat_baut_die_zeile_auch_ohne_lesbaren_kalender(monkeypatch):
    import app.chat.router as chat
    import app.planning.calendar as cal

    def kaputt():
        raise FileNotFoundError("school_year.yaml")

    monkeypatch.setattr(cal, "load_school_year", kaputt)
    assert chat._datum_zeile().startswith("Heute ist ")
