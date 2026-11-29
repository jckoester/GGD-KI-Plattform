"""Widerspruch beim Login (0.72, Päckchen BP, F1 a, F4, F5).

Geprüft wird die Anmeldung: Wer in einer Widerspruchsgruppe ist, wird abgewiesen, **bevor** ein
Konto oder ein Nutzer beim Proxy entsteht. Die Löschung selbst prüft
`tests/integration/test_widerspruch.py` an der echten Datenbank.
"""
import os
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

os.environ.setdefault("JWT_SECRET", "test-secret-123")
os.environ.setdefault("SCHOOL_SECRET", "test-school-secret")

from app.auth.base import NormalizedIdentity  # noqa: E402
from app.auth.config import SsoConfig, SsoGroupPatterns  # noqa: E402
from app.auth.dependencies import get_auth_adapter, get_jwt_service  # noqa: E402
from app.auth.jwt import JwtService  # noqa: E402
from app.auth.router import router as auth_router  # noqa: E402
from app.datenschutz.widerspruch import SEITE, ZUGANG_ABGESCHALTET, hat_widersprochen  # noqa: E402
from app.db.session import get_db  # noqa: E402


# ── Abgleich der Gruppen ─────────────────────────────────────────────────────

def test_abgleich_ohne_gross_und_kleinschreibung():
    assert hat_widersprochen(["Klasse.8", "Keine_KI"], ["keine_ki"])
    assert hat_widersprochen(["keine_ki"], [" KEINE_KI "])


def test_abgleich_exakt_kein_teilwort():
    assert not hat_widersprochen(["keine_ki_test", "ki"], ["keine_ki"])


def test_leere_liste_heisst_aus():
    assert not hat_widersprochen(["keine_ki"], [])
    assert not hat_widersprochen([], ["keine_ki"])
    assert not hat_widersprochen(["keine_ki"], ["", "  "])


# ── Anmeldung ────────────────────────────────────────────────────────────────

def _identitaet(gruppen):
    return NormalizedIdentity(external_id="ext-1", roles=["student"], grade="8", sso_groups=gruppen)


def _app(adapter):
    app = FastAPI()
    app.include_router(auth_router)
    db = AsyncMock()

    async def get_mock_db():
        yield db

    async def get_mock_adapter():
        return adapter

    app.dependency_overrides[get_auth_adapter] = get_mock_adapter
    app.dependency_overrides[get_db] = get_mock_db
    app.dependency_overrides[get_jwt_service] = lambda: JwtService(secret="test-secret-123", algorithm="HS256")
    return app


@pytest.fixture
def umgebung():
    """Alles nach der Widerspruchsprüfung ist ein Spion: Es darf nicht aufgerufen werden."""
    with patch("app.auth.router.upsert_pseudonym_audit") as konto, \
         patch("app.auth.router.ensure_litellm_user") as proxy, \
         patch("app.auth.router.ensure_litellm_team_membership"), \
         patch("app.auth.router.sync_groups"), \
         patch("app.auth.router.widerspruch.widerspruch_vollziehen", new_callable=AsyncMock) as vollziehen, \
         patch("app.auth.router.load_auth_config") as konfig, \
         patch("app.auth.router.settings") as einstellungen:
        einstellungen.school_secret = "test-school-secret"
        einstellungen.environment = "development"
        einstellungen.auth_config_path = "test/path"
        konto.return_value = ("student", "8")
        konfig.return_value = MagicMock(sso=SsoConfig(groups=SsoGroupPatterns(), widerspruch_gruppen=["keine_ki"]))
        yield {"konto": konto, "proxy": proxy, "vollziehen": vollziehen}


def test_direkter_login_wird_abgewiesen(umgebung):
    adapter = AsyncMock()
    adapter.mode = "direct"
    adapter.authenticate_direct = AsyncMock(return_value=_identitaet(["Klasse.8", "keine_ki"]))
    client = TestClient(_app(adapter), raise_server_exceptions=False)

    antwort = client.post("/login", json={"username": "w", "password": "p"})

    assert antwort.status_code == 403
    assert antwort.json()["detail"] == ZUGANG_ABGESCHALTET
    assert "session=" not in antwort.headers.get("set-cookie", "")
    umgebung["vollziehen"].assert_awaited_once()
    umgebung["konto"].assert_not_called()
    umgebung["proxy"].assert_not_called()


def test_callback_leitet_auf_die_seite(umgebung):
    adapter = AsyncMock()
    adapter.mode = "redirect"
    adapter.exchange_code = AsyncMock(return_value=_identitaet(["keine_ki"]))
    client = TestClient(_app(adapter), raise_server_exceptions=False)
    client.cookies.set("oauth_login", "st|verifier")

    antwort = client.get("/callback?code=c&state=st", follow_redirects=False)

    assert antwort.status_code == 303
    assert antwort.headers["location"] == SEITE
    cookies = "\n".join(antwort.headers.get_list("set-cookie")).lower()
    assert "session=\"\"" in cookies or "session=;" in cookies
    umgebung["vollziehen"].assert_awaited_once()
    umgebung["konto"].assert_not_called()


def test_ohne_widerspruch_laeuft_die_anmeldung(umgebung):
    adapter = AsyncMock()
    adapter.mode = "direct"
    adapter.authenticate_direct = AsyncMock(return_value=_identitaet(["Klasse.8"]))
    client = TestClient(_app(adapter), raise_server_exceptions=False)

    antwort = client.post("/login", json={"username": "s", "password": "p"})

    assert antwort.status_code == 200
    umgebung["vollziehen"].assert_not_called()
    umgebung["konto"].assert_called_once()


def test_fehler_beim_loeschen_haelt_die_abweisung(umgebung):
    """Scheitert die Löschung, kommt die Person trotzdem nicht hinein."""
    umgebung["vollziehen"].side_effect = RuntimeError("db weg")
    adapter = AsyncMock()
    adapter.mode = "direct"
    adapter.authenticate_direct = AsyncMock(return_value=_identitaet(["keine_ki"]))
    client = TestClient(_app(adapter), raise_server_exceptions=False)

    antwort = client.post("/login", json={"username": "w", "password": "p"})

    assert antwort.status_code == 403
    umgebung["konto"].assert_not_called()
