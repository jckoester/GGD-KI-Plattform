"""Krisenteam: Fälle sehen, öffnen, lesen, Identifizierung beauftragen, abschließen.

Seit 0.85 (Päckchen BV, ADR-008 Nachtrag 05.12.2026) liegt der Krisenfall beim **Krisenteam**
(Rolle `review`). Eine Person des Teams öffnet den Fall selbst — mit erneuter Anmeldung, für ein
Zeitfenster, jeder Zugriff protokolliert. Eine Zweitfreigabe gibt es nicht mehr (Wunsch des
Teams, F1). Braucht das Team die Person hinter dem Pseudonym, erteilt es dem Admin einen
**Auftrag zur Identifizierung**; der Admin sieht nie einen Inhalt (`app/api/admin/flags.py`).

Zwei Router:
- `/crisis/flags` — die Meldungen (pseudonymisiert, ohne Inhalt) und das Öffnen eines Falls.
- `/access-requests` — eine geöffnete Einsicht: lesen, exportieren, Auftrag, Abschluss.

Bis 0.84 beantragte der Admin die Einsicht, und `review` gab sie frei (`approve`/`deny`).
"""

import logging
from datetime import datetime, timedelta, timezone
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import require_any_role, require_fresh_stepup_for
from app.auth.jwt import JwtPayload
from app.auth.stepup import STEPUP_TTL_SECONDS, issue_stepup_token
from app.config import settings
from app.core.audit import audit
from app.core.client_ip import client_ip
from app.core.hintergrund import im_hintergrund
from app.crisis.benachrichtigung import benachrichtige_auftrag
from app.db.models import (
    NACHRICHTEN_FOLGE,
    Conversation,
    ConversationAccessAudit,
    ConversationAccessRequest,
    ConversationFlag,
    Message,
)
from app.db.session import AsyncSessionLocal, get_db

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/access-requests", tags=["krisenteam"])
faelle_router = APIRouter(prefix="/crisis/flags", tags=["krisenteam"])

_krisenteam = require_any_role(["review"])

# Flag-Zustände, in denen ein Fall noch bearbeitet wird.
_OFFENE_FLAGS = ("open", "under_review")
# Einsichten, die noch nicht abgeschlossen sind (`pending` nur aus der Zeit vor 0.85).
_LAUFENDE_EINSICHTEN = ("pending", "approved")


def _jetzt() -> datetime:
    return datetime.now(timezone.utc)


def _einsicht_laeuft(req: ConversationAccessRequest, jetzt: datetime) -> bool:
    return (
        req.status == "approved"
        and req.access_granted_until is not None
        and jetzt < req.access_granted_until
    )


def _identifizierung(req: ConversationAccessRequest) -> str | None:
    """`offen`, `treffer`, `kein_treffer` oder None (kein Auftrag)."""
    if req.identification_requested_at is None:
        return None
    return req.identification_result or "offen"


# ---------- Meldungen ----------


class FlagItem(BaseModel):
    id: UUID
    conversation_id: UUID
    pseudonym: str  # Pseudonym, keine reale Identität
    flag_source: str
    flag_category: str
    severity: str
    trigger_rule: str | None
    flagged_at: datetime
    status: str
    # Die jüngste Einsicht in diesen Fall (von wem auch immer) — für Abschluss und Auftrag.
    einsicht_id: UUID | None = None
    einsicht_von_mir: bool = False
    # Bis wann **ich** lesen darf; None = keine laufende eigene Einsicht.
    meine_einsicht_bis: datetime | None = None
    meine_einsicht_id: UUID | None = None
    identifizierung: str | None = None  # offen | treffer | kein_treffer


class FlagListResponse(BaseModel):
    items: list[FlagItem]
    total: int
    limit: int
    offset: int
    #: Kategorien, nach denen sich filtern lässt — **ungefiltert** erhoben, sonst schrumpfte
    #: die Auswahlliste auf den gerade gewählten Eintrag. Quelle ist der Bestand.
    kategorien: list[str] = []


class FlagSummaryResponse(BaseModel):
    open: int  # neu gemeldet, noch nicht geöffnet
    in_review: int  # geöffnet, noch nicht abgeschlossen


