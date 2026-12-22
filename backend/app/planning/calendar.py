"""Schuljahres- und Ferienkalender.

Lädt aus config/school_year.yaml als Single Source of Truth.
SCHOOL_YEAR_PATH-Umgebungsvariable überschreibt den Pfad.
"""

from __future__ import annotations

import logging
import os
import re
from datetime import date, timedelta
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, field_validator, model_validator

from app.core.betreiber_konfiguration import Bereich, alle, registriere, wert
from app.core.paths import aufloesen

logger = logging.getLogger(__name__)


class FerienPeriod(BaseModel):
    name: str
    von: date
    bis: date


class NamedDay(BaseModel):
    """Ein einzelner Tag (Feiertag oder unterrichtsfreier Tag), optional benannt.

    Akzeptiert in der YAML sowohl ein bloßes Datum (``- 2026-10-03``) als auch
    ein Mapping mit Namen (``- { name: "Tag der Deutschen Einheit", datum: 2026-10-03 }``),
    analog zu den Ferien.
    """

    datum: date
    name: str | None = None

    @model_validator(mode="before")
    @classmethod
    def _coerce_bare_date(cls, value):
        # Erlaubt die Kurzform ohne Namen: nur das Datum.
        if isinstance(value, (date, str)):
            return {"datum": value}
        return value


class SchoolYearConfig(BaseModel):
    schuljahr: str
    beginn: date
    ende: date
    halbjahreswechsel: date
    ferien: list[FerienPeriod] = []
    feiertage: list[NamedDay] = []
    unterrichtsfreie_tage: list[NamedDay] = []
    # Wie 14-tägige Wochen gezählt werden — siehe `ab_phasen()`. Die Vorgabe entspricht
    # der Beobachtung am GGD; welche gilt, liest man einmal am Stundenplan ab.
    ab_zaehlung: Literal["unterrichtswoche", "kalenderwoche"] = "unterrichtswoche"

    @model_validator(mode="after")
    def _validate_order(self) -> "SchoolYearConfig":
        if not (self.beginn < self.halbjahreswechsel < self.ende):
            raise ValueError(
                "Reihenfolge muss gelten: beginn < halbjahreswechsel < ende"
            )
        for f in self.ferien:
            if f.von < self.beginn or f.bis > self.ende:
                raise ValueError(
                    f"Ferienperiode '{f.name}' liegt außerhalb des Schuljahres"
                )
        return self

    @property
    def feiertage_set(self) -> frozenset[date]:
        return frozenset(t.datum for t in self.feiertage)

    @property
    def unterrichtsfrei_set(self) -> frozenset[date]:
        return frozenset(t.datum for t in self.unterrichtsfreie_tage)


# Die Wurzel **nicht** selbst ausrechnen: `parent`×4 ergab im Container `/` und damit
# `/config/school_year.yaml` — genau der Fehler vom 30.08.2026, der damals Jugendschutz
# und Krisenerkennung still ausfallen ließ. Dass es auf Prod trug, lag allein an
# `SCHOOL_YEAR_PATH` in der Compose; hier stand der Fehler weiter drin.
#
# Der Wächter über diese Fehlerklasse suchte nach `parents[N]` und übersah die
# Schreibweise mit aneinandergehängten `.parent`. Er kennt sie jetzt.
#
# Seit Schritt 5 (Stufe B) ist dieser Pfad nur noch die **Übernahmequelle**: Die Jahresdateien
# liegen daneben und werden einmal in die Datenbank übernommen. Gelesen wird aus der Datenbank.
_DEFAULT_PATH = aufloesen(
    os.environ.get("SCHOOL_YEAR_PATH", "") or "config/school_year.yaml"
)

_SCHULJAHR = re.compile(r"(\d{4})/(\d{2})")
_JAHRESDATEI = re.compile(r"school_year(_[^.]+)?\.yaml")


def ist_schuljahr(schuljahr: str | None) -> bool:
    """„2027/28“ — vier Ziffern, Schrägstrich, die zwei folgenden."""
    m = _SCHULJAHR.fullmatch(schuljahr or "")
    return bool(m) and (int(m.group(1)) + 1) % 100 == int(m.group(2))


def naechstes_schuljahr(schuljahr: str) -> str:
    start = int(schuljahr[:4]) + 1
    return f"{start}/{(start + 1) % 100:02d}"


