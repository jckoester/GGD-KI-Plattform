import asyncio
import logging
from datetime import date, datetime
from pathlib import Path
from typing import Literal, Optional

import yaml
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import require_any_role
from app.auth.jwt import JwtPayload
from app.budget.exchange import get_current_rate
from app.budget.forecast import BELASTBAR_AB_WOCHEN, Hochrechnung, hochrechnen, verlauf
from app.budget import haushalt, invariante, wochenstatistik
from app.budget import topf as topf_mod
from app.budget.schulwochen import anzahl_unterrichtswochen, unterrichtswochen, wochen_bis
from app.budget.tiers import (
    _load_budget_tiers,
    _stufe,
    einheiten_je_euro,
    invalidate_budget_tiers_cache,
    reserve_wochen,
    system_anteil,
    vorsprung_wochen,
)
from app.budget.zuschlag import buche_auf
from app.config import settings
from app.core.paths import aufloesen
from app.core.schreibbar import schreibschutz
from app.db.models import BudgetAnsatz, Group, GroupMembership, PseudonymAudit
from app.db.session import get_db
from app.planning.calendar import load_school_year
from app.litellm import systemkonto
from app.litellm.client import LiteLLMClient
from app.litellm.teams import STUDENT_TEAM_PREFIX, TEACHER_TEAM_ID, VALID_GRADES
from app.core.audit import audit, audit_getrennt

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/budgets", tags=["admin-budgets"])


# Pydantic-Modelle
class GradeInfo(BaseModel):
    key: str  # "jahrgang-5"..."jahrgang-12" | "lehrkraefte"
    label: str  # "Jahrgang 5"..."Jahrgang 12" | "Lehrkräfte"
    grade: Optional[int]  # None für Lehrkräfte
    max_budget_eur: float  # Betrag je **Unterrichtswoche**
    user_count: int  # Nutzer in pseudonym_audit


class HochrechnungInfo(BaseModel):
    """Läuft die Schule auf ihre Jahreszusage zu — und wie belastbar ist die Aussage?"""

    verbraucht_eur: float
    wochen_vergangen: int
    wochen_gesamt: int
    erwartet_eur: Optional[float]
    zugeteilt_eur: Optional[float]
    #: False in den ersten Wochen: Dann verdoppelt eine einzelne Projektwoche die Zahl.
    belastbar: bool


class VerlaufInfo(BaseModel):
    """Eine Kalenderwoche des Schuljahres: kumulierte Zusage und kumulierter Verbrauch."""

    montag: date
    soll_eur: float
    ist_eur: Optional[float]  # None = Woche hat noch nicht begonnen
    unterricht: bool


class SystemInfo(BaseModel):
    """Verbrauch der Plattform selbst seit Schuljahresbeginn (0.12, AP3)."""

    verbraucht_eur: float
    anfragen: int


class BudgetGradesResponse(BaseModel):
    grades: list[GradeInfo]  # aufsteigend nach grade, Lehrkräfte am Ende
    eur_usd_rate: float
    # Zahl, mit der ein Wochenbetrag zur Jahressumme wird (aus school_year.yaml).
    # `None`, wenn die Datei fehlt oder unlesbar ist — die Oberfläche lässt die
    # Jahressumme dann weg, statt eine erfundene Zahl zu zeigen.
    unterrichtswochen: Optional[int]
    hochrechnung: Optional[HochrechnungInfo]
    #: Ist gegen Soll je Kalenderwoche (0.12, AP2). Leer, wenn sich der Verlauf nicht
    #: ermitteln lässt — die Seite bleibt dann ohne Diagramm benutzbar.
    verlauf: list[VerlaufInfo] = []
    #: Einbettungen für Suche und Import — keinem Nutzerbudget angerechnet und in
    #: Hochrechnung und Verlauf nicht enthalten. `None`, wenn nicht ermittelbar.
    system: Optional[SystemInfo] = None
    #: Warum sich die Budget-Stufen nicht speichern lassen (`config/` schreibgeschützt).
    #: `None`, wenn Speichern geht — die Seite sperrt sonst „Speichern" und zeigt den Text.
    schreibschutz: Optional[str] = None


class GradeUpdate(BaseModel):
    key: str
    max_budget_eur: float


class BudgetGradesUpdateRequest(BaseModel):
    grades: list[GradeUpdate]


class BudgetGradesUpdateResult(BaseModel):
    ok: bool
    updated_users: int


@router.get("/grades", response_model=BudgetGradesResponse)
async def get_budget_grades(
    _: JwtPayload = Depends(require_any_role(["budget", "admin"])),
    db: AsyncSession = Depends(get_db),
) -> BudgetGradesResponse:
    """
    Gibt die Budget-Einstellungen pro Jahrgang/Rolle zurück.
    Enthält auch die Nutzerzahlen aus der pseudonym_audit-Tabelle.
    """
    rows = await _stufenzeilen(db)

    # EUR/USD-Kurs
    eur_usd_rate = await get_current_rate(db)

    wochen: Optional[int] = None
    try:
        wochen = anzahl_unterrichtswochen()
    except Exception:
        # Fehlende oder kaputte school_year.yaml darf die Budget-Seite nicht
        # unbenutzbar machen — die Oberfläche lässt die Jahressumme dann weg.
        logger.exception("Unterrichtswochen nicht ermittelbar")

    hochrechnung, verlauf_punkte = await _hochrechnung(db, rows, wochen, eur_usd_rate)
    return BudgetGradesResponse(
        grades=rows, eur_usd_rate=eur_usd_rate, unterrichtswochen=wochen,
        hochrechnung=hochrechnung, verlauf=verlauf_punkte,
        # Zuletzt: Scheitert die Abfrage (Migration fehlt), ist die Sitzung danach
        # unbrauchbar — davor stehende Abfragen wären mit ihr gescheitert.
        system=await _systemverbrauch(db, eur_usd_rate),
        schreibschutz=schreibschutz(aufloesen(settings.budget_tiers_path)),
    )


