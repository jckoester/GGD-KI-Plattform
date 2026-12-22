"""Status-Seite zum Schuljahreswechsel (Päckchen Q, Schritt 4): Befunde (F6) und Checkliste (F7)."""
from datetime import date

from app.betrieb.schuljahreswechsel import Zahlen, befunde, checkliste, erste_woche
from app.planning.calendar import SchoolYearConfig

J26 = SchoolYearConfig(schuljahr="2026/27", beginn=date(2026, 9, 14), ende=date(2027, 7, 28),
                       halbjahreswechsel=date(2027, 2, 1))
J27 = SchoolYearConfig(schuljahr="2027/28", beginn=date(2027, 9, 13), ende=date(2028, 7, 26),
                       halbjahreswechsel=date(2028, 1, 31))
BEIDE = {"2026/27", "2027/28"}


def _arten(liste):
    return [(b.art, b.name, b.zaehlt) for b in liste]


def test_alles_da_kein_befund():
    assert befunde(J26, BEIDE, date(2026, 12, 22), Zahlen(konten_alt=0, konten_neu=5)) == []


def test_kommendes_jahr_fehlt_zaehlt_erst_ab_juni():
    nur = {"2026/27"}
    assert _arten(befunde(J26, nur, date(2027, 5, 31), Zahlen())) == [("fehlt", "2027/28", False)]
    assert _arten(befunde(J26, nur, date(2027, 6, 1), Zahlen())) == [("fehlt", "2027/28", True)]


def test_nach_dem_letzten_schultag_bis_zum_stichtag_kein_problem():
    """`ende` ist der letzte Schultag (Ende Juli); bis zum Stichtag gilt das alte Jahr regulär."""
    assert befunde(J26, BEIDE, date(2027, 7, 30), Zahlen()) == []


def test_laufendes_jahr_fehlt_ab_dem_stichtag():
    [b] = befunde(J26, {"2026/27"}, date(2027, 8, 1), Zahlen())
    assert (b.art, b.name, b.zaehlt) == ("fehlt", "2027/28", True)
    assert "ist zu Ende" in b.folge


def test_laufendes_jahr_fehlt_richtet_sich_nach_dem_stichtag():
    # Stichtag 15.08.: Am 10.08. läuft noch 2026/27; es fehlt nur das kommende (zählt ab Juni).
    [b] = befunde(J26, {"2026/27"}, date(2027, 8, 10), Zahlen(), "08-15")
    assert b.zaehlt and "kommende" in b.folge


def test_wechsel_ausstehend_erst_nach_dem_ersten_montag():
    montag = erste_woche(J27)
    assert montag == date(2027, 9, 13)
    zahlen = Zahlen(konten_alt=12, konten_neu=0)
    assert befunde(J27, BEIDE | {"2028/29"}, montag, zahlen) == []
    [b] = befunde(J27, BEIDE | {"2028/29"}, date(2027, 9, 14), zahlen)
    assert (b.art, b.zaehlt) == ("Wechsel ausstehend", True) and "12 Konten" in b.folge


def test_wechsel_vollzogen_kein_befund():
    assert befunde(J27, BEIDE | {"2028/29"}, date(2027, 10, 4), Zahlen(konten_alt=0, konten_neu=40)) == []


def test_checkliste_nur_von_juni_bis_oktober():
    kal = {"2026/27": J26, "2027/28": J27}
    assert checkliste(date(2027, 5, 31), J26, kal, "08-01", Zahlen(), 0) is None
    assert checkliste(date(2027, 11, 1), J27, kal, "08-01", Zahlen(), 0) is None
    assert checkliste(date(2027, 6, 1), J26, kal, "08-01", Zahlen(), 0).schuljahr == "2027/28"


def test_checkliste_vor_dem_wechsel():
    liste = checkliste(date(2027, 6, 15), J26, {"2026/27": J26, "2027/28": J27}, "08-01", Zahlen(), 2)
    punkte = {p.schluessel: p for p in liste.punkte}
    assert list(punkte) == ["kalender", "wochen", "montagslauf", "gruppen", "altdateien"]
    assert punkte["kalender"].zustand == "ok" and "01.08.2027" in punkte["kalender"].text
    assert punkte["wochen"].zustand == "pruefen"
    assert punkte["montagslauf"].zustand == "wartet" and "13.09.2027" in punkte["montagslauf"].text
    assert punkte["gruppen"].zustand == "wartet"
    assert punkte["altdateien"].zustand == "pruefen" and punkte["altdateien"].text.startswith("2 ")


