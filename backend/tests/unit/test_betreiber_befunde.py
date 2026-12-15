"""Befunde zu den Schulentscheidungen (BY, Stufe B, Schritt 6): Dateien, die liegen bleiben,
fehlendes Schuljahr, Altlasten im Startlauf und der Budget-Export."""

import logging
from datetime import date
from unittest.mock import MagicMock

import pytest
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient
from unittest.mock import patch

from app.auth.dependencies import get_current_user
from app.auth.jwt import JwtPayload
from app.budget.konfiguration import BudgetTiers
from app.betrieb import konfiguration as betrieb
from app.config import settings
from app.core import betreiber_konfiguration as bk
from app.db.session import get_db
from app.planning import calendar as kal

LAUFEND = kal.SchoolYearConfig(schuljahr="2026/27", beginn=date(2026, 9, 14), ende=date(2027, 7, 28),
                               halbjahreswechsel=date(2027, 2, 1))


@pytest.fixture
def ordner(tmp_path, monkeypatch):
    monkeypatch.setattr(kal, "_DEFAULT_PATH", tmp_path / "school_year.yaml")
    monkeypatch.setattr(settings, "budget_tiers_path", str(tmp_path / "budget_tiers.yaml"))
    bk.zuruecksetzen()
    yield tmp_path
    bk.zuruecksetzen()


def _befunde_nach_art(ordner_arten=None):
    return {(b.datei, b.art) for b in betrieb.betreiber_befunde()}


def test_fehlendes_schuljahr_wird_gemeldet(ordner):
    arten = {b.art for b in betrieb.betreiber_befunde()}
    assert "fehlt" in arten


def test_altdatei_neben_geladener_zeile(ordner):
    (ordner / "school_year.yaml").write_text(yaml.safe_dump(LAUFEND.model_dump(mode="json")), encoding="utf-8")
    bk._werte["schuljahr:2026/27"] = LAUFEND
    assert ("school_year.yaml", "Altdatei") in _befunde_nach_art()


def test_datei_ohne_zeile_ist_nicht_uebernommen(ordner):
    (ordner / "school_year.yaml").write_text(yaml.safe_dump(LAUFEND.model_dump(mode="json")), encoding="utf-8")
    assert ("school_year.yaml", "nicht übernommen") in _befunde_nach_art()


def test_kaputte_datei_ist_nicht_lesbar(ordner):
    (ordner / "school_year_2027-28.yaml").write_text("schuljahr: [", encoding="utf-8")
    assert ("school_year_2027-28.yaml", "nicht lesbar") in _befunde_nach_art()


def test_budget_datei_neben_zeile_ist_altdatei(ordner):
    (ordner / "budget_tiers.yaml").write_text("grades: {}\n", encoding="utf-8")
    bk._werte["budget_tiers"] = BudgetTiers()
    assert ("budget_tiers.yaml", "Altdatei") in _befunde_nach_art()


def test_ohne_budget_zeile_gelten_die_vorgaben(ordner):
    assert ("budget_tiers", "Vorgaben") in _befunde_nach_art()


def test_sicherungskopie_ist_altlast(ordner):
    (ordner / "school_year.yaml.bak").write_text("x", encoding="utf-8")
    assert ("school_year.yaml.bak", "Altlast") in _befunde_nach_art()


def test_startlauf_meldet_altlasten_ins_log(ordner, caplog):
    (ordner / "school_year.yaml.bak").write_text("x", encoding="utf-8")
    with caplog.at_level(logging.WARNING):
        betrieb.altlasten_melden()
    assert "school_year.yaml.bak" in caplog.text


def test_budget_export_ist_yaml_und_wieder_lesbar():
    from tests.unit.test_budgets_router import _fake_admin_payload, _make_budgets_app

    bk.zuruecksetzen()
    app = _make_budgets_app(_fake_admin_payload(), MagicMock())
    antwort = TestClient(app).get("/budgets/tiers/export")
    assert antwort.status_code == 200
    assert "attachment" in antwort.headers["content-disposition"]
    assert BudgetTiers.model_validate(yaml.safe_load(antwort.text)) == BudgetTiers()
