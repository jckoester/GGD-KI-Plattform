"""Nachschlag aus dem Schultopf: Wer fast leer ist, holt sich einen Wochenbetrag (Päckchen AI).

Regeln (Budget-Schultopf-Plan):
- Betrag: ein Wochenbetrag der eigenen Stufe (E9).
- Erst, wenn das Guthaben unter `schwelle_anteil` des Wochenbetrags liegt (E28, Vorgabe 15 %).
- Höchstens einer je Kalenderwoche (Tempobremse) und `kontingent_je_halbjahr` je Halbjahr (E5).
- Nur, wenn der Topf der eigenen Rolle ihn deckt (E3).
- Nicht, solange die Haushaltsbremse des Topfs greift (`haushalt.bremslagen`, E19.2, E31): Der
  Haushaltsansatz reicht dann nur noch für die zugesagten Sockel.
- Konten ohne Grenze und ohne Wochenbetrag bekommen keinen.

**Ablauf wie beim Zuschlag** (`zuschlag.py`): erst sperren, dann prüfen, dann der Proxy, dann die
Zeilen, dann Commit. Die Sperre je Person (`sperre.py`) schließt Doppelklicks und den Montagslauf
aus, die Sperre je Topf zwei gleichzeitige Nachschläge, die den Topf gemeinsam überzögen.
Geprüft wird **nach** dem Sperren — sonst kämen zwei Klicks beide durch die Prüfung.

Der Nachschlag ist eine Zeile in `budget_grants` (`art = 'nachschlag'`) und hebt damit wie ein
Zuschlag den Deckel der Aufstockung an — sonst wäre er eine Vorauszahlung der nächsten Wochen.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Callable, Optional
from zoneinfo import ZoneInfo

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.budget import haushalt
from app.budget import topf as topf_mod
from app.budget import wochenstatistik
from app.budget.sperre import sperre, sperre_topf
from app.budget.tiers import get_budget_for, nachschlag_kontingent, nachschlag_schwelle
from app.db.models import BudgetGrant
from app.litellm.client import LiteLLMClient
from app.planning.calendar import SchoolYearConfig

logger = logging.getLogger(__name__)

BERLIN = ZoneInfo("Europe/Berlin")

#: Topf „knapp“, wenn er weniger als so viele Nachschläge der Durchschnittsstufe hergibt (E30).
KNAPP_NACHSCHLAEGE = 10

#: Gründe, warum es gerade keinen Nachschlag gibt — Schlüssel für die Oberfläche.
TEXTE = {
    "kein_wochenbetrag": "Für dein Konto ist kein Wochenbetrag eingestellt.",
    "unbegrenzt": "Dein Konto hat keine Grenze — du brauchst keinen Nachschlag.",
    "genug": "Du hast noch genug Guthaben. Den Nachschlag gibt es, wenn es fast aufgebraucht ist.",
    "diese_woche": "Diese Woche hast du schon einen Nachschlag geholt. Nächste Woche geht es wieder.",
    "kontingent": "Du hast alle Nachschläge dieses Halbjahres genutzt.",
    "topf_leer": "Im Schultopf ist gerade nichts übrig. Dein Wochenbetrag kommt am Montag wie immer.",
    "haushalt": (
        "Das Budget der Schule für dieses Jahr ist so gut wie verplant — Nachschläge sind "
        "pausiert. Dein Wochenbetrag kommt am Montag wie immer."
    ),
    "proxy": "Dein Budget ist gerade nicht erreichbar. Versuch es gleich noch einmal.",
}


@dataclass
class Lage:
    """Was die Oberfläche über den Nachschlag wissen muss."""

    betrag_usd: Optional[float]
    schwelle_usd: Optional[float]
    genutzt: int
    kontingent: int
    diese_woche: bool
    topf: str  # "gut" | "knapp" | "leer"
    #: ``None``, wenn ein Nachschlag jetzt möglich ist; sonst ein Schlüssel aus ``TEXTE``.
    grund: Optional[str] = None
    rest_usd: Optional[float] = None

    @property
    def moeglich(self) -> bool:
        return self.grund is None

    def als_dict(self) -> dict:
        return {
            "betrag_usd": self.betrag_usd,
            "schwelle_usd": self.schwelle_usd,
            "genutzt": self.genutzt,
            "kontingent": self.kontingent,
            "diese_woche": self.diese_woche,
            "topf": self.topf,
            "moeglich": self.moeglich,
            "grund": self.grund,
            "grund_text": TEXTE.get(self.grund) if self.grund else None,
        }


@dataclass
class Ergebnis:
    gebucht: bool
    lage: Lage
    neue_grenze_usd: Optional[float] = None
    extra: dict = field(default_factory=dict)


def _halbjahr_beginn(cfg: SchoolYearConfig, heute: date) -> date:
    return cfg.halbjahreswechsel if heute >= cfg.halbjahreswechsel else cfg.beginn


def _ab(tag: date) -> datetime:
    return datetime.combine(tag, time(), tzinfo=BERLIN)


async def _zaehle(db: AsyncSession, pseudonym: str, schuljahr: str, ab: date) -> int:
    return int(await db.scalar(
        select(func.count()).select_from(BudgetGrant).where(
            BudgetGrant.pseudonym == pseudonym,
            BudgetGrant.schuljahr == schuljahr,
            BudgetGrant.art == "nachschlag",
            BudgetGrant.erstellt_am >= _ab(ab),
        )
    ) or 0)


async def durchschnitt_wochenbetrag(db: AsyncSession, topf: str) -> Optional[float]:
    """Mittlerer Wochenbetrag (Euro) der angemeldeten Konten eines Topfs — für „knapp“ (E30)."""
    zeilen = (await db.execute(text(
        "SELECT role, grade, COUNT(*)::int FROM pseudonym_audit GROUP BY role, grade"
    ))).all()
    summe, anzahl = 0.0, 0
    for role, grade, n in zeilen:
        if topf_mod.topf_von(role) != topf:
            continue
        betrag = get_budget_for([role], grade) or 0.0
        summe += betrag * n
        anzahl += n
    return summe / anzahl if anzahl else None


def topf_stufe(stand_usd: float, eigener_betrag_usd: float, mittel_usd: Optional[float]) -> str:
    """E30: leer = deckt keinen eigenen Nachschlag; knapp = < 10 der Durchschnittsstufe."""
    if stand_usd < eigener_betrag_usd:
        return "leer"
    if mittel_usd and stand_usd < KNAPP_NACHSCHLAEGE * mittel_usd:
        return "knapp"
    return "gut"


async def lage(
    db: AsyncSession, *, pseudonym: str, role: str, roles: list[str], grade: Optional[int],
    user_info: Optional[dict], eur_usd: float, cfg: SchoolYearConfig, heute: date,
) -> Lage:
    """Bewertet die Regeln. Schreibt nichts. ``user_info`` ist die Antwort des Proxys."""
    kontingent = nachschlag_kontingent()
    wochenbetrag_eur = get_budget_for(roles, grade)
    topf = topf_mod.topf_von(role)
    genutzt = await _zaehle(db, pseudonym, cfg.schuljahr, _halbjahr_beginn(cfg, heute))
    diese_woche = await _zaehle(db, pseudonym, cfg.schuljahr, wochenstatistik.montag_von(heute)) > 0

    if not wochenbetrag_eur:
        return Lage(None, None, genutzt, kontingent, diese_woche, "leer", "kein_wochenbetrag")
    betrag = round(wochenbetrag_eur * eur_usd, 6)
    schwelle = round(betrag * nachschlag_schwelle(), 6)

    stand = await topf_mod.stand(db, cfg.schuljahr, topf)
    mittel = await durchschnitt_wochenbetrag(db, topf)
    stufe = topf_stufe(stand, betrag, mittel * eur_usd if mittel else None)

    def ergebnis(grund: Optional[str], rest: Optional[float] = None) -> Lage:
        return Lage(betrag, schwelle, genutzt, kontingent, diese_woche, stufe, grund, rest)

    if user_info is None:
        return ergebnis("proxy")
    grenze = user_info.get("max_budget")
    if grenze is None:
        return ergebnis("unbegrenzt")
    rest = grenze - (user_info.get("spend") or 0.0)
    if rest >= schwelle:
        return ergebnis("genug", rest)
    if diese_woche:
        return ergebnis("diese_woche", rest)
    if genutzt >= kontingent:
        return ergebnis("kontingent", rest)
    if stufe == "leer":
        return ergebnis("topf_leer", rest)
    bremse = (await haushalt.bremslagen(db, heute, eur_usd))[topf]
    if bremse.bremst(betrag / eur_usd):
        return ergebnis("haushalt", rest)
    return ergebnis(None, rest)


async def hole(
    db: AsyncSession, *, pseudonym: str, role: str, roles: list[str], grade: Optional[int],
    eur_usd: float, cfg: SchoolYearConfig, heute: Optional[date] = None,
    client_fabrik: Callable[[], LiteLLMClient] = LiteLLMClient,
) -> Ergebnis:
    """Bucht einen Nachschlag, wenn die Regeln es erlauben. Committet selbst."""
    heute = heute or datetime.now(BERLIN).date()
    topf = topf_mod.topf_von(role)

    await sperre(db, pseudonym)
    await sperre_topf(db, topf)

    client = client_fabrik()
    try:
        try:
            info = await client.get_user(pseudonym)
        except Exception:
            logger.warning("Nachschlag: Proxy nicht erreichbar pseudonym=%s", pseudonym, exc_info=True)
            info = None
        stand = await lage(
            db, pseudonym=pseudonym, role=role, roles=roles, grade=grade,
            user_info=info, eur_usd=eur_usd, cfg=cfg, heute=heute,
        )
        if not stand.moeglich:
            await db.rollback()
            return Ergebnis(False, stand)

        neue_grenze = round(info["max_budget"] + stand.betrag_usd, 6)
        try:
            await client.update_user_budget(pseudonym, max_budget=neue_grenze)
        except Exception:
            logger.warning("Nachschlag am Proxy gescheitert pseudonym=%s", pseudonym, exc_info=True)
            await db.rollback()
            stand.grund = "proxy"
            return Ergebnis(False, stand)
    finally:
        await client.close()

    montag = wochenstatistik.montag_von(heute)
    db.add(BudgetGrant(
        pseudonym=pseudonym, schuljahr=cfg.schuljahr, betrag_usd=stand.betrag_usd,
        grund="Nachschlag aus dem Schultopf", erstellt_von=pseudonym, art="nachschlag",
    ))
    topf_mod.buchen(
        db, schuljahr=cfg.schuljahr, topf=topf, art="nachschlag",
        betrag_usd=-stand.betrag_usd, montag=montag,
    )
    await wochenstatistik.nachschlag_addieren(
        db, montag, wochenstatistik.gruppe_von(role, grade), stand.betrag_usd
    )
    try:
        await db.commit()
    except Exception:
        logger.error(
            "Nachschlag: Grenze am Proxy angehoben, aber NICHT verbucht — Topf und Kontingent "
            "stimmen für %s nicht mehr; von Hand nachtragen.", pseudonym,
        )
        raise

    neu = await lage(
        db, pseudonym=pseudonym, role=role, roles=roles, grade=grade,
        user_info={**info, "max_budget": neue_grenze}, eur_usd=eur_usd, cfg=cfg, heute=heute,
    )
    return Ergebnis(True, neu, neue_grenze)
