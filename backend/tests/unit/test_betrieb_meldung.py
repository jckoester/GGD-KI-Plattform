"""Mail bei Problemen im Betrieb (0.76, `app/betrieb/meldung.py`): Inhalt, Empfänger, Dämpfung."""
import asyncio
import importlib.util
from collections import namedtuple
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.betrieb import meldung
from app.betrieb.laeufe import schreibe_status
from app.betrieb.zustand import GB, LaufZustand, ermittle
from app.config import settings
from app.mail import Versandergebnis

JETZT = datetime(2026, 12, 2, 6, 30, tzinfo=timezone.utc)
Nutzung = namedtuple("Nutzung", "total used free")


class Postfach:
    def __init__(self, versendet=True):
        self.mails, self.versendet = [], versendet

    async def __call__(self, betreff, text, empfaenger):
        self.mails.append((betreff, text, empfaenger))
        return Versandergebnis(self.versendet, None if self.versendet else "nicht konfiguriert")


@pytest.fixture(autouse=True)
def empfaenger(monkeypatch):
    monkeypatch.setattr(settings, "ops_notify_to", ["it@schule.example"])
    monkeypatch.setattr(settings, "frontend_origin", "https://ki.schule.example")


def _gescheitert(name="cleanup_oauth"):
    return LaufZustand(name=name, was="Räumt auf.", takt="taeglich", zustand="fehler",
                       beginn=JETZT - timedelta(minutes=5), ende=JETZT, exit_code=1,
                       ausgabe=["Traceback (most recent call last):", "OperationalError: db weg"])


def _melde(verz, postfach, jetzt=JETZT, name="cleanup_oauth"):
    return asyncio.run(meldung.melde_gescheitert(verz, _gescheitert(name), jetzt=jetzt, sender=postfach))


def test_sofortmeldung_nennt_lauf_exit_code_und_ausgabe(tmp_path):
    postfach = Postfach()
    assert _melde(tmp_path, postfach)
    betreff, text, an = postfach.mails[0]
    assert betreff == "KI-Client: Betrieb — cleanup_oauth gescheitert"
    assert an == ["it@schule.example"]
    assert "Exit-Code 1" in text and "| OperationalError: db weg" in text
    assert "https://ki.schule.example/operations/status" in text


def test_derselbe_befund_hoechstens_einmal_in_24_stunden(tmp_path):
    postfach = Postfach()
    _melde(tmp_path, postfach)
    assert not _melde(tmp_path, postfach, JETZT + timedelta(hours=23))
    assert _melde(tmp_path, postfach, JETZT + timedelta(hours=24))
    assert len(postfach.mails) == 2


def test_anderer_lauf_wird_trotzdem_gemeldet(tmp_path):
    postfach = Postfach()
    _melde(tmp_path, postfach)
    assert _melde(tmp_path, postfach, JETZT + timedelta(hours=1), name="cleanup_feedback")


def test_nicht_versendet_heisst_nicht_vermerkt(tmp_path):
    """Ohne SMTP bleibt es beim Log — nach dem Einrichten soll die Mail trotzdem kommen."""
    _melde(tmp_path, Postfach(versendet=False))
    assert not (tmp_path / meldung.GEMELDET).exists()
    postfach = Postfach()
    assert _melde(tmp_path, postfach, JETZT + timedelta(minutes=10))


def _zustand(verz, frei_gb=500):
    return ermittle(verz, JETZT, warn_prozent=10, warn_gb=5,
                    disk_usage=lambda _p: Nutzung(1000 * GB, 0, int(frei_gb * GB)))


