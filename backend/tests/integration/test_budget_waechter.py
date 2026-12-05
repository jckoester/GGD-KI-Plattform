"""Wächter im Montagslauf (0.86, Päckchen AI Teil B, Schritt 5) — gegen die echte Datenbank.

Zusagen:
- Der Montagslauf schreibt den Stand der Invariante ins Statusverzeichnis und meldet eine
  Verletzung per Mail; ein Probelauf schreibt und meldet nichts.
- `/budget` (Haushaltsjahr-Sicht) zeigt den letzten Stand, wenn er dieses Haushaltsjahr betrifft.
"""
import importlib.util
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from app.api.admin import budgets
from app.api.admin.budgets import haushaltsjahr_sicht
from app.auth.jwt import JwtPayload
from app.budget import haushalt, invariante
from app.db.models import BudgetAnsatz

pytestmark = pytest.mark.asyncio

SKRIPT = Path(__file__).resolve().parents[2] / "scripts" / "weekly_budget_accrual.py"
STICHTAG = date(2026, 12, 7)
ADMIN = JwtPayload(sub="admin-1", roles=["admin"], grade=None, jti="j", iat=1, exp=9999999999)


def _skript():
    spec = importlib.util.spec_from_file_location("weekly_budget_accrual_w", SKRIPT)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


@pytest.fixture
def statusdir(tmp_path, monkeypatch):
    monkeypatch.setattr("app.betrieb.laeufe.status_verzeichnis", lambda: tmp_path)
    return tmp_path


@pytest.fixture
def gemeldet(monkeypatch):
    mails = []

    async def _melde(verzeichnis, pruefung, **kw):
        mails.append(pruefung)
        return True
    monkeypatch.setattr("app.betrieb.meldung.melde_budget", _melde)
    return mails


async def test_verletzt_wird_geschrieben_und_gemeldet(db_session, statusdir, gemeldet):
    db_session.add(BudgetAnsatz(haushaltsjahr=2027, schueler_eur=0.0, lehrkraefte_eur=0.0,
                                system_eur=0.0))
    await db_session.flush()
    await _skript()._waechter(db_session, STICHTAG, 1.0, "2026/27",
                              {"schueler": 5.0, "lehrkraefte": 0.0}, unvollstaendig=0, dry_run=False)
    p = invariante.lies(statusdir)
    assert p.eingetragen and p.verletzt and p.haushaltsjahr == 2027
    assert next(t for t in p.toepfe if t.topf == "schueler").offen_eur == 5.0
    assert len(gemeldet) == 1 and gemeldet[0].verletzt


async def test_probelauf_schreibt_nichts(db_session, statusdir, gemeldet):
    db_session.add(BudgetAnsatz(haushaltsjahr=2027, schueler_eur=0.0, lehrkraefte_eur=0.0,
                                system_eur=0.0))
    await db_session.flush()
    await _skript()._waechter(db_session, STICHTAG, 1.0, "2026/27", {"schueler": 5.0},
                              unvollstaendig=0, dry_run=True)
    assert invariante.lies(statusdir) is None and gemeldet == []


async def test_ohne_ansatz_nicht_geprueft_und_still(db_session, statusdir, gemeldet):
    await _skript()._waechter(db_session, STICHTAG, 1.0, "2026/27", {}, unvollstaendig=0,
                              dry_run=False)
    p = invariante.lies(statusdir)
    assert not p.eingetragen and not p.problem and gemeldet == []


async def test_budget_zeigt_den_letzten_stand(db_session, statusdir, monkeypatch):
    class _Datum(date):
        @classmethod
        def today(cls):
            return STICHTAG
    monkeypatch.setattr(budgets, "date", _Datum)
    lagen = {t: haushalt.Bremslage(t, True, 100.0, 10.0, 20.0) for t in ("schueler", "lehrkraefte")}
    invariante.schreibe(statusdir, invariante.rechnen(
        lagen=lagen, offen_eur={}, topf_eur={"schueler": 500.0},
        geprueft_am=datetime(2026, 12, 7, 5, tzinfo=timezone.utc), haushaltsjahr=2027,
    ))
    s = await haushaltsjahr_sicht(jahr=None, _=ADMIN, db=db_session)
    assert s.waechter["verletzt"] and s.waechter["haushaltsjahr"] == 2027
    s = await haushaltsjahr_sicht(jahr=2028, _=ADMIN, db=db_session)
    assert s.waechter is None