class KeinSchuljahr(RuntimeError):
    """Kein Schuljahr geladen: frische Installation, oder der Start hat die Übernahme noch nicht hinter sich."""


class Schuljahreinstellung(BaseModel):
    """Wann das nächste Schuljahr laufend wird (F12). Der Stichtag gilt je Schuljahr im Kalenderjahr
    des Schulbeginns."""

    model_config = ConfigDict(extra="forbid")

    stichtag: str = "08-01"

    @field_validator("stichtag")
    @classmethod
    def _stichtag_ist_datum(cls, wert: str) -> str:
        m = re.fullmatch(r"(\d{2})-(\d{2})", wert or "")
        if not m:
            raise ValueError("Der Stichtag steht als MM-TT, etwa 08-01.")
        try:
            date(2000, int(m.group(1)), int(m.group(2)))
        except ValueError:
            raise ValueError(f"{wert} ist kein Datum.") from None
        return wert


def _jahresdateien() -> list[Path]:
    """Die Jahresdateien neben `SCHOOL_YEAR_PATH`: `school_year.yaml` und `school_year_JJJJ-JJ.yaml`.

    Die Beispieldatei zählt nicht.
    """
    ordner = _DEFAULT_PATH.parent
    if not ordner.is_dir():
        return []
    return sorted(p for p in ordner.iterdir() if _JAHRESDATEI.fullmatch(p.name))


EINSTELLUNG = Bereich(name="school_year", modell=Schuljahreinstellung)
SCHULJAHR = Bereich(
    name="schuljahr",
    modell=SchoolYearConfig,
    familie=True,
    dateien=_jahresdateien,
    schluessel=lambda werte: werte.schuljahr,  # type: ignore[attr-defined]
)
registriere(EINSTELLUNG)
registriere(SCHULJAHR)


