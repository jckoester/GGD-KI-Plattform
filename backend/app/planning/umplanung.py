"""Umplanung: Ausfall und Rücknahme, zurückgenommene Verlegung — eine Stelle.

Oberfläche (`app/planning/router.py`) und MCP (`app/mcp/planung.py`) rufen dieselben
Funktionen. Die Regeln stehen hier, nicht in den Routen, damit sie nicht doppelt stehen
(Plan „Stundenplan-Abgleich in Lehrkraft-Hand“, Schritt 4).

**Fakt und Folge trennen.** Diese Stelle schreibt beim Ausfall nur den Fakt. Was daraus folgt — Inhalte verschieben, umplanen, entfallen lassen —, entscheidet
die Lehrkraft (Verschiebe-Dialog, `plan_umbauen`). Niemand wird benachrichtigt.

**Von Hand gesetzte Fakten tragen `source='manual'`.** Der Stundenplan-Abgleich meldet sie
dann nur und ändert sie nicht (entschieden 16.12.2026: bei einem späteren WebUntis-Eintrag
nur melden, nicht ersetzen).

Jeder Schreibvorgang legt vorher je betroffener Gruppe einen Snapshot an, damit „Stand
wiederherstellen“ und das MCP-Rückgängig greifen, und committet am Ende.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.jwt import JwtPayload
from app.db.models import Group, LessonSlot
from app.planning import ausfall as ausfall_modul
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


# ── Zurückgenommene Verlegung (seit 0.93) ────────────────────────────────────


async def _zurueckgenommener_termin(db: AsyncSession, user: JwtPayload, slot_id: UUID) -> LessonSlot:
    slot = await _eigener_slot(db, user, slot_id)
    if slot.zurueckgenommen_von_slot_id is None:
        raise UmplanungsFehler(409, "An diesem Termin gibt es keine zurückgenommene Verlegung")
    return slot


async def verlegung_zurueckschieben(db: AsyncSession, user: JwtPayload, slot_id: UUID) -> bool:
    """Bringt den Stoff vom Zieltermin einer zurückgenommenen Verlegung auf den Ursprung.

    Hat der Abgleich den Zieltermin angelegt (`source='import'`) und ist er danach leer,
    verschwindet er — der Stundenplan kennt ihn nicht mehr. Gibt zurück, ob er gelöscht wurde.

    ⚠️ **„Rückgängig“ und der gelöschte Termin.** Der Snapshot vor dem Verschieben kennt beide
    Termine. Ein Wiederherstellen überspränge den gelöschten und leerte den Ursprung — der Stoff
    wäre weg. Deshalb nimmt diese Funktion beide Termine aus dem Snapshot; „Rückgängig“ lässt
    sie dann in Ruhe.
    """
    from app.db.models import SlotPlanSnapshot
    from app.planning.operations import apply_operations, parse_operations

    slot = await _zurueckgenommener_termin(db, user, slot_id)
    ursprung_id = slot.zurueckgenommen_von_slot_id
    group_id = slot.group_id
    ergebnis = await apply_operations(
        db,
        group_id,
        parse_operations([
            {"op": "move_content", "from_slot_id": str(slot_id), "to_slot_id": str(ursprung_id)}
        ]),
        summary="Inhalte der zurückgenommenen Verlegung zurückgeschoben",
        created_by=user.sub,
    )
    if ergebnis.errors:
        raise UmplanungsFehler(409, " · ".join(ergebnis.errors))

    slot = await db.get(LessonSlot, slot_id)
    await db.refresh(slot)
    slot.zurueckgenommen_von_slot_id = None
    slot.anpassung_noetig = False
    verwiesen = await db.scalar(
        sa.select(sa.func.count()).where(LessonSlot.verlegt_auf_slot_id == slot_id)
    )
    loeschen = slot.source == "import" and not ausfall_modul.hat_inhalt(slot) and not verwiesen
    if loeschen:
        await db.delete(slot)
        if ergebnis.snapshot_id:
            snap = await db.get(SlotPlanSnapshot, UUID(str(ergebnis.snapshot_id)))
            if snap is not None:
                weg = {str(slot_id), str(ursprung_id)}
                snap.payload = {
                    **snap.payload,
                    "slots": [d for d in snap.payload.get("slots", []) if d["slot_id"] not in weg],
                }
    await db.commit()
    return loeschen


async def ruecknahme_geprueft(db: AsyncSession, user: JwtPayload, slot_id: UUID) -> None:
    """„Geprüft, bleibt hier“: Der Stoff bleibt am Zieltermin, der Hinweis verschwindet.

    Nur für eine echte Stunde des Wochenmusters sinnvoll; die Oberfläche bietet es nur dort an.
    """
    slot = await _zurueckgenommener_termin(db, user, slot_id)
    await _snapshots(db, user, [slot.group_id])
    slot = await db.get(LessonSlot, slot_id)
    slot.zurueckgenommen_von_slot_id = None
    slot.anpassung_noetig = False
    await db.commit()
