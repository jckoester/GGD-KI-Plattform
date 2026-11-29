"""Nachholen von Löschungen nach dem Zurückspielen (0.73, Päckchen BQ, F6) — ohne Datenbank."""
import importlib.util
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.config import settings
from app.datenschutz import loeschprotokoll, nachholen
from app.datenschutz.loeschprotokoll import ARTEN

SKRIPTE = Path(__file__).resolve().parents[2] / "scripts"


def _skript():
    spec = importlib.util.spec_from_file_location("loeschungen_nachholen", SKRIPTE / "loeschungen_nachholen.py")
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


def test_jede_art_hat_einen_weg_zurueck():
    assert set(nachholen.WEGE) == set(ARTEN)


def test_aufraeumlaeufe_gibt_es_und_sie_kennen_den_trockenlauf():
    for name in _skript().AUFRAEUMLAEUFE:
        quelle = (SKRIPTE / name).read_text(encoding="utf-8")
        assert '"--dry-run"' in quelle, name


@pytest.mark.parametrize("text, erwartet", [
    ("2026-11-29_0130", (2026, 11, 29, 1, 30)),
    ("2026-11-29T01:30", (2026, 11, 29, 1, 30)),
    ("2026-11-29", (2026, 11, 29, 0, 0)),
])
def test_zeitpunkt_aus_dateiname_oder_iso_in_ortszeit(text, erwartet):
    wert = _skript().zeitpunkt(text)
    assert wert.tzinfo is not None
    assert (wert.year, wert.month, wert.day, wert.hour, wert.minute) == erwartet


def test_zeitpunkt_mit_zone_bleibt():
    wert = _skript().zeitpunkt("2026-11-29T01:30+00:00")
    assert wert.utcoffset() == timedelta(0)


def test_zeitpunkt_unlesbar():
    import argparse

    with pytest.raises(argparse.ArgumentTypeError):
        _skript().zeitpunkt("gestern")


async def test_ohne_zone_abgewiesen():
    with pytest.raises(ValueError):
        await nachholen.nachholen(None, datetime(2026, 11, 29))


class _Db:
    def __init__(self):
        self.zurueck = 0

    async def rollback(self):
        self.zurueck += 1


async def test_nur_ab_dem_auszug_und_fehler_brechen_nicht_ab(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "loeschprotokoll_dir", str(tmp_path))
    auszug = datetime(2026, 11, 29, 1, 30, tzinfo=timezone.utc)
    for minuten, kennung in ((-60, "vorher"), (10, "kaputt"), (20, "danach")):
        loeschprotokoll.vermerke("produkt", kennung=kennung, jetzt=auszug + timedelta(minutes=minuten))

    gesehen = []

    async def weg(db, e, *, trocken, jetzt, client):
        if e["kennung"] == "kaputt":
            raise RuntimeError("geht nicht")
        gesehen.append((e["kennung"], trocken))
        return nachholen.OFFEN

    monkeypatch.setitem(nachholen.WEGE, "produkt", weg)
    db = _Db()
    ergebnis = await nachholen.nachholen(db, auszug, trocken=True)
    assert gesehen == [("danach", True)]
    assert ergebnis.zahlen["produkt"] == {nachholen.OFFEN: 1, nachholen.FEHLER: 1}
    assert ergebnis.fehler == 1 and db.zurueck == 1
