"""Abgleich der Hilfe in den Kontextspeicher (Päckchen BI, 0.69, F4 a).

Mit einer kleinen Hilfe im temporären Verzeichnis statt `docs/user`: Die Zählungen hängen dann
nicht am Stand der echten Seiten. Der Abgleich committet selbst; die Fixture räumt die Knoten
danach weg, damit sie keinem anderen Test in die Zählung geraten.
"""
import pytest
import pytest_asyncio
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.context.hilfe_abgleich import TYP, abgleichen
from app.db.models import ContextNode

pytestmark = pytest.mark.asyncio

YAML = """\
- {gruppe: Test, label: Übersicht, slug: '', file: README}
- {gruppe: Test, label: Chat nutzen, slug: chat, file: chat}
- {gruppe: Test, label: Schulcurriculum, slug: curriculum, file: curriculum, fuer: teacher}
- {gruppe: Test, label: Inhaltsrichtlinien, slug: guardrails, file: guardrails, fuer: admin, geschuetzt: true}
"""
SEITEN = {
    "README": "# Hilfe\n\nWillkommen.\n\n## Inhaltsverzeichnis\n\n- Chat\n",
    "chat": ("# Den Chat nutzen\n\n## Modell wechseln\n\nOben rechts.\n\n"
             "## Bevorzugte Modelle (nur Lehrkräfte)\n\nIm Profil.\n"),
    "curriculum": "# Schulcurriculum\n\n## Ein Curriculum anlegen\n\nÜber Neu.\n",
    "guardrails": "# Guardrails\n\n## Was sind Guardrails?\n\nGeheim.\n",
}


@pytest.fixture
def hilfe_dir(tmp_path):
    (tmp_path / "hilfe.yaml").write_text(YAML, encoding="utf-8")
    for name, text in SEITEN.items():
        (tmp_path / f"{name}.md").write_text(text, encoding="utf-8")
    return tmp_path


@pytest_asyncio.fixture
async def sitzungen(async_engine):
    fabrik = async_sessionmaker(async_engine, class_=AsyncSession, expire_on_commit=False)
    yield fabrik
    async with fabrik() as db:
        await db.execute(sa.delete(ContextNode).where(ContextNode.content_type == TYP))
        await db.commit()


async def _knoten(fabrik) -> dict[str, ContextNode]:
    async with fabrik() as db:
        zeilen = (await db.execute(
            sa.select(ContextNode).where(ContextNode.content_type == TYP))).scalars().all()
        return {n.metadata_["schluessel"]: n for n in zeilen}


async def _lauf(fabrik, verzeichnis):
    async with fabrik() as db:
        return await abgleichen(db, verzeichnis, einbetten=False)


async def test_erster_lauf_legt_an_ohne_geschuetzte_seite_und_verzeichnis(sitzungen, hilfe_dir):
    e = await _lauf(sitzungen, hilfe_dir)
    assert (e.neu, e.geaendert, e.archiviert) == (4, 0, 0)
    k = await _knoten(sitzungen)
    assert set(k) == {"#", "chat#modell-wechseln", "chat#bevorzugte-modelle-nur-lehrkräfte",
                      "curriculum#ein-curriculum-anlegen"}
    m = k["chat#modell-wechseln"]
    assert m.title == "Den Chat nutzen › Modell wechseln" and m.content == "Oben rechts."
    assert m.category == "document" and m.status == "active"
    assert (m.read_scope, m.write_scope) == ("global", "global")
    assert m.metadata_["pfad"] == "/help/chat#modell-wechseln"
    assert m.metadata_["rolle"] == "alle"
    assert k["chat#bevorzugte-modelle-nur-lehrkräfte"].metadata_["rolle"] == "teacher"
    assert k["curriculum#ein-curriculum-anlegen"].metadata_["rolle"] == "teacher"
    assert k["#"].metadata_["pfad"] == "/help"


async def test_zweiter_lauf_ohne_aenderung_schreibt_nichts(sitzungen, hilfe_dir):
    await _lauf(sitzungen, hilfe_dir)
    vorher = {s: n.updated_at for s, n in (await _knoten(sitzungen)).items()}
    e = await _lauf(sitzungen, hilfe_dir)
    assert (e.neu, e.geaendert, e.archiviert, e.gleich) == (0, 0, 0, 4)
    assert {s: n.updated_at for s, n in (await _knoten(sitzungen)).items()} == vorher


