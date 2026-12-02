from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import get_current_user
from app.auth.jwt import JwtPayload
from app.auth.audit import get_primary_role
from app.budget import nachschlag
from app.budget.exchange import get_current_rate
from app.planning.calendar import load_school_year
from app.budget.service import get_budget_info
from app.db.session import get_db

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