async def _stufenzeilen(db: AsyncSession) -> list[GradeInfo]:
    """Wochenbetrag und angemeldete Konten je Jahrgang, Lehrkräfte am Ende."""
    # YAML laden
    config = _load_budget_tiers()

    # Nutzeranzahl aus pseudonym_audit
    result = await db.execute(
        text("SELECT role, grade, COUNT(*)::int FROM pseudonym_audit GROUP BY role, grade")
    )
    counts = {(row[0], row[1]): row[2] for row in result.fetchall()}

    # GradeInfo-Liste bauen
    rows = []
    for g in sorted(VALID_GRADES):
        rows.append(GradeInfo(
            key=f"{STUDENT_TEAM_PREFIX}{g}",
            label=f"Jahrgang {g}",
            grade=g,
            max_budget_eur=_stufe(config.get("grades", {}).get(g, {})) or 0.0,
            user_count=counts.get(("student", g), 0),
        ))

    teacher_count = sum(v for (role, _), v in counts.items() if role == "teacher")
    rows.append(GradeInfo(
        key=TEACHER_TEAM_ID,
        label="Lehrkräfte",
        grade=None,
        max_budget_eur=_stufe(config.get("roles", {}).get("teacher", {})) or 0.0,
        user_count=teacher_count,
    ))
    return rows


async def _systemverbrauch(db: AsyncSession, eur_usd: float) -> Optional[SystemInfo]:
    """Was die Plattform selbst verbraucht hat, seit Schuljahresbeginn.

    Steht **neben** der Hochrechnung, nicht in ihr: Kein Nutzerbudget trägt diese
    Kosten, und die Zusage, gegen die hochgerechnet wird, sieht sie nicht vor. Dieselbe
    Währungsregel wie dort (siehe `_hochrechnung`).
    """
    try:
        betrag, anfragen = await systemkonto.summe(db, load_school_year().beginn)
    except Exception:
        logger.exception("Systemverbrauch nicht ermittelbar")
        return None
    return SystemInfo(verbraucht_eur=betrag / eur_usd, anfragen=anfragen)


async def _wochenverbrauch(db: AsyncSession, beginn: date, eur_usd: float) -> dict[date, float]:
    """Verbrauch je Kalenderwoche (Montag, Ortszeit) seit Schuljahresbeginn, in Euro.

    ⚠️ **Die einzige Quelle für den Verbrauch auf dieser Seite.** Die Hochrechnung
    summiert genau diese Wochen, der Verlauf kumuliert sie — der letzte Punkt der
    Ist-Linie ist damit die Zahl „bisher verbraucht", per Konstruktion und nicht, weil
    zwei Abfragen zufällig übereinstimmen.

    **Zwei Quellen, je Woche die größere** (seit 0119): die Nachrichten (aktuell, auch für
    die laufende Woche) und die Wochenstatistik (`app/budget/wochenstatistik.py`), die
    Wochen festhält, deren Chats schon gelöscht sind. Weniger als dort kann in den
    Nachrichten nur stehen, weil gelöscht wurde — mehr nur, weil der Montagslauf die
    Woche noch nicht abgeschlossen hat.
    """
    zeilen = (await db.execute(
        text(
            "SELECT (DATE_TRUNC('week', m.created_at AT TIME ZONE 'Europe/Berlin'))::date "
            "AS montag, COALESCE(SUM(m.cost_usd), 0)::float AS summe "
            "FROM messages m WHERE m.cost_usd IS NOT NULL AND m.created_at >= :beginn "
            "GROUP BY 1"
        ),
        {"beginn": beginn},
    )).all()
    je_woche = {z.montag: z.summe for z in zeilen}
    for montag, summe in (await wochenstatistik.verbrauch_je_woche(db, beginn)).items():
        je_woche[montag] = max(je_woche.get(montag, 0.0), summe)
    return {montag: summe / eur_usd for montag, summe in je_woche.items()}


async def _hochrechnung(
    db: AsyncSession, rows: list[GradeInfo], wochen: Optional[int], eur_usd: float
) -> tuple[Optional[HochrechnungInfo], list[VerlaufInfo]]:
    """Bisheriger Verbrauch im laufenden Schuljahr, hochgerechnet aufs ganze Jahr.

    Der Verbrauch kommt aus der **eigenen** Datenbank (`messages.cost_usd`), nicht vom
    Proxy: Dort wäre er nur je Nutzer abrufbar, und 800 Einzelabfragen für eine
    Übersichtsseite verbieten sich.

    ⚠️ Die Spalte heißt historisch `cost_usd`, führt aber die Einheit der LiteLLM-Preise —
    im Euro-Betrieb also Euro (siehe `LITELLM_PRICE_CURRENCY`). Deshalb wird hier **nicht**
    umgerechnet: `get_current_rate` liefert dann 1,0, und eine zweite Division wäre falsch.
    """
    if not wochen:
        return None, []
    try:
        cfg = load_school_year()
        heute = date.today()
        vergangen = len(wochen_bis(heute, cfg))
        je_woche = await _wochenverbrauch(db, cfg.beginn, eur_usd)
        verbraucht = sum(je_woche.values())
        wochensumme = sum(r.max_budget_eur * r.user_count for r in rows)
        zugeteilt = wochensumme * wochen
        h: Hochrechnung = hochrechnen(
            verbraucht_eur=verbraucht,
            wochen_vergangen=vergangen,
            wochen_gesamt=wochen,
            zugeteilt_eur=zugeteilt or None,
        )
        punkte = verlauf(
            beginn=cfg.beginn,
            ende=cfg.ende,
            unterrichts_montage={w.montag for w in unterrichtswochen(cfg)},
            wochensumme_eur=wochensumme,
            ist_je_woche=je_woche,
            heute=heute,
        )
        return HochrechnungInfo(**h.__dict__), [VerlaufInfo(**p.__dict__) for p in punkte]
    except Exception:
        # Die Budget-Seite muss ohne die Hochrechnung benutzbar bleiben — sie ist
        # Zusatzinformation, nicht ihr Zweck.
        logger.exception("Hochrechnung nicht ermittelbar")
        return None, []


