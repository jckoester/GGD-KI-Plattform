"""Wiederverwendbare Planungs-Logik, geteilt von Router und Assistent-Tools."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

import sqlalchemy as sa
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.jwt import JwtPayload
from app.context.embedding import eingabe_ohne_aliase, enqueue_embedding_job, vektor_veraltet
from app.db.models import ContextEdge, ContextNode, Group, LessonSlot
from app.planning.einordnung import ordne_entwurf_ein
from app.planning.material_edges import synchronisiere_materialkanten
from app.planning.snapshots import create_snapshot


async def _get_or_create_jahresplan(
    db: AsyncSession,
    group_id: int,
    group_subject_id: int | None,
    user: JwtPayload,
) -> ContextNode:
    from app.planning.calendar import load_school_year

    cfg = load_school_year()
    schuljahr = cfg.schuljahr

    existing = await db.execute(
        sa.select(ContextNode).where(
            ContextNode.content_type == "jahresplan",
            ContextNode.write_scope.in_(("group", "group_teachers")),
            ContextNode.write_scope_group_id == group_id,
            ContextNode.metadata_["schuljahr"].astext == schuljahr,
            ContextNode.status == "active",
        )
    )
    node = existing.scalar_one_or_none()
    if node:
        return node

    node = ContextNode(
        category="knowledge",
        content_type="jahresplan",
        title=f"Jahresplan {schuljahr}",
        read_scope="group_teachers",
        write_scope="group_teachers",
        read_scope_group_id=group_id,
        write_scope_group_id=group_id,
        owner_pseudonym=user.sub,
        subject_id=group_subject_id,
        metadata_={"schuljahr": schuljahr},
        status="active",
    )
    db.add(node)
    await db.flush()
    return node


async def pruefe_kapitel(db: AsyncSession, kapitel_node_id: UUID) -> None:
    """422, wenn die Kennung kein veröffentlichtes Kapitel ist (0.45).

    Die Planung liest das Kapitel einer Einheit später ohne Statusprüfung (Soll-Stunden,
    Bilanz) — ein Entwurfskapitel hinge sonst sichtbar in der Jahresplanung, bevor das
    Curriculum veröffentlicht ist. Archivierte Kapitel sind ebenfalls ausgeschlossen: Neu
    verknüpft wird nur mit dem gültigen Curriculum.
    """
    kap = await db.get(ContextNode, kapitel_node_id)
    if kap is None or kap.content_type != "kapitel" or kap.status != "active":
        raise HTTPException(
            status_code=422, detail="Das Kapitel gehört zu keinem veröffentlichten Curriculum.")


async def _kapitel_id(db: AsyncSession, ue_id: UUID) -> UUID | None:
    """Das Kapitel, mit dem die Einheit jetzt verknüpft ist."""
    return (await db.execute(
        sa.select(ContextEdge.to_node_id)
        .join(ContextNode, ContextNode.id == ContextEdge.to_node_id)
        .where(
            ContextEdge.from_node_id == ue_id,
            ContextEdge.relation == "references",
            ContextNode.content_type == "kapitel",
        )
    )).scalars().first()


async def create_unit_node(
    db: AsyncSession,
    group_id: int,
    group_subject_id: int | None,
    user: JwtPayload,
    titel: str,
    farbe: int | None = None,
    kapitel_node_id: UUID | None = None,
    *,
    commit: bool = True,
) -> ContextNode:
    """Legt eine Unterrichtseinheit an und gibt den ContextNode zurück (committed).

    ``commit=False``: nur flushen — für Aufrufer, die mehr in derselben Transaktion
    anlegen (Kopieren, 0.42). Embedding-Job und Commit sind dann ihre Sache.
    """
    from app.planning.calendar import load_school_year

    if kapitel_node_id:  # vor jedem Anlegen — eine Ablehnung hinterlässt nichts in der Sitzung
        await pruefe_kapitel(db, kapitel_node_id)
    cfg = load_school_year()
    jahresplan = await _get_or_create_jahresplan(db, group_id, group_subject_id, user)

    meta: dict = {"schuljahr": cfg.schuljahr}
    if farbe is not None:
        meta["farbe"] = farbe

    ue_node = ContextNode(
        category="artifact",
        content_type="unterrichtseinheit",
        title=titel,
        read_scope="group_teachers",
        write_scope="group_teachers",
        read_scope_group_id=group_id,
        write_scope_group_id=group_id,
        owner_pseudonym=user.sub,
        subject_id=group_subject_id,
        metadata_=meta,
        status="active",
    )
    db.add(ue_node)
    await db.flush()

    db.add(
        ContextEdge(
            from_node_id=ue_node.id,
            to_node_id=jahresplan.id,
            relation="part_of",
            metadata_={},
        )
    )

    if kapitel_node_id:
        db.add(
            ContextEdge(
                from_node_id=ue_node.id,
                to_node_id=kapitel_node_id,
                relation="references",
                metadata_={},
            )
        )

    if not commit:
        await db.flush()
        return ue_node
    await db.commit()
    await db.refresh(ue_node)
    return ue_node


async def update_unit_node(
    db: AsyncSession,
    node_id: UUID,
    group_id: int,
    titel: str | None = None,
    farbe: int | None = None,
    kapitel_node_id: UUID | None = None,
    update_kapitel: bool = False,
) -> ContextNode:
    """Aktualisiert Titel/Farbe/Curriculum-Kapitel einer UE (committed).

    `update_kapitel=True` bedeutet: die Kapitel-Verknüpfung wird gesetzt — bei
    `kapitel_node_id=None` also entfernt. Ohne das Flag bleibt sie unangetastet.
    """
    node = await db.get(ContextNode, node_id)
    if (
        node is None
        or node.content_type != "unterrichtseinheit"
        or node.write_scope_group_id != group_id
    ):
        raise HTTPException(status_code=404, detail="Unterrichtseinheit nicht gefunden")

    vektor_vorher = eingabe_ohne_aliase(node)
    if titel is not None:
        titel = titel.strip()
        if not titel:
            raise HTTPException(status_code=422, detail="Titel darf nicht leer sein")
        node.title = titel

    if farbe is not None:
        # Neues dict, damit SQLAlchemy die JSON-Änderung erkennt.
        node.metadata_ = {**(node.metadata_ or {}), "farbe": farbe}

    if update_kapitel:
        # Nur ein **neues** Kapitel wird geprüft: Eine Einheit, deren Kapitel archiviert ist
        # (Curriculum ersetzt, 0.45), behält es, wenn die Lehrkraft nur Titel oder Farbe ändert.
        if kapitel_node_id and kapitel_node_id != await _kapitel_id(db, node.id):
            await pruefe_kapitel(db, kapitel_node_id)
        # Bestehende Kapitel-Verknüpfung(en) entfernen …
        edges = await db.execute(
            sa.select(ContextEdge).where(
                ContextEdge.from_node_id == node.id,
                ContextEdge.relation == "references",
            )
        )
        for edge in edges.scalars().all():
            kap = await db.get(ContextNode, edge.to_node_id)
            if kap and kap.content_type == "kapitel":
                await db.delete(edge)
        await db.flush()
        # … und die neue anlegen.
        if kapitel_node_id:
            db.add(
                ContextEdge(
                    from_node_id=node.id,
                    to_node_id=kapitel_node_id,
                    relation="references",
                    metadata_={},
                )
            )

    # Der Titel steht im Vektor der Einheit, Farbe und Kapitel nicht (`embedding_input`).
    veraltet = vektor_veraltet(node, vektor_vorher)
    await db.commit()
    if veraltet:
        await enqueue_embedding_job(node.id, db)
    await db.refresh(node)
    return node


async def delete_unit_node(
    db: AsyncSession,
    node_id: UUID,
    group_id: int,
) -> None:
    """Löscht eine UE (committed).

    Kanten (part_of/references) werden per FK-CASCADE mitgelöscht; zugewiesene
    Slots verlieren ihre UE-Zuordnung über `lesson_slots.ue_node_id` ON DELETE
    SET NULL. Verknüpfte Stundenentwürfe bleiben erhalten — nur ihre Slot-Zuordnung
    wird damit ungebunden.
    """
    node = await db.get(ContextNode, node_id)
    if (
        node is None
        or node.content_type != "unterrichtseinheit"
        or node.write_scope_group_id != group_id
    ):
        raise HTTPException(status_code=404, detail="Unterrichtseinheit nicht gefunden")

    await db.delete(node)
    await db.commit()


async def assign_slots_to_unit(
    db: AsyncSession,
    group_id: int,
    user: JwtPayload,
    unit_node_id: UUID,
    slot_ids: list[UUID],
) -> list[LessonSlot]:
    """Setzt ue_node_id auf allen angegebenen Slots (eine Transaktion, ein Snapshot)."""
    # Snapshot vor Änderung
    await create_snapshot(db, group_id, reason="assistant", created_by=user.sub)

    now = datetime.now(timezone.utc)
    updated = []
    for slot_id in slot_ids:
        slot = await db.get(LessonSlot, slot_id)
        if slot is None or slot.group_id != group_id:
            continue
        slot.ue_node_id = unit_node_id
        slot.updated_at = now
        await ordne_entwurf_ein(db, slot)
        updated.append(slot)

    await db.commit()
    for s in updated:
        await db.refresh(s)
    return updated


async def set_slot_topics(
    db: AsyncSession,
    group_id: int,
    user: JwtPayload,
    items: list[dict],
) -> list[LessonSlot]:
    """Setzt thema auf mehreren Slots (Bulk; ein Snapshot)."""
    await create_snapshot(db, group_id, reason="assistant", created_by=user.sub)

    now = datetime.now(timezone.utc)
    updated = []
    for item in items:
        slot_id = item.get("slot_id")
        thema = item.get("thema")
        if not slot_id:
            continue
        slot = await db.get(LessonSlot, slot_id)
        if slot is None or slot.group_id != group_id:
            continue
        slot.thema = thema
        slot.updated_at = now
        updated.append(slot)

    await db.commit()
    for s in updated:
        await db.refresh(s)
    return updated


async def set_slot_category(
    db: AsyncSession,
    group_id: int,
    user: JwtPayload,
    slot_id: UUID,
    kategorie: str,
) -> LessonSlot:
    """Setzt die Kategorie eines einzelnen Slots (ein Snapshot)."""
    valid = {"unterricht", "pruefung", "ausfall", "puffer", "vertretung"}
    if kategorie not in valid:
        raise ValueError(f"Ungültige Kategorie: {kategorie}")

    slot = await db.get(LessonSlot, slot_id)
    if slot is None or slot.group_id != group_id:
        raise ValueError(f"Slot {slot_id} nicht in Gruppe {group_id}")

    await create_snapshot(db, group_id, reason="assistant", created_by=user.sub)

    slot.kategorie = kategorie
    slot.updated_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(slot)
    return slot

async def stunde_einplanen(
    db: AsyncSession,
    group_id: int,
    user: JwtPayload,
    stunde_id: UUID,
    slot_id: UUID,
    heute=None,
) -> LessonSlot:
    """Hängt einen Entwurf ohne Termin an einen Termin — dieselben Regeln wie „Einplanen“ im
    Planer (`frontend/src/lib/einplanen.js`, PATCH /planning/slots): Unterrichtstermin ab heute
    ohne Entwurf, keiner einer anderen Einheit; ohne Einheit am Termin bekommt er die der Stunde,
    ohne Thema den Stundentitel. Ein Snapshot davor. Für die Chat-Funktion und MCP (0.75, BC)."""
    from datetime import date

    stunde = await db.get(ContextNode, stunde_id)
    if (stunde is None or stunde.content_type != "unterrichtsstunde"
            or stunde.write_scope_group_id != group_id):
        raise ValueError("Stunde nicht gefunden — nur Entwürfe dieser Gruppe.")
    slot = await db.get(LessonSlot, slot_id)
    if slot is None or slot.group_id != group_id:
        raise ValueError("Termin nicht gefunden — nur Termine dieser Gruppe.")
    if slot.stunde_node_id is not None:
        if slot.stunde_node_id == stunde.id:
            raise ValueError("Die Stunde hängt schon an diesem Termin.")
        raise ValueError("Der Termin hat schon einen Stundenentwurf. Einen anderen Termin wählen oder "
                         "die Stunde mit plan_umbauen verlegen.")
    if slot.kategorie != "unterricht":
        raise ValueError(f"Der Termin ist kein Unterricht (Kategorie {slot.kategorie}).")
    if slot.date < (heute or date.today()):
        raise ValueError("Der Termin liegt in der Vergangenheit; eingeplant wird ab heute.")
    belegt = (await db.execute(sa.select(LessonSlot).where(
        LessonSlot.stunde_node_id == stunde.id))).scalars().first()
    if belegt is not None:
        raise ValueError(f"Die Stunde hängt schon am {belegt.date:%d.%m.%Y}; verlegen geht mit plan_umbauen.")
    einheit = (await db.execute(
        sa.select(ContextEdge.to_node_id)
        .join(ContextNode, ContextNode.id == ContextEdge.to_node_id)
        .where(ContextEdge.from_node_id == stunde.id, ContextEdge.relation == "part_of",
               ContextNode.content_type == "unterrichtseinheit"))).scalars().first()
    if slot.ue_node_id is not None and einheit is not None and slot.ue_node_id != einheit:
        raise ValueError("Der Termin gehört zu einer anderen Unterrichtseinheit.")

    await create_snapshot(db, group_id, reason="assistant", created_by=user.sub)
    slot.stunde_node_id = stunde.id
    if slot.ue_node_id is None and einheit is not None:
        slot.ue_node_id = einheit
    if not (slot.thema or "").strip():
        slot.thema = stunde.title
    await ordne_entwurf_ein(db, slot)
    slot.updated_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(slot)
    return slot


async def entwurf_am_termin(
    db: AsyncSession, slot: LessonSlot, user: JwtPayload
) -> tuple[ContextNode, bool]:
    """Der Entwurf eines Termins — angelegt, wenn es noch keinen gibt. → (Stunde, neu?)

    Für `POST /planning/slots/{id}/lesson` und das Werkzeug `waehle_stunde` (0.15): Beide
    legen **denselben** Entwurf an. Die Berechtigung prüft der Aufrufer (Lehrkraft der
    Gruppe des Slots); hier wird nur angelegt.
    """
    # ⚠️ **Idempotent.** Der Aufruf hängt an einem Klick auf den Stundentitel; ein
    # Doppelklick oder ein zweiter Tab darf keinen zweiten Entwurf erzeugen. Der Slot
    # führt nur *einen* — der Überzählige wäre unauffindbar und bliebe für immer liegen.
    if slot.stunde_node_id:
        vorhanden = await db.get(ContextNode, slot.stunde_node_id)
        if vorhanden is not None and vorhanden.status == "active":
            return vorhanden, False

    ue_node = None
    if slot.ue_node_id:
        kandidat = await db.get(ContextNode, slot.ue_node_id)
        if kandidat is not None and kandidat.status == "active":
            ue_node = kandidat

    if ue_node is not None:
        subject_id = ue_node.subject_id
    else:
        group = await db.get(Group, slot.group_id)
        subject_id = group.subject_id if group else None

    stunde = ContextNode(
        category="artifact",
        content_type="unterrichtsstunde",
        title=(slot.thema or "").strip() or "Neue Stunde",
        read_scope="group_teachers",
        write_scope="group_teachers",
        read_scope_group_id=slot.group_id,
        write_scope_group_id=slot.group_id,
        owner_pseudonym=user.sub,
        subject_id=subject_id,
        metadata_={"phasen": []},
        status="active",
    )
    db.add(stunde)
    await db.flush()

    # Einordnung nur, wenn es eine Einheit gibt — sonst hängt die Stunde am Slot allein.
    if ue_node is not None:
        db.add(ContextEdge(
            from_node_id=stunde.id,
            to_node_id=ue_node.id,
            relation="part_of",
            metadata_={},
        ))
        vorgaenger = await db.execute(
            sa.select(ContextNode)
            .join(ContextEdge, ContextEdge.from_node_id == ContextNode.id)
            .where(
                ContextEdge.to_node_id == ue_node.id,
                ContextEdge.relation == "part_of",
                ContextNode.content_type == "unterrichtsstunde",
                ContextNode.status == "active",
                ContextNode.id != stunde.id,
            )
            .order_by(ContextNode.created_at.desc())
            .limit(1)
        )
        letzte = vorgaenger.scalar_one_or_none()
        if letzte is not None:
            db.add(ContextEdge(
                from_node_id=stunde.id,
                to_node_id=letzte.id,
                relation="follows",
                metadata_={},
            ))

    await create_snapshot(db, slot.group_id, reason="edit", created_by=user.sub)
    slot.stunde_node_id = stunde.id
    slot.updated_at = datetime.now(timezone.utc)
    # Heute ohne Wirkung — der Entwurf beginnt ohne Phasen. Der Aufruf steht trotzdem hier:
    # Wer ihn einmal vorbelegt, hätte sonst Material ohne Kanten
    # (`test_material_edges_abdeckung`).
    await synchronisiere_materialkanten(db, stunde.id, stunde.metadata_)

    await db.commit()
    await db.refresh(stunde)
    return stunde, True
