"""Unit-Tests für die Guards des Krisenteams (Phase 12, seit 0.85 Päckchen BV).

Rolle, erneute Anmeldung und Eingabeprüfung mit TestClient; den Ablauf selbst decken die
Integrationstests `test_krisenteam_ablauf.py`, `test_crisis_reader.py` und
`test_crisis_flag_dashboard.py` ab.
"""

import os
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://test:test@localhost/test")
os.environ.setdefault("SCHOOL_SECRET", "test-secret")
os.environ.setdefault("JWT_SECRET", "test-jwt")
os.environ.setdefault("PUBLIC_STUDENT_GRADES", "[5,6,7,8,9,10,11,12]")

from app.api.review import faelle_router, router
from app.auth.dependencies import get_current_user
from app.auth.jwt import JwtPayload
from app.auth.stepup import issue_stepup_token
from app.config import settings
from app.db.session import get_db

REVIEW = JwtPayload(sub="p-review", roles=["review"], grade=None, jti="j", iat=1, exp=9999999999)
TEACHER = JwtPayload(sub="p-teacher", roles=["teacher"], grade=None, jti="j", iat=1, exp=9999999999)
ADMIN = JwtPayload(sub="p-admin", roles=["teacher", "admin"], grade=None, jti="j", iat=1, exp=9999999999)


def _make_app(user, db=None):
    app = FastAPI()
    app.include_router(router)
    app.include_router(faelle_router)

    async def fake_user():
        return user

    async def fake_db():
        yield db or AsyncMock()

    app.dependency_overrides[get_current_user] = fake_user
    app.dependency_overrides[get_db] = fake_db
    return app


def _stepup_cookie(sub, action, rid):
    return issue_stepup_token(settings.jwt_secret, sub, action, str(rid))


# ---------- Meldungen: nur das Krisenteam ----------


def _leere_liste_db():
    db = AsyncMock()
    db.scalar = AsyncMock(return_value=0)
    result = MagicMock()
    result.all.return_value = []
    result.scalars.return_value.all.return_value = []
    db.execute = AsyncMock(return_value=result)
    return db


def test_meldungen_fuer_das_krisenteam():
    r = TestClient(_make_app(REVIEW, db=_leere_liste_db())).get("/crisis/flags")
    assert r.status_code == 200
    assert r.json()["items"] == []


def test_meldungen_nicht_fuer_admins():
    """F4: Die Meldungen gehören seit 0.85 dem Krisenteam."""
    assert TestClient(_make_app(ADMIN)).get("/crisis/flags").status_code == 403
    assert TestClient(_make_app(ADMIN)).get("/crisis/flags/summary").status_code == 403


def test_meldungen_nicht_fuer_lehrkraefte():
    assert TestClient(_make_app(TEACHER)).get("/crisis/flags").status_code == 403


def test_zusammenfassung():
    db = AsyncMock()
    result = MagicMock()
    result.all.return_value = [("open", 2), ("under_review", 1)]
    db.execute = AsyncMock(return_value=result)
    r = TestClient(_make_app(REVIEW, db=db)).get("/crisis/flags/summary")
    assert r.json() == {"open": 2, "in_review": 1}


def test_meldungen_ohne_inhalt():
    flag = SimpleNamespace(
        id=uuid4(), conversation_id=uuid4(), flag_source="auto_crisis",
        flag_category="suizidalitaet", severity="alert", trigger_rule=None,
        flagged_at="2026-12-05T10:00:00+00:00", status="open",
    )
    zeilen = MagicMock()
    zeilen.all.return_value = [(flag, "pseudo-x")]
    einsichten = MagicMock()
    einsichten.scalars.return_value = iter([])
    kategorien = MagicMock()
    kategorien.scalars.return_value.all.return_value = ["suizidalitaet"]
    db = AsyncMock()
    db.scalar = AsyncMock(return_value=1)
    db.execute = AsyncMock(side_effect=[zeilen, einsichten, kategorien])
    r = TestClient(_make_app(REVIEW, db=db)).get("/crisis/flags")
    item = r.json()["items"][0]
    assert item["pseudonym"] == "pseudo-x"
    assert "content" not in item and "messages" not in item


# ---------- Fall öffnen: Rolle + erneute Anmeldung, an das Flag gebunden ----------


def _nonce_db(rowcount=1):
    db = AsyncMock()
    db.execute = AsyncMock(return_value=SimpleNamespace(rowcount=rowcount))
    db.get = AsyncMock(return_value=None)
    return db