@router.post("/grades", response_model=BudgetGradesUpdateResult)
async def update_budget_grades(
    body: BudgetGradesUpdateRequest,
    current_user: JwtPayload = Depends(require_any_role(["budget", "admin"])),
    db: AsyncSession = Depends(get_db),
) -> BudgetGradesUpdateResult:
    """
    Aktualisiert die budgets pro Jahrgang/Rolle.
    
    - Validiert, dass alle max_budget_eur > 0 sind
    - Validiert, dass alle Keys bekannt sind (jahrgang-5...jahrgang-12 oder lehrkraefte)
    - Schreibt die YAML atomar (tmp + replace)
    - Invalidiert den Cache
    - Aktualisiert alle betroffenen LiteLLM-User-Budgets parallel
    """
    # 1. Validieren: max_budget_eur > 0 für alle Einträge
    for update in body.grades:
        if update.max_budget_eur <= 0:
            raise HTTPException(
                status_code=422,
                detail=f"max_budget_eur muss > 0 sein, erhalten: {update.max_budget_eur} für {update.key}"
            )

    # 2. Bekannte Keys bestimmen
    valid_keys = {f"{STUDENT_TEAM_PREFIX}{g}" for g in VALID_GRADES} | {TEACHER_TEAM_ID}
    unknown = {u.key for u in body.grades} - valid_keys
    if unknown:
        raise HTTPException(
            status_code=422,
            detail=f"Unbekannte Keys: {sorted(unknown)}"
        )

    # 3. Schreibbar? Vor jeder Änderung — sonst bräche der Lauf nach dem Lesen ab, und
    # die Meldung wäre ein 500 statt eines Satzes, mit dem ein Admin etwas anfangen kann.
    config_path = aufloesen(settings.budget_tiers_path)
    gesperrt = schreibschutz(config_path)
    if gesperrt:
        raise HTTPException(status_code=503, detail=gesperrt)

    # YAML lesen (aktueller Stand)
    with open(config_path, encoding="utf-8") as f:
        raw = yaml.safe_load(f)

    # 4. YAML-Struktur aktualisieren
    def _eintrag(key: str) -> dict:
        if key == TEACHER_TEAM_ID:
            return raw.setdefault("roles", {}).setdefault("teacher", {})
        grade = int(key[len(STUDENT_TEAM_PREFIX):])
        return raw.setdefault("grades", {}).setdefault(grade, {})

    for update in body.grades:
        eintrag = _eintrag(update.key)
        eintrag["wochenbudget_eur"] = update.max_budget_eur
        # Reste des Monatsmodells mit ausräumen, falls die Datei noch welche trägt.
        eintrag.pop("max_budget_eur", None)
        eintrag.pop("budget_duration", None)

    # 5. Atomar schreiben
    tmp = config_path.with_suffix(".yaml.tmp")
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            yaml.dump(raw, f, allow_unicode=True, default_flow_style=False)
        tmp.replace(config_path)
    except OSError as exc:
        logger.error("budget_tiers.yaml nicht geschrieben: %s", exc)
        raise HTTPException(
            status_code=503,
            detail=f"{config_path} ließ sich nicht schreiben ({exc.strerror or exc}).",
        ) from None

    # 6. Cache invalidieren
    invalidate_budget_tiers_cache()

    # 7. Betroffene Nutzer ermitteln (geänderte Keys)
    changed_keys = {u.key for u in body.grades}
    tasks = []  # [(pseudonym, new_eur)]
    
    for update in body.grades:
        if update.key == TEACHER_TEAM_ID:
            result = await db.execute(
                text("SELECT pseudonym FROM pseudonym_audit WHERE role = 'teacher'")
            )

        else:
            grade = int(update.key[len(STUDENT_TEAM_PREFIX):])
            result = await db.execute(
                text("SELECT pseudonym FROM pseudonym_audit WHERE role = 'student' AND grade = :g"),
                {"g": grade}
            )


        for row in result.fetchall():
            tasks.append((row[0], update.max_budget_eur))

    # 8. LiteLLM-Budgets parallel aktualisieren
    eur_usd = await get_current_rate(db)
    sem = asyncio.Semaphore(10)
    success = 0

    async def update_one(pseudonym: str, eur: float) -> None:
        nonlocal success
        async with sem:
            usd = round(eur * eur_usd, 2)
            client = LiteLLMClient()
            try:
                await client.update_user_budget(pseudonym, usd)
                success += 1
                logger.info("Budget-Update erfolgreich für %s: %.2f USD", pseudonym, usd)
            except Exception:
                logger.exception("Budget-Update fehlgeschlagen für %s", pseudonym)
            finally:
                await client.close()

    try:
        await asyncio.gather(*[update_one(p, e) for p, e in tasks])
    except Exception:
        logger.exception("Fehler beim parallelen Budget-Update")

    logger.info("Budget-Update abgeschlossen: %d/%d Nutzer erfolgreich aktualisiert", success, len(tasks))

    await audit_getrennt("admin", "budget_changed", akteur=current_user,
                         daten={"wochenbetrag_eur": {g.key: g.max_budget_eur for g in body.grades},
                                "konten_aktualisiert": success})
    return BudgetGradesUpdateResult(ok=True, updated_users=success)


