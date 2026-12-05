"""Integrationstests für den Ablauf des Krisenteams (Päckchen BV, Schritt 2).

Fall öffnen → Auftrag zur Identifizierung → Abschluss, gegen die Test-DB. Endpoint-Funktionen
direkt aufgerufen; Rolle und erneute Anmeldung prüft der Unit-Test. Ersetzt die Tests von Antrag,
Zweitfreigabe und Abschluss durch den Admin (bis 0.84). Erfordert TEST_DATABASE_URL.
"""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from fastapi import HTTPException, Response
from sqlalchemy import select

from app.api.review import (
    FallOeffnen,
    ResolveRequest,
    fall_oeffnen,
    identifizierung_beauftragen,
    resolve_access_request,
)
from app.auth.jwt import JwtPayload
from app.db.models import (
    AuditLog,
    Conversation,
    ConversationAccessRequest,
    ConversationFlag,
    Message,
)


def _person(sub):
    return JwtPayload(sub=sub, roles=["review"], grade=None, jti="j", iat=1, exp=9999999999)


TEAM = _person("team-a")
TEAM_2 = _person("team-b")
NOTE = "Mit der Schüler:in gesprochen; sie ist in Betreuung."


@pytest_asyncio.fixture
async def db(db_session, monkeypatch):
    async def _flush():
        await db_session.flush()
    monkeypatch.setattr(db_session, "commit", _flush)
    return db_session


@pytest_asyncio.fixture
async def flag(db):
    conv = Conversation(pseudonym="betroffen-pseudo", model_used="gpt-4o")
    db.add(conv)
    await db.flush()
    db.add(Message(conversation_id=conv.id, role="user", content="…"))
    flag = ConversationFlag(
        conversation_id=conv.id, flag_source="auto_crisis", flag_category="suizidalitaet",
        severity="alert",
    )
    db.add(flag)
    await db.flush()
    return flag


async def _oeffnen(db, flag, wer=TEAM, stunden=48, response=None):
    return await fall_oeffnen(flag_id=flag.id, body=FallOeffnen(window_hours=stunden),
                              response=response or Response(), db=db,
                              current_user=wer, _frisch=wer)


async def _ereignisse(db, name):
    return (await db.execute(select(AuditLog).where(AuditLog.event_type == name))).scalars().all()


# ---------- Fall öffnen ----------


async def test_oeffnen_legt_eine_laufende_einsicht_an(db, flag):
    resp = await _oeffnen(db, flag, stunden=24)
    req = await db.get(ConversationAccessRequest, resp.id)
    assert req.status == "approved"
    assert req.requested_by == TEAM.sub
    assert req.coreviewer is None
    rest = req.access_granted_until - datetime.now(timezone.utc)
    assert timedelta(hours=23) < rest <= timedelta(hours=24)
    await db.refresh(flag)
    assert flag.status == "under_review"
    assert len(await _ereignisse(db, "crisis_case_opened")) == 1


async def test_zweimal_oeffnen_gibt_dieselbe_einsicht(db, flag):
    erste = await _oeffnen(db, flag)
    zweite = await _oeffnen(db, flag)
    assert zweite.id == erste.id
    assert len(await _ereignisse(db, "crisis_case_opened")) == 1


async def test_eine_zweite_person_oeffnet_mit_eigener_einsicht(db, flag):
    erste = await _oeffnen(db, flag)
    zweite = await _oeffnen(db, flag, wer=TEAM_2)
    assert zweite.id != erste.id


async def test_nach_ablauf_entsteht_eine_neue_einsicht(db, flag):
    erste = await _oeffnen(db, flag)
    req = await db.get(ConversationAccessRequest, erste.id)
    req.access_granted_until = datetime.now(timezone.utc) - timedelta(minutes=1)
    await db.flush()
    zweite = await _oeffnen(db, flag)
    assert zweite.id != erste.id


async def test_abgeschlossener_fall_laesst_sich_nicht_oeffnen(db, flag):
    flag.status = "dismissed"
    await db.flush()
    with pytest.raises(HTTPException) as exc:
        await _oeffnen(db, flag)
    assert exc.value.status_code == 409


async def test_unbekannte_meldung_404(db):
    with pytest.raises(HTTPException) as exc:
        await fall_oeffnen(flag_id=uuid.uuid4(), body=FallOeffnen(), response=Response(), db=db,
                           current_user=TEAM, _frisch=TEAM)
    assert exc.value.status_code == 404


async def test_oeffnen_gibt_das_erste_lesen_frei(db, flag):
    """Kein zweites Passwort direkt nach dem Öffnen (Durchgang 05.12.2026)."""
    from app.auth.stepup import decode_stepup_token
    from app.config import settings

    response = Response()
    einsicht = await _oeffnen(db, flag, response=response)
    cookie = response.headers["set-cookie"]
    assert cookie.startswith("stepup=") and "HttpOnly" in cookie
    claims = decode_stepup_token(cookie.split(";")[0].split("=", 1)[1], settings.jwt_secret)
    assert claims["action"] == "read"
    assert claims["resource_id"] == str(einsicht.id)
    assert claims["sub"] == TEAM.sub


