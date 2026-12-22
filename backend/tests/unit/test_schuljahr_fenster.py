"""Die Bedingung „Termin im laufenden Schuljahr" (Q, Schritt 1)."""
from datetime import date

import sqlalchemy as sa

from app.planning import schuljahr_fenster
from app.planning.calendar import KeinSchuljahr, SchoolYearConfig


def _sql(bedingung) -> str:
    return str(bedingung.compile(compile_kwargs={"literal_binds": True}))


def test_grenzen_sind_beginn_und_ende():
    cfg = SchoolYearConfig(
        schuljahr="2027/28", beginn=date(2027, 9, 13), ende=date(2028, 7, 26),
        halbjahreswechsel=date(2028, 2, 1), ferien=[], feiertage=[], unterrichtsfreie_tage=[],
    )
    sql = _sql(schuljahr_fenster.im_schuljahr(cfg))
    assert "lesson_slots.date >= '2027-09-13'" in sql
    assert "lesson_slots.date <= '2028-07-26'" in sql


def test_ohne_schuljahr_keine_grenze(monkeypatch):
    """Eine frische Installation ohne Kalender bekommt keine Fehlermeldung, sondern alle Termine."""
    def kein():
        raise KeinSchuljahr("nicht eingerichtet")

    monkeypatch.setattr(schuljahr_fenster, "load_school_year", kein)
    assert _sql(schuljahr_fenster.im_schuljahr()) == _sql(sa.true())