async def test_geaendert_verschwunden_und_wiedergekehrt(sitzungen, hilfe_dir):
    await _lauf(sitzungen, hilfe_dir)
    ids = {s: n.id for s, n in (await _knoten(sitzungen)).items()}

    (hilfe_dir / "chat.md").write_text("# Den Chat nutzen\n\n## Modell wechseln\n\nOben links.\n",
                                       encoding="utf-8")
    e = await _lauf(sitzungen, hilfe_dir)
    assert (e.neu, e.geaendert, e.archiviert) == (0, 1, 1)
    k = await _knoten(sitzungen)
    assert k["chat#modell-wechseln"].content == "Oben links."
    assert k["chat#modell-wechseln"].id == ids["chat#modell-wechseln"]   # derselbe Knoten
    weg = k["chat#bevorzugte-modelle-nur-lehrkräfte"]
    assert weg.status == "archived" and weg.archived_at is not None

    (hilfe_dir / "chat.md").write_text(SEITEN["chat"], encoding="utf-8")
    e = await _lauf(sitzungen, hilfe_dir)
    assert (e.neu, e.geaendert, e.archiviert) == (0, 2, 0)
    zurueck = (await _knoten(sitzungen))["chat#bevorzugte-modelle-nur-lehrkräfte"]
    assert zurueck.status == "active" and zurueck.archived_at is None
    assert zurueck.id == ids["chat#bevorzugte-modelle-nur-lehrkräfte"]


async def test_geaenderter_abschnitt_verliert_seinen_vektor(sitzungen, hilfe_dir):
    from app.config import settings

    await _lauf(sitzungen, hilfe_dir)
    async with sitzungen() as db:
        await db.execute(sa.update(ContextNode).where(ContextNode.content_type == TYP)
                         .values(embedding=[0.1] * settings.embedding_dimensions))
        await db.commit()
    (hilfe_dir / "curriculum.md").write_text("# Schulcurriculum\n\n## Ein Curriculum anlegen\n\nNeu.\n",
                                             encoding="utf-8")
    await _lauf(sitzungen, hilfe_dir)
    k = await _knoten(sitzungen)
    assert k["curriculum#ein-curriculum-anlegen"].embedding is None
    assert k["chat#modell-wechseln"].embedding is not None


async def test_ohne_hilfe_yaml_wird_nichts_archiviert(sitzungen, hilfe_dir, tmp_path_factory):
    await _lauf(sitzungen, hilfe_dir)
    e = await _lauf(sitzungen, tmp_path_factory.mktemp("leer"))
    assert e.uebersprungen and "fehlt" in e.uebersprungen
    assert {n.status for n in (await _knoten(sitzungen)).values()} == {"active"}


async def test_einbetten_holt_vektoren_ueber_den_backfill(sitzungen, hilfe_dir, monkeypatch):
    """Mit `einbetten` läuft der Backfill für den Typ — hier mit falschem Embedding-Dienst."""
    from app.config import settings
    from app.context import embedding

    monkeypatch.setattr(settings, "embeddings_enabled", True)

    async def falsch(texte):
        return embedding.EmbeddingStapel(
            vektoren=[[0.2] * settings.embedding_dimensions for _ in texte], tokens=1)

    monkeypatch.setattr("app.crons.embedding_backfill_service.generate_embeddings", falsch)
    async with sitzungen() as db:
        e = await abgleichen(db, hilfe_dir)
    assert e.eingebettet == 4
    assert all(n.embedding is not None for n in (await _knoten(sitzungen)).values())


async def test_allgemeine_schreibwege_weisen_den_typ_ab():
    from fastapi import HTTPException

    from app.context.verlaufsplan import pruefe_eigener_weg

    with pytest.raises(HTTPException) as fehler:
        pruefe_eigener_weg(TYP)
    assert fehler.value.status_code == 422
    assert "Hilfeseiten" in fehler.value.detail