def test_oeffnen_verlangt_neue_anmeldung():
    r = TestClient(_make_app(REVIEW)).post(f"/crisis/flags/{uuid4()}/open", json={})
    assert r.status_code == 401
    assert r.headers.get("X-Stepup-Required") == "1"


def test_oeffnen_nicht_fuer_admins():
    fid = uuid4()
    client = TestClient(_make_app(ADMIN, db=_nonce_db()))
    client.cookies.set("stepup", _stepup_cookie("p-admin", "open", fid))
    assert client.post(f"/crisis/flags/{fid}/open", json={}).status_code == 403


def test_anmeldung_fuer_eine_andere_meldung_gilt_nicht():
    client = TestClient(_make_app(REVIEW, db=_nonce_db()))
    client.cookies.set("stepup", _stepup_cookie("p-review", "open", uuid4()))
    assert client.post(f"/crisis/flags/{uuid4()}/open", json={}).status_code == 401


def test_anmeldung_fuer_eine_andere_aktion_gilt_nicht():
    fid = uuid4()
    client = TestClient(_make_app(REVIEW, db=_nonce_db()))
    client.cookies.set("stepup", _stepup_cookie("p-review", "read", fid))
    assert client.post(f"/crisis/flags/{fid}/open", json={}).status_code == 401


def test_oeffnen_mit_frischer_anmeldung_erreicht_die_pruefung():
    fid = uuid4()
    client = TestClient(_make_app(REVIEW, db=_nonce_db()))
    client.cookies.set("stepup", _stepup_cookie("p-review", "open", fid))
    # db.get → None: die Meldung gibt es nicht. Die Guards sind also durch.
    assert client.post(f"/crisis/flags/{fid}/open", json={}).status_code == 404


def test_oeffnen_replay_abgelehnt():
    fid = uuid4()
    client = TestClient(_make_app(REVIEW, db=_nonce_db(rowcount=0)))
    client.cookies.set("stepup", _stepup_cookie("p-review", "open", fid))
    assert client.post(f"/crisis/flags/{fid}/open", json={}).status_code == 401


def test_zeitfenster_begrenzt():
    fid = uuid4()
    client = TestClient(_make_app(REVIEW, db=_nonce_db()))
    client.cookies.set("stepup", _stepup_cookie("p-review", "open", fid))
    assert client.post(f"/crisis/flags/{fid}/open", json={"window_hours": 500}).status_code == 422


# ---------- Lesen: erneute Anmeldung ----------


def test_lesen_verlangt_neue_anmeldung():
    r = TestClient(_make_app(REVIEW)).get(f"/access-requests/{uuid4()}/conversation")
    assert r.status_code == 401
    assert r.headers.get("X-Stepup-Required") == "1"


def test_export_verlangt_neue_anmeldung():
    assert TestClient(_make_app(REVIEW)).post(f"/access-requests/{uuid4()}/export").status_code == 401


# ---------- Auftrag und Abschluss: nur das Krisenteam ----------


def test_auftrag_nur_krisenteam():
    r = TestClient(_make_app(ADMIN)).post(f"/access-requests/{uuid4()}/identification")
    assert r.status_code == 403


def test_abschluss_nur_krisenteam():
    """F5: Bis 0.84 schloss der Admin ab, seit 0.85 das Krisenteam."""
    r = TestClient(_make_app(ADMIN)).post(
        f"/access-requests/{uuid4()}/resolve", json={"outcome": "resolved", "note": "x"}
    )
    assert r.status_code == 403


def test_abschluss_leerer_vermerk_422():
    r = TestClient(_make_app(REVIEW)).post(
        f"/access-requests/{uuid4()}/resolve", json={"outcome": "resolved", "note": "   "}
    )
    assert r.status_code == 422


def test_abschluss_unbekanntes_ergebnis_422():
    r = TestClient(_make_app(REVIEW)).post(
        f"/access-requests/{uuid4()}/resolve", json={"outcome": "bogus", "note": "x"}
    )
    assert r.status_code == 422


def test_zweitfreigabe_gibt_es_nicht_mehr():
    client = TestClient(_make_app(REVIEW))
    for weg in ("approve", "deny"):
        assert client.post(f"/access-requests/{uuid4()}/{weg}").status_code in (404, 405)
    assert client.get("/access-requests").status_code in (404, 405)
