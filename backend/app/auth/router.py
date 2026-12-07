import logging
import secrets
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from jose import JWTError

from app.auth.audit import get_primary_role, upsert_pseudonym_audit
from app.auth.base import AuthAdapter, LoginChallenge
from app.auth.config import load_auth_config
from app.auth.dependencies import get_auth_adapter, get_current_user, get_jwt_service
from app.auth.group_sync import sync_groups
from app.auth.jwt import JwtPayload, JwtService
from app.auth.pseudonym import pseudonymize
from app.auth.stepup import (
    ALLOWED_STEPUP_ACTIONS,
    STEPUP_AUTH_TIME_MAX_AGE,
    STEPUP_TTL_SECONDS,
    auth_time_is_fresh,
    is_stepup_state,
    issue_stepup_token,
    parse_stepup_state,
    sign_stepup_state,
)
from app.config import settings
from app.datenschutz import widerspruch
from app.db.session import get_db
from app.litellm.user_service import ensure_litellm_team_membership, ensure_litellm_user
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.audit import audit_getrennt
from app.core.hintergrund import im_hintergrund

router = APIRouter()
logger = logging.getLogger(__name__)


@router.get("/login")
async def get_login_challenge_v1(
    adapter: AuthAdapter = Depends(get_auth_adapter),
) -> LoginChallenge:
    return await adapter.get_login_challenge()


# Kurzlebiges Browser-Bindungs-Cookie für den OAuth-Login (Audit #4): trägt den signierten
# `state` (Double-Submit gegen Login-CSRF) + den PKCE-`code_verifier`. HttpOnly, SameSite=Lax
# (wird bei der Top-Level-Rücknavigation vom IdP mitgesendet).
_OAUTH_LOGIN_COOKIE = "oauth_login"
_OAUTH_LOGIN_TTL = 600  # 10 Minuten für den Login-Round-Trip


def _anmeldedienst() -> str | None:
    """Name auf dem Anmeldeknopf (`sso.anzeigename`). Die Anmeldung darf an einem Anzeigenamen
    nie scheitern — fehlt oder klemmt die Konfiguration, bleibt der Knopf neutral."""
    try:
        return load_auth_config(settings.auth_config_path).sso.anzeigename or None
    except Exception:  # noqa: BLE001 — bewusst breit, s. o.
        logger.warning("Anzeigename des Anmeldedienstes nicht lesbar", exc_info=True)
        return None


@router.get("/login-challenge")
async def login_challenge(
    response: Response,
    return_to: str = "",
    adapter: AuthAdapter = Depends(get_auth_adapter),
) -> LoginChallenge:
    """`return_to`: wohin der Callback nach dem Login führt (sonst `/welcome`) — etwa zurück
    zum Token-Formular nach „Kurz neu anmelden" (0.18.3). Nur lokale Pfade."""
    challenge = await adapter.get_login_challenge()
    challenge.anbieter = _anmeldedienst()
    # Nur der Redirect-Pfad (OAuth) liefert einen code_verifier → Browser-Bindung setzen.
    if challenge.code_verifier and challenge.state:
        secure = settings.environment != "development"
        ziel = _safe_return_to(return_to) if return_to else ""
        response.set_cookie(
            _OAUTH_LOGIN_COOKIE,
            f"{challenge.state}|{challenge.code_verifier}|{ziel}",
            httponly=True, secure=secure, samesite="lax",
            max_age=_OAUTH_LOGIN_TTL, path="/",
        )
        challenge.code_verifier = None  # niemals an den Client zurückgeben
    return challenge



async def _widerspruch(db: AsyncSession, pseudonym: str, identity) -> bool:
    """Hat die Person widersprochen? Dann Bestand löschen und `True` (Päckchen BP, F1 a).

    Scheitert die Löschung, bleibt die Anmeldung trotzdem abgewiesen; der Fehler steht im Log,
    und der nächste Versuch löscht erneut.
    """
    gruppen = load_auth_config(settings.auth_config_path).sso.objection_groups
    if not widerspruch.hat_widersprochen(identity.sso_groups, gruppen):
        return False
    from app.datenschutz import loeschprotokoll
    loeschprotokoll.vermerke("widerspruch", pseudonym=pseudonym)  # 0.73, BQ
    try:
        await widerspruch.widerspruch_vollziehen(db, pseudonym)
    except Exception:
        logger.exception("Widerspruch: Löschung beim Login fehlgeschlagen — Anmeldung abgewiesen")
    return True