# ── Haushaltsansatz (Päckchen AI, Teil B, Schritt 1) ─────────────────────────
#
# Drei Posten je Haushaltsjahr (E27), eingetragen in Euro. Die Schulleitung geht vom festen
# Gesamtbetrag aus und verteilt ihn; die Seite rechnet die Verteilung (`lib/haushaltsansatz.js`)
# und zeigt in der Tabelle der Wochenbeträge, was je Woche verfügbar ist — dafür braucht sie
# die Unterrichtswochen je Haushaltsjahr (geschätzt nach dem laufenden Schuljahr, E33).


class AnsatzJahr(BaseModel):
    haushaltsjahr: int
    von: date
    bis: date
    eingetragen: bool
    bearbeitbar: bool
    #: Unterrichtswochen des Haushaltsjahres (Schablone aus dem geladenen Schuljahr).
    unterrichtswochen: Optional[int] = None
    schueler_eur: Optional[float] = None
    lehrkraefte_eur: Optional[float] = None
    system_eur: Optional[float] = None
    summe_eur: Optional[float] = None
    #: Vorgeplante Wochenbeträge (`betraege`) und Nutzerzahlen (`personen`) je Schlüssel.
    planung: Optional[dict] = None
    geaendert_am: Optional[datetime] = None


class AnsatzAntwort(BaseModel):
    laufendes_jahr: int
    #: Nächstes und laufendes Jahr immer (auch ohne Eintrag), danach das Archiv absteigend.
    jahre: list[AnsatzJahr]
    #: Vorgabe für den Systemposten als Anteil des Schülerpostens (E22).
    system_anteil: float


class AnsatzEintrag(BaseModel):
    schueler_eur: float = Field(ge=0, le=1_000_000)
    lehrkraefte_eur: float = Field(ge=0, le=1_000_000)
    system_eur: float = Field(ge=0, le=1_000_000)


def _wochen_im_jahr(jahr: int) -> Optional[int]:
    try:
        return haushalt.schablone((w.montag for w in unterrichtswochen()), jahr).gesamt
    except Exception:
        logger.exception("Unterrichtswochen nicht ermittelbar")
        return None


def _jahr(jahr: int, zeile, heute: date) -> AnsatzJahr:
    von, bis = haushalt.zeitraum(jahr)
    werte = {}
    if zeile is not None:
        a = haushalt.Ansatz.aus_zeile(zeile)
        werte = dict(schueler_eur=a.schueler_eur, lehrkraefte_eur=a.lehrkraefte_eur,
                     system_eur=a.system_eur, summe_eur=a.summe_eur,
                     planung=zeile.planung, geaendert_am=zeile.geaendert_am)
    return AnsatzJahr(haushaltsjahr=jahr, von=von, bis=bis, eingetragen=zeile is not None,
                      bearbeitbar=haushalt.bearbeitbar(jahr, heute),
                      unterrichtswochen=_wochen_im_jahr(jahr), **werte)


@router.get("/ansatz", response_model=AnsatzAntwort)
async def ansatz_lesen(
    _: JwtPayload = Depends(require_any_role(["budget", "admin"])),
    db: AsyncSession = Depends(get_db),
) -> AnsatzAntwort:
    heute = date.today()
    laufend = haushalt.haushaltsjahr(heute)
    eingetragen = await haushalt.alle(db)
    jahre = [_jahr(j, eingetragen.get(j), heute) for j in (laufend + 1, laufend)]
    jahre += [_jahr(j, eingetragen[j], heute)
              for j in sorted(eingetragen, reverse=True) if j < laufend]
    return AnsatzAntwort(laufendes_jahr=laufend, jahre=jahre, system_anteil=system_anteil())


@router.put("/ansatz/{jahr}", response_model=AnsatzJahr)
async def ansatz_setzen(
    jahr: int,
    body: AnsatzEintrag,
    current_user: JwtPayload = Depends(require_any_role(["budget", "admin"])),
    db: AsyncSession = Depends(get_db),
) -> AnsatzJahr:
    heute = date.today()
    neu = haushalt.Ansatz(body.schueler_eur, body.lehrkraefte_eur, body.system_eur)
    try:
        alt = await haushalt.setzen(db, jahr, neu, heute=heute)
    except haushalt.NichtBearbeitbar as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None

    def _posten(a):
        return None if a is None else {"schueler": a.schueler_eur, "lehrkraefte": a.lehrkraefte_eur,
                                       "system": a.system_eur}

    await audit(db, "admin", "budget_plan_changed", akteur=current_user,
                ziel=("haushaltsjahr", jahr),
                daten={"vorher_eur": _posten(alt), "nachher_eur": _posten(neu)})
    await db.commit()
    zeile = await db.get(BudgetAnsatz, jahr)
    await db.refresh(zeile)
    return _jahr(jahr, zeile, heute)


class PlanungEintrag(BaseModel):
    """Vorgeplante Wochenbeträge fürs nächste Haushaltsjahr (E40)."""

    betraege: dict[str, float]
    personen: dict[str, int] = {}

    @model_validator(mode="after")
    def _pruefen(self) -> "PlanungEintrag":
        gueltig = {f"{STUDENT_TEAM_PREFIX}{g}" for g in VALID_GRADES} | {TEACHER_TEAM_ID}
        unbekannt = (set(self.betraege) | set(self.personen)) - gueltig
        if unbekannt:
            raise ValueError(f"Unbekannte Schlüssel: {sorted(unbekannt)}")
        if any(not 0 < b <= 1000 for b in self.betraege.values()):
            raise ValueError("Wochenbeträge müssen größer als 0 sein.")
        if any(n < 0 for n in self.personen.values()):
            raise ValueError("Nutzerzahlen dürfen nicht negativ sein.")
        return self


