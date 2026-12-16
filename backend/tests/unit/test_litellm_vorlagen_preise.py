"""Wächter: Jedes Text-, System- und Embedding-Modell in den LiteLLM-Vorlagen trägt Preise.

Fehlt der Preis in `model_info`, meldet LiteLLM 0 Kosten: EUR-Budgets, 429-Enforcement und
Kostenstatistik laufen ins Leere, ohne dass etwas fehlschlägt. Bildmodelle sind ausgenommen:
Ihre Preise kommen aus `IMAGE_PRICES` über den Guardrail-Callback (`guardrails.bildpreise`),
nicht aus `model_info` (siehe `infra/litellm_config.example.yaml`).
"""
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[3]
VORLAGEN = [
    REPO / "infra" / "litellm_config.example.yaml",
    REPO / "infra" / "litellm_config.dev.example.yaml",
]


def _modelle(pfad: Path) -> list[dict]:
    daten = yaml.safe_load(pfad.read_text(encoding="utf-8")) or {}
    return daten.get("model_list") or []


def _ist_bildmodell(eintrag: dict) -> bool:
    mi = eintrag.get("model_info") or {}
    return mi.get("mode") == "image_generation" or eintrag.get("model_name", "").startswith("bild-")


@pytest.mark.parametrize("pfad", VORLAGEN, ids=lambda p: p.name)
def test_vorlage_hat_modelle(pfad: Path):
    assert _modelle(pfad), f"{pfad.name}: keine Modelle gefunden"


@pytest.mark.parametrize("pfad", VORLAGEN, ids=lambda p: p.name)
def test_text_und_embedding_modelle_haben_preise(pfad: Path):
    fehlend = []
    for eintrag in _modelle(pfad):
        if _ist_bildmodell(eintrag):
            continue
        mi = eintrag.get("model_info") or {}
        name = eintrag.get("model_name")
        if mi.get("input_cost_per_token") is None:
            fehlend.append(f"{name}: input_cost_per_token")
        if mi.get("mode") != "embedding" and mi.get("output_cost_per_token") is None:
            fehlend.append(f"{name}: output_cost_per_token")
    assert not fehlend, f"{pfad.name} ohne Preis: {fehlend}"
