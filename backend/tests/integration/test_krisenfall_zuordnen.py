"""Integrationstests: Zuordnung eines Krisenfalls über die Datenbank (Päckchen BV, Schritt 4).

`identifizierung.zuordnen` gegen die Test-DB: nur mit offenem Auftrag, nur durch einen Admin,
nicht durch Beteiligte (F10), Audit ohne Namen. Erfordert TEST_DATABASE_URL.
"""

import json
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from sqlalchemy import select

from app.auth.pseudonym import pseudonymize
from app.crisis import identifizierung as ident
from app.db.models import (
    AuditLog,
    Conversation,
    ConversationAccessRequest,
    ConversationFlag,
    PseudonymAudit,
)

GEHEIM = "schulgeheimnis-test"
BETROFFEN = "lea.krise"
ADMIN = "ad" + "1" * 62
ZWEITER = "ad" + "2" * 62
TEAM = "fe" + "3" * 62


@pytest_asyncio.fixture
async def db(db_session, monkeypatch):
    async def _flush():
        await db_session.flush()
    monkeypatch.setattr(db_session, "commit", _flush)
    for pseudonym, rollen in ((ADMIN, ["teacher", "admin"]), (ZWEITER, ["teacher"]),
                              (TEAM, ["review", "admin"])):
        db_session.add(PseudonymAudit(pseudonym=pseudonym, role="teacher", roles=rollen))
    await db_session.flush()
    return db_session


async def _fall(db, *, auftrag=True, geoeffnet_von=TEAM):
    conv = Conversation(pseudonym=pseudonymize(BETROFFEN, GEHEIM), model_used="gpt-4o")
    db.add(conv)
    await db.flush()
    flag = ConversationFlag(conversation_id=conv.id, flag_source="auto_crisis",
                            flag_category="suizidalitaet", severity="alert", status="under_review")
    db.add(flag)
    await db.flush()
    jetzt = datetime.now(timezone.utc)
    req = ConversationAccessRequest(
        conversation_id=conv.id, flag_id=flag.id, requested_by=geoeffnet_von, status="approved",
        access_granted_until=jetzt + timedelta(hours=48),
        identification_requested_at=jetzt if auftrag else None,
        identification_requested_by_pseudonym=geoeffnet_von if auftrag else None,
    )
    db.add(req)
    await db.flush()
    return req


async def _zuordnen(db, req, namen, kennung=ADMIN[:12]):
    return await ident.zuordnen(db, ident.fall_nummer(req.id), kennung, namen, GEHEIM)


async def _protokoll(db):
    return (await db.execute(
        select(AuditLog).where(AuditLog.event_type == "crisis_identification_checked")
    )).scalars().all()


async def test_treffer_und_protokoll_ohne_namen(db):
    req = await _fall(db)
    namen = ["anna.a", BETROFFEN, "ben.b"]
    assert await _zuordnen(db, req, namen) == BETROFFEN

    [eintrag] = await _protokoll(db)
    assert eintrag.actor_pseudonym == ADMIN
    roh = json.dumps(eintrag.payload, default=str)
    assert BETROFFEN not in roh
    assert '"anzahl_geprueft": 3' in roh and '"treffer": true' in roh


async def test_kein_treffer_wird_auch_protokolliert(db):
    req = await _fall(db)
    assert await _zuordnen(db, req, ["anna.a"]) is None
    assert len(await _protokoll(db)) == 1


async def test_auftrag_bleibt_offen(db):
    """Erledigt meldet der Admin in der Plattform, nicht das Skript."""
    req = await _fall(db)
    await _zuordnen(db, req, [BETROFFEN])
    await db.refresh(req)
    assert req.identification_done_at is None


async def test_ohne_auftrag_keine_pruefung(db):
    req = await _fall(db, auftrag=False)
    with pytest.raises(ident.AuftragFehler) as exc:
        await _zuordnen(db, req, [BETROFFEN])
    assert exc.value.status == 404
    assert await _protokoll(db) == []


async def test_nur_admins(db):
    req = await _fall(db)
    with pytest.raises(ident.AuftragFehler) as exc:
        await _zuordnen(db, req, [BETROFFEN], kennung=ZWEITER[:12])
    assert exc.value.status == 403
    assert await _protokoll(db) == []


async def test_f10_nicht_wer_den_fall_geoeffnet_hat(db):
    """TEAM hat admin und review: öffnen ja, selbst zuordnen nein."""
    req = await _fall(db, geoeffnet_von=TEAM)
    with pytest.raises(ident.AuftragFehler) as exc:
        await _zuordnen(db, req, [BETROFFEN], kennung=TEAM[:12])
    assert exc.value.status == 403
    assert await _protokoll(db) == []


async def test_unbekannte_kennung(db):
    req = await _fall(db)
    with pytest.raises(ident.AuftragFehler) as exc:
        await _zuordnen(db, req, [BETROFFEN], kennung="ffffffffffff")
    assert exc.value.status == 404


async def test_leere_liste(db):
    req = await _fall(db)
    with pytest.raises(ident.AuftragFehler) as exc:
        await _zuordnen(db, req, [])
    assert exc.value.status == 422
