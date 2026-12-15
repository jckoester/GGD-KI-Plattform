"""Betrieb (0.76): Läufe, Speicherplatz und Jugendschutz-Filter für `/operations/status`.

Nur lesend; die Bewertung steht in `app/betrieb/zustand.py`. Die letzten Zeilen der Ausgabe
gehen mit hinaus — sie stammen aus den eigenen Skripten und nennen Zählungen, keine Inhalte.
"""
from dataclasses import asdict
from datetime import datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.auth.dependencies import require_role
from app.auth.jwt import JwtPayload
from app.betrieb.konfiguration import befunde as konfiguration_befunde, zaehlende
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


class GuardrailRead(BaseModel):
    zustand: str
    hinweis: str | None
    classifier_model: str | None
    fallback_model: str | None
    checked_at: str | None
    total: int
    failure_rate: float
    counters: dict[str, int]


class BudgetTopfRead(BaseModel):
    topf: str
    posten_eur: float
    zusagen_eur: float
    ueberschuss_eur: float
    verletzt: bool


class BudgetRead(BaseModel):
    """Letzte Prüfung der Budget-Invariante im Montagslauf (seit 0.86)."""

    geprueft_am: datetime
    haushaltsjahr: int
    eingetragen: bool
    verletzt: bool
    unvollstaendig: int
    toepfe: list[BudgetTopfRead]


class BuchungenRead(BaseModel):
    """Verlorene Buchungen der Systemkosten im laufenden Zeitraum (seit 10.12.2026)."""

    anzahl: int
    betrag_usd: float
    erster: datetime
    letzter: datetime


class KonfigBefundRead(BaseModel):
    """Ein Befund der Konfigurationsprüfung (BY, Stufe A); zählt er, steht `zaehlt` auf true."""

    datei: str
    art: str
    name: str
    folge: str
    zaehlt: bool


class BetriebRead(BaseModel):
    in_ordnung: bool
    probleme: int
    verzeichnis_fehlt: bool
    laeufe: list[LaufRead]
    speicher: SpeicherRead | None
    guardrail: GuardrailRead | None
    budget: BudgetRead | None = None
    buchungen: BuchungenRead | None = None
    konfiguration: list[KonfigBefundRead] = []


@router.get("", response_model=BetriebRead)
async def betrieb(_: JwtPayload = Depends(require_role("admin"))) -> BetriebRead:
    z = aktuell()
    s = z.speicher
    kon = konfiguration_befunde()
    # F6: Konfigurationsprobleme zählen nur, wenn sie ein Sicherheitsauslöser sind.
    probleme = z.anzahl_probleme + len(zaehlende(kon))
    return BetriebRead(
        in_ordnung=probleme == 0,
        probleme=probleme,
        verzeichnis_fehlt=z.verzeichnis_fehlt,
        laeufe=[LaufRead(name=l.name, was=l.was, takt=l.takt, zustand=l.zustand, beginn=l.beginn,
                         ende=l.ende, exit_code=l.exit_code, ausgabe=l.ausgabe) for l in z.laeufe],
        speicher=SpeicherRead(pfad=s.pfad, gesamt=s.gesamt, frei=s.frei, frei_prozent=s.frei_prozent,
                              knapp=s.knapp, warn_prozent=settings.disk_warn_percent,
                              warn_gb=settings.disk_warn_gb) if s else None,
        guardrail=GuardrailRead(**asdict(z.guardrail)) if z.guardrail else None,
        budget=_budget(z.budget),
        buchungen=BuchungenRead(**asdict(z.buchungen)) if z.buchungen else None,
        konfiguration=[KonfigBefundRead(datei=b.datei, art=b.art, name=b.name, folge=b.folge,
                                        zaehlt=b.zaehlt) for b in kon],
    )


def _budget(p) -> BudgetRead | None:
    if p is None:
        return None
    return BudgetRead(
        geprueft_am=p.geprueft_am, haushaltsjahr=p.haushaltsjahr, eingetragen=p.eingetragen,
        verletzt=p.verletzt, unvollstaendig=p.unvollstaendig,
        toepfe=[BudgetTopfRead(topf=t.topf, posten_eur=t.posten_eur, zusagen_eur=t.zusagen_eur,
                               ueberschuss_eur=t.ueberschuss_eur, verletzt=t.verletzt)
                for t in p.toepfe],
    )
