"""Kontolöschung, Päckchen U: Pseudonym-Spalten, die bis 0.69 nicht mit dem Konto gingen.

Ein verlassenes Konto hinterlässt je eine Zeile in jeder Spalte; danach steht sein Pseudonym nur
noch dort, wo es mit Begründung bleibt (Krisen-Einsicht, U F5). Ein aktives Konto zur Gegenprobe.
Wie `test_cleanup_konto.py` gegen die echte Datenbank, mit Stichtag im Jahr 2000.
"""
import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

import pytest
import pytest_asyncio
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.models import (
    Assistant, BudgetGrant, ContextNode, Conversation, ConversationAccessAudit,
    ConversationAccessRequest, ConversationFlag, CurriculumSnapshot, PseudonymAudit, SiteConfig,
    SlotPlanSnapshot,
)

pytestmark = pytest.mark.asyncio

VERLASSEN = "verlassen-u"
AKTIV = "aktiv-u"
SCHUELERIN = "schuelerin-u"
STICHTAG = datetime(2000, 6, 1, tzinfo=timezone.utc)
LANGE_HER = datetime(1999, 1, 1, tzinfo=timezone.utc)
SITE_KEY = "test_u_text"


@pytest_asyncio.fixture
async def bestand(async_engine, seed_test_group):
    fabrik = async_sessionmaker(async_engine, class_=AsyncSession, expire_on_commit=False)
    jetzt = datetime.now(timezone.utc)
    ids: dict = {}
    async with fabrik() as db:
        db.add_all([
            PseudonymAudit(pseudonym=VERLASSEN, role="teacher", roles=["teacher"], last_login_at=LANGE_HER),
            PseudonymAudit(pseudonym=AKTIV, role="teacher", roles=["teacher"], last_login_at=jetzt),
            PseudonymAudit(pseudonym=SCHUELERIN, role="student", roles=["student"], last_login_at=jetzt),
        ])
        await db.flush()

        def assistent(name, wer, scope, **extra):
            return Assistant(name=name, system_prompt="x", model="m", created_by=wer,
                             scope=scope, **extra)

        privat = assistent("U privat", VERLASSEN, "private")
        geteilt = assistent("U geteilt", VERLASSEN, "teachers", updated_by_pseudonym=VERLASSEN)
        fremd = assistent("U fremd", AKTIV, "teachers", updated_by_pseudonym=VERLASSEN)
        db.add_all([privat, geteilt, fremd])
        await db.flush()
        fremd.fallbacks = [privat.id, geteilt.id]

        db.add_all([
            BudgetGrant(pseudonym=AKTIV, schuljahr="2026/27", betrag_usd=1, grund="U", erstellt_von=VERLASSEN),
            BudgetGrant(pseudonym=AKTIV, schuljahr="2026/27", betrag_usd=1, grund="U fremd", erstellt_von=AKTIV),
            SlotPlanSnapshot(group_id=seed_test_group, reason="manual", payload={"slots": []}, created_by=VERLASSEN),
            SiteConfig(key=SITE_KEY, value="Text", updated_by=VERLASSEN),
        ])
        cur = ContextNode(category="knowledge", content_type="curriculum", title="U Curriculum",
                          status="active", read_scope="school", write_scope="private", owner_pseudonym=AKTIV)
        db.add(cur)
        await db.flush()
        db.add(CurriculumSnapshot(curriculum_id=cur.id, reason="editor", payload={"knoten": []},
                                  created_by=VERLASSEN))

        # Krisen-Einsicht: Die verlassene Lehrkraft hat in den Chat einer Schülerin gesehen.
        konv = Conversation(id=uuid.uuid4(), pseudonym=SCHUELERIN, model_used="m")
        db.add(konv)
        await db.flush()
        flag = ConversationFlag(conversation_id=konv.id, flag_source="manual_admin", flag_category="test",
                                severity="info")
        db.add(flag)
        await db.flush()
        antrag = ConversationAccessRequest(conversation_id=konv.id, flag_id=flag.id, requested_by=VERLASSEN,
                                           coreviewer=AKTIV)
        db.add(antrag)
        await db.flush()
        db.add(ConversationAccessAudit(access_request_id=antrag.id, viewer=VERLASSEN, action="view"))
        await db.commit()
        ids.update(privat=privat.id, geteilt=geteilt.id, fremd=fremd.id, cur=cur.id, konv=konv.id,
                   antrag=antrag.id)
    yield ids
    async with fabrik() as db:
        await db.execute(sa.delete(Assistant).where(Assistant.name.like("U %")))
        await db.execute(sa.delete(BudgetGrant).where(BudgetGrant.grund.like("U%")))
        await db.execute(sa.delete(SlotPlanSnapshot).where(SlotPlanSnapshot.group_id == seed_test_group,
                                                           SlotPlanSnapshot.reason == "manual"))
        await db.execute(sa.delete(SiteConfig).where(SiteConfig.key == SITE_KEY))
        await db.execute(sa.delete(ContextNode).where(ContextNode.id == ids["cur"]))  # Stand per Cascade
        await db.execute(sa.delete(Conversation).where(Conversation.id == ids["konv"]))
        await db.execute(sa.delete(PseudonymAudit).where(
            PseudonymAudit.pseudonym.in_([VERLASSEN, AKTIV, SCHUELERIN])))
        await db.commit()


