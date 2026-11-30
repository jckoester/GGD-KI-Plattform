import logging
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import require_role
from app.auth.jwt import JwtPayload
from app.core.paths import aufloesen
from app.db.models import SiteConfig
from app.db.session import get_db
from app.litellm.client import LiteLLMClient
from app.core.audit import audit
from app.betrieb.guardrail import aktuell as guardrail_aktuell

logger = logging.getLogger(__name__)





def _resolve(path_str: str) -> Path:
    """Absoluter Pfad bleibt; relativer wird an der Wurzel verankert (cwd-unabhängig).

    Ohne das zeigt `data/guardrail_health.json` je nach Startverzeichnis woandershin —
    das Backend läuft aus `backend/`, der Proxy aus `infra/`. Beide müssen aber dieselbe
    Datei meinen, sonst meldet der Endpunkt „kein Bericht", obwohl es einen gibt.

    Welche Wurzel gilt, entscheidet `app/core/paths.aufloesen` — dieses Modul liegt eine
    Ebene tiefer als die übrigen Verwender, und die frühere Rechnung von Hand
    (`parents[4]` statt `parents[3]`) war genau deshalb fehleranfällig.
    """
    return aufloesen(path_str)


router = APIRouter(prefix="/guardrail", tags=["admin-guardrail"])

_litellm = LiteLLMClient()
_GUARDRAIL_KEY = "guardrail_prompt"


# ---------- Pydantic-Schemas ----------

class GuardrailPromptResponse(BaseModel):
    prompt: str | None
    updated_at: datetime | None
    updated_by: str | None


class GuardrailPromptUpdate(BaseModel):
    prompt: str | None = Field(default=None, max_length=10_000)


class LiteLLMGuardrailItem(BaseModel):
    name: str
    mode: str | None = None


class LiteLLMGuardrailsResponse(BaseModel):
    guardrails: list[LiteLLMGuardrailItem]
    available: bool  # False wenn LiteLLM nicht erreichbar war


class GuardrailHealthResponse(BaseModel):
    """Betriebszustand des Jugendschutz-Klassifikators.

    `available=False` heißt: kein Zustandsbericht vorhanden — nicht „alles in Ordnung".
    """

    available: bool
    hinweis: str | None = None
    healthy: bool | None = None
    # True = Bericht vorhanden, aber zu alt. Eigenes Feld, damit ein Monitoring den
    # stehengebliebenen Proxy von echten Klassifikator-Ausfällen unterscheiden kann.
    stale: bool = False
    classifier_model: str | None = None
    fallback_model: str | None = None
    checked_at: str | None = None
    total: int = 0
    failure_rate: float = 0.0
    # primary_ok · retry_ok · fallback_ok · failed_open · failed_closed · blocked
    counters: dict[str, int] = Field(default_factory=dict)


# ---------- Endpunkte ----------

@router.get("/prompt", response_model=GuardrailPromptResponse)
async def get_guardrail_prompt(
    db: AsyncSession = Depends(get_db),
    _: JwtPayload = Depends(require_role("admin")),
) -> GuardrailPromptResponse:
    result = await db.execute(
        select(SiteConfig).where(SiteConfig.key == _GUARDRAIL_KEY)
    )
    row = result.scalar_one_or_none()
    if row is None:
        return GuardrailPromptResponse(prompt=None, updated_at=None, updated_by=None)
    return GuardrailPromptResponse(
        prompt=row.value,
        updated_at=row.updated_at,
        updated_by=row.updated_by,
    )


@router.put("/prompt", response_model=GuardrailPromptResponse)
async def update_guardrail_prompt(
    body: GuardrailPromptUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: JwtPayload = Depends(require_role("admin")),
) -> GuardrailPromptResponse:
    now = datetime.now(timezone.utc)
    stmt = (
        pg_insert(SiteConfig)
        .values(
            key=_GUARDRAIL_KEY,
            value=body.prompt,
            updated_at=now,
            updated_by=current_user.sub,
        )
        .on_conflict_do_update(
            index_elements=["key"],
            set_={
                "value": body.prompt,
                "updated_at": now,
                "updated_by": current_user.sub,
            },
        )
    )
    await db.execute(stmt)
    await audit(db, "admin", "guardrail_changed", akteur=current_user)
    await db.commit()

    # Chat-Router-Cache invalidieren
    import app.chat.router as chat_router
    chat_router._guardrail_prompt_cache = None

    result = await db.execute(
        select(SiteConfig).where(SiteConfig.key == _GUARDRAIL_KEY)
    )
    row = result.scalar_one()
    return GuardrailPromptResponse(
        prompt=row.value,
        updated_at=row.updated_at,
        updated_by=row.updated_by,
    )


@router.get("/litellm", response_model=LiteLLMGuardrailsResponse)
async def get_litellm_guardrails(
    _: JwtPayload = Depends(require_role("admin")),
) -> LiteLLMGuardrailsResponse:
    raw = await _litellm.list_guardrails()
    items = [LiteLLMGuardrailItem(name=g["name"], mode=g.get("mode")) for g in raw]
    return LiteLLMGuardrailsResponse(guardrails=items, available=True)


@router.get("/health", response_model=GuardrailHealthResponse)
async def get_guardrail_health(
    _: JwtPayload = Depends(require_role("admin")),
) -> GuardrailHealthResponse:
    """Betriebszustand des Jugendschutz-Klassifikators.

    Der Guardrail läuft im LiteLLM-Proxy, nicht hier — er legt seinen Zählerstand als
    JSON ab (`health_file` in der LiteLLM-Config), das Backend reicht ihn durch. Ein
    Monitoring kann diesen Endpunkt abfragen. Die Regel steht seit 0.76 in
    `app/betrieb/guardrail.py`; der Bereich „Betrieb“ zeigt sie, und ein veralteter oder
    gestörter Bericht geht in die tägliche Mail an `OPS_NOTIFY_TO`.

    Fehlt die Datei, ist das kein Fehler, sondern eine Aussage: Entweder ist `health_file`
    nicht konfiguriert, oder seit dem Proxy-Start wurde noch keine Antwort geprüft.
    """
    z = guardrail_aktuell()
    if z.zustand == "kein_bericht":
        return GuardrailHealthResponse(available=False, hinweis=z.hinweis)
    return GuardrailHealthResponse(
        available=True,
        healthy=z.zustand == "ok",
        stale=z.zustand == "veraltet",
        hinweis=z.hinweis,
        classifier_model=z.classifier_model,
        fallback_model=z.fallback_model,
        checked_at=z.checked_at,
        total=z.total,
        failure_rate=z.failure_rate,
        counters=z.counters,
    )
