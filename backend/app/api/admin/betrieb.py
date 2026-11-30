"""Betrieb (0.76): automatische Läufe und Speicherplatz für die Admin-Seite `/settings/operations`.

Nur lesend; die Bewertung steht in `app/betrieb/zustand.py`. Die letzten Zeilen der Ausgabe
gehen mit hinaus — sie stammen aus den eigenen Skripten und nennen Zählungen, keine Inhalte.
"""
from datetime import datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.auth.dependencies import require_role
from app.auth.jwt import JwtPayload
from app.betrieb.zustand import aktuell
from app.config import settings

router = APIRouter(prefix="/betrieb", tags=["admin-betrieb"])


class LaufRead(BaseModel):
    name: str
    was: str
    takt: str
    zustand: str
    beginn: datetime | None
    ende: datetime | None
    exit_code: int | None
    ausgabe: list[str]


class SpeicherRead(BaseModel):
    pfad: str
    gesamt: int
    frei: int
    frei_prozent: float
    knapp: bool
    warn_prozent: float
    warn_gb: float


class BetriebRead(BaseModel):
    in_ordnung: bool
    probleme: int
    verzeichnis_fehlt: bool
    laeufe: list[LaufRead]
    speicher: SpeicherRead | None


@router.get("", response_model=BetriebRead)
async def betrieb(_: JwtPayload = Depends(require_role("admin"))) -> BetriebRead:
    z = aktuell()
    s = z.speicher
    return BetriebRead(
        in_ordnung=z.in_ordnung,
        probleme=len(z.probleme) + (1 if s and s.knapp else 0),
        verzeichnis_fehlt=z.verzeichnis_fehlt,
        laeufe=[LaufRead(name=l.name, was=l.was, takt=l.takt, zustand=l.zustand, beginn=l.beginn,
                         ende=l.ende, exit_code=l.exit_code, ausgabe=l.ausgabe) for l in z.laeufe],
        speicher=SpeicherRead(pfad=s.pfad, gesamt=s.gesamt, frei=s.frei, frei_prozent=s.frei_prozent,
                              knapp=s.knapp, warn_prozent=settings.disk_warn_percent,
                              warn_gb=settings.disk_warn_gb) if s else None,
    )