@router.put("/ansatz/{jahr}/planung", response_model=AnsatzJahr)
async def planung_speichern(
    jahr: int,
    body: PlanungEintrag,
    _: JwtPayload = Depends(require_any_role(["budget", "admin"])),
    db: AsyncSession = Depends(get_db),
) -> AnsatzJahr:
    """Speichert die Planung — ändert keinen geltenden Wochenbetrag (die Übernahme geht über
    `POST /grades` mit Bestätigung und Protokoll)."""
    heute = date.today()
    try:
        await haushalt.planung_setzen(db, jahr, body.betraege, body.personen, heute=heute)
    except haushalt.NichtBearbeitbar as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    await db.commit()
    zeile = await db.get(BudgetAnsatz, jahr)
    await db.refresh(zeile)
    return _jahr(jahr, zeile, heute)


# ── Schultopf: Reserve und Korrektur (Päckchen AI, Teil B, Schritt 4; E25) ────
#
# Bis 0.85 nur über `scripts/budget_topf.py`. Beträge in Euro, gebucht in der Währung des
# Proxys (aktueller Kurs). Den Vorschlag für die Reserve rechnet die Seite:
# `reserve_wochen` × mittlerer Wochenbetrag × Personen (E6), die Personenzahl ist überschreibbar.


class TopfBuchung(BaseModel):
    art: str
    betrag_eur: float
    grund: Optional[str]
    erstellt_am: datetime


class TopfInfo(BaseModel):
    topf: Literal["schueler", "lehrkraefte"]
    stand_eur: float
    #: Summen des Schuljahres je Art (reserve, verfall, nachschlag ≤ 0, korrektur).
    summen_eur: dict[str, float]
    konten: int
    #: Mittlerer Wochenbetrag der angemeldeten Konten (ohne Konten: Mittel der Stufen).
    wochenbetrag_schnitt_eur: float


class TopfAntwort(BaseModel):
    schuljahr: str
    reserve_wochen: int
    toepfe: list[TopfInfo]
    #: Letzte Reserve- und Korrekturbuchungen, beide Töpfe, neueste zuerst.
    buchungen: list[dict]


class TopfEintrag(BaseModel):
    topf: Literal["schueler", "lehrkraefte"]
    art: Literal["reserve", "korrektur"]
    betrag_eur: float = Field(ge=-100_000, le=100_000)
    grund: str = Field(min_length=3, max_length=300)

    @model_validator(mode="after")
    def _vorzeichen(self) -> "TopfEintrag":
        if self.art == "reserve" and self.betrag_eur <= 0:
            raise ValueError("Eine Reserve muss größer als null sein.")
        if self.betrag_eur == 0:
            raise ValueError("Eine Buchung über 0 € ändert nichts.")
        return self


async def _topf_antwort(db: AsyncSession) -> TopfAntwort:
    schuljahr = load_school_year().schuljahr
    kurs = await get_current_rate(db)
    rows = await _stufenzeilen(db)
    toepfe = []
    for name in topf_mod.TOEPFE:
        eigene = [r for r in rows if (r.grade is None) == (name == "lehrkraefte")]
        konten = sum(r.user_count for r in eigene)
        if konten:
            schnitt = sum(r.max_budget_eur * r.user_count for r in eigene) / konten
        else:
            schnitt = sum(r.max_budget_eur for r in eigene) / len(eigene) if eigene else 0.0
        summen = await topf_mod.summen_je_art(db, schuljahr, name)
        toepfe.append(TopfInfo(
            topf=name, stand_eur=round(sum(summen.values()) / kurs, 2),
            summen_eur={k: round(v / kurs, 2) for k, v in summen.items()},
            konten=konten, wochenbetrag_schnitt_eur=round(schnitt, 4),
        ))
    buchungen = [
        {"topf": b.topf, "art": b.art, "betrag_eur": round(float(b.betrag_usd) / kurs, 2),
         "grund": b.grund, "erstellt_am": b.erstellt_am}
        for b in await topf_mod.letzte_buchungen(db, schuljahr)
    ]
    return TopfAntwort(schuljahr=schuljahr, reserve_wochen=reserve_wochen(), toepfe=toepfe,
                       buchungen=buchungen)


@router.get("/topf", response_model=TopfAntwort)
async def topf_lesen(
    _: JwtPayload = Depends(require_any_role(["budget", "admin"])),
    db: AsyncSession = Depends(get_db),
) -> TopfAntwort:
    return await _topf_antwort(db)


@router.post("/topf", response_model=TopfAntwort)
async def topf_buchen(
    body: TopfEintrag,
    current_user: JwtPayload = Depends(require_any_role(["budget", "admin"])),
    db: AsyncSession = Depends(get_db),
) -> TopfAntwort:
    """Reserve oder Korrektur in einen Topf buchen (Korrektur auch negativ)."""
    schuljahr = load_school_year().schuljahr
    kurs = await get_current_rate(db)
    topf_mod.buchen(db, schuljahr=schuljahr, topf=body.topf, art=body.art,
                    betrag_usd=round(body.betrag_eur * kurs, 6), grund=body.grund.strip())
    # Der Grund steht in der Buchung selbst; ins Protokoll nur die Handlung (wie beim Zuschlag).
    await audit(db, "admin", "budget_pot_booked", akteur=current_user,
                ziel=("topf", body.topf),
                daten={"art": body.art, "betrag_eur": body.betrag_eur, "schuljahr": schuljahr})
    await db.commit()
    return await _topf_antwort(db)


# ── Haushaltsjahr-Sicht (Päckchen AI, Teil B, Schritt 2) ─────────────────────
#
# Verbrauch Dezember–November je Posten gegen den Ansatz (E19, E26), linear hochgerechnet wie
# die Schuljahres-Hochrechnung, dazu die Zusage der Wochenbeträge und ihr Höchstfall (E21):
# Wer den Vorsprung voll stehen lässt, kann bis zu `vorsprung_wochen` Wochenbeträge mehr
# verbrauchen. Systemkosten nach Zweck (E22). Euro wie überall auf der Seite: geteilt durch
# `get_current_rate` (E32) — im Euro-Betrieb 1,0.