@faelle_router.get("/summary", response_model=FlagSummaryResponse)
async def flag_summary(
    db: AsyncSession = Depends(get_db),
    _: JwtPayload = Depends(_krisenteam),
) -> FlagSummaryResponse:
    """Zähler für Avatar und Nutzermenü: neue und laufende Fälle."""
    rows = (
        await db.execute(
            select(ConversationFlag.status, func.count())
            .where(ConversationFlag.status.in_(_OFFENE_FLAGS))
            .group_by(ConversationFlag.status)
        )
    ).all()
    counts = {status: n for status, n in rows}
    return FlagSummaryResponse(open=counts.get("open", 0), in_review=counts.get("under_review", 0))


@faelle_router.get("", response_model=FlagListResponse)
async def list_flags(
    status: str | None = Query(default=None),
    severity: str | None = Query(default=None),
    category: str | None = Query(default=None),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
    current_user: JwtPayload = Depends(_krisenteam),
) -> FlagListResponse:
    bedingungen = []
    if status is not None:
        bedingungen.append(ConversationFlag.status == status)
    if severity is not None:
        bedingungen.append(ConversationFlag.severity == severity)
    if category is not None:
        bedingungen.append(ConversationFlag.flag_category == category)

    total = await db.scalar(select(func.count()).select_from(ConversationFlag).where(*bedingungen))
    rows = (
        await db.execute(
            select(ConversationFlag, Conversation.pseudonym)
            .join(Conversation, ConversationFlag.conversation_id == Conversation.id)
            .where(*bedingungen)
            .order_by(ConversationFlag.flagged_at.desc())
            .limit(limit)
            .offset(offset)
        )
    ).all()

    # Einsichten der Seite in einer Abfrage, jüngste zuerst.
    flag_ids = [flag.id for flag, _ in rows]
    einsichten: dict[UUID, list[ConversationAccessRequest]] = {}
    if flag_ids:
        for req in (
            await db.execute(
                select(ConversationAccessRequest)
                .where(ConversationAccessRequest.flag_id.in_(flag_ids))
                .order_by(ConversationAccessRequest.requested_at.desc())
            )
        ).scalars():
            einsichten.setdefault(req.flag_id, []).append(req)

    jetzt = _jetzt()
    items = []
    for flag, pseudonym in rows:
        reqs = einsichten.get(flag.id, [])
        juengste = reqs[0] if reqs else None
        meine = next(
            (r for r in reqs if r.requested_by == current_user.sub and _einsicht_laeuft(r, jetzt)),
            None,
        )
        auftraege = [_identifizierung(r) for r in reqs if r.identification_requested_at]
        identifizierung = "offen" if "offen" in auftraege else (auftraege[0] if auftraege else None)
        items.append(FlagItem(
            id=flag.id,
            conversation_id=flag.conversation_id,
            pseudonym=pseudonym,
            flag_source=flag.flag_source,
            flag_category=flag.flag_category,
            severity=flag.severity,
            trigger_rule=flag.trigger_rule,
            flagged_at=flag.flagged_at,
            status=flag.status,
            einsicht_id=juengste.id if juengste else None,
            einsicht_von_mir=bool(juengste and juengste.requested_by == current_user.sub),
            meine_einsicht_bis=meine.access_granted_until if meine else None,
            meine_einsicht_id=meine.id if meine else None,
            identifizierung=identifizierung,
        ))

    kategorien = sorted(
        (await db.execute(select(ConversationFlag.flag_category).distinct())).scalars().all()
    )
    return FlagListResponse(items=items, total=total or 0, limit=limit, offset=offset,
                            kategorien=kategorien)


# ---------- Fall öffnen ----------


def _erstes_lesen_freigeben(response: Response, sub: str, einsicht_id: UUID) -> None:
    """Nach dem Öffnen gleich lesen, ohne zweite Anmeldung (Durchgang Jan, 05.12.2026).

    Das Öffnen hat eine frische Anmeldung eben erst eingelöst. Eine zweite für das erste Lesen
    derselben Person brächte keinen Schutz, nur ein zweites Passwort. Ausgestellt wird dasselbe
    einmalige, kurzlebige Token wie nach einer Anmeldung — gebunden an `read` und diese Einsicht.
    Jedes spätere Lesen verlangt wieder eine eigene Anmeldung.
    """
    response.set_cookie(
        "stepup", issue_stepup_token(settings.jwt_secret, sub, "read", str(einsicht_id)),
        httponly=True, secure=settings.environment != "development", samesite="lax",
        max_age=STEPUP_TTL_SECONDS, path="/",
    )


