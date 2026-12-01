"""Termine beim Beenden einer Gruppe entfernen und bei der Rücknahme zurückholen (BT, F6/F8).

**Beenden** (`endet_am` gesetzt): Snapshot mit Grund `gruppe_beendet`, dann alle Termine **nach**
dem Ende löschen. Einheiten und Stundenentwürfe sind eigene Knoten und bleiben — im Archiv
erreichbar. Der Parkplatz bleibt unberührt: In einer Gruppe, die endet, wird nichts wieder
eingeplant (Plan F6).

**Zurücknehmen** (`endet_am` geleert oder verschoben): die Termine aus dem jüngsten
`gruppe_beendet`-Snapshot wieder anlegen, die es nicht mehr gibt und die nach dem bisherigen Ende
lagen. Das allgemeine „Rückgängig“ (`restore_snapshot`) kann das nicht: Es überspringt Termine,
die es nicht mehr gibt, und ältere Snapshots tragen weder Stunde noch Länge (Befund Schritt 0).

⚠️ **Keine Dublette:** Liegt inzwischen ein Termin auf derselben Stunde, bleibt der stehen und der
alte kommt nicht zurück. Ein gelöschter Knoten (Einheit, Entwurf) kommt nicht zurück; der Termin
dann ohne ihn — dieselbe Regel wie in `restore_snapshot`.
"""
from __future__ import annotations

from datetime import date
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import ContextNode, LessonSlot, SlotPlanSnapshot
from app.planning.snapshots import create_snapshot


async def termine_entfernen(db: AsyncSession, group_id: int, ende: date, *, created_by: str | None) -> int:
    """Alle Termine nach `ende` löschen — vorher gesichert. Gibt die Zahl zurück."""
    anzahl = await db.scalar(
        sa.select(sa.func.count()).where(LessonSlot.group_id == group_id, LessonSlot.date > ende)
    )
    if not anzahl:
        return 0
    # Der Snapshot committet selbst; die Löschung folgt erst danach — bricht sie ab, ist nur
    # gesichert, nichts verloren.
    await create_snapshot(db, group_id, reason="gruppe_beendet", created_by=created_by,
                          label=f"Gruppe beendet zum {ende.strftime('%d.%m.%Y')}")
    await db.execute(sa.delete(LessonSlot).where(LessonSlot.group_id == group_id, LessonSlot.date > ende))
    return anzahl


async def termine_zurueckholen(db: AsyncSession, group_id: int, bisheriges_ende: date) -> int:
    """Die beim Beenden gelöschten Termine wieder anlegen. Gibt die Zahl zurück."""
    snapshot = (await db.execute(
        sa.select(SlotPlanSnapshot)
        .where(SlotPlanSnapshot.group_id == group_id, SlotPlanSnapshot.reason == "gruppe_beendet")
        .order_by(SlotPlanSnapshot.created_at.desc())
        .limit(1)
    )).scalar_one_or_none()
    if snapshot is None:
        return 0

    kandidaten = [
        d for d in snapshot.payload.get("slots", [])
        # Nur vollständige Einträge (seit 0118) und nur, was das Beenden entfernt hat.
        if d.get("halbjahr") is not None and date.fromisoformat(d["date"]) > bisheriges_ende
    ]
    if not kandidaten:
        return 0

    vorhanden = await db.execute(
        sa.select(LessonSlot.id, LessonSlot.date, LessonSlot.start_period, LessonSlot.periods)
        .where(LessonSlot.group_id == group_id, LessonSlot.date > bisheriges_ende)
    )
    ids: set[str] = set()
    belegt: set[tuple[date, int]] = set()
    for sid, tag, sp, pp in vorhanden.all():
        ids.add(str(sid))
        if sp is not None:
            belegt.update((tag, sp + k) for k in range(max(1, pp or 1)))

    knoten = {
        UUID(str(d[f])) for d in kandidaten for f in ("ue_node_id", "stunde_node_id") if d.get(f)
    }
    noch_da = {
        str(i) for (i,) in (await db.execute(
            sa.select(ContextNode.id).where(ContextNode.id.in_(knoten or {None}))
        )).all()
    }

    def knoten_oder_none(wert):
        return UUID(wert) if wert and wert in noch_da else None

    angelegt = 0
    for d in kandidaten:
        tag = date.fromisoformat(d["date"])
        sp = d.get("start_period")
        stunden = {(tag, sp + k) for k in range(max(1, d.get("periods") or 1))} if sp is not None else set()
        if d["slot_id"] in ids or stunden & belegt:
            continue
        db.add(LessonSlot(
            id=UUID(d["slot_id"]),
            group_id=group_id,
            date=tag,
            start_period=sp,
            periods=d.get("periods") or 1,
            halbjahr=d["halbjahr"],
            kategorie=d["kategorie"],
            ausfall_herkunft=d.get("ausfall_herkunft"),
            ausfall_vorher=d.get("ausfall_vorher"),
            ue_node_id=knoten_oder_none(d.get("ue_node_id")),
            stunde_node_id=knoten_oder_none(d.get("stunde_node_id")),
            thema=d.get("thema"),
            pinned=bool(d.get("pinned")),
            anpassung_noetig=bool(d.get("anpassung_noetig")),
            source=d.get("source") or "pattern",
            vorlaeufig=bool(d.get("vorlaeufig")),
            geteilt=bool(d.get("geteilt")),
            note=d.get("note"),
            external_uid=d.get("external_uid"),
        ))
        belegt |= stunden
        angelegt += 1
    return angelegt