@pytest_asyncio.fixture
async def gelaufen(async_engine, bestand):
    from app.crons.cleanup_service import cleanup_inactive_accounts

    with patch("app.crons.cleanup_service.LiteLLMClient") as klient:
        klient.return_value.delete_user = AsyncMock()
        klient.return_value.delete_key = AsyncMock()
        klient.return_value.delete_customer = AsyncMock()
        klient.return_value.close = AsyncMock()
        fabrik = async_sessionmaker(async_engine, expire_on_commit=False)
        async with fabrik() as db:
            stats = await cleanup_inactive_accounts(db, now=STICHTAG)
    assert stats.deleted_local == 1, "Genau das verlassene Konto sollte gelöscht werden"
    assert stats.errors == 0
    # F8′: auch die Endnutzer:in des Proxys (`/customer/delete`)
    klient.return_value.delete_customer.assert_awaited_once_with(VERLASSEN)
    assert stats.litellm_customer_delete_ok == 1
    return bestand


async def _eins(async_engine, sql, **werte):
    async with async_engine.connect() as conn:
        return (await conn.execute(sa.text(sql), werte)).all()


async def test_privater_assistent_geht_und_verschwindet_aus_fremden_rueckfall_listen(async_engine, gelaufen):
    assert await _eins(async_engine, "SELECT 1 FROM assistants WHERE id = :i", i=gelaufen["privat"]) == []
    (fallbacks,), = await _eins(async_engine, "SELECT fallbacks FROM assistants WHERE id = :i", i=gelaufen["fremd"])
    assert list(fallbacks) == [gelaufen["geteilt"]]


async def test_geteilter_assistent_bleibt_ohne_eigentuemerin(async_engine, gelaufen):
    zeilen = await _eins(async_engine, "SELECT created_by, updated_by_pseudonym FROM assistants WHERE id = :i",
                         i=gelaufen["geteilt"])
    assert zeilen == [(None, None)]


async def test_fremder_assistent_verliert_nur_die_bearbeitungsspur(async_engine, gelaufen):
    zeilen = await _eins(async_engine, "SELECT created_by, updated_by_pseudonym FROM assistants WHERE id = :i",
                         i=gelaufen["fremd"])
    assert zeilen == [(AKTIV, None)]


async def test_zuschlag_bleibt_ohne_vergebende_person(async_engine, gelaufen):
    zeilen = dict(await _eins(async_engine,
                              "SELECT grund, erstellt_von FROM budget_grants WHERE grund LIKE 'U%'"))
    assert zeilen == {"U": None, "U fremd": AKTIV}


async def test_staende_und_site_text_bleiben_ohne_pseudonym(async_engine, gelaufen):
    assert await _eins(async_engine, "SELECT created_by FROM slot_plan_snapshots WHERE reason = 'manual' "
                                     "AND payload = '{\"slots\": []}'::jsonb") == [(None,)]
    assert await _eins(async_engine, "SELECT created_by FROM curriculum_snapshots WHERE curriculum_id = :c",
                       c=gelaufen["cur"]) == [(None,)]
    assert await _eins(async_engine, "SELECT value, updated_by FROM site_config WHERE key = :k",
                       k=SITE_KEY) == [("Text", None)]


async def test_krisen_einsicht_bleibt_bewusst(async_engine, gelaufen):
    """U, F5: Wer in den Chat eines Kindes gesehen hat, bleibt nachvollziehbar."""
    assert await _eins(async_engine, "SELECT requested_by, coreviewer FROM conversation_access_requests "
                                     "WHERE id = :i", i=gelaufen["antrag"]) == [(VERLASSEN, AKTIV)]
    assert await _eins(async_engine, "SELECT viewer FROM conversation_access_audit WHERE access_request_id = :i",
                       i=gelaufen["antrag"]) == [(VERLASSEN,)]


async def test_sonst_steht_das_pseudonym_nirgends_mehr(async_engine, gelaufen):
    """Die Zusage des Päckchens: jede Pseudonym-Spalte aus dem Wächter, außer den Ausnahmen."""
    from tests.unit.test_pseudonym_deletion_coverage import BEHALTEN, ENTSCHEIDUNG

    reste = []
    for schluessel, (art, _) in ENTSCHEIDUNG.items():
        if art == BEHALTEN:
            continue
        tabelle, spalte = schluessel.split(".")
        (n,), = await _eins(async_engine, f"SELECT count(*) FROM {tabelle} WHERE {spalte} = :p", p=VERLASSEN)
        if n:
            reste.append(f"{schluessel}: {n}")
    assert reste == []


async def test_verwaltung_filtert_assistenten_ohne_eigentuemerin(test_client, auth_headers, async_engine):
    """Schritt 4: `/admin/assistants?ohne_eigentuemerin=true` zeigt, was die Löschung hinterließ."""
    fabrik = async_sessionmaker(async_engine, class_=AsyncSession, expire_on_commit=False)
    async with fabrik() as db:
        db.add_all([Assistant(name="U waise", system_prompt="x", model="m", scope="teachers", created_by=None),
                    Assistant(name="U mit", system_prompt="x", model="m", scope="teachers", created_by=AKTIV)])
        await db.commit()
    try:
        resp = await test_client.get("/admin/assistants", params={"ohne_eigentuemerin": "true", "limit": 500},
                                     headers=auth_headers)
        assert resp.status_code == 200, resp.text
        namen = {a["name"] for a in resp.json()["items"]}
        assert "U waise" in namen and "U mit" not in namen
        assert all(a["created_by"] is None for a in resp.json()["items"])
    finally:
        async with fabrik() as db:
            await db.execute(sa.delete(Assistant).where(Assistant.name.in_(["U waise", "U mit"])))
            await db.commit()