def test_checkliste_ohne_kalender():
    liste = checkliste(date(2027, 6, 15), J26, {"2026/27": J26}, "08-01", Zahlen(), 0)
    punkte = {p.schluessel: p for p in liste.punkte}
    assert punkte["kalender"].zustand == "offen" and "wochen" not in punkte
    assert punkte["altdateien"].zustand == "ok"


def test_checkliste_nach_dem_wechsel():
    kal = {"2026/27": J26, "2027/28": J27}
    offen = checkliste(date(2027, 9, 20), J27, kal, "08-01",
                       Zahlen(konten_alt=3, konten_neu=40, gruppen=10, ohne_muster=2, ohne_termine=4), 0)
    p = {x.schluessel: x for x in offen.punkte}
    assert p["montagslauf"].zustand == "offen" and "3 Konten" in p["montagslauf"].text
    assert p["gruppen"].zustand == "pruefen" and "2 kein Wochenmuster" in p["gruppen"].text

    fertig = checkliste(date(2027, 9, 20), J27, kal, "08-01",
                        Zahlen(konten_alt=0, konten_neu=43, gruppen=10, ohne_muster=0, ohne_termine=0), 0)
    p = {x.schluessel: x for x in fertig.punkte}
    assert p["montagslauf"].zustand == "ok" and "43 Konten" in p["montagslauf"].text
    assert p["gruppen"].zustand == "ok"


def test_jeder_abschnitt_steht_im_runbook():
    """Die Checkliste nennt Abschnitte des Runbooks; jeder muss dort als `###`-Überschrift stehen."""
    from pathlib import Path

    from app.betrieb.schuljahreswechsel import RUNBOOK

    text = (Path(__file__).resolve().parents[3] / RUNBOOK).read_text(encoding="utf-8")
    ueberschriften = {z[4:].replace("⚠️ ", "").strip() for z in text.splitlines() if z.startswith("### ")}
    kal = {"2026/27": J26, "2027/28": J27}
    abschnitte = set()
    for heute, laufend, zahlen in [
        (date(2027, 6, 15), J26, Zahlen()),
        (date(2027, 9, 20), J27, Zahlen(konten_alt=0, konten_neu=1, gruppen=1, ohne_muster=0, ohne_termine=0)),
    ]:
        for k in (kal, {"2026/27": J26}):
            liste = checkliste(heute, laufend, k, "08-01", zahlen, 1)
            abschnitte |= {p.abschnitt for p in liste.punkte}
    assert abschnitte and abschnitte <= ueberschriften, abschnitte - ueberschriften


def test_planer_hinweis_kalender_fehlt_ab_juni(monkeypatch):
    """F8: Der Planer nennt das fehlende kommende Jahr ab Juni, nicht vorher und nicht, wenn es da ist."""
    from app.planning import calendar as kal

    monkeypatch.setattr(kal, "alle", lambda familie: {"2026/27": J26})
    assert kal.kommendes_fehlt(J26, date(2027, 5, 31)) is None
    assert kal.kommendes_fehlt(J26, date(2027, 6, 1)) == "2027/28"
    assert kal.kommendes_fehlt(J26, date(2027, 9, 1)) == "2027/28"  # ab dem Stichtag bleibt 2026/27 laufend
    monkeypatch.setattr(kal, "alle", lambda familie: {"2026/27": J26, "2027/28": J27})
    assert kal.kommendes_fehlt(J26, date(2027, 6, 1)) is None


def test_sommerferien_zwischen_zwei_jahren():
    """Q: Sommer ist kein Fehler — außer der Stichtag des Folgejahrs ist vorbei und es gilt noch das alte."""
    from app.planning.calendar import in_den_sommerferien

    assert in_den_sommerferien(J26, date(2026, 8, 20))          # nach dem Stichtag, vor Schulbeginn
    assert in_den_sommerferien(J26, date(2027, 7, 31))          # nach dem letzten Schultag
    assert not in_den_sommerferien(J26, date(2027, 8, 1))       # Stichtag 2027: 2027/28 fehlt
    assert not in_den_sommerferien(J26, date(2026, 12, 22))     # mitten im Jahr
    assert in_den_sommerferien(J26, date(2027, 8, 10), "08-15")  # späterer Stichtag
