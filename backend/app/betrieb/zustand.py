"""Zustand des Betriebs: Statusdateien der Läufe bewerten, Speicherplatz messen (0.76).

Reine Funktion über Dateien und Uhrzeit — keine Datenbank. Damit taugt sie für die Seite
„Betrieb“, für `check_production.py` (läuft auch vor dem ersten Start) und für den täglichen
Prüflauf.

**Zustände eines Laufs:**
- `ok` — der letzte Lauf endete mit Exit-Code 0 und ist nicht zu alt;
- `fehler` — der letzte Lauf endete mit Exit-Code ≠ 0, oder die Statusdatei ist unlesbar;
- `ueberfaellig` — der letzte Lauf ist älter als die Grenze seines Takts (`GRENZE`). Wiegt
  schwerer als `fehler`: Dann läuft gar nichts mehr;
- `nie` — keine Statusdatei. Nach einem Update ist das normal, bis der Lauf zum ersten Mal
  dran war. **Überfällig** wird ein Lauf ohne Datei, sobald ein anderer Lauf seit länger als
  seine Grenze Dateien schreibt (`referenz`): Läuft die Datensicherung seit Tagen, der Dienst
  `cron` aber nie — so wie bis 0.39.2 —, fällt das auf.
"""
from __future__ import annotations

import json
import shutil
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Callable, Literal

from app.betrieb.buchungen import Verlust
from app.betrieb.guardrail import GuardrailZustand
from app.betrieb.laeufe import LAEUFE, Lauf, Takt

if TYPE_CHECKING:
    from app.budget.invariante import Pruefung

Zustand = Literal["ok", "fehler", "ueberfaellig", "nie"]

#: Ab diesem Alter des letzten Laufs gilt er als überfällig: das Doppelte des Takts (Plan
#: 0.76). Werktags: Freitag früh bis Dienstag früh, damit das Wochenende nicht alarmiert.
GRENZE: dict[Takt, timedelta] = {
    "taeglich": timedelta(hours=48),
    "werktags": timedelta(hours=96),
    "woechentlich": timedelta(days=14),
    "monatlich": timedelta(days=62),
}

GB = 10**9


@dataclass(frozen=True)
class LaufZustand:
    name: str
    was: str
    takt: Takt
    zustand: Zustand
    beginn: datetime | None = None
    ende: datetime | None = None
    exit_code: int | None = None
    ausgabe: list[str] = field(default_factory=list)

    @property
    def problem(self) -> bool:
        return self.zustand in ("fehler", "ueberfaellig")


@dataclass(frozen=True)
class Speicher:
    pfad: str
    gesamt: int
    frei: int
    knapp: bool

    @property
    def frei_prozent(self) -> float:
        return 100.0 * self.frei / self.gesamt if self.gesamt else 0.0


@dataclass(frozen=True)
class Betriebszustand:
    laeufe: list[LaufZustand]
    speicher: Speicher | None
    #: Das Statusverzeichnis gibt es (noch) nicht — vor dem ersten Lauf, oder falsch eingehängt.
    verzeichnis_fehlt: bool
    #: Jugendschutz-Filter (seit 0.76, `app/betrieb/guardrail.py`); None = nicht ermittelt.
    guardrail: GuardrailZustand | None = None
    #: Letzte Prüfung der Budget-Invariante im Montagslauf (seit 0.86, `app/budget/invariante.py`);
    #: None = noch nie geprüft.
    budget: Pruefung | None = None
    #: Verlorene Buchungen der Systemkosten im laufenden Zeitraum (seit 10.12.2026,
    #: `app/betrieb/buchungen.py`); None = keine.
    buchungen: Verlust | None = None

    @property
    def probleme(self) -> list[LaufZustand]:
        return [l for l in self.laeufe if l.problem]

    @property
    def anzahl_probleme(self) -> int:
        """Für die Zahl an „Betrieb“: Läufe, dazu knapper Speicher, gestörter Filter und
        verletzte Budget-Invariante und verlorene Buchungen der Systemkosten je eins."""
        return (len(self.probleme) + bool(self.speicher and self.speicher.knapp)
                + bool(self.guardrail and self.guardrail.problem)
                + bool(self.budget and self.budget.problem)
                + bool(self.buchungen and self.buchungen.problem))

    @property
    def in_ordnung(self) -> bool:
        return self.anzahl_probleme == 0


