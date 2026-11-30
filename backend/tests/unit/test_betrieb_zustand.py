"""Bewertung der Statusdateien und Messung des Speicherplatzes (0.76, `app/betrieb/zustand.py`)."""
import json
from collections import namedtuple
from datetime import datetime, timedelta, timezone

import pytest

from app.betrieb.laeufe import LAEUFE, schreibe_status
from app.betrieb.zustand import GB, GRENZE, ermittle, messe_speicher

JETZT = datetime(2026, 12, 2, 7, 0, tzinfo=timezone.utc)
Nutzung = namedtuple("Nutzung", "total used free")
REICHLICH = lambda _p: Nutzung(1000 * GB, 500 * GB, 500 * GB)  # noqa: E731


def _lauf(verz, name, *, vor: timedelta, code: int = 0, ausgabe=("ok",)):
    schreibe_status(verz, name, beginn=JETZT - vor, ende=JETZT - vor + timedelta(seconds=3),
                    exit_code=code, ausgabe=list(ausgabe))


def _zustand(verz, **kw):
    z = ermittle(verz, JETZT, warn_prozent=10, warn_gb=5, disk_usage=kw.pop("disk_usage", REICHLICH))
    return z, {l.name: l for l in z.laeufe}


def test_alle_laeufe_der_liste_erscheinen(tmp_path):
    z, nach = _zustand(tmp_path)
    assert list(nach) == [l.name for l in LAEUFE]


def test_ohne_dateien_noch_nie_und_kein_problem(tmp_path):
    z, nach = _zustand(tmp_path / "gibtsnicht")
    assert z.verzeichnis_fehlt
    assert {l.zustand for l in z.laeufe} == {"nie"}
    assert z.in_ordnung


def test_ok_fehler_und_ueberfaellig(tmp_path):
    _lauf(tmp_path, "cleanup_oauth", vor=timedelta(hours=3))
    _lauf(tmp_path, "cleanup_feedback", vor=timedelta(hours=3), code=1, ausgabe=["Traceback", "Boom"])
    _lauf(tmp_path, "cleanup_artifacts", vor=timedelta(hours=49))
    z, nach = _zustand(tmp_path)
    assert nach["cleanup_oauth"].zustand == "ok"
    assert nach["cleanup_feedback"].zustand == "fehler"
    assert nach["cleanup_feedback"].ausgabe == ["Traceback", "Boom"]
    assert nach["cleanup_artifacts"].zustand == "ueberfaellig"
    assert {"cleanup_feedback", "cleanup_artifacts"} <= {l.name for l in z.probleme}
    assert not z.in_ordnung


def test_ueberfaellig_wiegt_schwerer_als_fehler(tmp_path):
    _lauf(tmp_path, "cleanup_oauth", vor=timedelta(days=3), code=1)
    assert _zustand(tmp_path)[1]["cleanup_oauth"].zustand == "ueberfaellig"


@pytest.mark.parametrize("name, takt", [("sync_timetable", "werktags"),
                                         ("weekly_budget_accrual", "woechentlich"),
                                         ("refresh_ecb_rate", "monatlich")])
def test_grenze_je_takt(tmp_path, name, takt):
    _lauf(tmp_path, name, vor=GRENZE[takt] - timedelta(minutes=1))
    assert _zustand(tmp_path)[1][name].zustand == "ok"
    _lauf(tmp_path, name, vor=GRENZE[takt] + timedelta(minutes=1))
    assert _zustand(tmp_path)[1][name].zustand == "ueberfaellig"


def test_werktags_uebersteht_das_wochenende():
    # Freitag 05:30 gelaufen, Montag 07:00 geprüft.
    assert timedelta(days=3, hours=1, minutes=30) < GRENZE["werktags"]


def test_ohne_datei_ueberfaellig_wenn_andere_laengst_laufen(tmp_path):
    """Der Fall bis 0.39.2: Die Datensicherung schreibt seit Tagen, cron gar nicht."""
    _lauf(tmp_path, "datensicherung", vor=timedelta(hours=5))
    _lauf(tmp_path, "datensicherung_alt", vor=timedelta(days=3))   # kein Lauf der Liste: zählt nicht
    assert _zustand(tmp_path)[1]["cleanup_oauth"].zustand == "nie"

    _lauf(tmp_path, "cleanup_feedback", vor=timedelta(days=3))
    z, nach = _zustand(tmp_path)
    assert nach["cleanup_oauth"].zustand == "ueberfaellig"           # täglich, Referenz 3 Tage alt
    assert nach["refresh_ecb_rate"].zustand == "nie"                 # monatlich: noch nicht dran


def test_unlesbare_datei_ist_ein_fehler(tmp_path):
    (tmp_path / "cleanup_oauth.json").write_text("{kaputt")
    (tmp_path / "cleanup_feedback.json").write_text(json.dumps({"beginn": "gestern", "exit_code": 0}))
    _, nach = _zustand(tmp_path)
    assert nach["cleanup_oauth"].zustand == "fehler"
    assert nach["cleanup_feedback"].zustand == "fehler"


def test_zeit_ohne_zone_gilt_als_utc(tmp_path):
    (tmp_path / "cleanup_oauth.json").write_text(json.dumps(
        {"beginn": (JETZT - timedelta(hours=1)).replace(tzinfo=None).isoformat(), "exit_code": 0}))
    assert _zustand(tmp_path)[1]["cleanup_oauth"].zustand == "ok"


@pytest.mark.parametrize("gesamt, frei, knapp", [
    (1000, 200, False),   # 20 %, 200 GB
    (1000, 90, True),     # 9 % — unter 10 %
    (40, 6, False),       # 15 %, 6 GB
    (40, 4.5, True),      # 11 %, aber unter 5 GB
])
def test_speicher_knapp_nach_prozent_oder_gb(tmp_path, gesamt, frei, knapp):
    s = messe_speicher(tmp_path, warn_prozent=10, warn_gb=5,
                       disk_usage=lambda _p: Nutzung(int(gesamt * GB), 0, int(frei * GB)))
    assert s.knapp is knapp
    assert s.frei_prozent == pytest.approx(100 * frei / gesamt)


def test_speicher_misst_den_naechsten_vorhandenen_pfad(tmp_path):
    gesehen = []
    messe_speicher(tmp_path / "a" / "b", warn_prozent=10, warn_gb=5,
                   disk_usage=lambda p: gesehen.append(p) or Nutzung(100 * GB, 0, 50 * GB))
    assert gesehen == [tmp_path]


def test_knapper_speicher_ist_nicht_in_ordnung(tmp_path):
    z, _ = _zustand(tmp_path, disk_usage=lambda _p: Nutzung(100 * GB, 0, 2 * GB))
    assert z.speicher.knapp and not z.in_ordnung


def test_speicher_echt(tmp_path):
    s = messe_speicher(tmp_path, warn_prozent=0, warn_gb=0)
    assert s.gesamt > 0 and 0 <= s.frei <= s.gesamt
