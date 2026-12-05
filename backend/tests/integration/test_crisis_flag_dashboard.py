"""Integrationstest für die Meldungen des Krisenteams (bis 0.84 Admin-Dashboard).

Prüft die echte Query (Pseudonym-Join, Einsichten je Fall, Auftrag zur Identifizierung,
Status-/Severity-/Kategorie-Filter, Pagination) gegen die Test-DB. Die Endpoint-Funktion wird
direkt aufgerufen (die Rolle prüft der Unit-Test). Erfordert TEST_DATABASE_URL.
"""

from datetime import datetime, timedelta, timezone


import pytest_asyncio

from app.api.review import list_flags
from app.auth.jwt import JwtPayload
from app.db.models import (
    Conversation,
    ConversationAccessRequest,
    ConversationFlag,
    Message,
)

TEAM = JwtPayload(sub="p-team", roles=["review"], grade=None, jti="j", iat=1, exp=9999999999)


async def _flag(db, *, pseudonym, category, severity, status="open"):
    conv = Conversation(pseudonym=pseudonym, model_used="gpt-4o")
    db.add(conv)
    await db.flush()
    msg = Message(conversation_id=conv.id, role="user", content="…")
    db.add(msg)
    await db.flush()
    flag = ConversationFlag(
        conversation_id=conv.id,
        message_id=msg.id,
        flag_source="auto_crisis",
        flag_category=category,
        severity=severity,
        status=status,
    )
    db.add(flag)
    await db.flush()
    return conv, flag


@pytest_asyncio.fixture
async def seeded(db_session):
    a_conv, a_flag = await _flag(
        db_session, pseudonym="dash-alpha", category="suizidalitaet", severity="alert"
    )
    b_conv, b_flag = await _flag(
        db_session, pseudonym="dash-beta", category="mobbing", severity="warning"
    )
    return {"a": (a_conv, a_flag), "b": (b_conv, b_flag)}


async def test_lists_flags_pseudonymous(db_session, seeded):
    resp = await list_flags(
        status=None, severity=None, category=None, limit=25, offset=0, db=db_session, current_user=TEAM
    )
    pseudonyms = {i.pseudonym for i in resp.items}
    assert {"dash-alpha", "dash-beta"} <= pseudonyms
    assert resp.total >= 2
    # Ohne Einsicht: nichts geöffnet, kein Auftrag
    for item in resp.items:
        assert item.einsicht_id is None
        assert item.identifizierung is None


async def _einsicht(db, conv, flag, *, von, bis_in=timedelta(hours=1), **felder):
    req = ConversationAccessRequest(
        conversation_id=conv.id, flag_id=flag.id, requested_by=von, status="approved",
        access_granted_until=datetime.now(timezone.utc) + bis_in, **felder,
    )
    db.add(req)
    await db.flush()
    return req


async def _liste(db):
    resp = await list_flags(
        status=None, severity=None, category=None, limit=25, offset=0, db=db, current_user=TEAM
    )
    return {i.id: i for i in resp.items}


async def test_eigene_laufende_einsicht(db_session, seeded):
    a_conv, a_flag = seeded["a"]
    req = await _einsicht(db_session, a_conv, a_flag, von="p-team")
    item = (await _liste(db_session))[a_flag.id]
    assert item.einsicht_id == req.id
    assert item.einsicht_von_mir is True
    assert item.meine_einsicht_id == req.id
    assert item.meine_einsicht_bis is not None


async def test_einsicht_einer_anderen_person_ist_nicht_meine(db_session, seeded):
    a_conv, a_flag = seeded["a"]
    req = await _einsicht(db_session, a_conv, a_flag, von="p-team-2")
    item = (await _liste(db_session))[a_flag.id]
    assert item.einsicht_id == req.id
    assert item.einsicht_von_mir is False
    assert item.meine_einsicht_id is None


async def test_abgelaufene_eigene_einsicht_laeuft_nicht(db_session, seeded):
    a_conv, a_flag = seeded["a"]
    await _einsicht(db_session, a_conv, a_flag, von="p-team", bis_in=timedelta(hours=-1))
    item = (await _liste(db_session))[a_flag.id]
    assert item.meine_einsicht_id is None


async def test_auftrag_zur_identifizierung(db_session, seeded):
    a_conv, a_flag = seeded["a"]
    jetzt = datetime.now(timezone.utc)
    await _einsicht(db_session, a_conv, a_flag, von="p-team",
                    identification_requested_at=jetzt,
                    identification_requested_by_pseudonym="p-team")
    assert (await _liste(db_session))[a_flag.id].identifizierung == "offen"


async def test_erledigter_auftrag_zeigt_das_ergebnis(db_session, seeded):
    a_conv, a_flag = seeded["a"]
    jetzt = datetime.now(timezone.utc)
    await _einsicht(db_session, a_conv, a_flag, von="p-team",
                    identification_requested_at=jetzt,
                    identification_requested_by_pseudonym="p-team",
                    identification_done_at=jetzt,
                    identification_done_by_pseudonym="p-admin",
                    identification_result="treffer")
    assert (await _liste(db_session))[a_flag.id].identifizierung == "treffer"


async def test_severity_filter(db_session, seeded):
    resp = await list_flags(
        status=None, severity="alert", category=None, limit=25, offset=0, db=db_session, current_user=TEAM
    )
    assert all(i.severity == "alert" for i in resp.items)
    assert any(i.pseudonym == "dash-alpha" for i in resp.items)
    assert all(i.pseudonym != "dash-beta" for i in resp.items)


async def test_status_filter(db_session, seeded):
    resp = await list_flags(
        status="resolved", severity=None, category=None, limit=25, offset=0, db=db_session, current_user=TEAM
    )
    assert all(i.status == "resolved" for i in resp.items)


async def test_pagination_limits_items(db_session, seeded):
    resp = await list_flags(
        status=None, severity=None, category=None, limit=1, offset=0, db=db_session, current_user=TEAM
    )
    assert len(resp.items) == 1
    assert resp.limit == 1
    assert resp.total >= 2


async def test_category_filter(db_session, seeded):
    """E3: Ohne ihn wäre die eigene Kategorie `letalitaet` nicht getrennt auswertbar.

    Der Schweregrad trennt sie nicht — `letalitaet`, `suizidalitaet` und
    `selbstverletzung` sind alle `alert`.
    """
    resp = await list_flags(
        status=None, severity=None, category="mobbing", limit=25, offset=0,
        db=db_session, current_user=TEAM,
    )
    assert resp.items, "Testaufbau: es muss ein mobbing-Flag geben"
    assert all(i.flag_category == "mobbing" for i in resp.items)
    assert all(i.pseudonym != "dash-alpha" for i in resp.items)


async def test_kategorien_kommen_vom_server(db_session, seeded):
    resp = await list_flags(
        status=None, severity=None, category=None, limit=25, offset=0,
        db=db_session, current_user=TEAM,
    )
    assert "suizidalitaet" in resp.kategorien
    assert "mobbing" in resp.kategorien


async def test_kategorienliste_schrumpft_nicht_mit_dem_filter(db_session, seeded):
    """Sonst bliebe nach der ersten Wahl nur noch der gewählte Eintrag übrig — und
    man käme ohne Neuladen nicht mehr zu einer anderen Kategorie."""
    resp = await list_flags(
        status=None, severity=None, category="mobbing", limit=25, offset=0,
        db=db_session, current_user=TEAM,
    )
    assert "suizidalitaet" in resp.kategorien
