"""Im Prompt einer Schüler:in steht keine Klasse — nur Fach und (eigene Zeile) Klassenstufe.

Der Block „Aktueller Unterricht" ist Text im Systemprompt. Seine erste Zeile nannte bis
07.12.2026 für alle den Anzeigenamen der Gruppe („Chemie, 8b") — so ging die Klasse einer
Schüler:in an den KI-Anbieter. Lehrkräfte behalten den Namen: Er unterscheidet Parallelklassen.
Plan: `Gruppenname-Schuelerprompt-Plan.md`.
"""
from datetime import date
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import pytest

from app.context import service
from app.db.models import Conversation, Group, Subject
from app.planning.student_context import CurrentTopic, TopicSlot

CHAT = uuid4()


class _Db:
    """`db.get(Modell, Kennung)` für genau eine Konversation, Gruppe und ein Fach."""

    def __init__(self, display_name=None, mit_fach=True):
        self._daten = {
            (Conversation, CHAT): SimpleNamespace(group_id=7),
            (Group, 7): SimpleNamespace(
                subject_id=3 if mit_fach else None, name="ch-8b", display_name=display_name,
                anzeigename=display_name or "ch-8b"),
            (Subject, 3): SimpleNamespace(name="Chemie"),
        }

    async def get(self, modell, kennung):
        return self._daten.get((modell, kennung))


_THEMA = CurrentTopic(vergangene=[TopicSlot(
    datum=date(2026, 12, 4), kategorie="unterricht", thema="Atombau", stundenziel=None,
    ue_titel=None, nachbereitet=True)])


async def _block(rollen, **db):
    async def _thema(*_a, **_k):
        return _THEMA

    async def _keine_arbeit(*_a, **_k):
        return None

    with patch("app.planning.student_context.get_current_topic", _thema), \
         patch("app.planning.student_context.get_exam_scope", _keine_arbeit):
        text, _ = await service._planning_block(_Db(**db), CHAT, rollen)
    return text


@pytest.mark.asyncio
async def test_schuelerin_bekommt_nur_das_fach():
    text = await _block(["student"], display_name="Chemie 8b")
    assert text.splitlines()[0] == "## Aktueller Unterricht (Chemie)"
    assert "8b" not in text


@pytest.mark.asyncio
async def test_schuelerin_ohne_fach_ohne_klammer():
    text = await _block(["student"], display_name="8b Projekt", mit_fach=False)
    assert text.splitlines()[0] == "## Aktueller Unterricht"
    assert "8b" not in text


@pytest.mark.asyncio
@pytest.mark.parametrize("rollen", [["teacher"], ["teacher", "admin"], ["student", "teacher"]])
async def test_lehrkraft_behaelt_den_gruppennamen(rollen):
    text = await _block(rollen, display_name="8b")
    assert text.splitlines()[0] == "## Aktueller Unterricht (Chemie, 8b)"


@pytest.mark.asyncio
async def test_ohne_rollen_gilt_der_strengere_fall():
    """Ein Aufrufer ohne Rollenangabe bekommt keine Klasse — lieber zu wenig als zu viel."""
    text = await _block([], display_name="Chemie 8b")
    assert "8b" not in text
