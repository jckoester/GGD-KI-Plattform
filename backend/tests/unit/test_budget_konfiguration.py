"""Budget-Stufen als Modell (BY, Stufe B, Schritt 4).

Die Vorgaben im Modell sind die Werte aus `config/budget_tiers.example.yaml`. Weicht eine der
beiden Quellen ab, merkt das dieser Test — sonst rechnet eine Frische Installation mit anderen
Zahlen als die Vorlage ausweist.
"""

from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from app.budget import konfiguration as bk_budget
from app.budget.konfiguration import BudgetTiers, aktuell
from app.budget.tiers import _load_budget_tiers
from app.core import betreiber_konfiguration as bk

VORLAGE = Path(__file__).resolve().parents[3] / "config" / "budget_tiers.example.yaml"


@pytest.fixture(autouse=True)
def _ohne_prozesswert():
    bk.zuruecksetzen()
    yield
    bk.zuruecksetzen()


def test_vorgaben_stimmen_mit_der_vorlage_ueberein():
    vorlage = yaml.safe_load(VORLAGE.read_text(encoding="utf-8"))
    vorgaben = BudgetTiers().model_dump()

    assert vorgaben["einheiten_je_euro"] == vorlage["einheiten_je_euro"]
    assert vorgaben["vorsprung_wochen"] == vorlage["vorsprung_wochen"]
    assert vorgaben["nachschlag"] == vorlage["nachschlag"]
    assert vorgaben["system_anteil"] == vorlage["system_anteil"]
    assert vorgaben["reserve_wochen"] == vorlage["reserve_wochen"]
    assert {k: v["wochenbudget_eur"] for k, v in vorgaben["grades"].items()} == {
        k: v["wochenbudget_eur"] for k, v in vorlage["grades"].items()
    }
    assert vorgaben["roles"] == {"teacher": {"wochenbudget_eur": vorlage["roles"]["teacher"]["wochenbudget_eur"]}}


def test_ohne_zeile_gelten_die_vorgaben():
    assert aktuell() == BudgetTiers()


def test_lesen_liefert_den_wert_des_prozesses():
    geladen = BudgetTiers.model_validate({"vorsprung_wochen": 3, "grades": {10: {"wochenbudget_eur": 9.5}}})
    bk._werte[bk_budget.BEREICH_NAME] = geladen

    werte = _load_budget_tiers()
    assert werte["vorsprung_wochen"] == 3
    assert werte["grades"][10] == {"wochenbudget_eur": 9.5}


def test_altes_monatsmodell_wird_abgelehnt():
    """Eine Stufe nur mit `max_budget_eur` (Monatsmodell) ist keine gültige Zeile."""
    with pytest.raises(ValidationError):
        BudgetTiers.model_validate({"grades": {5: {"max_budget_eur": 1.0}}})


def test_tippfehler_im_schluessel_wird_abgelehnt():
    with pytest.raises(ValidationError):
        BudgetTiers.model_validate({"vorsprung_woche": 3})


@pytest.mark.parametrize("daten", [
    {"grades": {5: {"wochenbudget_eur": -0.1}}},
    {"vorsprung_wochen": 0},
    {"system_anteil": 1.5},
    {"nachschlag": {"schwelle_anteil": 0}},
])
def test_unsinnige_werte_werden_abgelehnt(daten):
    with pytest.raises(ValidationError):
        BudgetTiers.model_validate(daten)