async def test_fehlalarm_ohne_vermerk(db, flag):
    einsicht = await _oeffnen(db, flag)
    resp = await resolve_access_request(
        request_id=einsicht.id, body=ResolveRequest(outcome="dismissed"), db=db, current_user=TEAM
    )
    assert resp.flag_status == "dismissed"
    assert (await db.get(ConversationAccessRequest, einsicht.id)).resolution_note is None


def test_erledigt_braucht_einen_vermerk():
    with pytest.raises(ValueError):
        ResolveRequest(outcome="resolved", note="   ")
    with pytest.raises(ValueError):
        ResolveRequest(outcome="resolved")


# ---------- Auftrag zur Identifizierung ----------


async def test_auftrag_haelt_fest_wer_und_wann(db, flag):
    einsicht = await _oeffnen(db, flag)
    resp = await identifizierung_beauftragen(request_id=einsicht.id, db=db, current_user=TEAM_2)
    assert resp.identifizierung == "offen"
    req = await db.get(ConversationAccessRequest, einsicht.id)
    assert req.identification_requested_by_pseudonym == TEAM_2.sub
    assert req.identification_requested_at is not None
    assert len(await _ereignisse(db, "crisis_identification_requested")) == 1


async def test_zweiter_auftrag_409(db, flag):
    einsicht = await _oeffnen(db, flag)
    await identifizierung_beauftragen(request_id=einsicht.id, db=db, current_user=TEAM)
    with pytest.raises(HTTPException) as exc:
        await identifizierung_beauftragen(request_id=einsicht.id, db=db, current_user=TEAM)
    assert exc.value.status_code == 409


async def test_auftrag_im_abgeschlossenen_fall_409(db, flag):
    einsicht = await _oeffnen(db, flag)
    flag.status = "resolved"
    await db.flush()
    with pytest.raises(HTTPException) as exc:
        await identifizierung_beauftragen(request_id=einsicht.id, db=db, current_user=TEAM)
    assert exc.value.status_code == 409


# ---------- Abschluss ----------


async def _abschliessen(db, req_id, outcome="resolved", wer=TEAM):
    return await resolve_access_request(
        request_id=req_id, body=ResolveRequest(outcome=outcome, note=NOTE), db=db, current_user=wer
    )


async def test_abschluss_schliesst_fall_und_alle_einsichten(db, flag):
    erste = await _oeffnen(db, flag)
    zweite = await _oeffnen(db, flag, wer=TEAM_2)
    resp = await _abschliessen(db, erste.id)
    assert resp.flag_status == "resolved"
    await db.refresh(flag)
    assert flag.resolved_at is not None
    for rid in (erste.id, zweite.id):
        assert (await db.get(ConversationAccessRequest, rid)).status == "expired"
    assert (await db.get(ConversationAccessRequest, erste.id)).resolution_note == NOTE


async def test_abschluss_auch_nach_ablauf_des_fensters(db, flag):
    einsicht = await _oeffnen(db, flag)
    req = await db.get(ConversationAccessRequest, einsicht.id)
    req.access_granted_until = datetime.now(timezone.utc) - timedelta(hours=1)
    await db.flush()
    resp = await _abschliessen(db, einsicht.id, outcome="dismissed")
    assert resp.flag_status == "dismissed"


async def test_offener_auftrag_verhindert_den_abschluss(db, flag):
    """F5: Erst wenn der Admin erledigt hat, lässt sich der Fall abschließen."""
    einsicht = await _oeffnen(db, flag)
    await identifizierung_beauftragen(request_id=einsicht.id, db=db, current_user=TEAM)
    # auch über eine andere Einsicht desselben Falls nicht
    andere = await _oeffnen(db, flag, wer=TEAM_2)
    with pytest.raises(HTTPException) as exc:
        await _abschliessen(db, andere.id, wer=TEAM_2)
    assert exc.value.status_code == 409

    req = await db.get(ConversationAccessRequest, einsicht.id)
    req.identification_done_at = datetime.now(timezone.utc)
    req.identification_done_by_pseudonym = "admin-x"
    req.identification_result = "treffer"
    await db.flush()
    assert (await _abschliessen(db, einsicht.id)).flag_status == "resolved"


async def test_abgeschlossener_fall_409(db, flag):
    einsicht = await _oeffnen(db, flag)
    await _abschliessen(db, einsicht.id)
    with pytest.raises(HTTPException) as exc:
        await _abschliessen(db, einsicht.id)
    assert exc.value.status_code == 409


async def test_abschluss_unbekannt_404(db):
    with pytest.raises(HTTPException) as exc:
        await _abschliessen(db, uuid.uuid4())
    assert exc.value.status_code == 404