class FallOeffnen(BaseModel):
    window_hours: int = Field(default=48, ge=1, le=168)


class FallOeffnenResponse(BaseModel):
    id: UUID  # die Einsicht
    flag_id: UUID
    access_granted_until: datetime


@faelle_router.post("/{flag_id}/open", response_model=FallOeffnenResponse, status_code=201)
async def fall_oeffnen(
    flag_id: UUID,
    body: FallOeffnen,
    response: Response,
    db: AsyncSession = Depends(get_db),
    current_user: JwtPayload = Depends(_krisenteam),
    _frisch: JwtPayload = Depends(require_fresh_stepup_for("open", pfad="flag_id")),
) -> FallOeffnenResponse:
    """Eine Person des Krisenteams öffnet den Fall: eigene Einsicht mit Zeitfenster.

    Läuft schon eine eigene Einsicht, gilt sie weiter (keine zweite Zeile). Eine andere
    Person des Teams kann den Fall zugleich öffnen; jede liest mit eigener Spur.
    """
    flag = await db.get(ConversationFlag, flag_id)
    if flag is None:
        raise HTTPException(status_code=404, detail="Meldung nicht gefunden.")
    if flag.status not in _OFFENE_FLAGS:
        raise HTTPException(status_code=409, detail="Dieser Fall ist bereits abgeschlossen.")

    jetzt = _jetzt()
    for req in (
        await db.execute(
            select(ConversationAccessRequest).where(
                ConversationAccessRequest.flag_id == flag_id,
                ConversationAccessRequest.requested_by == current_user.sub,
            )
        )
    ).scalars():
        if _einsicht_laeuft(req, jetzt):
            _erstes_lesen_freigeben(response, current_user.sub, req.id)
            return FallOeffnenResponse(id=req.id, flag_id=flag_id,
                                       access_granted_until=req.access_granted_until)

    req = ConversationAccessRequest(
        conversation_id=flag.conversation_id,
        flag_id=flag.id,
        requested_by=current_user.sub,
        access_window_hours=body.window_hours,
        access_granted_until=jetzt + timedelta(hours=body.window_hours),
        status="approved",
    )
    db.add(req)
    flag.status = "under_review"
    await db.flush()
    await audit(db, "moderation", "crisis_case_opened", akteur=current_user,
                ziel=("flag", flag.id),
                daten={"antrag_id": str(req.id), "fenster_stunden": body.window_hours})
    await db.commit()
    logger.info("Krisenteam: Fall geöffnet (flag=%s, einsicht=%s, bis=%s)",
                flag.id, req.id, req.access_granted_until)
    _erstes_lesen_freigeben(response, current_user.sub, req.id)
    return FallOeffnenResponse(id=req.id, flag_id=flag.id,
                               access_granted_until=req.access_granted_until)


# ---------- Lesen (read-only) + Protokoll ----------


class ReaderMessage(BaseModel):
    role: str  # 'user' | 'assistant'
    content: str
    created_at: datetime
    # Von der Person durch eine bearbeitete Nachricht ersetzt (0.19). Die Einsicht zeigt sie
    # trotzdem — sie ist Teil dessen, was geschrieben wurde, und an ihr kann ein Flag hängen.
    ersetzt: bool = False
    abgebrochen: bool = False


class ReaderConversationResponse(BaseModel):
    request_id: UUID
    flag_id: UUID
    conversation_id: UUID
    subject_pseudonym: str
    flag_category: str
    severity: str
    flag_status: str
    access_granted_until: datetime
    identifizierung: str | None = None
    messages: list[ReaderMessage]


def _client_ip(request: Request) -> str | None:
    # Vertrauenswürdige Ableitung: X-Forwarded-For nur hinter konfiguriertem Proxy (Audit #13).
    return client_ip(request, settings.trusted_proxies)


