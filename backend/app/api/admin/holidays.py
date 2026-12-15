"""Ferienkalender-Import (UP-8, Schritt 4) und Schuljahr in der Datenbank (BY, Stufe B, Schritt 5).

Liest Ferien und Schuljahresgrenzen aus der Stundenplanquelle und speichert daraus den Kalender
des Schuljahres als Zeile in `betreiber_konfiguration` (vorher `config/school_year.yaml`). Zwei
Felder bleiben dabei unangetastet, weil die Quelle sie nicht kennt: `halbjahreswechsel` (eine
Schulentscheidung, auf dieser Seite eingetragen) und die Schreibweise von `schuljahr`.
"""
from __future__ import annotations

import logging
from datetime import date

import yaml
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import require_role
from app.auth.jwt import JwtPayload
from app.calendar.base import CalendarSourceError, NoActiveSchoolYearError
from app.calendar.holidays import (
    build_proposal,
    render_school_year,
)
from app.calendar.service import get_adapter, is_configured
from app.core.audit import audit_getrennt
from app.core.betreiber_konfiguration import alle, speichern, wert
from app.db.session import get_db
from app.planning.calendar import (
    EINSTELLUNG,
    SCHULJAHR,
    KeinSchuljahr,
    Schuljahreinstellung,
    SchoolYearConfig,
    ist_schuljahr,
    kalender_fuer,
    laufendes_schuljahr,
    load_school_year,
    naechstes_schuljahr,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/holidays", tags=["admin-holidays"])


class ApplyRequest(BaseModel):
    """Was übernommen werden soll.

    `bounds_uebernehmen` getrennt schaltbar, weil geänderte Schuljahresgrenzen den
    Halbjahreswechsel ungültig machen können — dann muss erst der gesetzt werden.
    `halbjahreswechsel` ist das Feld der Seite (Schritt 5); ohne Angabe bleibt der bisherige Wert.
    """

    bounds_uebernehmen: bool = True
    # Ohne Angabe das Schuljahr der bestehenden Konfiguration.
    schuljahr: str | None = None
    halbjahreswechsel: date | None = None


class NeuesSchuljahr(BaseModel):
    """Das kommende Schuljahr anlegen. Der Halbjahreswechsel kommt von der Schule, nicht von der Quelle."""

    halbjahreswechsel: date


class Stichtag(BaseModel):
    """Ab wann das nächste Schuljahr gilt, als MM-TT (F12)."""

    stichtag: str


def _waehle_jahr(years: list, cfg: SchoolYearConfig, gewuenscht: str | None):
    """Welches Schuljahr importiert wird.

    Ohne Angabe **das der bestehenden Konfiguration** — wer den Kalender mitten im Jahr
    abruft, soll nicht versehentlich auf das kommende umgestellt werden.

    Das allein genügt aber nicht: Zum Schuljahreswechsel wäre es ein Zirkelschluss. Solange
    die Datei 2025/26 sagt, käme der Import nie ins neue Jahr — und `beginn` müsste von
    Hand eingetragen werden, obwohl die Quelle ihn kennt. Deshalb ist das Jahr **wählbar**.
    """
    if gewuenscht:
        treffer = next((y for y in years if y.name == gewuenscht), None)
        if treffer is None:
            raise HTTPException(
                status_code=404,
                detail=f"Die Quelle kennt kein Schuljahr '{gewuenscht}'. "
                       f"Bekannt: {', '.join(y.name for y in years) or '—'}.",
            )
        return treffer
    return next(
        (y for y in years if y.start <= cfg.beginn <= y.end), None
    ) or next((y for y in years if y.contains(date.today())), None)


async def _hole_vorschlag(
    schuljahr: str | None = None,
) -> tuple[SchoolYearConfig, object, tuple[date, date] | None, list]:
    """Ferien und Schuljahresgrenzen abrufen. Gemeinsam für Vorschau und Übernahme."""
    cfg = load_school_year()
    adapter = get_adapter()
    async with adapter:  # type: ignore[attr-defined]
        years = await adapter.fetch_school_years()  # type: ignore[attr-defined]
        gewaehlt = _waehle_jahr(years, cfg, schuljahr)
        bounds = (gewaehlt.start, gewaehlt.end) if gewaehlt else None
        holidays = await adapter.fetch_holidays(  # type: ignore[attr-defined]
            within=bounds or (cfg.beginn, cfg.ende)
        )
    return cfg, holidays, bounds, years


def _bounds_pruefen(
    cfg: SchoolYearConfig, bounds: tuple[date, date] | None
) -> tuple[tuple[date, date] | None, list[str]]:
    """Grenzen nur übernehmen, wenn der Halbjahreswechsel darin liegt.

    `SchoolYearConfig` verlangt `beginn < halbjahreswechsel < ende`. Grenzen zu schreiben,
    die das verletzen, machte die Datei unladbar — und zwar erst beim nächsten Start.
    """
    if bounds is None:
        return None, []
    if bounds == (cfg.beginn, cfg.ende):
        return None, []
    if not (bounds[0] < cfg.halbjahreswechsel < bounds[1]):
        return None, [
            f"Die Schuljahresgrenzen der Quelle ({bounds[0]} – {bounds[1]}) passen nicht "
            f"zum eingetragenen Halbjahreswechsel ({cfg.halbjahreswechsel}). Erst den "
            f"Halbjahreswechsel in school_year.yaml setzen, dann erneut übernehmen."
        ]
    return bounds, [
        f"Beginn und Ende werden von {cfg.beginn} – {cfg.ende} auf "
        f"{bounds[0]} – {bounds[1]} geändert."
    ]


def _antwort(cfg, proposal, bounds, hinweise, years=None, gewaehlt=None) -> dict:
    return {
        "configured": True,
        "schuljahr": cfg.schuljahr,
        # Auswählbare Schuljahre der Quelle — ohne sie käme der Import zum Jahreswechsel
        # nie aus der bestehenden Konfiguration heraus.
        "schuljahre": [
            {"name": y.name, "beginn": y.start.isoformat(), "ende": y.end.isoformat(),
             "gewaehlt": gewaehlt is not None and y.name == gewaehlt.name}
            for y in (years or [])
        ],
        "halbjahreswechsel": cfg.halbjahreswechsel.isoformat(),
        "beginn": (bounds or (cfg.beginn, cfg.ende))[0].isoformat(),
        "ende": (bounds or (cfg.beginn, cfg.ende))[1].isoformat(),
        "abschnitte": len(proposal.ferien)
        + len(proposal.feiertage)
        + len(proposal.unterrichtsfreie_tage),
        "neu": [tag.isoformat() for tag in proposal.neu],
        "nur_in_config": [tag.isoformat() for tag in proposal.nur_in_config],
        "warnungen": [*proposal.warnungen, *hinweise],
        "freie_wochentage": proposal.freie_wochentage,
        "yaml": render_school_year(proposal, cfg, bounds),
        # Das kommende Schuljahr: ob es schon angelegt ist, und wann das laufende wechselt.
        "kommendes": {
            "schuljahr": naechstes_schuljahr(cfg.schuljahr),
            "angelegt": kalender_fuer(naechstes_schuljahr(cfg.schuljahr)) is not None,
        },
        "stichtag": _stichtag_nach_stand(),
    }


def _stichtag_nach_stand() -> str:
    einstellung = wert(EINSTELLUNG.name)
    return einstellung.stichtag if isinstance(einstellung, Schuljahreinstellung) else "08-01"


def _mit_halbjahreswechsel(cfg: SchoolYearConfig, neu: date | None) -> SchoolYearConfig:
    """Den Halbjahreswechsel von der Seite übernehmen, mit der Prüfung der Reihenfolge."""
    if neu is None:
        return cfg
    try:
        return SchoolYearConfig.model_validate({**cfg.model_dump(), "halbjahreswechsel": neu})
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc.errors()[0]["msg"])) from None


