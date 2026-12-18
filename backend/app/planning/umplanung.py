"""Umplanung: Ausfall, Verlegung, zusätzlicher Termin, Rücknahme — eine Stelle.

Oberfläche (`app/planning/router.py`) und MCP (`app/mcp/planung.py`) rufen dieselben
Funktionen. Die Regeln stehen hier, nicht in den Routen, damit sie nicht doppelt stehen
(Plan „Stundenplan-Abgleich in Lehrkraft-Hand“, Schritt 4).

**Fakt und Folge trennen.** Diese Stelle schreibt nur den Fakt: ausgefallen, verlegt,
zusätzlich. Was daraus folgt — Inhalte verschieben, umplanen, entfallen lassen —, entscheidet
die Lehrkraft (Verschiebe-Dialog, `plan_umbauen`). Niemand wird benachrichtigt.

**Von Hand gesetzte Fakten tragen `source='manual'`.** Der Stundenplan-Abgleich meldet sie
dann nur und ändert sie nicht (entschieden 16.12.2026: bei einem späteren WebUntis-Eintrag
nur melden, nicht ersetzen).

Jeder Schreibvorgang legt vorher je betroffener Gruppe einen Snapshot an, damit „Stand
wiederherstellen“ und das MCP-Rückgängig greifen, und committet am Ende.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Iterable
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.jwt import JwtPayload
from app.calendar.sync import mit_eigenem_text
from app.db.models import Group, LessonSlot
from app.planning import ausfall as ausfall_modul
from app.planning.calendar import load_school_year
from app.planning.jetzt import NICHT_GEHALTEN
from app.planning.permissions import ist_gruppenlehrkraft
from app.planning.snapshots import create_snapshot


class UmplanungsFehler(Exception):
    """Eine Umplanung, die nicht geht. `status` ist der HTTP-Code, den die Oberfläche
    zeigt; das MCP-Werkzeug macht daraus eine lesbare Fehlermeldung."""

    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status = status
        self.detail = detail


@dataclass(frozen=True)
class AusfallErgebnis:
    betroffen: int
    slot_ids: list[UUID] = field(default_factory=list)
    # Wie viele der Stunden etwas Geplantes trugen. Nur dort gibt es eine Entscheidung.
    mit_inhalt: int = 0


@dataclass(frozen=True)
class VerlegungErgebnis:
    ursprung_id: UUID
    ziel_id: UUID
    # True, wenn der Zieltermin dafür neu angelegt wurde (leer, `source='manual'`).
    ziel_neu: bool


# ── Helfer ───────────────────────────────────────────────────────────────────


def _reichweite_pruefen(reichweite: str, group_id: int | None) -> None:
    if reichweite not in ausfall_modul.REICHWEITEN:
        raise UmplanungsFehler(
            422, f"Reichweite muss {' oder '.join(ausfall_modul.REICHWEITEN)} sein"
        )
    if reichweite == "gruppe" and group_id is None:
        raise UmplanungsFehler(422, "Reichweite 'gruppe' verlangt eine group_id")


async def _eigene_gruppe(db: AsyncSession, user: JwtPayload, group_id: int) -> None:
    """Gruppe muss existieren und der Nutzer Lehrkraft dort sein.

    404 und 403 wie bisher in der Planung: Ohne Mitgliedschaft erfährt niemand, dass es
    die Gruppe gibt.
    """
    gruppe = await db.get(Group, group_id)
    if gruppe is None or gruppe.type != "teaching_group":
        raise UmplanungsFehler(404, "Unterrichtsgruppe nicht gefunden")
    if not await ist_gruppenlehrkraft(group_id, user, db):
        raise UmplanungsFehler(403, "Keine Berechtigung")


async def _eigener_slot(db: AsyncSession, user: JwtPayload, slot_id: UUID) -> LessonSlot:
    slot = await db.get(LessonSlot, slot_id)
    if slot is None or not await ist_gruppenlehrkraft(slot.group_id, user, db):
        raise UmplanungsFehler(404, "Termin nicht gefunden")
    return slot


async def _snapshots(db: AsyncSession, user: JwtPayload, gruppen: Iterable[int]) -> None:
    for gid in sorted(set(gruppen)):
        await create_snapshot(db, gid, reason="edit", created_by=user.sub)


def _halbjahr(datum) -> int:
    kalender = load_school_year()
    return 1 if datum < kalender.halbjahreswechsel else 2


# ── Ausfall ──────────────────────────────────────────────────────────────────


async def ausfall_eintragen(
    db: AsyncSession,
    user: JwtPayload,
    *,
    datum,
    reichweite: str,
    group_id: int | None = None,
    notiz: str | None = None,
) -> AusfallErgebnis:
    """Einen eigenen Ausfall eintragen — für eine Gruppe oder den ganzen Tag.

    Markiert, entscheidet nichts: Was aus dem Ausfall folgt, ist Arbeit der Lehrkraft.
    """
    _reichweite_pruefen(reichweite, group_id)
    if reichweite == "gruppe":
        await _eigene_gruppe(db, user, group_id)

    slots = await ausfall_modul.lade_slots_am_tag(
        db, user.sub, datum, group_id=group_id if reichweite == "gruppe" else None
    )
    markierungen = ausfall_modul.plane_ausfall(
        slots, datum=datum, reichweite=reichweite, group_id=group_id
    )
    if markierungen:
        await _snapshots(db, user, (m.group_id for m in markierungen))
        await ausfall_modul.wende_ausfall_an(
            db, slots, markierungen, herkunft="eigen", notiz=notiz
        )
        ids = {m.slot_id for m in markierungen}
        for slot in slots:
            if slot.id in ids:
                slot.source = "manual"
        await db.commit()
    return AusfallErgebnis(
        betroffen=len(markierungen),
        slot_ids=[m.slot_id for m in markierungen],
        mit_inhalt=sum(1 for m in markierungen if m.mit_inhalt),
    )


async def ausfall_zuruecknehmen(
    db: AsyncSession,
    user: JwtPayload,
    *,
    datum,
    reichweite: str,
    group_id: int | None = None,
) -> AusfallErgebnis:
    """Die eigenen Ausfälle dieses Tages zurücknehmen.

    Nimmt auch einzeln gesetzte mit (F4, 24.09.2026). Ausfälle aus dem Stundenplan bleiben:
    sie gehören dem Abgleich.
    """
    _reichweite_pruefen(reichweite, group_id)
    if reichweite == "gruppe":
        await _eigene_gruppe(db, user, group_id)

    slots = await ausfall_modul.lade_slots_am_tag(
        db, user.sub, datum, group_id=group_id if reichweite == "gruppe" else None
    )
    ruecknahmen = ausfall_modul.plane_ruecknahme(
        slots, datum=datum, reichweite=reichweite, group_id=group_id
    )
    if ruecknahmen:
        await _snapshots(db, user, (r.group_id for r in ruecknahmen))
        await ausfall_modul.nimm_ausfall_zurueck(db, slots, ruecknahmen)
        await db.commit()
    return AusfallErgebnis(
        betroffen=len(ruecknahmen), slot_ids=[r.slot_id for r in ruecknahmen]
    )


# ── Verlegung ────────────────────────────────────────────────────────────────


async def verlegung_eintragen(
    db: AsyncSession,
    user: JwtPayload,
    *,
    ursprung_id: UUID,
    ziel_datum,
    ziel_start_period: int,
    notiz: str | None = None,
) -> VerlegungErgebnis:
    """Eine Stunde auf einen anderen Termin derselben Gruppe verlegen.

    Der Ursprung wird `verlegt` und zeigt auf den Ziel-Termin; er braucht keine Umplanung.
    Der Inhalt wandert **nicht** mit — ihn verschiebt die Lehrkraft danach über den
    Verlegungs-Hinweis (`inhalt-verschieben`) oder im Assistenten.
    Gibt es am Zieltermin noch keine Stunde, wird eine leere angelegt.
    """
    ursprung = await _eigener_slot(db, user, ursprung_id)
    if ursprung.kategorie in NICHT_GEHALTEN:
        raise UmplanungsFehler(
            409, "Diese Stunde ist schon ausgefallen oder verlegt — zuerst zurücknehmen."
        )
    if ziel_datum == ursprung.date and ziel_start_period == ursprung.start_period:
        raise UmplanungsFehler(422, "Ziel und Ursprung sind derselbe Termin.")

    ziel = (
        await db.execute(
            sa.select(LessonSlot)
            .where(
                LessonSlot.group_id == ursprung.group_id,
                LessonSlot.date == ziel_datum,
                LessonSlot.start_period == ziel_start_period,
            )
            .order_by(LessonSlot.id)
            .limit(1)
        )
    ).scalar_one_or_none()

    if ziel is not None:
        if ziel.kategorie in NICHT_GEHALTEN:
            raise UmplanungsFehler(
                422, "Der Zieltermin ist ausgefallen oder verlegt — er nimmt keine Verlegung auf."
            )
        if ausfall_modul.hat_inhalt(ziel):
            raise UmplanungsFehler(
                409,
                "Am Zieltermin ist schon etwas geplant. Den Inhalt verschiebt die Lehrkraft "
                "im Verschiebe-Dialog.",
            )

    # Erst nach den Prüfungen: Der Snapshot soll den Stand vor dieser Änderung zeigen.
    await _snapshots(db, user, [ursprung.group_id])
    ziel_neu = ziel is None
    if ziel is None:
        ziel = LessonSlot(
            group_id=ursprung.group_id,
            date=ziel_datum,
            start_period=ziel_start_period,
            periods=1,
            halbjahr=_halbjahr(ziel_datum),
            kategorie="unterricht",
            source="manual",
        )
        db.add(ziel)
        await db.flush()

    ausfall_modul.setze_kategorie(ursprung, "verlegt", herkunft="eigen")
    ursprung.verlegt_auf_slot_id = ziel.id
    ursprung.anpassung_noetig = False
    ursprung.source = "manual"
    if notiz:
        ursprung.note = mit_eigenem_text(ursprung.note, notiz)
    ursprung.updated_at = datetime.now(timezone.utc)
    await db.commit()
    return VerlegungErgebnis(ursprung_id=ursprung.id, ziel_id=ziel.id, ziel_neu=ziel_neu)


# ── Zusätzlicher Termin ──────────────────────────────────────────────────────


async def zusatztermin_anlegen(
    db: AsyncSession,
    user: JwtPayload,
    *,
    group_id: int,
    datum,
    start_period: int,
    notiz: str | None = None,
) -> UUID:
    """Eine zusätzliche, leere Stunde in eigener Gruppe anlegen (z. B. bei Vertretung).

    Den Inhalt plant die Lehrkraft selbst. Ein belegter Termin wird nicht überschrieben.
    """
    await _eigene_gruppe(db, user, group_id)
    belegt = (
        await db.execute(
            sa.select(LessonSlot.id).where(
                LessonSlot.group_id == group_id,
                LessonSlot.date == datum,
                LessonSlot.start_period == start_period,
            )
        )
    ).first()
    if belegt is not None:
        raise UmplanungsFehler(409, "An diesem Termin gibt es schon eine Stunde.")

    await _snapshots(db, user, [group_id])
    slot = LessonSlot(
        group_id=group_id,
        date=datum,
        start_period=start_period,
        periods=1,
        halbjahr=_halbjahr(datum),
        kategorie="unterricht",
        source="manual",
        note=mit_eigenem_text(None, notiz),
    )
    db.add(slot)
    await db.commit()
    return slot.id