def _zeit(roh) -> datetime | None:
    try:
        t = datetime.fromisoformat(str(roh))
    except (TypeError, ValueError):
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def _lies(datei: Path) -> dict | None:
    try:
        daten = json.loads(datei.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return daten if isinstance(daten, dict) else None


def _bewerte(lauf: Lauf, daten: dict | None, vorhanden: bool, jetzt: datetime,
             referenz: datetime | None) -> LaufZustand:
    grenze = GRENZE[lauf.takt]
    basis = dict(name=lauf.name, was=lauf.was, takt=lauf.takt)
    if not vorhanden:
        alt = referenz is not None and jetzt - referenz > grenze
        return LaufZustand(**basis, zustand="ueberfaellig" if alt else "nie")
    beginn = _zeit((daten or {}).get("beginn"))
    if daten is None or beginn is None or not isinstance(daten.get("exit_code"), int):
        return LaufZustand(**basis, zustand="fehler", ausgabe=["Statusdatei nicht lesbar."])
    ausgabe = [str(z) for z in daten.get("ausgabe") or []]
    zustand: Zustand
    if jetzt - beginn > grenze:
        zustand = "ueberfaellig"
    elif daten["exit_code"] != 0:
        zustand = "fehler"
    else:
        zustand = "ok"
    return LaufZustand(**basis, zustand=zustand, beginn=beginn, ende=_zeit(daten.get("ende")),
                       exit_code=daten["exit_code"], ausgabe=ausgabe)


def messe_speicher(pfad: Path, *, warn_prozent: float, warn_gb: float,
                   disk_usage: Callable = shutil.disk_usage) -> Speicher | None:
    """Freier Platz auf dem Dateisystem von `pfad` (oder dem nächsten vorhandenen Elternpfad)."""
    p = pfad
    while not p.exists() and p != p.parent:
        p = p.parent
    try:
        nutzung = disk_usage(p)
    except OSError:
        return None
    knapp = (nutzung.total > 0 and 100.0 * nutzung.free / nutzung.total < warn_prozent) \
        or nutzung.free < warn_gb * GB
    return Speicher(pfad=str(p), gesamt=nutzung.total, frei=nutzung.free, knapp=knapp)


def ermittle(verzeichnis: Path, jetzt: datetime, *, warn_prozent: float, warn_gb: float,
             disk_usage: Callable = shutil.disk_usage) -> Betriebszustand:
    gelesen = {l.name: _lies(verzeichnis / f"{l.name}.json") for l in LAEUFE}
    vorhanden = {l.name: (verzeichnis / f"{l.name}.json").exists() for l in LAEUFE}
    anfaenge = [t for d in gelesen.values() if d for t in [_zeit(d.get("beginn"))] if t]
    referenz = min(anfaenge) if anfaenge else None
    return Betriebszustand(
        laeufe=[_bewerte(l, gelesen[l.name], vorhanden[l.name], jetzt, referenz) for l in LAEUFE],
        speicher=messe_speicher(verzeichnis, warn_prozent=warn_prozent, warn_gb=warn_gb,
                                disk_usage=disk_usage),
        verzeichnis_fehlt=not verzeichnis.is_dir(),
    )


def aktuell() -> Betriebszustand:
    """Der Zustand jetzt, mit den Werten aus der Konfiguration — Läufe, Speicher, Filter."""
    from dataclasses import replace

    from app.betrieb import buchungen, guardrail
    from app.betrieb.laeufe import status_verzeichnis
    from app.budget import invariante
    from app.config import settings

    jetzt = datetime.now(timezone.utc)
    verzeichnis = status_verzeichnis()
    z = ermittle(verzeichnis, jetzt,
                 warn_prozent=settings.disk_warn_percent, warn_gb=settings.disk_warn_gb)
    return replace(z, guardrail=guardrail.aktuell(jetzt), budget=invariante.lies(verzeichnis),
                   buchungen=buchungen.lies(verzeichnis, jetzt))
