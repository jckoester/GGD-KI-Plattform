"""Alembic 0115 (Päckchen U, F3): `owner_pseudonym` verschwindet aus den Ständen des Curriculums."""
import importlib.util
from pathlib import Path

import pytest
import sqlalchemy as sa

from app.db.models import ContextNode, CurriculumSnapshot

pytestmark = pytest.mark.asyncio

_PFAD = Path(__file__).resolve().parents[2] / "alembic" / "versions" / "0115_kontoloeschung_pseudonyme.py"
_spec = importlib.util.spec_from_file_location("migration_0115", _PFAD)
migration = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(migration)


async def test_pseudonym_faellt_der_rest_bleibt(db_session):
    cur = ContextNode(category="knowledge", content_type="curriculum", title="M0115", status="active",
                      read_scope="school", write_scope="private", owner_pseudonym="wer")
    db_session.add(cur)
    await db_session.flush()
    voll = CurriculumSnapshot(curriculum_id=cur.id, reason="editor", payload={
        "knoten": [{"id": "a", "title": "A", "owner_pseudonym": "wer"},
                   {"id": "b", "title": "B", "owner_pseudonym": None}],
        "kanten": [{"from": "b", "to": "a", "relation": "part_of"}]})
    leer = CurriculumSnapshot(curriculum_id=cur.id, reason="editor", payload={"knoten": [], "kanten": []})
    db_session.add_all([voll, leer])
    await db_session.flush()

    await db_session.execute(sa.text(migration.STAENDE_OHNE_EIGENTUEMERIN))
    for s in (voll, leer):
        await db_session.refresh(s)
    assert voll.payload["knoten"] == [{"id": "a", "title": "A"}, {"id": "b", "title": "B"}]
    assert voll.payload["kanten"] == [{"from": "b", "to": "a", "relation": "part_of"}]
    assert leer.payload == {"knoten": [], "kanten": []}      # ohne Pseudonym nicht angefasst
