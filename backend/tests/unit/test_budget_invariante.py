"""Wächter des Haushalts (0.86, `app/budget/invariante.py`): Rechnung, Ablage, Betrieb, Mail.

Zusagen:
- Je Topf: Verbrauch + offene Guthaben + künftige Sockel + Topfstand ≤ Posten; ein Cent ist Toleranz.
- Ohne Ansatz wird nicht geprüft — und das ist kein Problem.
- Der Stand liegt als Datei im Statusverzeichnis, wird gelesen, zählt als Problem im Betrieb und
  geht per Mail hinaus, gedämpft wie jeder Befund.
"""
import asyncio
from datetime import datetime, timedelta, timezone

from app.betrieb import meldung
from app.betrieb.zustand import Betriebszustand
from app.budget import haushalt, invariante
from app.config import settings
from app.mail import Versandergebnis

JETZT = datetime(2026, 12, 7, 5, 0, tzinfo=timezone.utc)


def _lagen(posten_s=1150.0, posten_l=500.0, eingetragen=True):
    if not eingetragen:
        return {t: haushalt.Bremslage(t, False) for t in ("schueler", "lehrkraefte")}
    return {
        "schueler": haushalt.Bremslage("schueler", True, posten_s, 400.0, 460.0),
        "lehrkraefte": haushalt.Bremslage("lehrkraefte", True, posten_l, 100.0, 300.0),
    }


def _pruefung(**kw):
    return invariante.rechnen(
        lagen=kw.pop("lagen", _lagen()), offen_eur=kw.pop("offen", {"schueler": 100.0, "lehrkraefte": 50.0}),
        topf_eur=kw.pop("topf", {"schueler": 150.0, "lehrkraefte": 40.0}),
        geprueft_am=JETZT, haushaltsjahr=2027, **kw,
    )


def test_eingehalten_und_verletzt():
    p = _pruefung()
    s, l = p.toepfe
    assert s.zusagen_eur == 1110.0 and s.ueberschuss_eur == -40.0 and not s.verletzt
    assert l.zusagen_eur == 490.0 and not l.verletzt
    assert not p.problem

    p = _pruefung(topf={"schueler": 190.02, "lehrkraefte": 40.0})
    assert p.toepfe[0].ueberschuss_eur == 0.02 and p.problem


def test_ein_cent_ist_toleranz():
    assert not _pruefung(topf={"schueler": 190.01, "lehrkraefte": 40.0}).problem


def test_ohne_ansatz_kein_problem():
    p = _pruefung(lagen=_lagen(eingetragen=False))
    assert not p.eingetragen and p.toepfe == [] and not p.problem


def test_ablage_hin_und_zurueck(tmp_path):
    p = _pruefung(topf={"schueler": 500.0, "lehrkraefte": 40.0}, unvollstaendig=2)
    invariante.schreibe(tmp_path, p)
    gelesen = invariante.lies(tmp_path)
    assert gelesen == p
    assert gelesen.problem and gelesen.unvollstaendig == 2


def test_fehlende_oder_kaputte_datei(tmp_path):
    assert invariante.lies(tmp_path) is None
    (tmp_path / invariante.DATEI).write_text("{kaputt")
    assert invariante.lies(tmp_path) is None


def test_zaehlt_als_problem_im_betrieb():
    z = Betriebszustand(laeufe=[], speicher=None, verzeichnis_fehlt=False,
                        budget=_pruefung(topf={"schueler": 500.0, "lehrkraefte": 40.0}))
    assert z.anzahl_probleme == 1 and not z.in_ordnung
    assert Betriebszustand(laeufe=[], speicher=None, verzeichnis_fehlt=False,
                           budget=_pruefung()).in_ordnung


class _Postfach:
    def __init__(self):
        self.mails = []

    async def __call__(self, betreff, text, empfaenger):
        self.mails.append((betreff, text, empfaenger))
        return Versandergebnis(True, None)


def test_mail_sofort_und_gedaempft(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "ops_notify_to", ["it@schule.example"])
    verletzt = _pruefung(topf={"schueler": 500.0, "lehrkraefte": 40.0})
    post = _Postfach()
    assert asyncio.run(meldung.melde_budget(tmp_path, verletzt, jetzt=JETZT, sender=post))
    betreff, text, an = post.mails[0]
    assert "Budget über dem Haushaltsansatz" in betreff
    assert "Schüler:innen (mit System)" in text and "1.460,00 €" in text and "310,00 € darüber" in text
    assert an == ["it@schule.example"]
    # am selben Tag nicht noch einmal — auch nicht über den täglichen Prüflauf
    z = Betriebszustand(laeufe=[], speicher=None, verzeichnis_fehlt=False, budget=verletzt)
    assert not asyncio.run(meldung.pruefe_und_melde(tmp_path, z, jetzt=JETZT + timedelta(hours=2),
                                                    sender=post))
    assert asyncio.run(meldung.pruefe_und_melde(tmp_path, z, jetzt=JETZT + timedelta(hours=25),
                                                sender=post))


def test_eingehalten_wird_nicht_gemeldet(tmp_path):
    post = _Postfach()
    assert not asyncio.run(meldung.melde_budget(tmp_path, _pruefung(), jetzt=JETZT, sender=post))
    assert post.mails == []
