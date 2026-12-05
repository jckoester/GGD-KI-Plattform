"""Haushaltsjahr und Haushaltsansatz (Päckchen AI, Teil B; E26, E27, E35).

**Haushaltsjahr (E26).** Das im Dezember zugewiesene Budget gilt für das folgende Kalenderjahr;
im Dezember wird das neue geplant und das alte noch abgerechnet. Verbrauch von Dezember bis
November zählt deshalb gegen den Ansatz des *folgenden* Kalenderjahres: Haushaltsjahr 2027 =
01.12.2026 bis 30.11.2027.

**Ansatz (E27).** Ein Eintrag je Haushaltsjahr mit drei Posten in Euro (Schüler:innen,
Lehrkräfte, System). Bearbeitbar sind das laufende und das nächste Haushaltsjahr (E35); ältere
Einträge sind das Archiv und werden nie überschrieben.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Iterable, Optional

import time

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.budget import wochenstatistik
from app.db.models import BudgetAnsatz, SystemSpend

POSTEN = ("schueler", "lehrkraefte", "system")


def haushaltsjahr(tag: date) -> int:
    """Das Haushaltsjahr, gegen das der Verbrauch an diesem Tag zählt."""
    return tag.year + 1 if tag.month == 12 else tag.year


def zeitraum(jahr: int) -> tuple[date, date]:
    """Erster und letzter Tag (einschließlich) des Haushaltsjahres."""
    return date(jahr - 1, 12, 1), date(jahr, 11, 30)


def bearbeitbar(jahr: int, heute: date) -> bool:
    """Laufendes und nächstes Haushaltsjahr lassen sich eintragen (E35)."""
    laufend = haushaltsjahr(heute)
    return jahr in (laufend, laufend + 1)


class NichtBearbeitbar(ValueError):
    """Das Haushaltsjahr ist vergangen (Archiv) oder liegt zu weit voraus."""


@dataclass(frozen=True)
class Ansatz:
    schueler_eur: float
    lehrkraefte_eur: float
    system_eur: float

    @property
    def summe_eur(self) -> float:
        return round(self.schueler_eur + self.lehrkraefte_eur + self.system_eur, 2)

    @classmethod
    def aus_zeile(cls, zeile: BudgetAnsatz) -> "Ansatz":
        return cls(float(zeile.schueler_eur), float(zeile.lehrkraefte_eur),
                   float(zeile.system_eur))


async def alle(db: AsyncSession) -> dict[int, BudgetAnsatz]:
    """Alle eingetragenen Ansätze, nach Haushaltsjahr."""
    zeilen = (await db.execute(select(BudgetAnsatz))).scalars().all()
    return {z.haushaltsjahr: z for z in zeilen}


async def lesen(db: AsyncSession, jahr: int) -> Optional[Ansatz]:
    zeile = await db.get(BudgetAnsatz, jahr)
    return Ansatz.aus_zeile(zeile) if zeile else None


async def setzen(
    db: AsyncSession, jahr: int, neu: Ansatz, *, heute: Optional[date] = None
) -> Optional[Ansatz]:
    """Trägt den Ansatz ein oder ändert ihn. Gibt den vorigen Stand zurück (für das Audit-Log).

    Committet nicht. Wirft ``NichtBearbeitbar`` für Jahre außerhalb von E35 und ``ValueError``
    für negative Posten.
    """
    if not bearbeitbar(jahr, heute or date.today()):
        raise NichtBearbeitbar(
            f"Das Haushaltsjahr {jahr} lässt sich nicht mehr ändern — eintragen lassen sich "
            "nur das laufende und das nächste."
        )
    if min(neu.schueler_eur, neu.lehrkraefte_eur, neu.system_eur) < 0:
        raise ValueError("Ein Posten darf nicht negativ sein.")
    zeile = await db.get(BudgetAnsatz, jahr)
    alt = Ansatz.aus_zeile(zeile) if zeile else None
    if zeile is None:
        zeile = BudgetAnsatz(haushaltsjahr=jahr)
        db.add(zeile)
    zeile.schueler_eur = round(neu.schueler_eur, 2)
    zeile.lehrkraefte_eur = round(neu.lehrkraefte_eur, 2)
    zeile.system_eur = round(neu.system_eur, 2)
    if alt is not None:
        zeile.geaendert_am = func.now()
    return alt



async def planung_setzen(
    db: AsyncSession, jahr: int, betraege: dict[str, float], personen: dict[str, int],
    *, heute: Optional[date] = None,
) -> None:
    """Speichert vorgeplante Wochenbeträge für das **nächste** Haushaltsjahr. Committet nicht.

    Nur mit eingetragenem Ansatz — geplant wird gegen ihn. Angewendet wird nie automatisch.
    """
    laufend = haushaltsjahr(heute or date.today())
    if jahr != laufend + 1:
        raise NichtBearbeitbar(
            f"Vorplanen lässt sich nur das nächste Haushaltsjahr ({laufend + 1})."
        )
    zeile = await db.get(BudgetAnsatz, jahr)
    if zeile is None:
        raise NichtBearbeitbar(
            f"Für {jahr} ist noch kein Haushaltsansatz eingetragen — erst den Ansatz, dann die Planung."
        )
    zeile.planung = {"betraege": dict(betraege), "personen": dict(personen)}
    zeile.geaendert_am = func.now()

# ── Haushaltsjahr-Sicht (Teil B, Schritt 2) ──────────────────────────────────


@dataclass(frozen=True)
class Wochenschablone:
    """Unterrichtswochen eines Haushaltsjahres, aus dem geladenen Schuljahr geschätzt (E33).

    Ein Schuljahr (September–Juli) und ein Haushaltsjahr (Dezember–November) überdecken
    dieselben Monate. Deshalb legt die Schablone jede Unterrichtswoche des geladenen
    Schuljahres auf denselben Monat im Haushaltsjahr: Dezember ins Vorjahr, alles andere ins
    Haushaltsjahr selbst. Die Wochen, die nicht im geladenen Kalender stehen (meist September
    bis November des nächsten Schuljahres), sind damit **geschätzt**.
    """

    montage: tuple[date, ...]
    geschaetzt: int  # wie viele davon verschoben, also nicht aus dem echten Kalender

    @property
    def gesamt(self) -> int:
        return len(self.montage)

    def vergangen(self, heute: date) -> int:
        """Unterrichtswochen, deren Montag spätestens in dieser Woche liegt."""
        diese = wochenstatistik.montag_von(heute)
        return sum(1 for m in self.montage if m <= diese)


def _verlegt(tag: date, jahr: int) -> date:
    try:
        return tag.replace(year=jahr)
    except ValueError:  # 29. Februar
        return tag.replace(year=jahr, day=28)


def schablone(unterrichts_montage: Iterable[date], jahr: int) -> Wochenschablone:
    verlegt = []
    geschaetzt = 0
    for montag in unterrichts_montage:
        ziel = _verlegt(montag, jahr - 1 if montag.month == 12 else jahr)
        geschaetzt += ziel != montag
        verlegt.append(ziel)
    return Wochenschablone(montage=tuple(sorted(verlegt)), geschaetzt=geschaetzt)


def wochenbereich(jahr: int) -> tuple[date, date]:
    """Erster Montag und der Montag nach der letzten Woche des Haushaltsjahres.

    Gerechnet wird in ganzen Wochen: Eine Woche zählt zu dem Haushaltsjahr, in dem ihr
    **Montag** liegt — die Woche vom 30.11. zählt also noch zum alten Jahr.
    """
    von, bis = zeitraum(jahr)
    erster = von + timedelta(days=(7 - von.weekday()) % 7)
    nach_letztem = wochenstatistik.montag_von(bis) + timedelta(days=7)
    return erster, nach_letztem


def topf_der_gruppe(gruppe: str) -> str:
    """Gruppe der Wochenstatistik → Posten. `unbekannt` (Konto inzwischen gelöscht, sehr
    selten, weil mit dem Konto auch die Chats gehen) zählt zu den Schüler:innen."""
    return "lehrkraefte" if gruppe == "lehrkraefte" else "schueler"


async def verbrauch_je_topf(db: AsyncSession, jahr: int) -> dict[str, float]:
    """Verbrauch der Personen im Haushaltsjahr je Topf, in der Währung des Proxys."""
    erster, nach_letztem = wochenbereich(jahr)
    summen = {"schueler": 0.0, "lehrkraefte": 0.0}
    zellen = await wochenstatistik.verbrauch_je_woche_und_gruppe(db, erster, nach_letztem)
    for (_, gruppe), betrag in zellen.items():
        summen[topf_der_gruppe(gruppe)] += betrag
    return summen


async def system_je_zweck(db: AsyncSession, jahr: int) -> dict[str, tuple[float, int]]:
    """Systemkosten im Haushaltsjahr je Zweck (Berliner Tage, genau bis zum 30.11.)."""
    von, bis = zeitraum(jahr)
    zeilen = (await db.execute(
        select(SystemSpend.zweck, func.sum(SystemSpend.kosten_usd), func.sum(SystemSpend.anfragen))
        .where(SystemSpend.tag >= von, SystemSpend.tag <= bis)
        .group_by(SystemSpend.zweck)
    )).all()
    return {zweck: (float(betrag or 0), int(anzahl or 0)) for zweck, betrag, anzahl in zeilen}


# ── Haushaltsbremse (Teil B, Schritt 3; E19.2, E31, E34) ─────────────────────
#
# Gebremst wird nur die nicht garantierte Schicht: Nachschläge eines Topfs pausieren, wenn der
# Posten nicht mehr reicht für das, was schon verbraucht ist, plus die Sockel, die bis Ende
# November noch zugesagt sind. Die Schüler:innen rechnen gegen ihren Posten **plus** den
# Systemposten und zählen dafür den Systemverbrauch mit; ihre ausstehenden Sockel tragen den
# Systemzuschlag (`system_anteil`, E22). Die Lehrkräfte rechnen gegen ihren Posten allein (E31).
# Ohne eingetragenen Ansatz bremst nichts (E34).
#
# Nicht mitgezählt: Guthaben, das schon zugeteilt, aber noch nicht verbraucht ist (Vorsprung,
# offene Nachschläge) — das wären 800 Abfragen am Proxy. Diese Lücke zeigt die Haushaltsjahr-
# Sicht als Höchstfall.

#: So lange gilt eine berechnete Bremslage. `/budget/me` fragt bei jedem Seitenaufruf; die
#: Rechnung liest den Verbrauch des ganzen Haushaltsjahres.
BREMSE_GUELTIG_SEKUNDEN = 600


@dataclass(frozen=True)
class Bremslage:
    topf: str
    eingetragen: bool
    posten_eur: Optional[float] = None
    verbraucht_eur: float = 0.0
    ausstehend_eur: float = 0.0

    @property
    def spielraum_eur(self) -> Optional[float]:
        if not self.eingetragen:
            return None
        return round(self.posten_eur - self.verbraucht_eur - self.ausstehend_eur, 2)

    def bremst(self, betrag_eur: float = 0.0) -> bool:
        """Pausiert ein Nachschlag über ``betrag_eur``? Ohne Ansatz nie."""
        spiel = self.spielraum_eur
        if spiel is None:
            return False
        return spiel <= 0 or spiel < betrag_eur


async def wochensumme_je_topf(db: AsyncSession) -> dict[str, float]:
    """Σ Wochenbetrag × angemeldete Konten je Topf, in Euro."""
    from app.budget.tiers import get_budget_for
    from app.budget.topf import topf_von

    summen = {"schueler": 0.0, "lehrkraefte": 0.0}
    zeilen = (await db.execute(text(
        "SELECT role, grade, COUNT(*)::int FROM pseudonym_audit GROUP BY role, grade"
    ))).all()
    for role, grade, n in zeilen:
        summen[topf_von(role)] += (get_budget_for([role], grade) or 0.0) * n
    return summen


def bremslagen_rechnen(
    *, ansatz: Optional[Ansatz], verbrauch_eur: dict[str, float], system_eur: float,
    wochensumme_eur: dict[str, float], wochen_rest: int, anteil: float,
) -> dict[str, Bremslage]:
    """Die reine Rechnung — ohne Datenbank, damit sie sich prüfen lässt."""
    if ansatz is None:
        return {t: Bremslage(t, False) for t in ("schueler", "lehrkraefte")}
    return {
        "schueler": Bremslage(
            "schueler", True,
            posten_eur=ansatz.schueler_eur + ansatz.system_eur,
            verbraucht_eur=round(verbrauch_eur.get("schueler", 0.0) + system_eur, 2),
            ausstehend_eur=round(wochensumme_eur["schueler"] * wochen_rest * (1 + anteil), 2),
        ),
        "lehrkraefte": Bremslage(
            "lehrkraefte", True,
            posten_eur=ansatz.lehrkraefte_eur,
            verbraucht_eur=round(verbrauch_eur.get("lehrkraefte", 0.0), 2),
            ausstehend_eur=round(wochensumme_eur["lehrkraefte"] * wochen_rest, 2),
        ),
    }


_zwischenspeicher: dict[int, tuple[float, dict[str, Bremslage]]] = {}


def zwischenspeicher_leeren() -> None:
    _zwischenspeicher.clear()


async def bremslagen(
    db: AsyncSession, heute: date, eur_usd: float, *, frisch: bool = False
) -> dict[str, Bremslage]:
    """Bremslage beider Töpfe im laufenden Haushaltsjahr (zwischengespeichert)."""
    from app.budget.schulwochen import unterrichtswochen
    from app.budget.tiers import system_anteil

    jahr = haushaltsjahr(heute)
    gemerkt = _zwischenspeicher.get(jahr)
    if gemerkt and not frisch and time.monotonic() - gemerkt[0] < BREMSE_GUELTIG_SEKUNDEN:
        return gemerkt[1]

    ansatz = await lesen(db, jahr)
    if ansatz is None:
        lagen = bremslagen_rechnen(ansatz=None, verbrauch_eur={}, system_eur=0.0,
                                   wochensumme_eur={}, wochen_rest=0, anteil=0.0)
    else:
        sch = schablone((w.montag for w in unterrichtswochen()), jahr)
        verbrauch = {k: v / eur_usd for k, v in (await verbrauch_je_topf(db, jahr)).items()}
        system = sum(b for b, _ in (await system_je_zweck(db, jahr)).values()) / eur_usd
        lagen = bremslagen_rechnen(
            ansatz=ansatz, verbrauch_eur=verbrauch, system_eur=system,
            wochensumme_eur=await wochensumme_je_topf(db),
            wochen_rest=max(sch.gesamt - sch.vergangen(heute), 0), anteil=system_anteil(),
        )
    _zwischenspeicher[jahr] = (time.monotonic(), lagen)
    return lagen
