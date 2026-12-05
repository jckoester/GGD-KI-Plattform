"""Unit-Tests: Aufträge zur Identifizierung für Admins (Päckchen BV, Schritt 3).

Rolle und Eingabe mit TestClient; die Regeln gegen die Datenbank prüft
`tests/integration/test_krisen_identifizierung.py`.
"""

import os
from unittest.mock import AsyncMock
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://test:test@localhost/test")
os.environ.setdefault("SCHOOL_SECRET", "test-secret")
os.environ.setdefault("JWT_SECRET", "test-jwt")
os.environ.setdefault("PUBLIC_STUDENT_GRADES", "[5,6,7,8,9,10,11,12]")

from app.api.admin.flags import router
from app.auth.dependencies import get_current_user
from app.auth.jwt import JwtPayload
from app.crisis.identifizierung import fall_nummer
from app.db.session import get_db

ADMIN = JwtPayload(sub="p-admin", roles=["teacher", "admin"], grade=None, jti="j", iat=1, exp=9999999999)
TEAM = JwtPayload(sub="p-team", roles=["review"], grade=None, jti="j", iat=1, exp=9999999999)


def _client(user, db=None):
    app = FastAPI()
    app.include_router(router)

    async def fake_user():
        return user

    async def fake_db():
        yield db or AsyncMock()

    app.dependency_overrides[get_current_user] = fake_user
    app.dependency_overrides[get_db] = fake_db
    return TestClient(app)


def test_nur_admins():
    c = _client(TEAM)
    assert c.get("/flags/identifications").status_code == 403
    assert c.get("/flags/identifications/count").status_code == 403
    assert c.post(f"/flags/identifications/{uuid4()}/done", json={"ergebnis": "treffer"}).status_code == 403


def test_zaehler():
    db = AsyncMock()
    db.scalar = AsyncMock(return_value=3)
    assert _client(ADMIN, db).get("/flags/identifications/count").json() == {"count": 3}


def test_unbekanntes_ergebnis_422():
    r = _client(ADMIN).post(f"/flags/identifications/{uuid4()}/done", json={"ergebnis": "vielleicht"})
    assert r.status_code == 422


def test_unbekannter_auftrag_404():
    db = AsyncMock()
    db.get = AsyncMock(return_value=None)
    r = _client(ADMIN, db).post(f"/flags/identifications/{uuid4()}/done", json={"ergebnis": "treffer"})
    assert r.status_code == 404


def test_fall_nummer_sind_die_ersten_acht_zeichen():
    rid = uuid4()
    assert fall_nummer(rid) == rid.hex[:8]
