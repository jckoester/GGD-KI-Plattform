"""Slot-Generator: erzeugt lesson_slots für ein Halbjahr aus group_week_patterns."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta

import sqlalchemy as sa
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.calendar.sync import eigener_teil
from app.db.models import GroupWeekPattern, LessonSlot
from app.planning.calendar import (
    A_WOCHE,
    WOECHENTLICH,
    SchoolYearConfig,
    ab_phasen,
    halbjahr_bounds,
    is_schoolday,
    load_school_year,
)
from app.planning.snapshots import create_snapshot
from app.planning.umhaengen import (
    AlterSlot,
    NeuerTermin,
    plane_umhaengen,
    wende_umhaengen_an,
)


@dataclass
class SlotGenStats:
    created: int
    halbjahr: int
    used_hj1_fallback: bool = False
    # Wurden die erzeugten Termine als vorläufig markiert?
    vorlaeufig: bool = False
    # Wie viele vorhandene Slots der Neuaufbau **nicht** angefasst hat, weil sie nicht
    # aus dem Muster stammen. Null bei einem Lauf ohne `regenerate`.
    verschont: int = 0
    # Wurde eine bestehende Planung auf das neue Raster umgehängt?
    umgehaengt: int = 0
    geparkt: int = 0
    meldungen: list[str] = field(default_factory=list)
    # Der Fallback trug ein 14-tägiges Muster ins zweite Halbjahr. Das ist die einzige
    # Stelle, an der eine Phase über den Halbjahreswechsel hinweg fortgeschrieben wird —
    # und die einzige, an der sie danebenliegen kann, wenn die Schule dort neu zählt.
    fallback_vierzehntaegig: bool = False


def _findet_statt(rhythmus: str, phase: int) -> bool:
    """Ob ein Muster in einer Woche dieser Phase Unterricht hat.

    Phase 0 heißt A-Woche, Phase 1 B-Woche (`ab_phasen`). Welche Woche welchen Buchstaben
    trägt, ist gleichgültig — entscheidend ist allein, dass die Ableitung aus dem
    Stundenplan und diese Funktion dieselbe Regel benutzen.
    """
    if rhythmus == WOECHENTLICH:
        return True
    return phase == (0 if rhythmus == A_WOCHE else 1)


def _raster(patterns, start, end, phasen, calendar, belegt) -> list[tuple]:
    """Die Termine des Halbjahres als `(datum, start_period, periods)`.

    Ausgelagert, weil zwei Wege sie brauchen: das gewöhnliche Erzeugen und das Umhängen.
    Zwei Rechnungen desselben Rasters wären die eine Stelle, an der beide auseinanderlaufen
    könnten, ohne dass es auffiele.
    """
    by_weekday: dict[int, list[GroupWeekPattern]] = defaultdict(list)
    for p in patterns:
        by_weekday[p.weekday].append(p)

    termine: list[tuple] = []
    d = start
    while d <= end:
        if is_schoolday(d, calendar):
            # Der Montag liegt immer in `phasen`: `is_schoolday(d)` macht die Woche zur
            # Unterrichtswoche, und genau die sammelt `ab_phasen`.
            phase = phasen[d - timedelta(days=d.weekday())]
            for p in by_weekday.get(d.weekday(), []):
                if not _findet_statt(p.rhythmus, phase):
                    continue
                if any((d, p.start_period + k) in belegt for k in range(max(1, p.periods))):
                    # Ein verschonter Slot sitzt schon auf einer ihrer Stunden. Die
                    # Musterzeile entfällt — zwei Slots auf derselben Stunde wären eine
                    # Dublette. Geprüft wird **jede** Stunde: Bis 0.19 nur die erste, und eine
                    # Doppelstunde aus dem Muster legte sich über die zweite Hälfte einer
                    # geteilten (oder eine importierte Einzelstunde in der 6.).
                    continue
                termine.append((d, p.start_period, p.periods))
        d += timedelta(days=1)
    return termine


def _ersetzbar(slot, im_raster: set[tuple[date, int]]) -> bool:
    """Ob der Neuaufbau den Slot ersetzt — Muster-Slots und leere Import-Platzhalter,
    die auf einer Stunde des neuen Musters liegen (`im_raster`).

    Leer heißt: gewöhnlicher Unterricht, nicht festgehalten, nicht geteilt, ohne Thema,
    Einheit oder Stundenentwurf und ohne eigene Notiz (die `[Stundenplan]`-Zeile zählt nicht,
    sie schreibt der nächste Abgleich wieder). Ein Import-Slot mit Inhalt oder mit Entfall
    trägt eine Entscheidung oder eine Auskunft und bleibt.
    """
    if slot.geteilt:
        return False
    if slot.source == "pattern":
        return True
    if slot.source != "import":
        return False
    if slot.start_period is None or not any(
        (slot.date, slot.start_period + k) in im_raster for k in range(max(1, slot.periods or 1))
    ):
        return False
    return (
        slot.kategorie == "unterricht"
        and not slot.pinned
        and slot.ue_node_id is None
        and slot.stunde_node_id is None
        and not (slot.thema or "").strip()
        and not eigener_teil(slot.note)
    )


async def generate_slots(
    db: AsyncSession,
    group_id: int,
    halbjahr: int,
    *,
    regenerate: bool = False,
    vorlaeufig: bool = False,
    dry_run: bool = False,
    created_by: str | None = None,
    cfg: SchoolYearConfig | None = None,
) -> SlotGenStats:
    """Erzeugt lesson_slots für ein Halbjahr aus den Wochenmustern der Gruppe.

    Idempotenz-Guard: ohne regenerate=True bricht die Funktion mit 409 ab wenn
    das Halbjahr bereits Slots hat.

    Mit regenerate=True: erst Snapshot anlegen, dann alte Slots löschen, dann neu erzeugen.
    Ohne Muster für HJ2 wird das HJ1-Muster als Fallback verwendet (vorläufig).

    **Der Neuaufbau verschont, was kein Muster reproduziert.** Gelöscht wird nur
    `source='pattern'` — und seit BT leere Import-Platzhalter auf einer Stunde des neuen
    Musters (`_ersetzbar`). Ein Slot mit `source='import'` trägt eine Quellangabe aus dem
    Stundenplan, einer mit `source='manual'` eine Entscheidung von Hand — beides entsteht
    beim Neuaufbau nicht wieder. Bis zum 22.09.2026 fiel das ganze Halbjahr; ein vom
    Abgleich angelegter Termin verschwand damit beim nächsten Erzeugen wieder.

    Trägt ein verschonter Slot denselben Termin wie eine Musterzeile, **entfällt die
    Musterzeile** (Entscheidung 22.09.2026, F4): Der bestehende Slot ist der konkretere —
    er kennt seine Quelle — und zwei Slots auf derselben Stunde wären eine Dublette, die
    niemand auflösen kann.

    `vorlaeufig=True` markiert die erzeugten Termine als Annahme; siehe
    `LessonSlot.vorlaeufig`.

    `dry_run=True` rechnet nur: Die Statistik sagt, was geschähe — wie viele Stunden
    umgehängt würden, wie viele danach auf dem Parkplatz lägen —, geschrieben wird
    nichts. Für die Vorschau vor dem Neuaufbau: Die Frage „darf ich das Halbjahr neu
    aufbauen" ist ohne diese Zahlen nicht zu beantworten.

    **14-tägige Muster erzeugen nur in ihrer Woche einen Slot.** Welche Woche das ist,
    entscheidet `ab_phasen` — dieselbe Regel, mit der die Ableitung aus dem Stundenplan das
    Etikett vergeben hat. Bis zum 14.09.2026 wurde `rhythmus` hier gar nicht gelesen; ein
    14-tägiger Termin erzeugte doppelt so viele Stunden, wie er sollte.

    **Nur Termine im Halbjahr dieses Schuljahrs zählen** (Q, 22.12.2026). `halbjahr` allein
    ist 1 oder 2 und kennt kein Jahr. Ein Kursstufenkurs behält seine Gruppe über zwei
    Schuljahre; bis Q zählte die Prüfung im zweiten Jahr die Termine des ersten (409), und
    der Neuaufbau löschte sie und hängte ihre Stunden auf das neue Jahr um. Begrenzt wird
    auf das Datumsfenster `halbjahr_bounds` des Kalenders.
    """
    calendar = cfg or load_school_year()
    start, end = halbjahr_bounds(halbjahr, calendar)
    im_halbjahr = (
        LessonSlot.group_id == group_id,
        LessonSlot.halbjahr == halbjahr,
        LessonSlot.date >= start,
        LessonSlot.date <= end,
    )
    existing_count = await db.scalar(sa.select(sa.func.count()).where(*im_halbjahr))
    if existing_count and not regenerate:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Halbjahr {halbjahr} hat bereits {existing_count} Slots. "
                "regenerate=true verwenden um neu zu generieren."
            ),
        )

    patterns_result = await db.execute(
        sa.select(GroupWeekPattern).where(
            GroupWeekPattern.group_id == group_id,
            GroupWeekPattern.halbjahr == halbjahr,
        )
    )
    patterns = patterns_result.scalars().all()

    used_hj1_fallback = False
    if not patterns and halbjahr == 2:
        patterns_result = await db.execute(
            sa.select(GroupWeekPattern).where(
                GroupWeekPattern.group_id == group_id,
                GroupWeekPattern.halbjahr == 1,
            )
        )
        patterns = patterns_result.scalars().all()
        used_hj1_fallback = True

    # Einmal bauen, danach nachschlagen: Die Unterrichtswochenzählung fängt bei jeder
    # Einzelabfrage wieder am Schuljahresbeginn an.
    phasen = ab_phasen(calendar)
    fallback_vierzehntaegig = used_hj1_fallback and any(
        p.rhythmus != WOECHENTLICH for p in patterns
    )

    verschont: list[LessonSlot] = []
    umzuhaengen: list[AlterSlot] = []
    if regenerate and existing_count:
        vorhanden = list(
            (
                await db.execute(sa.select(LessonSlot).where(*im_halbjahr))
            )
            .scalars()
            .all()
        )
        # Nur Muster-Slots verschwinden; alles andere trägt eine Quellangabe oder eine
        # Entscheidung von Hand und überlebt (AP1). Eine geteilte Doppelstunde ist eine
        # solche Entscheidung, auch wenn ihre Herkunft das Muster ist (0.19).
        #
        # **Leere Import-Slots zählen wie Muster-Slots** (BT, 01.12.2026): Der Abgleich legt
        # sie als Platzhalter an, wo der Stundenplan Unterricht kennt und die Planung nicht.
        # Verschont belegten sie ihre Termine im neuen Raster, und die umgehängte Planung
        # rutschte um diese Termine nach hinten — zum Halbjahreswechsel um Wochen.
        #
        # **Nur auf einer Stunde des neuen Musters** (Jan, 01.12.2026): Ein leerer Platzhalter
        # abseits des Musters ist meist das Ziel einer Verlegung — der Verschiebe-Dialog
        # braucht ihn, und kein Muster legt ihn wieder an.
        im_raster = {
            (d, sp + k)
            for d, sp, pp in _raster(patterns, start, end, phasen, calendar, set())
            for k in range(max(1, pp))
        }
        aus_muster = [s for s in vorhanden if _ersetzbar(s, im_raster)]
        verschont = [s for s in vorhanden if not _ersetzbar(s, im_raster)]
        umzuhaengen = [
            AlterSlot(
                id=s.id,
                datum=s.date,
                start_period=s.start_period,
                periods=s.periods,
                kategorie=s.kategorie,
                pinned=s.pinned,
                ue_node_id=s.ue_node_id,
                stunde_node_id=s.stunde_node_id,
                thema=s.thema,
            )
            for s in aus_muster
        ]

    # Jede Stunde eines verschonten Termins, nicht nur seine erste (0.19).
    belegt = {
        (s.date, s.start_period + k)
        for s in verschont
        if s.start_period is not None
        for k in range(max(1, s.periods))
    }

    raster = _raster(patterns, start, end, phasen, calendar, belegt)

    # Trug die alte Planung Inhalt, wird sie **umgehängt** statt weggeworfen: Inhalt
    # wandert nach Reihenfolge auf die neuen Termine (`app/planning/umhaengen.py`).
    # Bis zum 22.09.2026 löschte der Neuaufbau die Planung des Halbjahres mit.
    if umzuhaengen and any(a.hat_inhalt for a in umzuhaengen):
        plan = plane_umhaengen(
            umzuhaengen,
            [NeuerTermin(datum=d, start_period=sp, periods=pp) for d, sp, pp in raster],
        )
        created = (
            len(plan.zuordnungen) + len(plan.freie_termine)
            if dry_run
            else await wende_umhaengen_an(
                db, group_id, halbjahr, plan, vorlaeufig=vorlaeufig, created_by=created_by
            )
        )
        return SlotGenStats(
            created=created,
            halbjahr=halbjahr,
            used_hj1_fallback=used_hj1_fallback,
            fallback_vierzehntaegig=fallback_vierzehntaegig,
            vorlaeufig=vorlaeufig,
            verschont=len(verschont),
            umgehaengt=len(plan.zuordnungen),
            geparkt=len(plan.ueberhang),
            meldungen=plan.meldungen,
        )

    if dry_run:
        # Ohne Planung ist die Vorschau die Zahl der Termine — mehr passiert nicht.
        return SlotGenStats(
            created=len(raster),
            halbjahr=halbjahr,
            used_hj1_fallback=used_hj1_fallback,
            fallback_vierzehntaegig=fallback_vierzehntaegig,
            vorlaeufig=vorlaeufig,
            verschont=len(verschont),
        )

    # Keine Planung zu retten: der bisherige Weg — Snapshot, löschen, neu erzeugen.
    if umzuhaengen:
        await create_snapshot(db, group_id, reason="regeneration", created_by=created_by)
        await db.execute(
            sa.delete(LessonSlot).where(LessonSlot.id.in_([a.id for a in umzuhaengen]))
        )
        await db.flush()

    created = 0
    for d, sp, pp in raster:
        db.add(
            LessonSlot(
                group_id=group_id,
                date=d,
                start_period=sp,
                periods=pp,
                halbjahr=halbjahr,
                kategorie="unterricht",
                vorlaeufig=vorlaeufig,
            )
        )
        created += 1

    await db.commit()
    return SlotGenStats(
        created=created,
        halbjahr=halbjahr,
        used_hj1_fallback=used_hj1_fallback,
        fallback_vierzehntaegig=fallback_vierzehntaegig,
        vorlaeufig=vorlaeufig,
        verschont=len(verschont),
    )
