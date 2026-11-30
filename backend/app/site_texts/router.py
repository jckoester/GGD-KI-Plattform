from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import SiteConfig
from app.db.session import get_db

router = APIRouter(prefix="/site-texts", tags=["site-texts"])

# Whitelist der gültigen Keys
# `einrichtung_hinweis`: freier Absatz der Schule auf „Gut zu wissen“ der Einrichtung (0.43, F9 b);
# `einrichtung_hinweis_schueler`: dasselbe für Schüler:innen (0.47, F7 a).
# `zugang_abgeschaltet`: wie man nach einem Widerspruch wieder Zugang bekommt (0.72, BP F5).
# `nutzungsvereinbarung_mcp`: Vereinbarung für die Unterrichtsplanung über ein KI-Programm (0.75, BC F4).
VALID_KEYS = {"impressum", "datenschutz", "hilfe", "regeln", "einrichtung_hinweis",
              "einrichtung_hinweis_schueler", "zugang_abgeschaltet",
              "nutzungsvereinbarung_mcp"}


@router.get("/{key}")
async def get_site_text(
    key: str,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Öffentlicher Endpoint: Gibt den Site-Text für den gegebenen Key zurück.
    
    Keine Authentifizierung erforderlich - Impressum/Datenschutz müssen öffentlich zugänglich sein.
    """
    if key not in VALID_KEYS:
        raise HTTPException(status_code=404, detail="Unbekannter Text-Key")
    
    result = await db.execute(
        select(SiteConfig).where(SiteConfig.key == key)
    )
    site_config = result.scalar_one_or_none()
    
    if site_config is None:
        raise HTTPException(status_code=404, detail="Text nicht gefunden")
    
    return {
        "key": site_config.key,
        "content": site_config.value or "",
        "updated_at": site_config.updated_at.isoformat() if site_config.updated_at else None,
    }
