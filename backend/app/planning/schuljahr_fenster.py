"""Termine einer Gruppe im laufenden Schuljahr (Päckchen Q, Schritt 1).

`lesson_slots` trägt kein Schuljahr, nur `halbjahr` (1 oder 2) und ein Datum. Meist reicht das,
denn eine Gruppe gehört zu einem Schuljahr. Ein **Kursstufenkurs** behält seine Gruppe aber über
zwei Schuljahre, und dann liegen die Termine beider Jahre unter derselben Gruppe. Was „die Termine
der Gruppe" lädt, um das laufende Jahr zu planen oder zu zeigen, begrenzt deshalb auf das
Datumsfenster des Kalenders — mit dieser Bedingung, damit die Grenze an einer Stelle steht.

Entschieden (Jan, 22.12.2026, F1 (a)): Datumsfenster statt einer Spalte, ohne Migration. Die
Planung des Vorjahres bleibt über die Archivansicht lesbar (F2).

**Nicht** begrenzt sind Wege, die ausdrücklich über die Zeit gehen: der Schüler-Kontext (rechnet
nach Datum, der Umfang einer Klassenarbeit darf ins Vorjahr reichen), Snapshots (sichern die ganze
Gruppe) und der vorige/nächste Termin einer Stunde.
"""
from __future__ import annotations

import sqlalchemy as sa

from app.db.models import LessonSlot
from app.planning.calendar import KeinSchuljahr, SchoolYearConfig, load_school_year


def im_schuljahr(cfg: SchoolYearConfig | None = None) -> sa.ColumnElement[bool]:
    """SQL-Bedingung: Der Termin liegt zwischen Beginn und Ende des Schuljahrs (beide inklusiv).

    Ohne `cfg` das laufende Schuljahr. Ist gar keins eingerichtet, gilt keine Grenze: Ohne
    Kalender kann der Generator keine Termine erzeugen, und was von Hand oder aus dem Stundenplan
    da ist, soll eine frische Installation nicht mit einem Fehler beantworten.
    """
    if cfg is None:
        try:
            cfg = load_school_year()
        except KeinSchuljahr:
            return sa.true()
    return sa.and_(LessonSlot.date >= cfg.beginn, LessonSlot.date <= cfg.ende)