async def _authorize_reader(
    request_id: UUID, current_user: JwtPayload, db: AsyncSession
) -> ConversationAccessRequest:
    """Nur das Krisenteam, nur die Person, die geöffnet hat, nur im Zeitfenster. 403/404/410."""
    if "review" not in current_user.roles:
        # Seit 0.85 liest der Admin nie mit (F3) — auch nicht eine alte Einsicht.
        raise HTTPException(status_code=403, detail="Lesen darf nur das Krisenteam.")
    req = await db.get(ConversationAccessRequest, request_id)
    if req is None:
        raise HTTPException(status_code=404, detail="Einsicht nicht gefunden.")
    if current_user.sub != req.requested_by:
        raise HTTPException(status_code=403, detail="Diese Einsicht hat eine andere Person geöffnet.")
    if req.status != "approved":
        raise HTTPException(status_code=403, detail="Diese Einsicht ist nicht offen.")
    if req.access_granted_until is None or _jetzt() >= req.access_granted_until:
        raise HTTPException(status_code=410, detail="Das Zeitfenster der Einsicht ist abgelaufen.")
    return req


async def _build_reader_payload(
    req: ConversationAccessRequest,
    current_user: JwtPayload,
    db: AsyncSession,
    request: Request,
    action: str,
) -> ReaderConversationResponse:
    from app.chat.router import _parse_stored_content  # lazy: vermeidet Import-Zyklus

    flag = await db.get(ConversationFlag, req.flag_id)
    conv = await db.get(Conversation, req.conversation_id)
    if conv is None or flag is None:
        raise HTTPException(status_code=404, detail="Konversation nicht gefunden.")

    rows = (
        await db.execute(
            select(Message)
            .where(Message.conversation_id == req.conversation_id)
            .order_by(*NACHRICHTEN_FOLGE)
        )
    ).scalars().all()

    messages: list[ReaderMessage] = []
    for m in rows:
        content = m.content
        if m.role == "user":
            content, _ = _parse_stored_content(m.content)  # Anhänge-Marker entfernen
        messages.append(
            ReaderMessage(role=m.role, content=content, created_at=m.created_at,
                          ersetzt=m.ersetzt_am is not None, abgebrochen=m.abgebrochen)
        )

    # Append-only-Protokoll: JEDER Zugriff wird festgehalten.
    db.add(
        ConversationAccessAudit(
            access_request_id=req.id,
            viewer=current_user.sub,
            action=action,
            ip_address=_client_ip(request),
        )
    )
    await db.commit()
    logger.info("Krisenteam: %s (einsicht=%s, conv=%s, viewer=%s)",
                action, req.id, req.conversation_id, current_user.sub)

    return ReaderConversationResponse(
        request_id=req.id,
        flag_id=flag.id,
        conversation_id=conv.id,
        subject_pseudonym=conv.pseudonym,
        flag_category=flag.flag_category,
        severity=flag.severity,
        flag_status=flag.status,
        access_granted_until=req.access_granted_until,
        identifizierung=_identifizierung(req),
        messages=messages,
    )


@router.get("/{request_id}/conversation", response_model=ReaderConversationResponse)
async def read_conversation(
    request_id: UUID,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: JwtPayload = Depends(require_fresh_stepup_for("read")),
) -> ReaderConversationResponse:
    req = await _authorize_reader(request_id, current_user, db)
    return await _build_reader_payload(req, current_user, db, request, action="view")


@router.post("/{request_id}/export", response_model=ReaderConversationResponse)
async def export_conversation(
    request_id: UUID,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: JwtPayload = Depends(require_fresh_stepup_for("export")),
) -> ReaderConversationResponse:
    # Gleiche Zugriffskontrolle; protokolliert action='export'. Den Download baut das Frontend.
    req = await _authorize_reader(request_id, current_user, db)
    return await _build_reader_payload(req, current_user, db, request, action="export")


# ---------- Auftrag zur Identifizierung ----------


class AuftragResponse(BaseModel):
    request_id: UUID
    identifizierung: str


async def _offener_fall(req_id: UUID, db: AsyncSession) -> tuple[ConversationAccessRequest, ConversationFlag]:
    req = await db.get(ConversationAccessRequest, req_id)
    if req is None:
        raise HTTPException(status_code=404, detail="Einsicht nicht gefunden.")
    flag = await db.get(ConversationFlag, req.flag_id)
    if flag is None or flag.status not in _OFFENE_FLAGS:
        raise HTTPException(status_code=409, detail="Dieser Fall ist bereits abgeschlossen.")
    return req, flag