def test_tagesmeldung_sammelt_ueberfaellige_und_speicher(tmp_path):
    schreibe_status(tmp_path, "cleanup_oauth", beginn=JETZT - timedelta(hours=60), ende=JETZT,
                    exit_code=0, ausgabe=[])
    postfach = Postfach()
    assert asyncio.run(meldung.pruefe_und_melde(tmp_path, _zustand(tmp_path, frei_gb=3),
                                                jetzt=JETZT, sender=postfach))
    betreff, text, _ = postfach.mails[0]
    assert betreff.startswith("KI-Client: Betrieb — Speicherplatz knapp, ")
    assert "Läufe gescheitert oder überfällig" in betreff
    assert "Speicherplatz knapp: 3,0 GB von 1000 GB frei" in text
    assert "Überfällig: cleanup_oauth — zuletzt gelaufen" in text
    assert "Überfällig: cleanup_feedback — noch nie gelaufen" in text   # Referenz 60 h alt

    # Am selben Tag nichts Neues: keine zweite Mail.
    assert not asyncio.run(meldung.pruefe_und_melde(tmp_path, _zustand(tmp_path, frei_gb=3),
                                                    jetzt=JETZT + timedelta(hours=2), sender=postfach))
    assert len(postfach.mails) == 1


def test_tagesmeldung_bei_ordnung_schweigt(tmp_path):
    schreibe_status(tmp_path, "cleanup_oauth", beginn=JETZT - timedelta(hours=2), ende=JETZT,
                    exit_code=0, ausgabe=[])
    postfach = Postfach()
    assert not asyncio.run(meldung.pruefe_und_melde(tmp_path, _zustand(tmp_path), jetzt=JETZT,
                                                    sender=postfach))
    assert postfach.mails == []


def test_vermerkdatei_waechst_nicht(tmp_path):
    postfach = Postfach()
    _melde(tmp_path, postfach, name="cleanup_oauth")
    _melde(tmp_path, postfach, JETZT + timedelta(days=2), name="cleanup_feedback")
    import json
    assert list(json.loads((tmp_path / meldung.GEMELDET).read_text())) == ["cleanup_feedback:fehler"]


def test_vermerkdatei_ist_kein_lauf(tmp_path):
    """`_gemeldet.json` liegt im Statusverzeichnis, darf aber nicht als Lauf zählen."""
    _melde(tmp_path, Postfach())
    namen = {l.name for l in _zustand(tmp_path).laeufe}
    assert "_gemeldet" not in namen


# ── Wrapper ──────────────────────────────────────────────────────────────────

def _wrapper():
    pfad = Path(__file__).resolve().parents[2] / "scripts" / "cron_lauf.py"
    spec = importlib.util.spec_from_file_location("cron_lauf", pfad)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


def test_wrapper_meldet_nur_gescheiterte_laeufe(tmp_path, monkeypatch):
    gemeldet = []

    async def fake(verz, lauf, **_):
        gemeldet.append((lauf.name, lauf.exit_code, lauf.ausgabe))
        return True

    monkeypatch.setattr(meldung, "melde_gescheitert", fake)
    gut = tmp_path / "gut.py"
    gut.write_text("print('fein')\n")
    schlecht = tmp_path / "schlecht.py"
    schlecht.write_text("print('kaputt')\nraise SystemExit(4)\n")

    w = _wrapper()
    assert w.fuehre_aus("cleanup_oauth", gut, tmp_path) == 0
    assert gemeldet == []
    assert w.fuehre_aus("cleanup_oauth", schlecht, tmp_path) == 4
    assert gemeldet == [("cleanup_oauth", 4, ["kaputt"])]


def test_wrapper_uebersteht_eine_scheiternde_mail(tmp_path, monkeypatch, capsys):
    async def kaputt(*_a, **_k):
        raise RuntimeError("SMTP weg")

    monkeypatch.setattr(meldung, "melde_gescheitert", kaputt)
    skript = tmp_path / "s.py"
    skript.write_text("raise SystemExit(2)\n")
    assert _wrapper().fuehre_aus("cleanup_oauth", skript, tmp_path) == 2
    assert "Mail zu cleanup_oauth nicht versendet: SMTP weg" in capsys.readouterr().err