@router.get("/proposal")
async def holiday_proposal(
    schuljahr: str | None = None,
    _: JwtPayload = Depends(require_role("admin")),
) -> dict:
    """Vorschau — ändert nichts."""
    if not is_configured():
        return {
            "configured": False,
            "detail": "Es ist keine Stundenplanquelle eingerichtet (WEBUNTIS_SERVER).",
        }
    try:
        cfg, holidays, bounds, years = await _hole_vorschlag(schuljahr)
    except NoActiveSchoolYearError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    except CalendarSourceError as exc:
        logger.warning("Ferienabruf fehlgeschlagen: %s", exc)
        raise HTTPException(status_code=502, detail=str(exc)) from None

    genutzte_bounds, hinweise = _bounds_pruefen(cfg, bounds)
    gewaehlt = _waehle_jahr(years, cfg, schuljahr)
    proposal = build_proposal(holidays, cfg)
    return _antwort(cfg, proposal, genutzte_bounds, hinweise, years, gewaehlt)


def _als_kalender(inhalt: str) -> SchoolYearConfig:
    """Der erzeugte YAML-Text als Kalender. Was nicht lädt, wird nicht gespeichert."""
    try:
        return SchoolYearConfig.model_validate(yaml.safe_load(inhalt))
    except Exception as exc:
        logger.error("Erzeugter Kalender ist ungültig: %s", exc)
        raise HTTPException(
            status_code=500,
            detail=f"Der erzeugte Kalender ist ungültig und wurde nicht gespeichert: {exc}",
        ) from None