class PostenSicht(BaseModel):
    posten: Literal["schueler", "lehrkraefte", "system", "summe"]
    ansatz_eur: Optional[float]
    verbraucht_eur: float
    erwartet_eur: Optional[float]
    #: Wochenbeträge × angemeldete Konten × Unterrichtswochen. System: geschätzter Anteil.
    zusage_eur: Optional[float]
    #: Zusage plus der volle Vorsprung (E21).
    hoechstfall_eur: Optional[float]
    ueber_ansatz: bool = False
    hoechstfall_ueber_ansatz: bool = False


class ZweckSicht(BaseModel):
    zweck: str
    verbraucht_eur: float
    anfragen: int


class BremseInfo(BaseModel):
    """Haushaltsbremse eines Topfs (E19.2, E31): pausiert Nachschläge, wenn der Spielraum fehlt."""

    topf: Literal["schueler", "lehrkraefte"]
    eingetragen: bool
    #: Schüler:innen: ihr Posten plus der Systemposten.
    posten_eur: Optional[float]
    verbraucht_eur: float
    #: Bis Ende November noch zugesagte Sockel (Schüler:innen mit Systemzuschlag).
    ausstehend_eur: float
    spielraum_eur: Optional[float]
    gebremst: bool


class HaushaltsjahrSicht(BaseModel):
    haushaltsjahr: int
    von: date
    bis: date
    eingetragen: bool
    wochen_vergangen: Optional[int]
    wochen_gesamt: Optional[int]
    #: Wochen, die nicht aus dem echten Kalender stammen, sondern geschätzt sind (E33).
    wochen_geschaetzt: Optional[int]
    belastbar: bool
    vorsprung_wochen: int
    system_anteil: float
    schueler_konten: int
    lehrkraefte_konten: int
    posten: list[PostenSicht]
    system_zwecke: list[ZweckSicht]
    #: Nur für das laufende Haushaltsjahr — für andere gibt es keine Bremse.
    bremse: list[BremseInfo] = []
    #: Letzte Prüfung der Invariante im Montagslauf, wenn sie dieses Haushaltsjahr betraf.
    waechter: Optional[dict] = None


def _r(x: Optional[float]) -> Optional[float]:
    return None if x is None else round(x, 2)


def _summe(werte: dict[str, Optional[float]]) -> Optional[float]:
    """Summe der drei Posten — oder None, wenn einer fehlt."""
    if any(v is None for v in werte.values()):
        return None
    return sum(werte.values())


@router.get("/haushaltsjahr", response_model=HaushaltsjahrSicht)
async def haushaltsjahr_sicht(
    jahr: Optional[int] = Query(None, description="Ohne Angabe das laufende Haushaltsjahr."),
    _: JwtPayload = Depends(require_any_role(["budget", "admin"])),
    db: AsyncSession = Depends(get_db),
) -> HaushaltsjahrSicht:
    heute = date.today()
    laufend = haushalt.haushaltsjahr(heute)
    jahr = laufend if jahr is None else jahr
    if not 2000 <= jahr <= laufend + 1:
        raise HTTPException(status_code=422, detail=f"Haushaltsjahr {jahr} liegt außerhalb.")
    von, bis = haushalt.zeitraum(jahr)
    eur_usd = await get_current_rate(db)
    rows = await _stufenzeilen(db)
    anteil = system_anteil()
    vorsprung = vorsprung_wochen()

    sch: Optional[haushalt.Wochenschablone] = None
    try:
        sch = haushalt.schablone((w.montag for w in unterrichtswochen()), jahr)
    except Exception:
        logger.exception("Unterrichtswochen nicht ermittelbar")
    gesamt = sch.gesamt if sch else None
    vergangen = sch.vergangen(heute) if sch else None

    verbrauch = {k: v / eur_usd for k, v in (await haushalt.verbrauch_je_topf(db, jahr)).items()}
    zwecke = await haushalt.system_je_zweck(db, jahr)
    verbrauch["system"] = sum(b for b, _ in zwecke.values()) / eur_usd

    wochensumme = {
        "schueler": sum(r.max_budget_eur * r.user_count for r in rows if r.grade is not None),
        "lehrkraefte": sum(r.max_budget_eur * r.user_count for r in rows if r.grade is None),
    }
    zusage: dict[str, Optional[float]] = {k: None for k in ("schueler", "lehrkraefte", "system")}
    hoechst: dict[str, Optional[float]] = dict(zusage)
    if gesamt:
        for k in ("schueler", "lehrkraefte"):
            zusage[k] = wochensumme[k] * gesamt
            hoechst[k] = wochensumme[k] * (gesamt + vorsprung)
        zusage["system"] = zusage["schueler"] * anteil
        hoechst["system"] = hoechst["schueler"] * anteil

    ansatz = await haushalt.lesen(db, jahr)
    ansatz_je = None if ansatz is None else {
        "schueler": ansatz.schueler_eur, "lehrkraefte": ansatz.lehrkraefte_eur,
        "system": ansatz.system_eur, "summe": ansatz.summe_eur,
    }

    def _erwartet(v: float) -> Optional[float]:
        if not gesamt or not vergangen:
            return None
        return v / min(vergangen, gesamt) * gesamt

    def _posten(k: str, v: float, z: Optional[float], h: Optional[float]) -> PostenSicht:
        a = ansatz_je[k] if ansatz_je else None
        e = _erwartet(v)
        return PostenSicht(
            posten=k, ansatz_eur=a, verbraucht_eur=round(v, 2), erwartet_eur=_r(e),
            zusage_eur=_r(z), hoechstfall_eur=_r(h),
            ueber_ansatz=a is not None and e is not None and e > a,
            hoechstfall_ueber_ansatz=a is not None and h is not None and h > a,
        )

    posten = [_posten(k, verbrauch[k], zusage[k], hoechst[k])
              for k in ("schueler", "lehrkraefte", "system")]
    posten.append(_posten("summe", sum(verbrauch.values()), _summe(zusage), _summe(hoechst)))

    bremse: list[BremseInfo] = []
    if jahr == laufend:
        lagen = await haushalt.bremslagen(db, heute, eur_usd, frisch=True)
        bremse = [
            BremseInfo(topf=b.topf, eingetragen=b.eingetragen, posten_eur=b.posten_eur,
                       verbraucht_eur=b.verbraucht_eur, ausstehend_eur=b.ausstehend_eur,
                       spielraum_eur=b.spielraum_eur, gebremst=b.bremst())
            for b in lagen.values()
        ]

    pruefung = invariante.aktuell()
    waechter = pruefung.als_dict() if pruefung and pruefung.haushaltsjahr == jahr else None

    return HaushaltsjahrSicht(
        bremse=bremse, waechter=waechter,
        haushaltsjahr=jahr, von=von, bis=bis, eingetragen=ansatz is not None,
        wochen_vergangen=vergangen, wochen_gesamt=gesamt,
        wochen_geschaetzt=sch.geschaetzt if sch else None,
        belastbar=bool(vergangen and vergangen >= BELASTBAR_AB_WOCHEN),
        vorsprung_wochen=vorsprung, system_anteil=anteil,
        schueler_konten=sum(r.user_count for r in rows if r.grade is not None),
        lehrkraefte_konten=sum(r.user_count for r in rows if r.grade is None),
        posten=posten,
        system_zwecke=sorted(
            (ZweckSicht(zweck=z, verbraucht_eur=round(b / eur_usd, 4), anfragen=n)
             for z, (b, n) in zwecke.items()),
            key=lambda z: -z.verbraucht_eur,
        ),
    )


