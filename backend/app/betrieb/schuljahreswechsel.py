"""Schuljahreswechsel auf der Status-Seite (Päckchen Q, Schritt 4).

Zwei Teile:

* **Befunde** (F6), die als Problem zählen: das laufende Schuljahr fehlt, das kommende fehlt (ab
  1. Juni), oder der Montagslauf hat den Wechsel nicht vollzogen. Sie stehen das ganze Jahr.
* **Checkliste** (F7): ein Abschnitt von Juni bis Ende Oktober mit den Punkten des Runbooks. Er
  zählt nicht; was dort offen ist und zählen muss, steht schon als Befund da.

Die Rechnung ist rein (`befunde`, `checkliste`) und bekommt ihre Zahlen von `erheben`, das die
Datenbank fragt. Befund-Texte ohne Anrede: Sie stehen in der Oberfläche (du) wie im Log (Sie).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import distinct, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.befund import Befund

#: Die Checkliste steht von Juni bis Ende Oktober (F7).
FENSTER_MONATE = range(6, 11)

RUNBOOK = "docs/runbooks/schuljahreswechsel.md"


@dataclass(frozen=True)
class Punkt:
    """Eine Zeile der Checkliste."""

    schluessel: str
    titel: str
    zustand: str   # "ok" · "offen" · "pruefen" · "wartet"
    text: str
    abschnitt: str  # Abschnitt im Runbook


@dataclass(frozen=True)
class Checkliste:
    schuljahr: str
    runbook: str
    punkte: list[Punkt] = field(default_factory=list)


@dataclass(frozen=True)
class Zahlen:
    """Was `erheben` aus der Datenbank holt. `None`: nicht erhoben (noch nicht sinnvoll)."""

    konten_alt: int | None = None
    konten_neu: int | None = None
    gruppen: int | None = None
    ohne_muster: int | None = None
    ohne_termine: int | None = None


def _datum(d: date) -> str:
    return d.strftime("%d.%m.%Y")


def zieljahr(heute: date) -> str:
    """Das Schuljahr, um dessen Wechsel es im Fenster geht: das im Kalenderjahr von `heute` beginnende."""
    return f"{heute.year}/{(heute.year + 1) % 100:02d}"


def erste_woche(cfg) -> date | None:
    """Montag der ersten Unterrichtswoche — der Lauf an diesem Tag vollzieht den Wechsel."""
    from app.budget.schulwochen import unterrichtswochen

    wochen = unterrichtswochen(cfg)
    return wochen[0].montag if wochen else None


def wechsel_faellig(cfg, heute: date) -> bool:
    """Ob der Montagslauf den Wechsel ins Jahr `cfg` schon vollzogen haben müsste."""
    montag = erste_woche(cfg)
    return montag is not None and montag < heute <= cfg.ende


def _stichtag_im(jahr: int, stichtag: str) -> date:
    monat, tag = (int(t) for t in stichtag.split("-"))
    return date(jahr, monat, tag)


def befunde(laufend, jahre: set[str], heute: date, zahlen: Zahlen, stichtag: str = "08-01") -> list[Befund]:
    """Die zählenden Befunde (F6). `laufend` ist der Kalender nach dem Stichtag (F12).

    Das laufende Jahr fehlt erst ab dem Stichtag des folgenden: Zwischen letztem Schultag
    (`ende`, Ende Juli) und Stichtag gilt das alte Jahr regulär weiter.
    """
    from app.planning.calendar import KOMMEND_AB_MONAT, naechstes_schuljahr

    out: list[Befund] = []
    if heute >= _stichtag_im(laufend.beginn.year + 1, stichtag):
        neu = naechstes_schuljahr(laufend.schuljahr)
        out.append(Befund(
            datei="schuljahr", art="fehlt", name=neu,
            folge=(f"Das Schuljahr {laufend.schuljahr} ist zu Ende, {neu} ist nicht eingetragen. "
                   "Der Montagslauf teilt kein Budget zu, und der Planer erzeugt keine Termine. "
                   "Ferienseite (/settings/holidays) öffnen."),
            zaehlt=True,
        ))
        return out
    kommend = naechstes_schuljahr(laufend.schuljahr)
    if kommend not in jahre:
        zaehlt = heute >= date(laufend.beginn.year + 1, KOMMEND_AB_MONAT, 1)
        out.append(Befund(
            datei="schuljahr", art="fehlt", name=kommend,
            folge=("Das kommende Schuljahr ist nicht eingetragen. Fachschaften planen das nächste Jahr "
                   "dann ohne Kalender. Ferienseite (/settings/holidays) öffnen."
                   + ("" if zaehlt else " Zählt ab Juni als Problem.")),
            zaehlt=zaehlt,
        ))
    if zahlen.konten_alt and wechsel_faellig(laufend, heute):
        out.append(Befund(
            datei="weekly_budget_accrual", art="Wechsel ausstehend", name=laufend.schuljahr,
            folge=(f"{zahlen.konten_alt} Konten stehen noch auf einem früheren Schuljahr. Der Montagslauf "
                   "hat den Wechsel nicht vollzogen; ihr Budget wächst nicht. Den Lauf unter "
                   "„Automatische Läufe“ prüfen."),
            zaehlt=True,
        ))
    return out


def checkliste(
    heute: date, laufend, kalender: dict, stichtag: str, zahlen: Zahlen, altdateien: int,
) -> Checkliste | None:
    """Der Abschnitt „Schuljahreswechsel“ (F7), von Juni bis Ende Oktober; sonst `None`."""
    from app.budget.schulwochen import anzahl_unterrichtswochen

    if heute.month not in FENSTER_MONATE:
        return None
    ziel = zieljahr(heute)
    k = kalender.get(ziel)
    begonnen = laufend is not None and laufend.schuljahr == ziel
    punkte: list[Punkt] = []

    if k is None:
        punkte.append(Punkt("kalender", f"Kalender {ziel}", "offen",
                            "Nicht eingetragen.", "1. Schuljahr auf der Ferienseite eintragen"))
    else:
        punkte.append(Punkt(
            "kalender", f"Kalender {ziel}", "ok",
            (f"Beginn {_datum(k.beginn)}, Halbjahreswechsel {_datum(k.halbjahreswechsel)}, "
             f"Ende {_datum(k.ende)}. Gilt ab dem Stichtag {_datum(_stichtag_im(k.beginn.year, stichtag))}."),
            "1. Schuljahr auf der Ferienseite eintragen",
        ))
        punkte.append(Punkt(
            "wochen", "Unterrichtswochen", "pruefen",
            f"{anzahl_unterrichtswochen(k)} Unterrichtswochen. Mit der Zahl auf /budget und dem "
            "Haushaltsansatz abgleichen.",
            "2. ⚠️ Die Zahl der Unterrichtswochen prüfen",
        ))

    montag = erste_woche(k) if k is not None else None
    if not begonnen or montag is None or heute <= montag or zahlen.konten_alt is None:
        punkte.append(Punkt(
            "montagslauf", "Wechsel im Montagslauf", "wartet",
            f"Beim ersten Montagslauf ab {_datum(montag)}." if montag else "Nach dem Eintragen des Kalenders.",
            "5. Ersten Zuteilungslauf prüfen",
        ))
    elif zahlen.konten_alt:
        punkte.append(Punkt(
            "montagslauf", "Wechsel im Montagslauf", "offen",
            f"{zahlen.konten_alt} Konten stehen noch auf einem früheren Schuljahr, "
            f"{zahlen.konten_neu or 0} auf {ziel}.",
            "5. Ersten Zuteilungslauf prüfen",
        ))
    else:
        punkte.append(Punkt(
            "montagslauf", "Wechsel im Montagslauf", "ok",
            f"Vollzogen: {zahlen.konten_neu or 0} Konten auf {ziel}.", "5. Ersten Zuteilungslauf prüfen",
        ))

    if not begonnen or zahlen.gruppen is None:
        punkte.append(Punkt("gruppen", "Gruppen mit Muster und Terminen", "wartet",
                            "Ab Schuljahresbeginn.", "4. Nutzerkreis und Jahrgänge"))
    else:
        offen = (zahlen.ohne_muster or 0) + (zahlen.ohne_termine or 0)
        punkte.append(Punkt(
            "gruppen", "Gruppen mit Muster und Terminen", "pruefen" if offen else "ok",
            (f"Von {zahlen.gruppen} Unterrichtsgruppen haben {zahlen.ohne_muster} kein Wochenmuster und "
             f"{zahlen.ohne_termine} keine Termine in {ziel}. Beides richten die Lehrkräfte selbst ein.")
            if offen else f"Alle {zahlen.gruppen} Unterrichtsgruppen haben Muster und Termine.",
            "4. Nutzerkreis und Jahrgänge",
        ))

    punkte.append(Punkt(
        "altdateien", "Alte Jahresdateien", "pruefen" if altdateien else "ok",
        (f"{altdateien} Jahresdatei(en) in config/ werden nicht mehr gelesen und können gelöscht werden."
         if altdateien else "Keine."),
        "1. Schuljahr auf der Ferienseite eintragen",
    ))
    return Checkliste(schuljahr=ziel, runbook=RUNBOOK, punkte=punkte)


async def _konten(db: AsyncSession, schuljahr: str) -> tuple[int, int]:
    from app.db.models import BudgetAccrual, PseudonymAudit

    neu = BudgetAccrual.schuljahr == schuljahr
    zeile = (await db.execute(
        select(func.count().filter(~neu), func.count().filter(neu))
        .select_from(BudgetAccrual)
        .join(PseudonymAudit, PseudonymAudit.pseudonym == BudgetAccrual.pseudonym)
    )).one()
    return int(zeile[0]), int(zeile[1])


async def _gruppen(db: AsyncSession, cfg, heute: date) -> tuple[int, int, int]:
    """Aktuelle Unterrichtsgruppen mit Lehrkraft: Anzahl, ohne Wochenmuster, ohne Termin im Jahr."""
    from app.db.models import Group, GroupMembership, GroupWeekPattern, LessonSlot
    from app.groups.aktualitaet import gruppen_mit_beleg, gruppen_mit_quellklasse, ist_aktuell
    from app.planning.schuljahr_fenster import im_schuljahr

    mit_lehrkraft = select(GroupMembership.group_id).where(GroupMembership.role_in_group == "teacher")
    gruppen = (await db.execute(
        select(Group).where(Group.type == "teaching_group", Group.id.in_(mit_lehrkraft))
    )).scalars().all()
    ids = [g.id for g in gruppen]
    beleg = await gruppen_mit_beleg(db, ids, cfg)
    quellklasse = await gruppen_mit_quellklasse(db, ids)
    aktuelle = [g.id for g in gruppen if ist_aktuell(g, beleg, cfg, quellklasse, heute=heute)]
    if not aktuelle:
        return 0, 0, 0
    muster = set((await db.execute(
        select(distinct(GroupWeekPattern.group_id)).where(GroupWeekPattern.group_id.in_(aktuelle))
    )).scalars().all())
    termine = set((await db.execute(
        select(distinct(LessonSlot.group_id)).where(LessonSlot.group_id.in_(aktuelle), im_schuljahr(cfg))
    )).scalars().all())
    return len(aktuelle), len(set(aktuelle) - muster), len(set(aktuelle) - termine)


def _altdateien() -> int:
    """Jahresdateien neben `SCHOOL_YEAR_PATH`, deren Kalender schon in der Datenbank steht."""
    from app.core import betreiber_konfiguration as bk
    from app.planning import calendar as kal

    jahre = bk.alle("schuljahr")
    n = 0
    for datei in kal._jahresdateien():
        try:
            if kal._lies(datei).schuljahr in jahre:
                n += 1
        except Exception:  # noqa: BLE001 — eine kaputte Datei meldet `betreiber_befunde`
            continue
    return n


async def erheben(db: AsyncSession, heute: date) -> tuple[list[Befund], Checkliste | None]:
    """Befunde und Checkliste zum Schuljahr. Ohne eingerichtetes Schuljahr nichts — das meldet
    `betreiber_befunde` als „fehlt“."""
    from app.core import betreiber_konfiguration as bk
    from app.planning.calendar import KeinSchuljahr, laufendes_schuljahr

    try:
        laufend = laufendes_schuljahr(heute)
    except KeinSchuljahr:
        return [], None
    kalender = dict(bk.alle("schuljahr"))
    einstellung = bk.wert("school_year")
    stichtag = einstellung.stichtag if einstellung is not None else "08-01"  # type: ignore[attr-defined]

    zahlen = Zahlen()
    if laufend.beginn <= heute <= laufend.ende:
        alt, neu = await _konten(db, laufend.schuljahr)
        zahlen = Zahlen(konten_alt=alt, konten_neu=neu)
        if heute.month in FENSTER_MONATE and laufend.schuljahr == zieljahr(heute):
            g, ohne_muster, ohne_termine = await _gruppen(db, laufend, heute)
            zahlen = Zahlen(konten_alt=alt, konten_neu=neu, gruppen=g,
                            ohne_muster=ohne_muster, ohne_termine=ohne_termine)
    return (
        befunde(laufend, set(kalender), heute, zahlen, stichtag),
        checkliste(heute, laufend, kalender, stichtag, zahlen, _altdateien()),
    )