@router.post("/apply")
async def holiday_apply(
    payload: ApplyRequest,
    current_user: JwtPayload = Depends(require_role("admin")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Den Kalender des laufenden Schuljahres aus der Quelle übernehmen und speichern.

    Die bisherige Fassung wird überschrieben; das Audit-Log hält den Vorgang fest. Eine
    Sicherungskopie wie früher bei der Datei gibt es nicht mehr.
    """
    if not is_configured():
        raise HTTPException(status_code=409, detail="Keine Stundenplanquelle eingerichtet.")
    try:
        cfg, holidays, bounds, _years = await _hole_vorschlag(payload.schuljahr)
    except NoActiveSchoolYearError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    except CalendarSourceError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from None

    cfg = _mit_halbjahreswechsel(cfg, payload.halbjahreswechsel)
    genutzte_bounds, hinweise = _bounds_pruefen(cfg, bounds)
    if not payload.bounds_uebernehmen:
        genutzte_bounds = None
    proposal = build_proposal(holidays, cfg)
    neu = _als_kalender(render_school_year(proposal, cfg, genutzte_bounds))

    await speichern(db, SCHULJAHR, neu, akteur=current_user.sub)
    logger.info(
        "Schuljahr %s gespeichert: %s Ferien, %s Feiertage, %s unterrichtsfreie Tage",
        neu.schuljahr, len(neu.ferien), len(neu.feiertage), len(neu.unterrichtsfreie_tage),
    )
    await audit_getrennt("admin", "holidays_changed", akteur=current_user,
                         daten={"schuljahr": neu.schuljahr, "ferien": len(neu.ferien),
                                "feiertage": len(neu.feiertage)})
    return {
        "gespeichert": True,
        "schuljahr": neu.schuljahr,
        "warnungen": [*proposal.warnungen, *hinweise],
        "uebernommen": len(proposal.neu),
    }


@router.post("/next-year")
async def holiday_next_year(
    payload: NeuesSchuljahr,
    current_user: JwtPayload = Depends(require_role("admin")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Das kommende Schuljahr anlegen: Grenzen und Ferien aus der Quelle, Halbjahreswechsel von der Schule.

    Ein bestehendes Schuljahr wird nicht überschrieben — dafür ist die Übernahme oben da.
    """
    if not is_configured():
        raise HTTPException(status_code=409, detail="Keine Stundenplanquelle eingerichtet.")
    cfg = load_school_year()
    kommend = naechstes_schuljahr(cfg.schuljahr)
    if kalender_fuer(kommend) is not None:
        raise HTTPException(status_code=409, detail=f"Das Schuljahr {kommend} ist schon angelegt.")
    try:
        adapter = get_adapter()
        async with adapter:  # type: ignore[attr-defined]
            years = await adapter.fetch_school_years()  # type: ignore[attr-defined]
            gewaehlt = _waehle_jahr(years, cfg, kommend)
            if gewaehlt is None:
                raise HTTPException(status_code=404, detail=f"Die Quelle kennt {kommend} nicht.")
            holidays = await adapter.fetch_holidays(  # type: ignore[attr-defined]
                within=(gewaehlt.start, gewaehlt.end)
            )
    except NoActiveSchoolYearError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    except CalendarSourceError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from None

    try:
        skelett = SchoolYearConfig(
            schuljahr=kommend, beginn=gewaehlt.start, ende=gewaehlt.end,
            halbjahreswechsel=payload.halbjahreswechsel,
        )
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc.errors()[0]["msg"])) from None
    proposal = build_proposal(holidays, skelett)
    neu = _als_kalender(render_school_year(proposal, skelett, None))

    await speichern(db, SCHULJAHR, neu, akteur=current_user.sub)
    await audit_getrennt("admin", "holidays_changed", akteur=current_user,
                         daten={"schuljahr": kommend, "angelegt": True})
    return {"angelegt": True, "schuljahr": kommend, "warnungen": proposal.warnungen}


