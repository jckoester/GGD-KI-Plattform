"""Datum und schulfreie Zeiten im Systemtext jedes Chats (0.79).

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
        {"name": "Pfingstferien", "von": date(2027, 5, 17), "bis": date(2027, 5, 30)},
    ],
    feiertage=[
        {"name": "Tag der Deutschen Einheit", "datum": date(2026, 10, 3)},
        {"name": "Dreikönig", "datum": date(2027, 1, 6)},          # in den Ferien
        {"name": "Tag der Arbeit", "datum": date(2027, 5, 1)},
        {"name": "Bewegl. Ferientag", "datum": date(2027, 5, 7)},
    ],
    unterrichtsfreie_tage=[
        {"name": "Brückentag", "datum": date(2027, 5, 7)},         # derselbe Tag wie oben
        {"name": "Reisewoche", "datum": date(2027, 7, 19)},
        {"name": "Reisewoche", "datum": date(2027, 7, 20)},
        {"name": "Reisewoche", "datum": date(2027, 7, 21)},
        {"name": "letzter Schultag", "datum": date(2027, 7, 28)},  # steht eigens in der Zeile
    ],
)

SCHLUSS = "Andere schulfreie Tage als diese und die Wochenenden gibt es in diesem Schuljahr nicht."


def test_normaler_tag_nennt_das_ganze_schuljahr():
    assert datum_hinweis(date(2026, 12, 2), KALENDER) == (
        "Heute ist Mittwoch, 2. Dezember 2026. "
        "Schon vorbei: Tag der Deutschen Einheit 03.10.2026; Allerheiligen 01.11.2026. "
        "Noch schulfrei: Weihnachtsferien 23.12.2026–10.01.2027 (darin 1. Weihnachtsfeiertag 25.12., "
        "2. Weihnachtsfeiertag 26.12., Neujahr 01.01., Dreikönig 06.01.); "
        "Osterferien 24.03.–04.04.2027 (darin Karfreitag 26.03., Ostermontag 29.03.); "
        "Tag der Arbeit 01.05.2027; Christi Himmelfahrt 06.05.2027; Bewegl. Ferientag 07.05.2027; "
        "Pfingstferien 17.–30.05.2027 (darin Pfingstmontag 17.05., Fronleichnam 27.05.); "
        "Reisewoche 19.–21.07.2027. Letzter Schultag: 28.07.2027. " + SCHLUSS
    )


def _zeile(tag=date(2026, 12, 2)):
    return datum_hinweis(tag, KALENDER)


def test_der_schlusssatz_schliesst_die_luecke():
    """Mit nur den nächsten Ferien erfand das Modell einen Feiertag (8. Dezember, Mariä
    Empfängnis). Was nicht dasteht, gibt es nicht — das muss die Zeile sagen."""
    assert _zeile().endswith(SCHLUSS)


def test_vergangenes_steht_als_vorbei_da():
    """Ohne das Vergangene schloss das Modell „In diesem Schuljahr gibt es keine Herbstferien“."""
    zeile = _zeile()
    vorbei, kommend = zeile.split("Noch schulfrei: ")
    assert "Schon vorbei: Tag der Deutschen Einheit 03.10.2026" in vorbei
    assert "Weihnachtsferien" in kommend and "Weihnachtsferien" not in vorbei


def test_feiertage_in_den_ferien_in_klammern():
    """Ohne sie hieß es „an Fronleichnam ist normal Schule“ — das Datum kennt das Modell nicht."""
    assert "Pfingstferien 17.–30.05.2027 (darin Pfingstmontag 17.05., Fronleichnam 27.05.)" in _zeile()


def test_name_aus_der_datei_gewinnt():
    assert "Dreikönig 06.01." in _zeile()
    assert "Heilige Drei Könige" not in _zeile()


def test_berechneter_feiertag_ausserhalb_der_ferien_steht_einzeln_da():
    """Allerheiligen fehlt in der Datei, und Herbstferien gibt es hier nicht — die Berechnung
    ergänzt den Tag, statt ihn als Schultag stehen zu lassen."""
    assert "Allerheiligen 01.11.2026" in _zeile()


def test_doppelt_eingetragener_tag_einmal():
    zeile = _zeile()
    assert zeile.count("07.05.2027") == 1
    assert "Brückentag" not in zeile


def test_folgetage_gleichen_namens_als_zeitraum():
    assert "Reisewoche 19.–21.07.2027" in _zeile()


def test_letzter_schultag_nicht_als_schulfrei():
    zeile = _zeile()
    assert "letzter Schultag" not in zeile
    assert "Letzter Schultag: 28.07.2027." in zeile


def test_in_den_ferien_steht_bis_wann():
    zeile = _zeile(date(2026, 12, 28))
    assert zeile.startswith(
        "Heute ist Montag, 28. Dezember 2026. Gerade sind Weihnachtsferien (bis 10.01.2027). "
    )
    assert "Noch schulfrei: Weihnachtsferien" in zeile


def test_letzter_ferientag_zaehlt_noch_zu_den_ferien():
    assert "Gerade sind Weihnachtsferien" in _zeile(date(2027, 1, 10))
    nach = _zeile(date(2027, 1, 11))
    assert "Gerade sind" not in nach
    assert nach.index("Weihnachtsferien") < nach.index("Noch schulfrei")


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