# ── Zuschläge von Hand (0.12, Paket 2, AP1) ───────────────────────────────────
#
# Einzelne Person oder Gruppe, je Mitglied ein Betrag (F1), endet mit dem Schuljahr (F2),
# vergeben von allen, die Budget verwalten (F3). Die Rechnung dahinter steht in
# `app/budget/accrual.py`, der Ablauf in `app/budget/zuschlag.py`.
#
# **Kein fest eingebauter Höchstbetrag.** Gegen einen Tippfehler (5,00 → 500) schützt der
# Probelauf: Er nennt Anzahl und Summe, **bevor** gebucht wird — „28 × 5 € = 140 €" ist
# eine andere Entscheidung als „5 €". Eine feste Grenze im Code wäre eine Schulentscheidung,
# die jemand anderes getroffen hat.

Mitgliederwahl = Literal["alle", "schueler", "lehrkraefte"]


class ZuschlagAnfrage(BaseModel):
    betrag_eur: float = Field(gt=0, description="Je Person, nicht für die ganze Gruppe.")
    grund: str = Field(min_length=3, max_length=500)
    pseudonym: Optional[str] = None
    gruppe_id: Optional[int] = None
    #: Nur bei Gruppen. ⚠️ Eine Unterrichtsgruppe hat auch Lehrkräfte als Mitglieder —
    #: „alle" träfe bei „Klasse 7b" die Lehrkraft mit.
    mitglieder: Mitgliederwahl = "alle"
    #: Nur zählen und rechnen, nichts buchen.
    probelauf: bool = False

    @model_validator(mode="after")
    def _genau_ein_ziel(self) -> "ZuschlagAnfrage":
        if (self.pseudonym is None) == (self.gruppe_id is None):
            raise ValueError("Genau eines angeben: pseudonym oder gruppe_id.")
        return self


class ZuschlagVorschau(BaseModel):
    anzahl: int
    schueler: int
    lehrkraefte: int
    #: Mitglieder ohne Rolle in der Gruppe — werden bei „schueler"/„lehrkraefte" nicht
    #: getroffen, bei „alle" schon.
    ohne_rolle: int
    betrag_eur: float
    summe_eur: float
    einheiten_je_person: int
    gruppenname: Optional[str] = None


class ZuschlagErgebnis(BaseModel):
    gebucht: int
    fehlgeschlagen: list[str]
    unbegrenzt: list[str]


#: So viele Zeichen zeigt das Profil als **Kennung**. 12 Hex-Zeichen sind 48 Bit — bei
#: einigen hundert Konten ist ein Zusammenfall praktisch ausgeschlossen, und falls doch,
#: meldet die Auflösung ihn, statt zu raten.
KENNUNG_LAENGE = 12


async def _person_zur_kennung(db: AsyncSession, eingabe: str) -> PseudonymAudit:
    """Volles Pseudonym oder Kennung (die ersten 12 Zeichen) → das Konto.

    **Warum eine Kennung.** Der Server kennt keine Namen — das ist das
    Pseudonymisierungsprinzip, und es bleibt unberührt. Wer einer Lehrkraft etwas
    aufbuchen will, braucht deshalb deren Mitwirkung: Sie liest ihre Kennung im Profil ab
    und nennt sie. Den Namen erfährt dabei nur der Mensch, nie der Server.

    Leerzeichen und Großschreibung werden ignoriert — das Profil zeigt die Kennung in
    Vierergruppen („a3f9 c2b8 1e04"), damit sie sich vorlesen lässt.
    """
    kennung = "".join(eingabe.split()).lower()
    if len(kennung) < KENNUNG_LAENGE or any(z not in "0123456789abcdef" for z in kennung):
        raise HTTPException(
            422, detail=f"Eine Kennung hat {KENNUNG_LAENGE} Zeichen aus 0–9 und a–f."
        )
    treffer = (await db.execute(
        select(PseudonymAudit)
        .where(PseudonymAudit.pseudonym.startswith(kennung))
        .limit(2)
    )).scalars().all()
    if not treffer:
        # Früh und deutlich: Sonst schlüge erst der Proxy fehl, und die Meldung spräche
        # von einer Störung statt von einem Tippfehler.
        raise HTTPException(404, detail="Diese Kennung ist nicht bekannt.")
    if len(treffer) > 1:
        raise HTTPException(
            409, detail="Diese Kennung ist nicht eindeutig — bitte mehr Zeichen angeben."
        )
    return treffer[0]