@router.put("/stichtag")
async def holiday_stichtag(
    payload: Stichtag,
    current_user: JwtPayload = Depends(require_role("admin")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Stichtag setzen (F12). Er darf für kein bekanntes Schuljahr nach dessen Schulbeginn liegen."""
    try:
        einstellung = Schuljahreinstellung(stichtag=payload.stichtag)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc.errors()[0]["msg"])) from None
    monat, tag = (int(teil) for teil in einstellung.stichtag.split("-"))
    for kal in alle("schuljahr").values():
        if date(kal.beginn.year, monat, tag) > kal.beginn:
            raise HTTPException(
                status_code=422,
                detail=f"Der Stichtag {einstellung.stichtag} liegt für {kal.schuljahr} nach dem "
                       f"Schulbeginn ({kal.beginn.isoformat()}).",
            )
    await speichern(db, EINSTELLUNG, einstellung, akteur=current_user.sub)
    return {"stichtag": einstellung.stichtag}


def _schuljahr_von_heute(heute: date) -> str:
    """Das Schuljahr nach Kalenderdatum (ab August das neue). Nur für den Fall, dass noch keines
    eingerichtet ist; sonst gilt das laufende Jahr nach Stichtag."""
    beginn = heute.year if heute.month >= 8 else heute.year - 1
    return f"{beginn}/{(beginn + 1) % 100:02d}"


@router.get("/schuljahre")
async def schuljahre_liste(_: JwtPayload = Depends(require_role("admin"))) -> dict:
    """Alle Schuljahre in der Datenbank. Pflicht sind das laufende und das kommende.

    `fehlt` nennt die Pflichtjahre, die noch keine Zeile haben — die Seite bietet sie dann zum
    Anlegen an.
    """
    try:
        laufend: str | None = laufendes_schuljahr().schuljahr
    except KeinSchuljahr:
        laufend = None
    basis = laufend or _schuljahr_von_heute(date.today())
    kommend = naechstes_schuljahr(basis)
    pflicht = [basis, kommend]
    # Vergangene Jahre werden nicht gezeigt und nicht bearbeitet; die Plattform hält sie nur für
    # die Archive der Verlaufspläne.
    kommende = [
        cfg for cfg in sorted(alle("schuljahr").values(), key=lambda c: c.beginn)
        if laufend is None or cfg.schuljahr >= laufend
    ]
    return {
        "schuljahre": [
            {**cfg.model_dump(mode="json"), "laufend": cfg.schuljahr == laufend}
            for cfg in kommende
        ],
        "laufend": laufend,
        "pflicht": pflicht,
        "fehlt": [name for name in pflicht if kalender_fuer(name) is None],
    }


@router.put("/schuljahre/{schuljahr:path}")
async def schuljahr_speichern(
    schuljahr: str,
    payload: SchoolYearConfig,
    current_user: JwtPayload = Depends(require_role("admin")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Ein Schuljahr direkt speichern — ohne Stundenplanquelle (Nachtrag 5a).

    Die Prüfregeln von `SchoolYearConfig` (Reihenfolge, Ferien im Schuljahr) gelten unverändert.
    Der Name im Pfad und im Inhalt müssen übereinstimmen.
    """
    if not ist_schuljahr(schuljahr):
        raise HTTPException(status_code=422, detail=f"'{schuljahr}' ist kein Schuljahr (JJJJ/JJ).")
    if payload.schuljahr != schuljahr:
        raise HTTPException(
            status_code=422,
            detail=f"Im Pfad steht {schuljahr}, im Inhalt {payload.schuljahr}.",
        )
    try:
        laufend = laufendes_schuljahr().schuljahr
    except KeinSchuljahr:
        laufend = None
    if laufend is not None and schuljahr < laufend:
        raise HTTPException(
            status_code=409,
            detail=f"{schuljahr} ist vergangen und lässt sich nicht mehr ändern.",
        )
    await speichern(db, SCHULJAHR, payload, akteur=current_user.sub)
    await audit_getrennt("admin", "holidays_changed", akteur=current_user,
                         daten={"schuljahr": schuljahr, "von_hand": True})
    return payload.model_dump(mode="json")


@router.get("/schuljahre/export")
async def schuljahr_export(
    schuljahr: str,
    _: JwtPayload = Depends(require_role("admin")),
) -> Response:
    """Ein Schuljahr als YAML zum Herunterladen (BY, Stufe B, Schritt 6). Lesend, ohne Audit."""
    cfg = kalender_fuer(schuljahr) if ist_schuljahr(schuljahr) else None
    if cfg is None:
        raise HTTPException(status_code=404, detail=f"Kein Schuljahr {schuljahr} in der Datenbank.")
    inhalt = yaml.safe_dump(cfg.model_dump(mode="json"), allow_unicode=True, sort_keys=False)
    kopf = ("# Export aus der Plattform. Die Werte stehen in der Datenbank; diese Datei ist "
            "eine Sicherung.\n")
    dateiname = f"school_year_{schuljahr.replace('/', '-')}.yaml"
    return Response(
        content=kopf + inhalt,
        media_type="application/x-yaml; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{dateiname}"'},
    )
