"""Die Kette beim Nachrücken endet am Halbjahr — auch über zwei Schuljahre (Q, Schritt 1).

`halbjahr` ist 1 oder 2. Ein Kursstufenkurs hat zwei erste Halbjahre in zwei Schuljahren; bis Q
zählten alle späteren Termine mit gleicher Nummer, aus dem zweiten Halbjahr heraus also auch das
erste des nächsten Schuljahrs.
"""
from datetime import date
from types import SimpleNamespace

from app.planning.operations import _nachrueck_kette


def _s(datum, halbjahr, *, inhalt=True, kategorie="unterricht"):
    return SimpleNamespace(
        date=datum, start_period=1, halbjahr=halbjahr, kategorie=kategorie, pinned=False,
        inhalt=inhalt,
    )


def _belegt(s):
    return s.inhalt


def test_kette_im_halbjahr():
    quelle = _s(date(2027, 1, 4), 1)
    frei = _s(date(2027, 1, 11), 1, inhalt=False)
    kette, grenze = _nachrueck_kette(quelle, [quelle, frei], _belegt)
    assert kette == [quelle, frei] and grenze is None


def test_kette_springt_nicht_ins_naechste_schuljahr():
    """Zweites Halbjahr J1, alles belegt; der nächste freie Termin läge im ersten Halbjahr J2."""
    quelle = _s(date(2027, 6, 7), 2)
    belegt = _s(date(2027, 6, 14), 2)
    naechstes_jahr = _s(date(2027, 9, 20), 1, inhalt=False)
    uebernaechstes = _s(date(2028, 3, 6), 2, inhalt=False)

    kette, grenze = _nachrueck_kette(
        quelle, [quelle, belegt, naechstes_jahr, uebernaechstes], _belegt,
    )

    assert kette is None and grenze is None  # Halbjahresende: nichts frei
