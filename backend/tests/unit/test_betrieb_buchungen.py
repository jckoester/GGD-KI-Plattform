"""Verlorene Buchungen der Systemkosten im Betrieb (Plan Chat-DB-Verbindungen, F4).

Bis 10.12.2026 stand ein Verlust nur im Log; unter Last (Lastprobe) gingen 25 Buchungen verloren.
"""
import asyncio
import json
import logging
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.betrieb import buchungen, meldung
from app.betrieb.zustand import Betriebszustand
from app.config import settings
from app.core.production_check import pruefe_betrieb
from app.litellm import systemkonto
from app.mail import Versandergebnis

JETZT = datetime(2026, 12, 10, 9, 0, tzinfo=timezone.utc)


def test_ohne_verlust_kein_befund(tmp_path):
    assert buchungen.lies(tmp_path, JETZT) is None


def test_verluste_im_zeitraum_werden_zusammengezaehlt(tmp_path):
    buchungen.vermerke(0.001, verzeichnis=tmp_path, jetzt=JETZT)
    buchungen.vermerke(0.002, verzeichnis=tmp_path, jetzt=JETZT + timedelta(hours=3))
    v = buchungen.lies(tmp_path, JETZT + timedelta(hours=4))
    assert v.anzahl == 2 and v.betrag_usd == pytest.approx(0.003)
    assert v.erster == JETZT and v.letzter == JETZT + timedelta(hours=3)
    assert v.problem


def test_nach_sieben_tagen_ohne_verlust_vorbei(tmp_path):
    buchungen.vermerke(0.001, verzeichnis=tmp_path, jetzt=JETZT)
    assert buchungen.lies(tmp_path, JETZT + timedelta(days=7)) is not None
    assert buchungen.lies(tmp_path, JETZT + timedelta(days=7, minutes=1)) is None


def test_ein_spaeterer_verlust_beginnt_einen_neuen_zeitraum(tmp_path):
    buchungen.vermerke(0.5, verzeichnis=tmp_path, jetzt=JETZT)
    buchungen.vermerke(0.001, verzeichnis=tmp_path, jetzt=JETZT + timedelta(days=8))
    v = buchungen.lies(tmp_path, JETZT + timedelta(days=8))
    assert v.anzahl == 1 and v.betrag_usd == pytest.approx(0.001)


def test_vermerken_wirft_nie(tmp_path, caplog):
    datei = tmp_path / "keinverzeichnis"
    datei.write_text("x")              # ein Verzeichnis, das eine Datei ist
    with caplog.at_level(logging.ERROR, logger="app.betrieb.buchungen"):
        buchungen.vermerke(0.001, verzeichnis=datei, jetzt=JETZT)
    assert "nicht vermerkt" in caplog.text


def test_unlesbare_datei_ist_kein_befund(tmp_path):
    (tmp_path / buchungen.DATEI).write_text("{kaputt")
    assert buchungen.lies(tmp_path, JETZT) is None


def test_ohne_personenbezug(tmp_path):
    buchungen.vermerke(0.001, verzeichnis=tmp_path, jetzt=JETZT)
    assert set(json.loads((tmp_path / buchungen.DATEI).read_text())) == {"anzahl", "betrag_usd", "erster", "letzter"}


@pytest.mark.asyncio
async def test_gescheiterte_buchung_wird_vermerkt(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "cron_status_dir", str(tmp_path))

    def kaputt():
        raise RuntimeError("QueuePool limit reached")

    antwort = SimpleNamespace(headers={systemkonto.KOSTENKOPF: "0.0004"})
    await systemkonto.verbuche(antwort, zweck="einbettung", sitzungen=kaputt)
    v = buchungen.lies(tmp_path)
    assert v is not None and v.anzahl == 1 and v.betrag_usd == pytest.approx(0.0004)


def test_zaehlt_als_problem_im_betrieb():
    v = buchungen.Verlust(anzahl=3, betrag_usd=0.01, erster=JETZT, letzter=JETZT)
    z = Betriebszustand(laeufe=[], speicher=None, verzeichnis_fehlt=False, buchungen=v)
    assert z.anzahl_probleme == 1 and not z.in_ordnung
    assert any("Systemkosten: 3 Buchung" in b.message for b in pruefe_betrieb(z))


def test_tagesmeldung_nennt_den_verlust_einmal_am_tag(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "ops_notify_to", ["it@schule.example"])
    mails = []

    async def postfach(betreff, text, empfaenger):
        mails.append((betreff, text))
        return Versandergebnis(True, None)

    v = buchungen.Verlust(anzahl=25, betrag_usd=0.0123, erster=JETZT, letzter=JETZT)
    z = Betriebszustand(laeufe=[], speicher=None, verzeichnis_fehlt=False, buchungen=v)
    assert asyncio.run(meldung.pruefe_und_melde(tmp_path, z, jetzt=JETZT, sender=postfach))
    assert "Systemkosten nicht gebucht" in mails[0][0]
    assert "25 Buchungen gingen verloren" in mails[0][1] and "0,0123 USD" in mails[0][1]
    assert not asyncio.run(meldung.pruefe_und_melde(tmp_path, z, jetzt=JETZT + timedelta(hours=1), sender=postfach))
