import logging
from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import get_current_user
from app.auth.jwt import JwtPayload
from app.auth.audit import get_primary_role
from app.budget import nachschlag, statistik
from app.budget.exchange import get_current_rate
from app.planning.calendar import load_school_year
from app.budget.service import get_budget_info
from app.db.session import get_db
from app.litellm.client import LiteLLMClient

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/budget", tags=["budget"])


@router.get("/me")
async def read_my_budget(
    current_user: JwtPayload = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    # In der Vorschau (0.29) zählt das **echte** Budget: Bezahlt wird aus dem Konto der
    # Lehrkraft, also gelten ihr Wochenbetrag und ihre Stufe, nicht die simulierten.
    merkmal = current_user.preview
    return await get_budget_info(
        db, current_user.sub,
        roles=merkmal.echte_rollen if merkmal else current_user.roles,
        grade=merkmal.echter_jahrgang if merkmal else current_user.grade,
    )


@router.post("/me/nachschlag")
async def hole_nachschlag(
    current_user: JwtPayload = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Ein Wochenbetrag aus dem Schultopf (Päckchen AI). Gibt die neue Budget-Auskunft zurück.

    409 mit lesbarem Grund, wenn die Regeln es gerade nicht erlauben; 503, wenn der Proxy
    nicht erreichbar ist. In der Vorschau gesperrt (schreibende Route, nicht in `ERLAUBT`).
    """
    roles = current_user.roles
    ergebnis = await nachschlag.hole(
        db, pseudonym=current_user.sub, role=get_primary_role(roles), roles=roles,
        grade=current_user.grade, eur_usd=await get_current_rate(db), cfg=load_school_year(),
    )
    if not ergebnis.gebucht:
        grund = ergebnis.lage.grund
        raise HTTPException(
            status_code=503 if grund == "proxy" else 409,
            detail=nachschlag.TEXTE.get(grund, "Gerade gibt es keinen Nachschlag."),
        )
    return await get_budget_info(db, current_user.sub, roles=roles, grade=current_user.grade)


@router.get("/me/statistik")
async def read_my_statistik(
    current_user: JwtPayload = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Eigener Verbrauch aus den eigenen Chats (Päckchen AI, E29) — keine Vergleiche.

    Der Proxy liefert nur die Summe des Schuljahres; ist er weg, fehlt sie, der Rest steht.
    In der Vorschau zählt das echte Konto (wie `/budget/me`).
    """
    spend = None
    client = LiteLLMClient()
    try:
        info = await client.get_user(current_user.sub)
        spend = (info or {}).get("spend")
    except Exception:
        logger.warning("Statistik: Proxy nicht erreichbar pseudonym=%s", current_user.sub)
    finally:
        await client.close()
    return await statistik.eigene(
        db, pseudonym=current_user.sub, cfg=load_school_year(),
        heute=datetime.now(ZoneInfo("Europe/Berlin")).date(), proxy_spend_usd=spend,
    )