def _lies(p: Path) -> SchoolYearConfig:
    with open(p, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    return SchoolYearConfig.model_validate(data)


def _heute() -> date:
    return date.today()


def _stichtag_von(cfg: SchoolYearConfig, stichtag: str) -> date:
    monat, tag = (int(teil) for teil in stichtag.split("-"))
    return date(cfg.beginn.year, monat, tag)


_gewarnt: set[str] = set()


def laufendes_schuljahr(heute: date | None = None) -> SchoolYearConfig:
    """Das laufende Schuljahr aus der Datenbank: das mit dem neuesten Stichtag, der nicht nach heute
    liegt (F12). Ohne Zeilen: `KeinSchuljahr`."""
    kalender = list(alle("schuljahr").values())
    if not kalender:
        raise KeinSchuljahr(
            "Das Schuljahr ist nicht eingerichtet. Auf der Ferienseite (/settings/holidays) den "
            "Kalender holen oder anlegen."
        )
    return _laufendes_aus(kalender, stichtag_einstellung(), heute or _heute())


def stichtag_einstellung() -> str:
    """Der Stichtag als MM-TT von der Ferienseite, Vorgabe 08-01."""
    einstellung = wert("school_year")
    return einstellung.stichtag if einstellung is not None else "08-01"  # type: ignore[attr-defined]


def in_den_sommerferien(cfg: SchoolYearConfig, heute: date, stichtag: str = "08-01") -> bool:
    """Ob `heute` außerhalb von `cfg` liegt, weil Sommer ist — und nicht, weil ein Jahr fehlt (Q).

    Zwei Lagen sind normal: nach dem Stichtag vor dem ersten Schultag von `cfg`, und nach dem
    letzten Schultag von `cfg` vor dem Stichtag des Folgejahrs. Liegt dieser Stichtag zurück und
    gilt `cfg` noch, fehlt das neue Jahr: kein Sommer, sondern ein Fehler.
    """
    if heute < cfg.beginn:
        return True
    if heute > cfg.ende:
        monat, tag = (int(teil) for teil in stichtag.split("-"))
        return heute < date(cfg.beginn.year + 1, monat, tag)
    return False


def _laufendes_aus(kalender: list[SchoolYearConfig], stichtag: str, heute: date) -> SchoolYearConfig:
    """Die Regel aus F12, für eine beliebige Liste von Kalendern.

    Ab dem Stichtag (Vorgabe 1.8.) gilt der Kalender des kommenden Schuljahrs, auch wenn die
    Schule noch Ferien hat. Liegt kein Stichtag zurück, etwa in einer Installation, die nur das
    kommende Jahr kennt, gilt das früheste Jahr — mit einer Warnung.
    """
    erreicht = [c for c in kalender if _stichtag_von(c, stichtag) <= heute]
    if erreicht:
        return max(erreicht, key=lambda c: _stichtag_von(c, stichtag))
    fruehestes = min(kalender, key=lambda c: c.beginn)
    if fruehestes.schuljahr not in _gewarnt:
        _gewarnt.add(fruehestes.schuljahr)
        logger.warning(
            "Kein Schuljahr mit Stichtag %s bis heute; es gilt %s, das früheste bekannte.",
            stichtag, fruehestes.schuljahr,
        )
    return fruehestes


def jahresdateien_laufend() -> SchoolYearConfig | None:
    """Das laufende Schuljahr aus den Dateien neben `SCHOOL_YEAR_PATH` — für Prüfungen ohne Datenbank
    (`check_production.py`). Der Stichtag ist dort die Vorgabe. `None`, wenn keine Datei lesbar ist."""
    kalender: list[SchoolYearConfig] = []
    for pfad in _jahresdateien():
        try:
            kalender.append(_lies(pfad))
        except Exception:  # noqa: BLE001 — eine kaputte Datei zählt nicht
            continue
    if not kalender:
        return None
    return _laufendes_aus(kalender, "08-01", _heute())


def load_school_year(path: Path | None = None) -> SchoolYearConfig:
    """Das laufende Schuljahr aus der Datenbank (Prozess). Mit `path`: diese Datei, für Prüfungen."""
    if path is not None:
        return _lies(path)
    return laufendes_schuljahr()


def kalender_fuer(schuljahr: str) -> SchoolYearConfig | None:
    """Der Kalender eines Schuljahrs — oder None, wenn die Plattform ihn nicht kennt.

    Jedes Schuljahr hat eine eigene Zeile in der Datenbank (F4): das laufende, das kommende
    (Fachschaften schreiben ihren Verlaufsplan vor dem Schuljahr) und vergangene (damit
    archivierte Pläne ihre Daten behalten).
    """
    if not ist_schuljahr(schuljahr):
        return None
    return alle("schuljahr").get(schuljahr)  # type: ignore[return-value]


#: Ab diesem Monat im letzten Halbjahr gilt ein fehlendes kommendes Schuljahr als Lücke (Q).
KOMMEND_AB_MONAT = 6


def kommendes_fehlt(cfg: SchoolYearConfig, heute: date | None = None) -> str | None:
    """Das kommende Schuljahr, wenn sein Kalender fehlt und das laufende in seine letzten Monate geht.

    Ab Juni (Q, F6/F8): Der Planer weist darauf hin, die Status-Seite zählt es als Problem. Ab dem
    Stichtag bleibt ohne Kalender das alte Jahr laufend (F12), und die Antwort gilt weiter.
    """
    heute = heute or _heute()
    kommend = naechstes_schuljahr(cfg.schuljahr)
    if heute < date(cfg.beginn.year + 1, KOMMEND_AB_MONAT, 1) or kommend in alle("schuljahr"):
        return None
    return kommend


def schuljahr_eines_tages(d: date) -> str:
    """Das Schuljahr, zu dem ein Tag gehört — etwa für die Termine eines Vorjahrs (Q, Schritt 2).

    Erst der Kalender, der den Tag enthält; ohne einen solchen (Sommerferien zwischen zwei Jahren,
    ein Jahr, das die Plattform nicht kennt) nach dem Kalenderdatum: ab August das neue.
    """
    for c in alle("schuljahr").values():
        if c.beginn <= d <= c.ende:  # type: ignore[attr-defined]
            return c.schuljahr  # type: ignore[attr-defined]
    beginn = d.year if d.month >= 8 else d.year - 1
    return f"{beginn}/{(beginn + 1) % 100:02d}"


def is_schoolday(d: date, cfg: SchoolYearConfig | None = None) -> bool:
    """True wenn d ein regulärer Schultag ist (kein Wochenende, Ferien, Feiertag)."""
    c = cfg or load_school_year()
    if d < c.beginn or d > c.ende:
        return False
    if d.weekday() >= 5:  # 5=Samstag, 6=Sonntag
        return False
    if d in c.feiertage_set:
        return False
    if d in c.unterrichtsfrei_set:
        return False
    for f in c.ferien:
        if f.von <= d <= f.bis:
            return False
    return True


def halbjahr_of(d: date, cfg: SchoolYearConfig | None = None) -> int:
    """Gibt 1 oder 2 zurück. Tage außerhalb des Schuljahres: 1 wenn vor Wechsel, 2 sonst."""
    c = cfg or load_school_year()
    return 1 if d < c.halbjahreswechsel else 2


def halbjahr_bounds(halbjahr: int, cfg: SchoolYearConfig | None = None) -> tuple[date, date]:
    """Gibt (start, end) des Halbjahres zurück (beide Grenzen inklusiv)."""
    c = cfg or load_school_year()
    if halbjahr == 1:
        return c.beginn, c.halbjahreswechsel - timedelta(days=1)
    return c.halbjahreswechsel, c.ende


# ── A-/B-Wochen ──────────────────────────────────────────────────────────────

# Die drei erlaubten Werte von `group_week_patterns.rhythmus`. Sie stehen hier, weil hier
# auch die Regel steht, die sie in konkrete Wochen übersetzt — die Ableitung aus dem
# Stundenplan und der Slot-Generator müssen dieselben benutzen.
WOECHENTLICH = "woechentlich"
A_WOCHE = "a_woche"
B_WOCHE = "b_woche"


def ab_phasen(cfg: SchoolYearConfig | None = None) -> dict[date, int]:
    """Montag jeder Unterrichtswoche des Schuljahres → 0 (A) oder 1 (B).

    Phase 0 ist die **erste Unterrichtswoche des Schuljahres**. Ein konfiguriertes
    Ankerdatum gibt es bewusst nicht: Welche Woche „A" heißt, ist gleichgültig, solange
    Ableitung und Generator dieselbe Zuordnung benutzen. Gebraucht wird nur die Zählweise,
    und die unterscheidet sich zwischen Schulen wirklich:

    * `unterrichtswoche` — Ferienwochen zählen nicht mit, der Takt läuft über sie hinweg
      weiter. So hält es das GGD (am Stundenplan abgelesen: vor den einwöchigen
      Herbstferien B, danach A).
    * `kalenderwoche` — jede Kalenderwoche zählt, auch eine Ferienwoche.

    Der Unterschied ist keine Geschmacksfrage: Bei **ungerader** Ferienlänge laufen beide
    Zählweisen auseinander, und dann liegt jede 14-tägige Stunde bis zu den nächsten Ferien
    in der falschen Woche. Im Schuljahr 2025/26 traf das drei von sechs Ferienlücken.

    Ein **Mapping**, keine Einzelabfrage: Die Unterrichtswochenzählung muss bei jeder
    Frage wieder am Schuljahresbeginn anfangen, und der Slot-Generator geht jeden Schultag
    eines Halbjahres durch. Einmal bauen, danach nachschlagen.
    """
    c = cfg or load_school_year()
    nach_kalenderwochen = c.ab_zaehlung == "kalenderwoche"
    phasen: dict[date, int] = {}
    montag = c.beginn - timedelta(days=c.beginn.weekday())
    erste: date | None = None
    gezaehlt = 0
    while montag <= c.ende:
        if any(is_schoolday(montag + timedelta(days=n), c) for n in range(5)):
            if erste is None:
                erste = montag
            if nach_kalenderwochen:
                phasen[montag] = ((montag - erste).days // 7) % 2
            else:
                phasen[montag] = gezaehlt % 2
                gezaehlt += 1
        montag += timedelta(weeks=1)
    return phasen


def ab_schultage(
    halbjahr: int, cfg: SchoolYearConfig | None = None
) -> tuple[list[date], list[date]]:
    """Die Schultage eines Halbjahres, getrennt nach A-Woche (Phase 0) und B-Woche.

    Die **Tage**, nicht die Wochenanfänge: Erst damit beantwortet ein Filter nach Wochentag
    die Frage „wann findet dieses Muster statt" vollständig — ein Feiertag nimmt einen
    einzelnen Termin heraus, ohne die Woche zu berühren. Die Oberfläche braucht deshalb
    keinen eigenen Schulkalender; zwei Kalenderrechnungen könnten auseinanderlaufen.
    """
    c = cfg or load_school_year()
    start, ende = halbjahr_bounds(halbjahr, c)
    phasen = ab_phasen(c)
    je_phase: tuple[list[date], list[date]] = ([], [])
    tag = start
    while tag <= ende:
        if is_schoolday(tag, c):
            je_phase[phasen[tag - timedelta(days=tag.weekday())]].append(tag)
        tag += timedelta(days=1)
    return je_phase