@router.get("/callback", response_model=None)
async def auth_callback(
    request: Request,
    response: Response,
    adapter: AuthAdapter = Depends(get_auth_adapter),
    db: AsyncSession = Depends(get_db),
    jwt_service: JwtService = Depends(get_jwt_service),
) -> RedirectResponse | dict:
    if adapter.mode != "redirect":
        raise HTTPException(status_code=405, detail="Adapter unterstützt kein OIDC-Callback")
    code = request.query_params.get("code")
    state = request.query_params.get("state")
    # OAuth-Fehler-Redirect des Providers (z. B. ungültiger Scope, abgelehnte
    # Zustimmung): kommt mit ?error=...&error_description=... statt code/state.
    error = request.query_params.get("error")
    if error is not None and is_stepup_state(state):
        # Abbruch beim Schulkonto während der erneuten Anmeldung: zurück zur Seite, von der
        # sie ausging, statt auf eine JSON-Fehlermeldung.
        parsed = parse_stepup_state(settings.school_secret, state)
        return _stepup_abgelehnt(
            "abgebrochen", parsed[1] if parsed else "/welcome",
            f"Provider meldet error={error!r}",
        )
    if error is not None:
        logger.warning(
            "OAuth-Callback: Provider meldet error=%r description=%r (state vorhanden=%s)",
            error,
            request.query_params.get("error_description"),
            state is not None,
        )
        await audit_getrennt("auth", "login_failed", daten={"grund": "provider", "fehler": str(error)[:60]})
        raise HTTPException(
            status_code=400, detail=f"Anmeldung vom Schulkonto abgelehnt: {error}"
        )
    if code is None or state is None:
        # Diagnose: zeigt, welche Parameter der Provider tatsächlich geschickt hat,
        # ohne deren (potenziell sensible) Werte zu loggen.
        logger.warning(
            "OAuth-Callback ohne code/state. Vorhandene Query-Parameter: %s",
            sorted(request.query_params.keys()),
        )
        raise HTTPException(status_code=400, detail="Missing code or state")
    # Step-up-Rückkehr nutzt denselben redirect_uri; am State-Präfix unterscheidbar.
    if is_stepup_state(state):
        return await _handle_stepup_callback(
            request, db, jwt_service, adapter, code, state
        )
    # Browser-Bindung (Audit #4): der Callback muss aus demselben Browser kommen, der die
    # Challenge geholt hat. Das HttpOnly-Cookie trägt den erwarteten `state` (Double-Submit
    # gegen Login-CSRF) + den PKCE-`code_verifier`.
    cookie = request.cookies.get(_OAUTH_LOGIN_COOKIE)
    if not cookie or "|" not in cookie:
        logger.warning("OAuth-Callback ohne gültiges Login-Bindungs-Cookie")
        await audit_getrennt("auth", "login_failed", daten={"grund": "bindung"})
        raise HTTPException(status_code=401, detail="Anmeldung abgelaufen oder ungültig")
    # Drittes Feld (seit 0.18.3): Rücksprungziel; ältere Cookies haben es nicht.
    cookie_state, code_verifier, *rest = cookie.split("|", 2)
    ziel = _safe_return_to(rest[0]) if rest and rest[0] else "/welcome"
    if not secrets.compare_digest(cookie_state, state):
        logger.warning("OAuth-Callback: State stimmt nicht mit dem Browser-Cookie überein")
        await audit_getrennt("auth", "login_failed", daten={"grund": "state"})
        raise HTTPException(status_code=401, detail="Anmeldung abgelaufen oder ungültig")
    try:
        identity = await adapter.exchange_code(code, state, code_verifier)
    except Exception:
        logger.exception("OAuth-Callback: exchange_code/Identity-Aufbau fehlgeschlagen")
        await audit_getrennt("auth", "login_failed", daten={"grund": "austausch"})
        raise HTTPException(status_code=401, detail="Authentifizierung fehlgeschlagen")
    pseudonym = pseudonymize(identity.external_id, settings.school_secret)
    # Widerspruch (0.72, Päckchen BP): vor allem anderen — sonst legte die Abweisung erst ein
    # Konto und einen Nutzer beim Proxy an.
    if await _widerspruch(db, pseudonym, identity):
        abgewiesen = RedirectResponse(url=widerspruch.SEITE, status_code=303)
        abgewiesen.delete_cookie(_OAUTH_LOGIN_COOKIE, path="/")
        abgewiesen.delete_cookie("session", path="/")
        return abgewiesen
    old_role, old_grade = await upsert_pseudonym_audit(db, pseudonym, identity)
    await ensure_litellm_user(
        db,
        pseudonym,
        identity.roles,
        identity.grade,
        old_role=old_role,
        old_grade=old_grade,
    )
    await ensure_litellm_team_membership(pseudonym, identity.roles, identity.grade)
    
    # Sync SSO-Gruppen
    #
    # ⚠️ **Ein Fehler hier darf die Anmeldung nicht verhindern.** Bis zum 23.09.2026 lief
    # der Aufruf ungeschützt: Eine Ausnahme im Gruppen-Sync — etwa die inzwischen
    # entfernte Adoptionsheuristik, die bei zwei Gruppen desselben Fachs
    # `MultipleResultsFound` warf — endete als HTTP 500, und die Lehrkraft kam nicht
    # hinein.
    #
    # Die Kopplung war falsch, unabhängig von jenem Befund: **Rollen und Budget stehen im
    # Token**, die Gruppen sind Komfort. Wer sich anmelden kann, soll arbeiten können,
    # auch wenn die Gruppenzuordnung gerade klemmt. Der Fehler wird protokolliert; die
    # Gruppen holt der nächste Login nach.
    auth_config = load_auth_config(settings.auth_config_path)
    primary_role = get_primary_role(identity.roles)
    try:
        await sync_groups(
            db=db,
            pseudonym=pseudonym,
            sso_groups=identity.sso_groups,
            primary_role=primary_role,
            patterns=auth_config.sso.groups,
        )
    except Exception:
        await db.rollback()
        logger.exception(
            "Gruppen-Sync fehlgeschlagen für %s — Anmeldung läuft weiter", pseudonym
        )
    
    token, _ = jwt_service.issue(
        pseudonym, identity.roles, identity.grade, identity.display_name,
        sso_groups=identity.sso_groups, sso_roles=identity.sso_roles,
    )
    secure = settings.environment != "development"
    redirect = RedirectResponse(url=ziel, status_code=303)
    redirect.set_cookie(
        "session", token,
        httponly=True, secure=secure, samesite="lax",
        max_age=30 * 24 * 3600, path="/",
    )
    redirect.delete_cookie(_OAUTH_LOGIN_COOKIE, path="/")  # Bindungs-Cookie verbraucht
    return redirect