@router.post("/{request_id}/identification", response_model=AuftragResponse, status_code=201)
async def identifizierung_beauftragen(
    request_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: JwtPayload = Depends(_krisenteam),
) -> AuftragResponse:
    """Das Krisenteam braucht die Person hinter dem Pseudonym: Auftrag an den Admin.

    Gespeichert wird nur wer und wann — nie ein Name. Erledigen darf ihn nur jemand anderes
    (F10, CHECK in der Datenbank).
    """
    req, flag = await _offener_fall(request_id, db)
    if req.identification_requested_at is not None:
        raise HTTPException(status_code=409, detail="Für diese Einsicht gibt es schon einen Auftrag.")
    req.identification_requested_at = _jetzt()
    req.identification_requested_by_pseudonym = current_user.sub
    await audit(db, "moderation", "crisis_identification_requested", akteur=current_user,
                ziel=("flag", flag.id), daten={"antrag_id": str(req.id)})
    await db.commit()
    logger.info("Krisenteam: Identifizierung beauftragt (flag=%s, einsicht=%s)", flag.id, req.id)
    # Erst nach dem Commit, und im Hintergrund: Ein Mailserver soll die Antwort nicht aufhalten.
    im_hintergrund(
        lambda: benachrichtige_auftrag(AsyncSessionLocal),
        was=f"Benachrichtigung über Auftrag zur Identifizierung {req.id}",
    )
    return AuftragResponse(request_id=req.id, identifizierung="offen")


# ---------- Abschluss (ADR-008 Teil 7) ----------


class ResolveRequest(BaseModel):
    outcome: Literal["resolved", "dismissed"]
    # Der Abschlussvermerk: Pflicht bei „erledigt“ (was wurde veranlasst?), freiwillig bei
    # „verworfen“ — ein Fehlalarm braucht keine Begründung (Durchgang Jan, 05.12.2026).
    note: str | None = Field(default=None, max_length=2000)

    @field_validator("note")
    @classmethod
    def note_bereinigen(cls, v: str | None) -> str | None:
        return (v or "").strip() or None

    @model_validator(mode="after")
    def vermerk_bei_erledigt(self) -> "ResolveRequest":
        if self.outcome == "resolved" and not self.note:
            raise ValueError("Bei „erledigt“ ist der Vermerk Pflicht: Was wurde veranlasst?")
        return self


class ResolveResponse(BaseModel):
    request_id: UUID
    request_status: str
    flag_status: str


@router.post("/{request_id}/resolve", response_model=ResolveResponse)
async def resolve_access_request(
    request_id: UUID,
    body: ResolveRequest,
    db: AsyncSession = Depends(get_db),
    current_user: JwtPayload = Depends(_krisenteam),
) -> ResolveResponse:
    """Das Krisenteam schließt den Fall ab (F5) — nicht, solange ein Auftrag offen ist."""
    req, flag = await _offener_fall(request_id, db)
    alle = (
        await db.execute(
            select(ConversationAccessRequest).where(ConversationAccessRequest.flag_id == flag.id)
        )
    ).scalars().all()
    if any(r.identification_requested_at and r.identification_done_at is None for r in alle):
        raise HTTPException(
            status_code=409,
            detail="Der Auftrag zur Identifizierung ist noch offen. Erst wenn er erledigt ist, "
                   "lässt sich der Fall abschließen.",
        )

    jetzt = _jetzt()
    req.resolution_note = body.note
    for r in alle:
        if r.status in _LAUFENDE_EINSICHTEN:
            r.status = "expired"  # Zugriff nicht mehr nötig
    flag.status = body.outcome  # 'resolved' | 'dismissed'
    flag.resolved_at = jetzt  # startet die 180-Tage-Aufbewahrung
    await audit(db, "moderation", "crisis_flag_resolved", akteur=current_user,
                ziel=("flag", flag.id), daten={"ergebnis": flag.status, "antrag_id": str(req.id)})
    await db.commit()
    logger.info("Krisenteam: Fall abgeschlossen (flag=%s, einsicht=%s, ergebnis=%s)",
                flag.id, req.id, body.outcome)
    return ResolveResponse(request_id=req.id, request_status=req.status, flag_status=flag.status)
