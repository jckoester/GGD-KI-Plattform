"""Krisenfälle aus Sicht des Admins: Aufträge zur Identifizierung (seit 0.85, Päckchen BV).

Bis 0.84 lagen hier die Liste der Meldungen und der Antrag auf Einsicht. Beides gehört seit BV
dem Krisenteam (`app/api/review.py`). Der Admin sieht **keinen Inhalt, keine Kategorie und kein
Pseudonym** (F3, F4) — nur, dass ein Auftrag offen ist, mit Fall-Nummer und Datum. Die Zuordnung
selbst geschieht außerhalb der Oberfläche mit `scripts/krisenfall_zuordnen.py`; hier meldet der
Admin den Auftrag als erledigt. Regeln: `app/crisis/identifizierung.py`.
"""

import logging
from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import require_role
from app.auth.jwt import JwtPayload
from app.core.audit import audit
from app.crisis import identifizierung as ident
from app.db.models import ConversationAccessRequest
from app.db.session import get_db

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/flags", tags=["admin-flags"])


class Auftrag(BaseModel):
    id: UUID  # die Einsicht, an der der Auftrag hängt
    fall_nummer: str
    erteilt_am: datetime


class AuftragListe(BaseModel):
    items: list[Auftrag]


class Anzahl(BaseModel):
    count: int


class Erledigt(BaseModel):
    ergebnis: Literal["treffer", "kein_treffer"]


@router.get("/identifications", response_model=AuftragListe)
async def offene_auftraege(
    db: AsyncSession = Depends(get_db),
    _: JwtPayload = Depends(require_role("admin")),
) -> AuftragListe:
    return AuftragListe(items=[
        Auftrag(id=r.id, fall_nummer=ident.fall_nummer(r.id), erteilt_am=r.identification_requested_at)
        for r in await ident.offene_auftraege(db)
    ])


@router.get("/identifications/count", response_model=Anzahl)
async def anzahl_offener_auftraege(
    db: AsyncSession = Depends(get_db),
    _: JwtPayload = Depends(require_role("admin")),
) -> Anzahl:
    """Für Seitenleiste und Nutzermenü."""
    n = await db.scalar(
        select(func.count()).select_from(ConversationAccessRequest).where(*ident.offen())
    )
    return Anzahl(count=n or 0)


@router.post("/identifications/{request_id}/done", response_model=Auftrag)
async def auftrag_erledigt(
    request_id: UUID,
    body: Erledigt,
    db: AsyncSession = Depends(get_db),
    current_user: JwtPayload = Depends(require_role("admin")),
) -> Auftrag:
    req = await db.get(ConversationAccessRequest, request_id)
    if req is None:
        raise HTTPException(status_code=404, detail="Auftrag nicht gefunden.")
    try:
        flag = await ident.erledige(db, req, current_user.sub, body.ergebnis)
    except ident.AuftragFehler as f:
        raise HTTPException(status_code=f.status, detail=f.meldung) from None
    await audit(db, "moderation", "crisis_identification_done", akteur=current_user,
                ziel=("flag", req.flag_id),
                daten={"antrag_id": str(req.id), "treffer": body.ergebnis == "treffer"})
    await db.commit()
    logger.info("Identifizierung erledigt (flag=%s, einsicht=%s, treffer=%s)",
                flag.id if flag else None, req.id, body.ergebnis == "treffer")
    return Auftrag(id=req.id, fall_nummer=ident.fall_nummer(req.id),
                   erteilt_am=req.identification_requested_at)