# ===== Step-up-Re-Authentifizierung (Phase 12, Schritt 5) =====

def _safe_return_to(return_to: str) -> str:
    """Schützt vor Open-Redirect: nur lokale Pfade zulassen.

    `/\\` zählt wie `//`: Browser lesen den Rückstrich als Schrägstrich, `/\\evil.example`
    wäre also eine fremde Adresse. Steuerzeichen (Zeilenumbruch im Location-Kopf) auch nicht.
    """
    if (
        not return_to.startswith("/")
        or return_to[1:2] in ("/", "\\")
        or any(ord(c) < 0x20 for c in return_to)
    ):
        return "/welcome"
    return return_to


def _stepup_abgelehnt(grund: str, return_to: str, detail: str) -> RedirectResponse:
    """Lehnt eine erneute Anmeldung ab: Logzeile mit Grund, Rücksprung mit Fehlercode.

    Die Seite, von der die Anmeldung ausging, liest `stepup_fehler` und zeigt einen Satz
    dazu (`StepUpFehler.svelte`). Vor 0.18.1 landete die Lehrkraft auf einem rohen JSON-401,
    und im Log stand nicht, warum.
    """
    logger.warning("Step-up abgelehnt (%s): %s", grund, detail)
    im_hintergrund(lambda: audit_getrennt("auth", "stepup_denied", daten={"grund": grund}),
                   was="Audit stepup_denied")
    ziel = _safe_return_to(return_to)
    trenner = "&" if "?" in ziel else "?"
    return RedirectResponse(url=f"{ziel}{trenner}stepup_fehler={grund}", status_code=303)


