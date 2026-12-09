"""Stundenplan der Foto-Welt — ein Adapter ohne WebUntis (Päckchen BL Teil B, Schritt 20).

Nur für die Foto-Umgebung: `foto_welt.py` setzt ihn an die Stelle von `WebUntisAdapter` in
`app.calendar.service`; `umgebung.sh` setzt `WEBUNTIS_SERVER=foto`, damit die Plattform eine
Quelle für eingerichtet hält. Am Code der App ändert sich nichts — Dev und Prod sehen ihn nie.

Der Plan gehört Anna Berger (Kürzel BER) und passt zur Foto-Welt:

* 8b Chemie dienstags 3./4. Stunde, 8c Chemie donnerstags 5./6. — wie die Wochenmuster aus `fuellen`.
* 6a Mathematik montags 1./2., mittwochs 3. und **14-täglich** freitags 5. (gerade Kalenderwochen)
  — für die Zeile „findet statt am …“ im Wochenmuster.
* In der Woche von „heute“ (31.05.–04.06.2027) drei Änderungen für die Vorschau des Abgleichs:
  Die 8c fällt am Donnerstag aus, die 6a wird am Montag vertreten, die Mittwochsstunde der 6a
  ist auf Freitag 4. Stunde verlegt.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

from app.calendar.base import (
    CalendarAdapter,
    FetchResult,
    Holiday,
    Lesson,
    LessonState,
    Reschedule,
    SchoolYear,
)

KUERZEL = "BER"

#: Stundenraster in Minuten ab Mitternacht (7:45, 45 Minuten, Pausen wie üblich).
RASTER = [(465, 510), (515, 560), (580, 625), (630, 675), (695, 740), (745, 790), (820, 865), (870, 915)]

#: (Wochentag 0=Mo, erste Stunde, Stunden, Fach, Klasse, nur gerade Kalenderwochen)
PLAN = [
    (1, 3, 2, "CH", "8b", False),
    (3, 5, 2, "CH", "8c", False),
    (0, 1, 2, "M", "6a", False),
    (2, 3, 1, "M", "6a", False),
    (4, 5, 1, "M", "6a", True),
]

#: Die Woche mit den Änderungen (Montag) — die Woche von „heute“ der Fotos.
AENDERUNGSWOCHE = date(2027, 5, 31)


def _montag(tag: date) -> date:
    return tag - timedelta(days=tag.weekday())


def stunden_der_woche(woche: date) -> list[Lesson]:
    """Die Stunden der Kalenderwoche, in der `woche` liegt — Ferien prüft die Plattform selbst."""
    montag = _montag(woche)
    stunden: list[Lesson] = []
    for wochentag, erste, anzahl, fach, klasse, nur_gerade in PLAN:
        tag = montag + timedelta(days=wochentag)
        if nur_gerade and tag.isocalendar().week % 2:
            continue
        stunden.append(Lesson(
            date=tag, start_period=erste, periods=anzahl, state=LessonState.REGULAR,
            external_uid=f"foto-{fach}-{klasse}-{tag.isoformat()}-{erste}", subject=fach,
            class_names=(klasse,), teacher_names=(KUERZEL,), room="N204" if fach == "CH" else "A112",
        ))
    if montag == AENDERUNGSWOCHE:
        stunden = [_geaendert(s) for s in stunden]
        # Ziel der Verlegung: Freitag 4. Stunde, die Mittwochsstunde der 6a.
        stunden.append(Lesson(
            date=montag + timedelta(days=4), start_period=4, periods=1, state=LessonState.SHIFTED,
            external_uid="foto-M-6a-verlegt", subject="M", class_names=("6a",), teacher_names=(KUERZEL,),
            room="A112", reschedule=Reschedule(date=montag + timedelta(days=2), start_period=3, is_source=False),
        ))
    return stunden


def _geaendert(s: Lesson) -> Lesson:
    """Die drei Änderungen der Woche von „heute“."""
    from dataclasses import replace

    wochentag = s.date.weekday()
    if s.class_names == ("8c",) and wochentag == 3:
        return replace(s, state=LessonState.CANCELLED)
    if s.class_names == ("6a",) and wochentag == 0:
        return replace(s, state=LessonState.SUBSTITUTION, covered_by="KRA")
    if s.class_names == ("6a",) and wochentag == 2:
        return replace(s, state=LessonState.CANCELLED,
                       reschedule=Reschedule(date=s.date + timedelta(days=2), start_period=4, is_source=True))
    return s


class FotoStundenplan(CalendarAdapter):
    """Erfüllt, was die App von `WebUntisAdapter` braucht: Kürzel, Raster, Wochen, Ferien, Schuljahr."""

    def __init__(self, **_verbindung) -> None:   # Server, Benutzer … wie WebUntis — hier ohne Bedeutung
        pass

    @property
    def name(self) -> str:
        return "foto"

    async def __aenter__(self) -> "FotoStundenplan":
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        return None

    async def check(self) -> None:
        return None

    async def kuerzel(self) -> list[str]:
        return [KUERZEL, "KRA"]

    async def timegrid(self, day: date | None = None) -> list[tuple[int, int]]:
        return list(RASTER)

    async def fetch_week(self, element: str, week: date) -> FetchResult:
        lessons = stunden_der_woche(week) if element.strip().upper() == KUERZEL else []
        return FetchResult(lessons=lessons, fetched_at=datetime.now())

    async def fetch_school_years(self) -> list[SchoolYear]:
        from app.planning.calendar import load_school_year

        cfg = load_school_year()
        return [SchoolYear(name=cfg.schuljahr, start=cfg.beginn, end=cfg.ende)]

    async def fetch_holidays(self, within: tuple[date, date] | None = None) -> list[Holiday]:
        from app.planning.calendar import load_school_year

        return [Holiday(start=f.von, end=f.bis, name=f.name) for f in load_school_year().ferien]


def einhaengen() -> None:
    """Den Foto-Stundenplan an die Stelle von WebUntis setzen (nur in diesem Prozess)."""
    import app.calendar.service as service

    service.WebUntisAdapter = FotoStundenplan  # type: ignore[assignment,misc]