async def _ziele(db: AsyncSession, anfrage: ZuschlagAnfrage) -> tuple[list[tuple[str, Optional[str]]], Optional[str]]:
    """(Pseudonym, Rolle in der Gruppe) je Ziel — plus Gruppenname für die Vorschau."""
    if anfrage.pseudonym is not None:
        bekannt = await _person_zur_kennung(db, anfrage.pseudonym)
        return [(bekannt.pseudonym, bekannt.role)], None

    gruppe = await db.get(Group, anfrage.gruppe_id)
    if gruppe is None:
        raise HTTPException(404, detail="Gruppe nicht gefunden.")
    zeilen = (await db.execute(
        select(GroupMembership.pseudonym, GroupMembership.role_in_group)
        .where(GroupMembership.group_id == anfrage.gruppe_id)
    )).all()
    filter_rolle = {"schueler": "student", "lehrkraefte": "teacher"}.get(anfrage.mitglieder)
    if filter_rolle is not None:
        zeilen = [z for z in zeilen if z.role_in_group == filter_rolle]
    return [(z.pseudonym, z.role_in_group) for z in zeilen], gruppe.anzeigename


@router.post("/grants", response_model=ZuschlagVorschau | ZuschlagErgebnis)
async def zuschlag_buchen(
    anfrage: ZuschlagAnfrage,
    db: AsyncSession = Depends(get_db),
    current_user: JwtPayload = Depends(require_any_role(["budget", "admin"])),
):
    ziele, gruppenname = await _ziele(db, anfrage)
    if not ziele:
        raise HTTPException(422, detail="Die Auswahl trifft niemanden.")

    if anfrage.probelauf:
        rollen = [r for _, r in ziele]
        return ZuschlagVorschau(
            anzahl=len(ziele),
            schueler=rollen.count("student"),
            lehrkraefte=rollen.count("teacher"),
            ohne_rolle=sum(1 for r in rollen if r not in ("student", "teacher")),
            betrag_eur=anfrage.betrag_eur,
            summe_eur=round(anfrage.betrag_eur * len(ziele), 2),
            einheiten_je_person=round(anfrage.betrag_eur * einheiten_je_euro()),
            gruppenname=gruppenname,
        )

    kurs = await get_current_rate(db)
    ergebnis = await buche_auf(
        db,
        pseudonyme=[p for p, _ in ziele],
        betrag_usd=round(anfrage.betrag_eur * kurs, 6),
        grund=anfrage.grund,
        erstellt_von=current_user.sub,
        schuljahr=load_school_year().schuljahr,
        quelle_gruppe_id=anfrage.gruppe_id,
    )
    logger.info(
        "Zuschlag: %d gebucht, %d fehlgeschlagen, %d unbegrenzt (gruppe=%s, betrag_eur=%.2f)",
        len(ergebnis.gebucht), len(ergebnis.fehlgeschlagen), len(ergebnis.unbegrenzt),
        anfrage.gruppe_id, anfrage.betrag_eur,
    )
    # Der Zuschlag selbst steht in `budget_grants`; hier die Handlung, ohne den Freitext `grund`.
    await audit_getrennt("admin", "budget_granted", akteur=current_user,
                         ziel=("group", anfrage.gruppe_id) if anfrage.gruppe_id else None,
                         daten={"betrag_eur": anfrage.betrag_eur, "gebucht": len(ergebnis.gebucht),
                                "fehlgeschlagen": len(ergebnis.fehlgeschlagen)})
    return ZuschlagErgebnis(
        gebucht=len(ergebnis.gebucht),
        fehlgeschlagen=ergebnis.fehlgeschlagen,
        unbegrenzt=ergebnis.unbegrenzt,
    )


class ZuschlagGruppe(BaseModel):
    id: int
    name: str
    typ: str
    schueler: int
    lehrkraefte: int


@router.get("/grants/gruppen", response_model=list[ZuschlagGruppe])
async def zuschlag_gruppen(
    db: AsyncSession = Depends(get_db),
    _: JwtPayload = Depends(require_any_role(["budget", "admin"])),
) -> list[ZuschlagGruppe]:
    """Die Gruppen, auf die sich aufbuchen lässt — **nur**, was die Auswahl braucht.

    ⚠️ Bewusst nicht die Admin-Gruppenliste (`/admin/groups`) für die Budget-Rolle
    geöffnet: Die führt mehr, als zum Aufbuchen nötig ist. Hier stehen Name, Art und die
    Zahl der Mitglieder je Rolle — keine Pseudonyme.
    """
    zahlen = (
        select(
            GroupMembership.group_id,
            func.count().filter(GroupMembership.role_in_group == "student").label("s"),
            func.count().filter(GroupMembership.role_in_group == "teacher").label("l"),
        )
        .group_by(GroupMembership.group_id)
        .subquery()
    )
    zeilen = (await db.execute(
        select(Group, zahlen.c.s, zahlen.c.l)
        .join(zahlen, zahlen.c.group_id == Group.id)
        .order_by(Group.type, Group.name)
    )).all()
    return [
        ZuschlagGruppe(id=g.id, name=g.anzeigename, typ=g.type,
                       schueler=s or 0, lehrkraefte=l or 0)
        for g, s, l in zeilen
    ]