async def _handle_stepup_callback(
    request: Request,
    db: AsyncSession,
    jwt_service: JwtService,
    adapter: AuthAdapter,
    code: str,
    state: str,
) -> RedirectResponse:
    # Step-up frischt eine *laufende* Sitzung auf — Session muss gültig bestehen.
    # Ohne sie bleibt nur die Anmeldeseite.
    session_token = request.cookies.get("session")
    if not session_token:
        logger.warning("Step-up abgelehnt (sitzung): kein Sitzungs-Cookie")
        return RedirectResponse(url="/", status_code=303)
    try:
        current = jwt_service.verify(session_token)
    except JWTError:
        logger.warning("Step-up abgelehnt (sitzung): Sitzung ungültig")
        return RedirectResponse(url="/", status_code=303)
    if await jwt_service.is_revoked(db, current):
        logger.warning("Step-up abgelehnt (sitzung): Sitzung beendet")
        return RedirectResponse(url="/", status_code=303)
    if current.preview is not None:
        # Die Krisen-Einsicht gehört nicht in die Vorschau (0.29); Challenge und Direktweg
        # sperrt `pruefe_schreibsperre`, dieser Rückweg liest das Token selbst.
        return _stepup_abgelehnt("vorschau", "/welcome", "in der Vorschau")

    parsed = parse_stepup_state(settings.school_secret, state)
    if parsed is None:
        # Unsigniertes Ziel ist nicht vertrauenswürdig → Startseite.
        return _stepup_abgelehnt("fehlgeschlagen", "/welcome", "State ungültig")
    state_sub, return_to, action, resource_id = parsed
    wer = f"aktion={action} nutzer={current.sub[:8]}…"
    if state_sub != current.sub:
        return _stepup_abgelehnt("fehlgeschlagen", return_to, f"{wer} State gehört zu anderem Nutzer")
    if action not in ALLOWED_STEPUP_ACTIONS:
        return _stepup_abgelehnt("fehlgeschlagen", return_to, f"{wer} Aktion unbekannt")

    try:
        fresh = await adapter.exchange_code_fresh(code, state)
    except Exception as exc:
        return _stepup_abgelehnt(
            "fehlgeschlagen", return_to, f"{wer} Code-Tausch scheitert ({type(exc).__name__})"
        )

    if pseudonymize(fresh.identity.external_id, settings.school_secret) != current.sub:
        return _stepup_abgelehnt("anderes_konto", return_to, f"{wer} angemeldet als anderer Nutzer")

    # Frische. Liefert der Anbieter `auth_time`, wird es geprüft: Honoriert er prompt=login
    # nicht, ist es alt. Liefert er keins — so das Schulkonto (Befund 19.10.2026) —, vertrauen
    # wir darauf, dass er `prompt=login` beachtet: Auf Prod verlangt er dabei reproduzierbar
    # Passwort und 2FA, nur nachweisen lässt es sich am Token nicht (`sid`, `iat`, `amr`
    # sehen aus wie bei einer stillen Bestätigung). Restrisiko, festgehalten in ADR-008:
    # Wer an einem entsperrten Gerät die Weiterleitung ohne prompt=login nachbaut, kommt
    # ohne Eingabe durch — braucht dafür aber auch einen freigegebenen Antrag.
    now_ts = int(datetime.now(timezone.utc).timestamp())
    if fresh.auth_time is not None and not auth_time_is_fresh(fresh.auth_time, now_ts):
        # Negativ heißt: Zeitpunkt in der Zukunft — die Uhr des Providers geht vor.
        alter = f"alter_s={now_ts - fresh.auth_time} (erlaubt 0–{STEPUP_AUTH_TIME_MAX_AGE})"
        return _stepup_abgelehnt(
            "nicht_frisch", return_to, f"{wer} {alter} diagnose={fresh.diagnose}"
        )
    pflicht = list(getattr(adapter, "stepup_amr", []) or [])
    fehlt = [w for w in pflicht if w not in (fresh.amr or [])]
    if fehlt:
        return _stepup_abgelehnt(
            "ohne_2fa", return_to,
            f"{wer} amr={fresh.amr} ohne {fehlt} diagnose={fresh.diagnose}",
        )
    if fresh.auth_time is None:
        logger.info(
            "Step-up angenommen ohne auth_time (Vertrauen auf prompt=login): %s amr=%s",
            wer, fresh.amr,
        )

    token = issue_stepup_token(settings.jwt_secret, current.sub, action, resource_id)
    secure = settings.environment != "development"
    redirect = RedirectResponse(url=_safe_return_to(return_to), status_code=303)
    redirect.set_cookie(
        "stepup", token,
        httponly=True, secure=secure, samesite="lax",
        max_age=STEPUP_TTL_SECONDS, path="/",
    )
    return redirect


