"""Integrationstests: Aufträge zur Identifizierung für Admins (Päckchen BV, Schritt 3).

Liste, Zähler, Erledigen, F10 und die Suche nach der Fall-Nummer gegen die Test-DB.
Erfordert TEST_DATABASE_URL.
"""

from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from fastapi import HTTPException
from sqlalchemy import select

from app.api.admin.flags import (
    Erledigt,
    anzahl_offener_auftraege,
    auftrag_erledigt,
    offene_auftraege,
)
from app.auth.jwt import JwtPayload
from app.crisis.identifizierung import AuftragFehler, fall_nummer, finde_offenen_auftrag
from app.db.models import AuditLog, Conversation, ConversationAccessRequest, ConversationFlag

TEAM = "team-pseudo"
ADMIN = JwtPayload(sub="admin-pseudo", roles=["teacher", "admin"], grade=None, jti="j", iat=1, exp=9999999999)


@pytest_asyncio.fixture
async def db(db_session, monkeypatch):
    async def _flush():
        await db_session.flush()
    monkeypatch.setattr(db_session, "commit", _flush)
    return db_session


async def _einsicht(db, *, auftrag=True, geoeffnet_von=TEAM, beauftragt_von=TEAM):
    conv = Conversation(pseudonym="betroffen", model_used="gpt-4o")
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
        identification_requested_by_pseudonym=beauftragt_von if auftrag else None,
    )
    db.add(req)
    await db.flush()
    return req


async def _erledigen(db, req, wer=ADMIN, ergebnis="treffer"):
    return await auftrag_erledigt(request_id=req.id, body=Erledigt(ergebnis=ergebnis), db=db,
                                  current_user=wer)


async def test_liste_und_zaehler_nur_offene(db):
    offen = await _einsicht(db)
    await _einsicht(db, auftrag=False)
    vorher = (await anzahl_offener_auftraege(db=db, _=ADMIN)).count
    liste = await offene_auftraege(db=db, _=ADMIN)
    eintrag = next(a for a in liste.items if a.id == offen.id)
    assert eintrag.fall_nummer == fall_nummer(offen.id)
    # Ohne Inhalt, Kategorie, Pseudonym
    assert set(eintrag.model_dump()) == {"id", "fall_nummer", "erteilt_am"}

    await _erledigen(db, offen)
    assert (await anzahl_offener_auftraege(db=db, _=ADMIN)).count == vorher - 1


async def test_erledigen_haelt_ergebnis_fest(db):
    req = await _einsicht(db)
    await _erledigen(db, req, ergebnis="kein_treffer")
    await db.refresh(req)
    assert req.identification_result == "kein_treffer"
    assert req.identification_done_by_pseudonym == ADMIN.sub
    ereignisse = (await db.execute(
        select(AuditLog).where(AuditLog.event_type == "crisis_identification_done")
    )).scalars().all()
    assert len(ereignisse) == 1


async def test_zweimal_erledigen_409(db):
    req = await _einsicht(db)
    await _erledigen(db, req)
    with pytest.raises(HTTPException) as exc:
        await _erledigen(db, req)
    assert exc.value.status_code == 409


async def test_ohne_auftrag_409(db):
    req = await _einsicht(db, auftrag=False)
    with pytest.raises(HTTPException) as exc:
        await _erledigen(db, req)
    assert exc.value.status_code == 409


@pytest.mark.parametrize("rolle", ["geoeffnet", "beauftragt"])
async def test_f10_nicht_die_beteiligte_person(db, rolle):
    """Wer admin und review hat, erledigt den eigenen Fall nicht."""
    felder = {"geoeffnet_von": ADMIN.sub} if rolle == "geoeffnet" else {"beauftragt_von": ADMIN.sub}
    req = await _einsicht(db, **felder)
    with pytest.raises(HTTPException) as exc:
        await _erledigen(db, req)
    assert exc.value.status_code == 403
    await db.refresh(req)
    assert req.identification_done_at is None


async def test_fall_nummer_findet_den_offenen_auftrag(db):
    req = await _einsicht(db)
    nummer = fall_nummer(req.id)
    assert (await finde_offenen_auftrag(db, nummer.upper())).id == req.id
    assert (await finde_offenen_auftrag(db, str(req.id))).id == req.id


async def test_fall_nummer_ohne_offenen_auftrag(db):
    req = await _einsicht(db, auftrag=False)
    with pytest.raises(AuftragFehler) as exc:
        await finde_offenen_auftrag(db, fall_nummer(req.id))
    assert exc.value.status == 404


@pytest.mark.parametrize("eingabe", ["abc", "zzzzzzzz"])
async def test_fall_nummer_ungueltig(db, eingabe):
    with pytest.raises(AuftragFehler) as exc:
        await finde_offenen_auftrag(db, eingabe)
    assert exc.value.status == 422