@router.get("/step-up")
async def step_up_challenge(
    return_to: str = "/welcome",
    action: str = "",
    resource_id: str = "",
    current_user: JwtPayload = Depends(get_current_user),
    adapter: AuthAdapter = Depends(get_auth_adapter),
) -> dict:
    """Beschreibt, wie sich der:die Nutzer:in frisch authentifiziert.

    `action`+`resource_id` binden das entstehende Step-up-Token an genau eine sensible
    Aktion (Audit #3). direct: Frontend zeigt Passwort-Dialog (→ POST /step-up mit denselben
    Feldern). redirect: Aktion/Ressource reisen mitsigniert im State.
    """
    if action not in ALLOWED_STEPUP_ACTIONS or not resource_id:
        # Jede Step-up-Aktion ist an einen Antrag gebunden (Audit #3).
        raise HTTPException(status_code=400, detail="Ungültige Step-up-Aktion")
    if adapter.mode == "direct":
        return {"mode": "direct"}
    nonce = secrets.token_urlsafe(16)
    state = sign_stepup_state(
        settings.school_secret, current_user.sub, _safe_return_to(return_to),
        nonce, action, resource_id,
    )
    challenge = await adapter.get_stepup_challenge(state)
    return {"mode": "redirect", "redirect_url": challenge.redirect_url}


@router.post("/step-up")
async def step_up_direct(
    request: Request,
    response: Response,
    current_user: JwtPayload = Depends(get_current_user),
    adapter: AuthAdapter = Depends(get_auth_adapter),
) -> dict:
    """Direct-Adapter: Passwort-Re-Entry → frisches Step-up-Token (`stepup`-Cookie)."""
    if adapter.mode != "direct":
        raise HTTPException(status_code=405, detail="Adapter unterstützt kein direktes Step-up")
    body = await request.json()
    username = body.get("username")
    password = body.get("password")
    action = body.get("action") or ""
    resource_id = body.get("resource_id") or ""
    if not username or not password:
        raise HTTPException(status_code=400, detail="Missing username or password")
    if action not in ALLOWED_STEPUP_ACTIONS or not resource_id:
        # Jede Step-up-Aktion ist an einen Antrag gebunden (Audit #3).
        raise HTTPException(status_code=400, detail="Ungültige Step-up-Aktion")
    identity = await adapter.authenticate_direct(username, password)
    if identity is None:
        await audit_getrennt("auth", "stepup_denied", akteur=current_user, daten={"grund": "anmeldedaten"})
        raise HTTPException(status_code=401, detail="Re-Authentifizierung fehlgeschlagen")
    if pseudonymize(identity.external_id, settings.school_secret) != current_user.sub:
        await audit_getrennt("auth", "stepup_denied", akteur=current_user, daten={"grund": "anderes_konto"})
        raise HTTPException(status_code=401, detail="Re-Authentifizierung als anderer Nutzer")
    token = issue_stepup_token(settings.jwt_secret, current_user.sub, action, resource_id)
    secure = settings.environment != "development"
    response.set_cookie(
        "stepup", token,
        httponly=True, secure=secure, samesite="lax",
        max_age=STEPUP_TTL_SECONDS, path="/",
    )
    return {"ok": True}


@router.post("/login")
async def login_direct(
    request: Request,
    response: Response,
    adapter: AuthAdapter = Depends(get_auth_adapter),
    db: AsyncSession = Depends(get_db),
    jwt_service: JwtService = Depends(get_jwt_service),
) -> dict:
    if adapter.mode != "direct":
        raise HTTPException(status_code=405, detail="Adapter unterstützt kein direktes Login")
    body = await request.json()
    username = body.get("username")
    password = body.get("password")
    if username is None or password is None:
        raise HTTPException(status_code=400, detail="Missing username or password")
    identity = await adapter.authenticate_direct(username, password)
    if identity is None:
        # Ohne Benutzernamen: Er ist der Klarname-nahe Teil, und ein Tippfehler im
        # Passwortfeld landete sonst im Protokoll.
        await audit_getrennt("auth", "login_failed", daten={"grund": "anmeldedaten"})
        raise HTTPException(status_code=401, detail="Falsche Anmeldedaten")
    pseudonym = pseudonymize(identity.external_id, settings.school_secret)
    # Widerspruch (0.72, Päckchen BP): wie im Callback, vor dem Anlegen des Kontos.
    if await _widerspruch(db, pseudonym, identity):
        raise HTTPException(status_code=403, detail=widerspruch.ZUGANG_ABGESCHALTET)
    old_role, old_grade = await upsert_pseudonym_audit(db, pseudonym, identity)
    await ensure_litellm_user(
        db,
        pseudonym,
        identity.roles,
        identity.grade,
        old_role=old_role,
        old_grade=old_grade,
    )
    await ensure_litellm_team_membership(pseudonym, identity.roles, identity.grade)
    
    # Sync SSO-Gruppen
    #
    # ⚠️ **Ein Fehler hier darf die Anmeldung nicht verhindern.** Bis zum 23.09.2026 lief
    # der Aufruf ungeschützt: Eine Ausnahme im Gruppen-Sync — etwa die inzwischen
    # entfernte Adoptionsheuristik, die bei zwei Gruppen desselben Fachs
    # `MultipleResultsFound` warf — endete als HTTP 500, und die Lehrkraft kam nicht
    # hinein.
    #
    # Die Kopplung war falsch, unabhängig von jenem Befund: **Rollen und Budget stehen im
    # Token**, die Gruppen sind Komfort. Wer sich anmelden kann, soll arbeiten können,
    # auch wenn die Gruppenzuordnung gerade klemmt. Der Fehler wird protokolliert; die
    # Gruppen holt der nächste Login nach.
    auth_config = load_auth_config(settings.auth_config_path)
    primary_role = get_primary_role(identity.roles)
    try:
        await sync_groups(
            db=db,
            pseudonym=pseudonym,
            sso_groups=identity.sso_groups,
            primary_role=primary_role,
            patterns=auth_config.sso.groups,
        )
    except Exception:
        await db.rollback()
        logger.exception(
            "Gruppen-Sync fehlgeschlagen für %s — Anmeldung läuft weiter", pseudonym
        )
    
    token, _ = jwt_service.issue(
        pseudonym, identity.roles, identity.grade, identity.display_name,
        sso_groups=identity.sso_groups, sso_roles=identity.sso_roles,
    )
    secure = settings.environment != "development"
    response.set_cookie(
        "session", token,
        httponly=True, secure=secure, samesite="lax",
        max_age=30 * 24 * 3600, path="/",
    )
    return {
        "ok": True,
        "display_name": identity.display_name,
        "username": username,
    }


@router.post("/logout")
async def logout(
    response: Response,
    current_user: JwtPayload = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    jwt_service: JwtService = Depends(get_jwt_service),
) -> dict:
    await jwt_service.revoke(
        db,
        jti=current_user.jti,
        pseudonym=current_user.sub,
        expires_at=datetime.fromtimestamp(current_user.exp, timezone.utc),
        reason="user_logout",
    )
    # Attribute müssen mit dem set_cookie übereinstimmen, sonst löscht der Browser nicht
    # zuverlässig. Auch das kurzlebige `stepup`-Cookie mitlöschen (Audit #12).
    secure = settings.environment != "development"
    response.delete_cookie("session", path="/", httponly=True, secure=secure, samesite="lax")
    response.delete_cookie("stepup", path="/", httponly=True, secure=secure, samesite="lax")
    return {"ok": True}


@router.get("/me")
async def get_me(current_user: JwtPayload = Depends(get_current_user)) -> dict:
    return {
        "pseudonym": current_user.sub,
        "roles": current_user.roles,
        "grade": current_user.grade,
        "display_name": current_user.display_name,
        # Roh-Claims vom SSO-Provider, nur zur Selbst-Diagnose im Profil
        # (z.B. fälschlich als student eingestufte Lehrkraft sieht ihre Gruppen).
        "sso_groups": current_user.sso_groups,
        "sso_roles": current_user.sso_roles,
        # Vorschaumodus (0.29): `roles`/`grade` oben sind dann die simulierten; die
        # Oberfläche zeigt das Band und bietet den Rückweg an. Sonst `None`.
        "vorschau": (
            {
                "jahrgang": current_user.grade,
                "gruppe_id": current_user.preview.gruppe_id,
                "assistent_id": current_user.preview.assistent_id,
                "beginn": current_user.preview.beginn,
                "ablauf": current_user.exp,
                "echte_rollen": current_user.preview.echte_rollen,
            }
            if current_user.preview is not None else None
        ),
    }


# ===== Vorschaumodus (0.29, ADR-016) — eigene Datei, hier nur eingehängt =====
from app.auth.vorschau_router import router as _vorschau_router  # noqa: E402

router.include_router(_vorschau_router)
