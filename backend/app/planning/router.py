"""CRUD-API für die Unterrichtsplanung.

Alle Endpoints erfordern Lehrkraft-Mitgliedschaft in der betroffenen teaching_group
(require_group_teacher). Kein Admin-Sonderfall — ohne Mitgliedschaft kein Zugriff.

Auto-Snapshot-Regel:
- PATCH Slot mit Zuordnungsfeldern (ue_node_id, stunde_node_id, thema, kategorie)
- POST swap, POST generate(regenerate), POST restore
lösen jeweils einen Snapshot aus.
"""

from __future__ import annotations

import logging
from datetime import date, datetime, timezone
from typing import Any, Optional
from uuid import UUID

import sqlalchemy as sa
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import get_current_user, require_any_role
from app.auth.jwt import JwtPayload
from app.config import settings
from app.context.embedding import (
    eingabe_ohne_aliase,
    enqueue_embedding_job,
    vektor_veraltet,
)
from app.context.stunden import als_stundenzahl
from app.context.taxonomy import validate_content_type, validate_unterrichtsstunde_metadata
from app.planning import archiv, kopieren, teilen, zuordnung
from app.db.models import (
    ContextEdge,
    ContextNode,
    Group,
    GroupMembership,
    GroupSourceClass,
    GroupWeekPattern,
    LessonSlot,
    ParkedLessonContent,
    SlotPlanSnapshot,
    Subject,
)
from app.db.session import get_db
from app.groups.aktualitaet import gruppen_mit_beleg, ist_aktuell
from app.groups.jahrgang import jahrgang_aus
from app.planning.calendar import ab_schultage, kommendes_fehlt, load_school_year, schuljahr_eines_tages
from app.planning.curriculum_resolver import resolve_group_curricula
from app.planning.material_edges import synchronisiere_materialkanten
from app.planning.schuljahr_fenster import im_schuljahr
from app.planning.jetzt import NICHT_GEHALTEN
from app.planning import ausfall as ausfall_modul
from app.planning import umplanung
from app.planning import jetzt as jetzt_modul
from app.planning import mein_tag as mein_tag_modul
from app.planning import vorbedingung
from app.planning.permissions import require_group_teacher, zugang_zur_stunde
from app.planning.operations import apply_operations, parse_operations
from app.planning.phasen import sichere_phasen_kennungen, uebernimm_zusatzfelder
from app.planning.begriffe import begriffe_vorschlagen, nur_aliase_des_knotens, vorschlag_zur_anzeige
from app.planning.termin_nav import termin_nachbarn
from app.planning.schemas import (
    AbWochenRead,
    BalanceRead,
    JetztEinheit,
    JetztRead,
    JetztStunde,
    CurriculumKapitelOption,
    CurriculumOption,
    FerienItem,
    SondertagItem,
    GroupCurriculaRead,
    LessonCreate,
    LessonNav,
    TerminNachbar,
    TerminNav,
    LessonRead,
    LessonSlotContext,
    LessonUeContext,
    LessonUpdate,
    OverviewRead,
    ReviewCreate,
    ReviewResultRead,
    ReviewStatusItem,
    SlotGenStatsRead,
    SlotGenerateRequest,
    SlotRead,
    SlotSwapRequest,
    SlotUpdate,
    SnapshotCreate,
    SnapshotRead,
    StundeKopieren,
    EinheitKopieren,
    EinheitKopiertRead,
    StundeKopiertRead,
    UnitBalanceItem,
    UnitCreate,
    UnitUpdate,
    UnitRead,
    WeekPatternRead,
    WeekPatternSet,
)
from app.planning.service import create_unit_node, delete_unit_node, entwurf_am_termin, update_unit_node
from app.planning.reflow_service import OverhangFinding, detect_overhang
from app.planning.einordnung import ordne_entwurf_ein
from app.planning.snapshots import create_snapshot, restore_snapshot
from app.planning.slot_generator import generate_slots
from app.auth.vorschau import mitglied

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/planning", tags=["planning"])

_TEACHER_OR_ADMIN = require_any_role(["teacher", "admin"])

_SNAPSHOT_ASSIGNMENT_FIELDS = frozenset(
    {"ue_node_id", "stunde_node_id", "thema", "kategorie"}
)



async def _kapitel_std(db: AsyncSession, kapitel_node_id: UUID) -> int | None:
    """Gibt metadata.std eines Kapitel-Knotens zurück (None wenn nicht vorhanden)."""
    node = await db.get(ContextNode, kapitel_node_id)
    if node is None:
        return None
    return als_stundenzahl((node.metadata_ or {}).get("std"))


async def _kapitel_ref(db: AsyncSession, ue_id: UUID) -> tuple[UUID | None, int | None]:
    """Verknüpftes Curriculum-Kapitel einer UE: (kapitel_node_id, std) oder (None, None).

    Archivierte Kapitel zählen mit (ersetztes Curriculum, 0.45) — die Verknüpfung bleibt
    gültig, `_kapitel_felder` meldet sie für das Banner."""
    edges = await db.execute(
        sa.select(ContextEdge).where(
            ContextEdge.from_node_id == ue_id,
            ContextEdge.relation == "references",
        )
    )
    for edge in edges.scalars().all():
        kap = await db.get(ContextNode, edge.to_node_id)
        if kap and kap.content_type == "kapitel":
            return kap.id, als_stundenzahl((kap.metadata_ or {}).get("std"))
    return None, None


async def _kapitel_felder(db: AsyncSession, ue_id: UUID) -> dict:
    """Kapitelfelder für `UnitRead` — mit `kapitel_archiviert` für das Banner (0.45, E15)."""
    kapitel_node_id, kapitel_std = await _kapitel_ref(db, ue_id)
    archiviert = False
    if kapitel_node_id is not None:
        archiviert = (await db.get(ContextNode, kapitel_node_id)).status == "archived"
    return {"kapitel_node_id": kapitel_node_id, "kapitel_std": kapitel_std,
            "kapitel_archiviert": archiviert}


async def _build_balance(
    db: AsyncSession,
    group_id: int,
    units: list[ContextNode],
    slots: list[LessonSlot],
) -> BalanceRead:
    # Ausgefallene Stunden zählen nicht zum Unterrichtsbudget: sie fanden nicht
    # statt. Die UE-Zuordnung bleibt am Slot erhalten (Nachvollziehbarkeit, einfaches
    # Zurücksetzen), wird hier aber komplett aus der Bilanz herausgerechnet. Dasselbe gilt
    # für den Ursprung einer Verlegung; gezählt wird am Zieltermin.
    aktive_slots = [s for s in slots if s.kategorie not in NICHT_GEHALTEN]
    total_slots = len(aktive_slots)
    assigned_slot_ids: set[UUID] = set()
    items: list[UnitBalanceItem] = []

    for ue_node in units:
        ue_slots = [s for s in aktive_slots if s.ue_node_id == ue_node.id]
        # Curriculum-Stunden sind Einzelstunden; ein Doppelstunden-Slot (periods=2)
        # zählt entsprechend als 2 Stunden. Daher Summe der periods, nicht Slot-Anzahl.
        zugewiesen = sum(s.periods for s in ue_slots)
        for s in ue_slots:
            assigned_slot_ids.add(s.id)

        soll_std: int | None = None
        kapitel_edge = await db.execute(
            sa.select(ContextEdge).where(
                ContextEdge.from_node_id == ue_node.id,
                ContextEdge.relation == "references",
            )
        )
        for edge in kapitel_edge.scalars().all():
            kapitel = await db.get(ContextNode, edge.to_node_id)
            if kapitel and kapitel.content_type == "kapitel":
                soll_std = als_stundenzahl((kapitel.metadata_ or {}).get("std"))
                break

        puffer = 0
        if soll_std is not None:
            puffer = max(0, zugewiesen - soll_std)

        items.append(
            UnitBalanceItem(
                ue_node_id=ue_node.id,
                titel=ue_node.title,
                soll_std=soll_std,
                zugewiesen=zugewiesen,
                puffer=puffer,
            )
        )

    # Eine Klassenarbeit ist verplant, auch ohne Einheit — sie zählt nicht als „nicht zugewiesen“.
    # Ein Puffer dagegen schon: Dort ist der Termin absichtlich freigehalten (Jan, 08.12.2026).
    offen = [s for s in aktive_slots if s.id not in assigned_slot_ids and s.kategorie != "pruefung"]
    return BalanceRead(
        items=items, total_slots=total_slots, unzugewiesen=len(offen),
        stunden_gesamt=sum(s.periods for s in aktive_slots),
        stunden_unzugewiesen=sum(s.periods for s in offen),
    )


async def _load_units(db: AsyncSession, group_id: int) -> list[ContextNode]:
    result = await db.execute(
        sa.select(ContextNode).where(
            ContextNode.content_type == "unterrichtseinheit",
            ContextNode.write_scope.in_(("group", "group_teachers")),
            ContextNode.write_scope_group_id == group_id,
            ContextNode.status == "active",
        ).order_by(ContextNode.created_at)
    )
    return result.scalars().all()


# ── GET /planning/groups/{group_id}/overview ──────────────────────────────────


async def _stunden_mit_phasen(db: AsyncSession, slots) -> set[UUID]:
    """Welche der verknüpften Stundenentwürfe schon Phasen haben.

    **Eine Abfrage für alle Slots**, nicht eine je Slot: Ein Schuljahr einer Gruppe
    bringt rund 40 bis 120 Slots mit, und die Jahresübersicht lädt sie in einem Zug.

    Gefiltert wird in der Datenbank (`jsonb_array_length > 0`) statt im Python — so
    wandern nur die Treffer über die Leitung, und die Regel „leer heißt Idee" steht
    an einer Stelle.
    """
    ids = {s.stunde_node_id for s in slots if s.stunde_node_id}
    if not ids:
        return set()

    phasen = sa.func.coalesce(
        ContextNode.metadata_["phasen"], sa.text("'[]'::jsonb")
    )
    treffer = await db.execute(
        sa.select(ContextNode.id).where(
            ContextNode.id.in_(ids),
            sa.func.jsonb_array_length(phasen) > 0,
        )
    )
    return set(treffer.scalars())


@router.get("/groups/{group_id}/overview", response_model=OverviewRead)
async def get_overview(
    group_id: int,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    await require_group_teacher(group_id, user, db)

    cfg = load_school_year()

    # Nur das laufende Schuljahr (Q): Ein Kursstufenkurs trägt im zweiten Jahr auch die Termine
    # des ersten. Die liest die Archivansicht.
    slots_result = await db.execute(
        sa.select(LessonSlot)
        .where(LessonSlot.group_id == group_id, im_schuljahr(cfg))
        .order_by(LessonSlot.date, LessonSlot.start_period)
    )
    slots = slots_result.scalars().all()

    patterns_result = await db.execute(
        sa.select(GroupWeekPattern)
        .where(GroupWeekPattern.group_id == group_id)
        .order_by(GroupWeekPattern.halbjahr, GroupWeekPattern.weekday, GroupWeekPattern.start_period)
    )
    patterns = patterns_result.scalars().all()

    ausgearbeitet = await _stunden_mit_phasen(db, slots)

    units = await _load_units(db, group_id)
    balance = await _build_balance(db, group_id, units, slots)

    # Ein Vorjahr mit Terminen (Q, Schritt 2): Ein Kursstufenkurs läuft über zwei Schuljahre. Der
    # Planer verweist dann auf die Archivansicht dieses Jahres.
    letzter_frueherer = await db.scalar(
        sa.select(sa.func.max(LessonSlot.date)).where(
            LessonSlot.group_id == group_id, LessonSlot.date < cfg.beginn
        )
    )
    vorjahr = schuljahr_eines_tages(letzter_frueherer) if letzter_frueherer else None

    unit_reads = []
    for ue in units:
        unit_reads.append(
            UnitRead(
                id=ue.id,
                title=ue.title,
                metadata_=ue.metadata_ or {},
                **await _kapitel_felder(db, ue.id),
                updated_at=ue.updated_at,
            )
        )

    return OverviewRead(
        slots=[
            SlotRead.model_validate(s).model_copy(
                update={"hat_phasen": s.stunde_node_id in ausgearbeitet}
            )
            for s in slots
        ],
        patterns=[WeekPatternRead.model_validate(p) for p in patterns],
        units=unit_reads,
        balance=balance,
        schuljahr=cfg.schuljahr,
        vorjahr=vorjahr,
        kalender_fehlt=kommendes_fehlt(cfg),
        beginn=cfg.beginn,
        ende=cfg.ende,
        halbjahreswechsel=cfg.halbjahreswechsel,
        ferien=[FerienItem(name=f.name, von=f.von, bis=f.bis) for f in cfg.ferien],
        feiertage=[SondertagItem(name=t.name, datum=t.datum) for t in cfg.feiertage],
        unterrichtsfreie_tage=[
            SondertagItem(name=t.name, datum=t.datum) for t in cfg.unterrichtsfreie_tage
        ],
    )


# ── GET /planning/groups/{group_id}/jetzt ─────────────────────────────────────


@router.get("/groups/{group_id}/jetzt", response_model=JetztRead)
async def get_jetzt(
    group_id: int,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    """Wo die Gruppe gerade steht — für den ersten Block der Gruppenübersicht.

    Bewusst **nicht** `…/overview`: Der liefert dieselben Slots, dazu aber
    Wochenmuster, alle Einheiten, die Stundenbilanz und den kompletten
    Schuljahreskalender mit Ferien und Feiertagen — für fünf Zeilen.

    Die Slots des ganzen Schuljahres zu laden ist trotzdem richtig: Es sind je
    Gruppe rund hundert Zeilen, und die Stundenzahl einer Einheit („6 von 12")
    braucht sie ohnehin alle. Die Auswahl selbst steht in `app.planning.jetzt` —
    ohne Datenbank, damit ihre Grenzfälle prüfbar bleiben.
    """
    await require_group_teacher(group_id, user, db)

    result = await db.execute(
        sa.select(LessonSlot)
        .where(LessonSlot.group_id == group_id, im_schuljahr())
        .order_by(LessonSlot.date, LessonSlot.start_period)
    )
    slots = list(result.scalars().all())

    auswahl = jetzt_modul.waehle(slots, date.today())

    # Titel der beiden Einheiten in einer Abfrage, nicht in zweien.
    ue_ids = [
        e.node_id
        for e in (auswahl.laufende_einheit, auswahl.naechste_einheit)
        if e is not None
    ]
    titel: dict[UUID, str] = {}
    if ue_ids:
        res = await db.execute(
            sa.select(ContextNode.id, ContextNode.title).where(ContextNode.id.in_(ue_ids))
        )
        titel = {row[0]: row[1] for row in res.all()}

    def _einheit(e) -> JetztEinheit | None:
        if e is None:
            return None
        return JetztEinheit(
            node_id=e.node_id,
            # Eine Einheit ohne Knoten sollte es nicht geben (Fremdschlüssel mit
            # SET NULL); falls doch, ist ein Platzhalter besser als ein 500er.
            titel=titel.get(e.node_id, "Unbenannte Einheit"),
            stunden_gesamt=e.stunden_gesamt,
            stunden_gehalten=e.stunden_gehalten,
        )

    return JetztRead(
        hat_plan=bool(slots),
        laufende_einheit=_einheit(auswahl.laufende_einheit),
        naechste_einheit=_einheit(auswahl.naechste_einheit),
        zuletzt=JetztStunde(**vars(auswahl.zuletzt)) if auswahl.zuletzt else None,
        kommende=[JetztStunde(**vars(s)) for s in auswahl.kommende],
    )


# ── PUT /planning/groups/{group_id}/pattern ───────────────────────────────────


@router.put("/groups/{group_id}/pattern", response_model=list[WeekPatternRead])
async def set_week_pattern(
    group_id: int,
    payload: WeekPatternSet,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    await require_group_teacher(group_id, user, db)

    await db.execute(
        sa.delete(GroupWeekPattern).where(
            GroupWeekPattern.group_id == group_id,
            GroupWeekPattern.halbjahr == payload.halbjahr,
        )
    )
    new_patterns = []
    for item in payload.patterns:
        p = GroupWeekPattern(
            group_id=group_id,
            halbjahr=payload.halbjahr,
            weekday=item.weekday,
            start_period=item.start_period,
            periods=item.periods,
            rhythmus=item.rhythmus,
        )
        db.add(p)
        new_patterns.append(p)

    await db.commit()
    for p in new_patterns:
        await db.refresh(p)
    return new_patterns


# ── GET /planning/ab-wochen ───────────────────────────────────────────────────


@router.get("/ab-wochen", response_model=AbWochenRead)
async def ab_wochen(
    halbjahr: int = Query(..., ge=1, le=2),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    """Welche Schultage im Halbjahr zur A- und welche zur B-Woche gehören.

    Damit kann der Wochenmuster-Editor neben „B-Woche" die konkreten Termine zeigen — und
    erst das macht den Buchstaben entbehrlich: Heißt die Woche in eurem Stundenplan anders
    als hier, prüft die Lehrkraft die Daten und muss die Bezeichnungen nicht vergleichen.
    Ohne das korrigiert früher oder später jemand das Auswahlfeld und verschiebt die Phase
    um eine Woche.

    Weder Gruppe noch Datenbank: Das ist reiner Schulkalender.
    """
    a_woche, b_woche = ab_schultage(halbjahr)
    return AbWochenRead(halbjahr=halbjahr, a_woche=a_woche, b_woche=b_woche)


# ── POST /planning/groups/{group_id}/slots/generate ───────────────────────────


@router.post("/groups/{group_id}/slots/generate", response_model=SlotGenStatsRead)
async def generate_group_slots(
    group_id: int,
    payload: SlotGenerateRequest,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    await require_group_teacher(group_id, user, db)

    stats = await generate_slots(
        db,
        group_id,
        payload.halbjahr,
        regenerate=payload.regenerate,
        vorlaeufig=payload.vorlaeufig,
        dry_run=payload.dry_run,
        created_by=user.sub,
    )
    if not payload.dry_run and not payload.vorlaeufig:
        # BT: Das Halbjahr steht jetzt auf dem Stundenplan — der Hinweis ist erledigt.
        from app.crons.calendar_sync_service import hinweise_erledigt

        await hinweise_erledigt(db, group_id, halbjahr=payload.halbjahr)
        await db.commit()
    return SlotGenStatsRead(
        created=stats.created,
        halbjahr=stats.halbjahr,
        used_hj1_fallback=stats.used_hj1_fallback,
        fallback_vierzehntaegig=stats.fallback_vierzehntaegig,
        vorlaeufig=stats.vorlaeufig,
        verschont=stats.verschont,
        umgehaengt=stats.umgehaengt,
        geparkt=stats.geparkt,
        meldungen=stats.meldungen,
    )


# ── PATCH /planning/slots/{slot_id} ──────────────────────────────────────────


@router.patch("/slots/{slot_id}", response_model=SlotRead)
async def update_slot(
    slot_id: UUID,
    payload: SlotUpdate,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    slot = await db.get(LessonSlot, slot_id)
    if slot is None:
        raise HTTPException(status_code=404, detail="Slot nicht gefunden")

    await require_group_teacher(slot.group_id, user, db)

    vorbedingung.pruefe(slot.updated_at, payload.expected_updated_at, "Diese Stunde")

    update_data = payload.model_dump(exclude_unset=True)
    # Kein Datenfeld, sondern eine Bedingung — sie gehört nicht in die Schleife unten.
    # Ohne das Entfernen setzte `setattr` sie als **nicht abgebildetes** Attribut auf die
    # Instanz: folgenlos für die Datenbank (nachgemessen), aber ein Wert, der aussieht,
    # als gehörte er dorthin. Der nächste, der die Schleife erweitert, soll nicht darüber
    # stolpern.
    update_data.pop("expected_updated_at", None)

    # Nur Stunden und Einheiten **dieser** Gruppe (`zuordnung.py`) — vor dem Snapshot,
    # damit eine abgelehnte Änderung keinen Wiederherstellungspunkt hinterlässt.
    for feld in zuordnung.ARTEN:
        if feld in update_data:
            fehler = await zuordnung.fehler_fuer(db, slot.group_id, feld, update_data[feld])
            if fehler:
                raise HTTPException(status_code=422, detail=fehler)

    # Ein Entwurf hängt an höchstens einem Termin (0.19, Migration 0087). Bis dahin ließ sich
    # derselbe Entwurf an einen zweiten Termin hängen — und das Laden der Stunde brach dann
    # mit `MultipleResultsFound` ab. Statt ihn still vom anderen Termin zu lösen: sagen, wo.
    neuer_entwurf = update_data.get("stunde_node_id")
    if neuer_entwurf is not None and neuer_entwurf != slot.stunde_node_id:
        belegt = (await db.execute(
            sa.select(LessonSlot).where(
                LessonSlot.stunde_node_id == neuer_entwurf, LessonSlot.id != slot.id)
        )).scalars().first()
        if belegt is not None:
            stunde = f", {belegt.start_period}. Stunde" if belegt.start_period else ""
            raise HTTPException(status_code=409, detail=(
                f"Dieser Stundenentwurf hängt schon am {belegt.date:%d.%m.%Y}{stunde}. "
                "Löse ihn dort zuerst oder verschieb die Stunde."))

    changes_assignment = bool(_SNAPSHOT_ASSIGNMENT_FIELDS & update_data.keys())
    if changes_assignment:
        await create_snapshot(
            db, slot.group_id, reason="edit", created_by=user.sub
        )

    if "kategorie" in update_data:
        valid_kategorien = {"unterricht", "pruefung", "ausfall", "puffer", "vertretung"}
        if update_data["kategorie"] not in valid_kategorien:
            raise HTTPException(
                status_code=422,
                detail=f"Ungültige Kategorie. Erlaubt: {sorted(valid_kategorien)}",
            )

    # ⚠️ Die Kategorie **nicht** über `setattr`: Sie bewegt zwei weitere Felder mit
    # (Herkunft und Vorzustand). Ohne das bliebe ein von Hand gesetzter Ausfall
    # ungeschützt — der nächste Stundenplan-Abgleich machte ihn lautlos rückgängig.
    neue_kategorie = update_data.pop("kategorie", None)
    for field, value in update_data.items():
        setattr(slot, field, value)
    if neue_kategorie is not None:
        ausfall_modul.setze_kategorie(slot, neue_kategorie, herkunft="eigen")
    if {"ue_node_id", "stunde_node_id"} & update_data.keys():
        await ordne_entwurf_ein(db, slot)

    slot.updated_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(slot)
    return slot


# ── Doppelstunde teilen / zusammenlegen (0.19) ───────────────────────────────


class SlotVorbedingung(BaseModel):
    expected_updated_at: Optional[datetime] = None


class SlotsGeteilt(BaseModel):
    slots: list[SlotRead]


@router.post("/slots/{slot_id}/teilen", response_model=SlotsGeteilt)
async def teile_slot(
    slot_id: UUID,
    payload: SlotVorbedingung = SlotVorbedingung(),
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    """Teilt eine Doppelstunde in zwei Einzelstunden (`planning/teilen.py`).

    Entwurf und Thema bleiben an der ersten Hälfte, Einheit, Kategorie und Herkunft an
    beiden. → beide Hälften.
    """
    slot = await db.get(LessonSlot, slot_id)
    if slot is None:
        raise HTTPException(status_code=404, detail="Slot nicht gefunden")
    await require_group_teacher(slot.group_id, user, db)
    vorbedingung.pruefe(slot.updated_at, payload.expected_updated_at, "Diese Stunde")
    erste, zweite = await teilen.teile(db, slot)
    await db.commit()
    await db.refresh(erste)
    await db.refresh(zweite)
    logger.info("doppelstunde_geteilt pseudonym=%s slot=%s gruppe=%s", user.sub, slot_id, erste.group_id)
    return SlotsGeteilt(slots=[erste, zweite])


@router.post("/slots/{slot_id}/zusammenlegen", response_model=SlotRead)
async def lege_slot_zusammen(
    slot_id: UUID,
    payload: SlotVorbedingung = SlotVorbedingung(),
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    """Legt eine geteilte Doppelstunde wieder zusammen — von jeder ihrer Hälften aus.

    409, solange die zweite Hälfte eigenen Inhalt trägt. → die Doppelstunde.
    """
    slot = await db.get(LessonSlot, slot_id)
    if slot is None:
        raise HTTPException(status_code=404, detail="Slot nicht gefunden")
    await require_group_teacher(slot.group_id, user, db)
    vorbedingung.pruefe(slot.updated_at, payload.expected_updated_at, "Diese Stunde")
    doppel = await teilen.lege_zusammen(db, slot)
    await db.commit()
    await db.refresh(doppel)
    logger.info("doppelstunde_zusammengelegt pseudonym=%s slot=%s gruppe=%s", user.sub, doppel.id, doppel.group_id)
    return doppel


# ── Parkplatz: Planungsinhalt ohne Termin ────────────────────────────────────


class ParkplatzItem(BaseModel):
    id: UUID
    halbjahr: int
    herkunft_datum: date
    thema: Optional[str] = None
    ue_node_id: Optional[UUID] = None
    ue_titel: Optional[str] = None
    stunde_node_id: Optional[UUID] = None
    stunde_titel: Optional[str] = None


class ParkplatzRead(BaseModel):
    items: list[ParkplatzItem]
    # Welche Unterrichtseinheit über ihrem Soll liegt. Ohne diese Angabe stünde auf dem
    # Parkplatz eine Liste ohne Begründung — und der Weg „kürzen" wäre nicht wählbar,
    # sondern geraten.
    ueberhang: list[OverhangFinding]


@router.get("/groups/{group_id}/parkplatz", response_model=ParkplatzRead)
async def get_parkplatz(
    group_id: int,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    """Was gerade keinen Termin hat — und warum.

    Entsteht beim Umhängen der Jahresplanung auf ein neues Stundenraster: Gibt es
    weniger Termine als Inhalte, bleibt der Rest hier liegen statt verloren zu gehen.
    Zurück kommt er durch Umplanen (`unpark_content`) oder durch Kürzen.
    """
    await require_group_teacher(group_id, user, db)

    eintraege = list(
        (
            await db.execute(
                sa.select(ParkedLessonContent)
                .where(ParkedLessonContent.group_id == group_id)
                .order_by(ParkedLessonContent.herkunft_datum)
            )
        )
        .scalars()
        .all()
    )

    knoten_ids = {
        i for e in eintraege for i in (e.ue_node_id, e.stunde_node_id) if i is not None
    }
    titel = {
        n.id: n.title
        for n in (
            await db.execute(
                sa.select(ContextNode).where(ContextNode.id.in_(knoten_ids or {None}))
            )
        )
        .scalars()
        .all()
    }

    return ParkplatzRead(
        items=[
            ParkplatzItem(
                id=e.id,
                halbjahr=e.halbjahr,
                herkunft_datum=e.herkunft_datum,
                thema=e.thema,
                ue_node_id=e.ue_node_id,
                ue_titel=titel.get(e.ue_node_id),
                stunde_node_id=e.stunde_node_id,
                stunde_titel=titel.get(e.stunde_node_id),
            )
            for e in eintraege
        ],
        ueberhang=await detect_overhang(db, group_id),
    )


class UnparkRequest(BaseModel):
    to_slot_id: UUID


@router.post("/parkplatz/{parkplatz_id}/unpark", response_model=dict)
async def unpark_eintrag(
    parkplatz_id: UUID,
    payload: UnparkRequest,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    """Holt einen geparkten Inhalt auf eine freie Stunde.

    **Warum ein eigener Endpunkt und nicht „Operationen anwenden".** Plan-Operationen
    laufen sonst über das Chat-Werkzeug `apply_plan_operations`; einen HTTP-Weg dorthin
    gibt es nicht. Statt einen allgemeinen aufzumachen — der jede Operation von außen
    erreichbar machte — bekommt der eine Vorgang, den die Oberfläche braucht, seinen
    eigenen Eingang. Die Prüfung dahinter ist dieselbe: `apply_operations` mit der
    Operation `unpark_content`, samt Snapshot und Undo.
    """
    eintrag = await db.get(ParkedLessonContent, parkplatz_id)
    if eintrag is None:
        raise HTTPException(status_code=404, detail="Parkplatz-Eintrag nicht gefunden")

    await require_group_teacher(eintrag.group_id, user, db)

    ergebnis = await apply_operations(
        db,
        eintrag.group_id,
        parse_operations([
            {
                "op": "unpark_content",
                "parkplatz_id": str(parkplatz_id),
                "to_slot_id": str(payload.to_slot_id),
            }
        ]),
        summary="Stunde vom Parkplatz eingeplant",
        created_by=user.sub,
    )
    if ergebnis.errors:
        # 409: Der Zielslot ist belegt oder gehört zu einer anderen Gruppe — beides ist
        # ein Konflikt mit dem Bestand, keine fehlerhafte Anfrage.
        raise HTTPException(status_code=409, detail=" · ".join(ergebnis.errors))
    return {"ok": True}


class VerlegtInhaltRequest(BaseModel):
    to_slot_id: UUID


@router.post("/slots/{slot_id}/inhalt-verschieben", response_model=dict)
async def verlegten_inhalt_verschieben(
    slot_id: UUID,
    payload: VerlegtInhaltRequest,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    """Verschiebt den Inhalt einer verlegten Stunde auf deren neuen Termin.

    Gegenstück zum Assistenten-Knopf im Verlegungs-Hinweis, ohne Chat: Die Operation
    `move_content` leert die Ursprungsstunde, setzt den Inhalt auf den leeren Zieltermin
    und räumt den Anpassungsbedarf ab — mit Snapshot und Undo wie jede Planänderung.
    Das Ziel muss ein leerer Termin derselben Gruppe sein; sonst 409.
    """
    slot = await db.get(LessonSlot, slot_id)
    if slot is None:
        raise HTTPException(status_code=404, detail="Stunde nicht gefunden")

    await require_group_teacher(slot.group_id, user, db)

    ergebnis = await apply_operations(
        db,
        slot.group_id,
        parse_operations([
            {
                "op": "move_content",
                "from_slot_id": str(slot_id),
                "to_slot_id": str(payload.to_slot_id),
            }
        ]),
        summary="Inhalte der verlegten Stunde verschoben",
        created_by=user.sub,
    )
    if ergebnis.errors:
        raise HTTPException(status_code=409, detail=" · ".join(ergebnis.errors))
    return {"ok": True}


@router.post("/slots/{slot_id}/inhalt-zurueckschieben", response_model=dict)
async def verlegung_zurueckschieben(
    slot_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    """Stoff einer zurückgenommenen Verlegung zurück auf den Ursprung (seit 0.93).

    `slot_id` ist der frühere Zieltermin. Den hat der Abgleich angelegt und ist er danach
    leer, wird er gelöscht (`geloescht: true`).
    """
    try:
        geloescht = await umplanung.verlegung_zurueckschieben(db, user, slot_id)
    except umplanung.UmplanungsFehler as fehler:
        raise HTTPException(fehler.status, fehler.detail) from None
    return {"ok": True, "geloescht": geloescht}


@router.post("/slots/{slot_id}/ruecknahme-geprueft", response_model=dict)
async def ruecknahme_geprueft(
    slot_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    """„Geprüft, bleibt hier“ am Zieltermin einer zurückgenommenen Verlegung (seit 0.93)."""
    try:
        await umplanung.ruecknahme_geprueft(db, user, slot_id)
    except umplanung.UmplanungsFehler as fehler:
        raise HTTPException(fehler.status, fehler.detail) from None
    return {"ok": True}


@router.delete("/parkplatz/{parkplatz_id}", response_model=dict)
async def delete_parkplatz_eintrag(
    parkplatz_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    """Verwirft einen Parkplatz-Eintrag.

    ⚠️ **Der Stundenentwurf bleibt.** Verworfen wird nur die Zusage, dass er in diesen
    Jahresplan gehört; der Knoten steht weiter im Wissensgraphen und ist dort auffindbar.
    Der übliche Weg hierher: Die Phasen wurden per `transfer_phases` in eine andere
    Stunde übernommen oder gekürzt — dann braucht der Eintrag keinen Termin mehr.
    """
    eintrag = await db.get(ParkedLessonContent, parkplatz_id)
    if eintrag is None:
        raise HTTPException(status_code=404, detail="Parkplatz-Eintrag nicht gefunden")

    await require_group_teacher(eintrag.group_id, user, db)

    await db.delete(eintrag)
    await db.commit()
    logger.info(
        "parkplatz_verworfen pseudonym=%s eintrag=%s gruppe=%s",
        user.sub, parkplatz_id, eintrag.group_id,
    )
    return {"ok": True}


# ── DELETE /planning/slots/{slot_id} ─────────────────────────────────────────


@router.delete("/slots/{slot_id}", response_model=dict)
async def delete_slot(
    slot_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    """Löscht einen einzelnen, leeren Termin.

    **Warum es diesen Endpunkt gibt.** Slots ließen sich bis zum 22.09.2026 überhaupt
    nicht einzeln löschen — es gab nur `regenerate`, und der nahm das ganze Halbjahr.
    Seit derselben Änderung verschont der Neuaufbau aber Slots mit `source='import'`
    oder `'manual'`: Ohne diesen Weg wäre ein versehentlich angelegter Termin
    **unlöschbar**.

    **Zwei Grenzen, beide mit 409:**

    *Inhalt daran* — eine Stunde mit Thema, Einheit oder Entwurf zu löschen hieße, die
    Planung wegzuwerfen, um einen Termin loszuwerden. Erst den Inhalt verschieben.

    *Aus dem Wochenmuster* (`source='pattern'`) — ein solcher Slot wäre beim nächsten
    Erzeugen wieder da. Die richtige Korrektur ist das Muster, nicht die Zeile.

    ⚠️ **Kein Weg für „an diesem Termin findet nichts statt".** Den Termin gibt es im
    Stundenplan, der Kalender zeigt ihn — das ist `kategorie='ausfall'` und keine
    gelöschte Zeile. Der Abgleich schreibt das ohnehin selbst.
    """
    slot = await db.get(LessonSlot, slot_id)
    if slot is None:
        raise HTTPException(status_code=404, detail="Slot nicht gefunden")

    await require_group_teacher(slot.group_id, user, db)

    if slot.ue_node_id or slot.stunde_node_id or (slot.thema or "").strip():
        raise HTTPException(
            status_code=409,
            detail=(
                "Diese Stunde trägt Inhalt. Verschieb ihn zuerst auf einen "
                "anderen Termin."
            ),
        )
    if slot.source == "pattern":
        raise HTTPException(
            status_code=409,
            detail=(
                "Diese Stunde stammt aus dem Wochenmuster und entsteht beim nächsten "
                "Erzeugen wieder. Ändere das Wochenmuster der Gruppe."
            ),
        )

    await create_snapshot(db, slot.group_id, reason="edit", created_by=user.sub)
    await db.delete(slot)
    await db.commit()
    logger.info(
        "slot_geloescht pseudonym=%s slot=%s gruppe=%s source=%s",
        user.sub, slot_id, slot.group_id, slot.source,
    )
    return {"ok": True}


# ── POST /planning/groups/{group_id}/slots/swap ───────────────────────────────


@router.post("/groups/{group_id}/slots/swap", response_model=list[SlotRead])
async def swap_slots(
    group_id: int,
    payload: SlotSwapRequest,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    await require_group_teacher(group_id, user, db)

    slot_a = await db.get(LessonSlot, payload.slot_a_id)
    slot_b = await db.get(LessonSlot, payload.slot_b_id)

    if slot_a is None or slot_b is None:
        raise HTTPException(status_code=404, detail="Slot nicht gefunden")
    if slot_a.group_id != group_id or slot_b.group_id != group_id:
        raise HTTPException(status_code=403, detail="Slot gehört nicht zur Gruppe")

    await create_snapshot(db, group_id, reason="swap", created_by=user.sub)

    now = datetime.now(timezone.utc)
    slot_a.ue_node_id, slot_b.ue_node_id = slot_b.ue_node_id, slot_a.ue_node_id
    slot_a.stunde_node_id, slot_b.stunde_node_id = slot_b.stunde_node_id, slot_a.stunde_node_id
    slot_a.thema, slot_b.thema = slot_b.thema, slot_a.thema
    slot_a.updated_at = now
    slot_b.updated_at = now

    await db.commit()
    await db.refresh(slot_a)
    await db.refresh(slot_b)
    return [slot_a, slot_b]


# ── POST /planning/groups/{group_id}/units ────────────────────────────────────


@router.post("/groups/{group_id}/units", response_model=UnitRead, status_code=201)
async def create_unit(
    group_id: int,
    payload: UnitCreate,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    group = await require_group_teacher(group_id, user, db)

    ue_node = await create_unit_node(
        db=db,
        group_id=group_id,
        group_subject_id=group.subject_id,
        user=user,
        titel=payload.titel,
        farbe=payload.farbe,
        kapitel_node_id=payload.kapitel_node_id,
    )

    kapitel_std = None
    if payload.kapitel_node_id:
        kapitel_std = await _kapitel_std(db, payload.kapitel_node_id)

    return UnitRead(
        id=ue_node.id,
        title=ue_node.title,
        metadata_=ue_node.metadata_ or {},
        kapitel_node_id=payload.kapitel_node_id,
        kapitel_std=kapitel_std,
        updated_at=ue_node.updated_at,
    )


# ── PATCH /planning/groups/{group_id}/units/{node_id} ─────────────────────────


@router.patch("/groups/{group_id}/units/{node_id}", response_model=UnitRead)
async def update_unit(
    group_id: int,
    node_id: UUID,
    payload: UnitUpdate,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    await require_group_teacher(group_id, user, db)

    ue_node = await update_unit_node(
        db=db,
        node_id=node_id,
        group_id=group_id,
        titel=payload.titel,
        farbe=payload.farbe,
        kapitel_node_id=payload.kapitel_node_id,
        update_kapitel="kapitel_node_id" in payload.model_fields_set,
    )

    return UnitRead(
        id=ue_node.id,
        title=ue_node.title,
        metadata_=ue_node.metadata_ or {},
        **await _kapitel_felder(db, ue_node.id),
        updated_at=ue_node.updated_at,
    )


# ── DELETE /planning/groups/{group_id}/units/{node_id} ────────────────────────


@router.delete("/groups/{group_id}/units/{node_id}", status_code=204)
async def delete_unit(
    group_id: int,
    node_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    await require_group_teacher(group_id, user, db)
    await delete_unit_node(db=db, node_id=node_id, group_id=group_id)


# ── GET /planning/groups/{group_id}/units ────────────────────────────────────


@router.get("/groups/{group_id}/units", response_model=list[UnitRead])
async def list_units(
    group_id: int,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    await require_group_teacher(group_id, user, db)

    units = await _load_units(db, group_id)
    result = []
    for ue in units:
        result.append(
            UnitRead(
                id=ue.id,
                title=ue.title,
                metadata_=ue.metadata_ or {},
                **await _kapitel_felder(db, ue.id),
                updated_at=ue.updated_at,
            )
        )
    return result


# ── GET /planning/groups/{group_id}/curriculum-chapters ───────────────────────


@router.get(
    "/groups/{group_id}/curriculum-chapters",
    response_model=GroupCurriculaRead,
)
async def get_group_curriculum_chapters(
    group_id: int,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    """Zur Gruppe passende Curricula mit Kapiteln (Quelle für den UE-Picker)."""
    await require_group_teacher(group_id, user, db)

    resolved = await resolve_group_curricula(db, group_id)
    return GroupCurriculaRead(
        curricula=[
            CurriculumOption(
                curriculum_id=cur.curriculum_id,
                titel=cur.titel,
                jahrgangsstufe=cur.jahrgangsstufe,
                kapitel=[
                    CurriculumKapitelOption(
                        id=k.id,
                        titel=k.titel,
                        std=k.std,
                        reihenfolge=k.reihenfolge,
                        ues=k.ues,
                    )
                    for k in cur.kapitel
                ],
            )
            for cur in resolved.curricula
        ],
        grade=resolved.grade,
        grade_unbekannt=resolved.grade_unbekannt,
        fach_fehlt=resolved.fach_fehlt,
    )


# ── POST /planning/units/{node_id}/lessons ────────────────────────────────────


@router.post("/units/{node_id}/lessons", response_model=dict, status_code=201)
async def create_lesson(
    node_id: UUID,
    payload: LessonCreate,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    ue_node = await db.get(ContextNode, node_id)
    if ue_node is None or ue_node.status != "active":
        raise HTTPException(status_code=404, detail="Unterrichtseinheit nicht gefunden")
    if ue_node.content_type != "unterrichtseinheit":
        raise HTTPException(status_code=422, detail="Das ist keine Unterrichtseinheit")

    group_id = ue_node.write_scope_group_id
    if group_id is None:
        raise HTTPException(status_code=422, detail="UE hat keine Gruppe")

    await require_group_teacher(group_id, user, db)

    if payload.slot_id:
        slot = await db.get(LessonSlot, payload.slot_id)
        if slot is None:
            raise HTTPException(status_code=404, detail="Slot nicht gefunden")
        if slot.group_id != group_id:
            raise HTTPException(status_code=403, detail="Slot gehört nicht zur Gruppe")

    # Vorgängerstunde für follows-Kante ermitteln
    last_lesson = await db.execute(
        sa.select(ContextNode)
        .join(ContextEdge, ContextEdge.from_node_id == ContextNode.id)
        .where(
            ContextEdge.to_node_id == node_id,
            ContextEdge.relation == "part_of",
            ContextNode.content_type == "unterrichtsstunde",
            ContextNode.status == "active",
        )
        .order_by(ContextNode.created_at.desc())
        .limit(1)
    )
    predecessor = last_lesson.scalar_one_or_none()

    stunde = ContextNode(
        category="artifact",
        content_type="unterrichtsstunde",
        title=payload.titel,
        read_scope="group_teachers",
        write_scope="group_teachers",
        read_scope_group_id=group_id,
        write_scope_group_id=group_id,
        owner_pseudonym=user.sub,
        subject_id=ue_node.subject_id,
        metadata_={"phasen": []},
        status="active",
    )
    db.add(stunde)
    await db.flush()

    db.add(ContextEdge(
        from_node_id=stunde.id,
        to_node_id=node_id,
        relation="part_of",
        metadata_={},
    ))

    if predecessor:
        db.add(ContextEdge(
            from_node_id=stunde.id,
            to_node_id=predecessor.id,
            relation="follows",
            metadata_={},
        ))

    if payload.slot_id:
        slot = await db.get(LessonSlot, payload.slot_id)
        if slot:
            await create_snapshot(db, group_id, reason="edit", created_by=user.sub)
            slot.stunde_node_id = stunde.id
            slot.ue_node_id = ue_node.id
            slot.updated_at = datetime.now(timezone.utc)

    await db.commit()
    await db.refresh(stunde)
    return {"id": str(stunde.id), "title": stunde.title}


# ── POST /planning/slots/{slot_id}/lesson ─────────────────────────────────────


@router.post("/slots/{slot_id}/lesson", response_model=dict, status_code=201)
async def create_lesson_for_slot(
    slot_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    """Entwurf **vom Termin aus** anlegen — auch ohne Unterrichtseinheit.

    Die ältere Route `POST /units/{node_id}/lessons` hängt am Einheitenknoten, weil sie
    Gruppe und Fach von dort nimmt. Ein Termin ohne Einheit kann darüber keinen Entwurf
    bekommen — und das ist der Normalfall am Anfang eines Schuljahres: Der Stundenplan
    steht, die Jahresplanung noch nicht.

    Beides steht aber genauso am Slot. Die **Leseseite trägt das längst**: `get_lesson`
    lässt `ue_edge` fehlen, `_lesson_nav` fängt `unit_id is None` ab, und die
    Jahresplanung liest `stunde_node_id` vom Slot statt über die Einheit. Gesperrt war
    nur das Anlegen.

    Eine so entstandene Stunde zählt in **keiner** Einheitenbilanz mit — sie gehört zu
    keiner. Das ist kein Mangel, sondern die Aussage: Die Zuordnung steht noch aus. Wird
    die Einheit später am Slot gesetzt, zieht `PATCH /planning/slots/{id}` die Kante nach.
    """
    slot = await db.get(LessonSlot, slot_id)
    if slot is None:
        raise HTTPException(status_code=404, detail="Termin nicht gefunden")

    await require_group_teacher(slot.group_id, user, db)

    stunde, neu = await entwurf_am_termin(db, slot, user)
    return {"id": str(stunde.id), "title": stunde.title, "neu": neu}

# ── GET /planning/groups/{group_id}/balance ───────────────────────────────────


@router.get("/groups/{group_id}/balance", response_model=BalanceRead)
async def get_balance(
    group_id: int,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    await require_group_teacher(group_id, user, db)

    slots_result = await db.execute(
        sa.select(LessonSlot).where(LessonSlot.group_id == group_id, im_schuljahr())
    )
    slots = slots_result.scalars().all()

    units = await _load_units(db, group_id)
    return await _build_balance(db, group_id, units, slots)


# ── GET /planning/groups/{group_id}/overhang ──────────────────────────────────


@router.get("/groups/{group_id}/overhang", response_model=list[OverhangFinding])
async def get_overhang(
    group_id: int,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    """Überhang-Befunde pro UE für die Assistenten-Hinweisleiste (UP-6 Schritt 8)."""
    await require_group_teacher(group_id, user, db)
    return await detect_overhang(db, group_id)


# ── POST /planning/groups/{group_id}/snapshots ────────────────────────────────


@router.post(
    "/groups/{group_id}/snapshots", response_model=SnapshotRead, status_code=201
)
async def create_manual_snapshot(
    group_id: int,
    payload: SnapshotCreate,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    await require_group_teacher(group_id, user, db)

    snapshot = await create_snapshot(
        db,
        group_id,
        reason="manual",
        label=payload.label,
        created_by=user.sub,
    )
    return snapshot


# ── GET /planning/groups/{group_id}/snapshots ─────────────────────────────────


@router.get("/groups/{group_id}/snapshots", response_model=list[SnapshotRead])
async def list_snapshots(
    group_id: int,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    await require_group_teacher(group_id, user, db)

    result = await db.execute(
        sa.select(SlotPlanSnapshot)
        .where(SlotPlanSnapshot.group_id == group_id)
        .order_by(SlotPlanSnapshot.created_at.desc())
    )
    return result.scalars().all()


# ── POST /planning/snapshots/{snapshot_id}/restore ───────────────────────────


@router.post("/snapshots/{snapshot_id}/restore", response_model=dict)
async def restore_snapshot_endpoint(
    snapshot_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    snapshot = await db.get(SlotPlanSnapshot, snapshot_id)
    if snapshot is None:
        raise HTTPException(status_code=404, detail="Snapshot nicht gefunden")

    await require_group_teacher(snapshot.group_id, user, db)

    return await restore_snapshot(db, snapshot_id, user)


# ── Hilfsfunktion: Navigations-Reihenfolge innerhalb einer UE ─────────────────


async def _build_lesson_nav(
    db: AsyncSession,
    node_id: UUID,
    unit_id: UUID | None,
    *,
    mit_archivierten: bool = False,
) -> LessonNav:
    if unit_id is None:
        return LessonNav(prev_node_id=None, next_node_id=None, position=1, total=1)

    lessons_result = await db.execute(
        sa.select(ContextNode)
        .join(ContextEdge, ContextEdge.from_node_id == ContextNode.id)
        .where(
            ContextEdge.to_node_id == unit_id,
            ContextEdge.relation == "part_of",
            ContextNode.content_type == "unterrichtsstunde",
            ContextNode.status.in_(LESBAR if mit_archivierten else ("active",)),
        )
    )
    all_lessons = {n.id: n for n in lessons_result.scalars().all()}

    if not all_lessons:
        return LessonNav(prev_node_id=None, next_node_id=None, position=1, total=1)

    follows_result = await db.execute(
        sa.select(ContextEdge).where(
            ContextEdge.from_node_id.in_(list(all_lessons.keys())),
            ContextEdge.relation == "follows",
        )
    )
    # follows[a] = b: lesson a follows lesson b (b is predecessor of a)
    follows = {e.from_node_id: e.to_node_id for e in follows_result.scalars().all()}

    # Build ordered list: first lesson has no outgoing follows edge
    first_candidates = set(all_lessons.keys()) - set(follows.keys())
    if not first_candidates:
        ordered = [n.id for n in sorted(all_lessons.values(), key=lambda n: n.created_at)]
    else:
        current = next(iter(first_candidates))
        ordered = [current]
        reverse_follows = {v: k for k, v in follows.items()}
        visited = {current}
        while current in reverse_follows and reverse_follows[current] not in visited:
            current = reverse_follows[current]
            ordered.append(current)
            visited.add(current)

    total = len(ordered)
    try:
        pos = ordered.index(node_id) + 1
    except ValueError:
        pos = total

    return LessonNav(
        prev_node_id=ordered[pos - 2] if pos > 1 else None,
        next_node_id=ordered[pos] if pos < total else None,
        position=pos,
        total=total,
    )


async def _termin_nav(
    db: AsyncSession,
    slot: LessonSlot | None,
    *,
    darf_bearbeiten: bool,
    mit_archivierten: bool,
) -> TerminNav | None:
    """Voriger und nächster Termin der Gruppe (0.48) — Regel in `termin_nav.py`."""
    if slot is None:
        return None
    termine = (await db.execute(
        sa.select(LessonSlot).where(LessonSlot.group_id == slot.group_id)
    )).scalars().all()
    kandidaten = {t.stunde_node_id for t in termine if t.stunde_node_id is not None}
    lesbar: set[UUID] = set()
    if kandidaten:
        lesbar = set((await db.execute(
            sa.select(ContextNode.id).where(
                ContextNode.id.in_(kandidaten),
                ContextNode.content_type == "unterrichtsstunde",
                ContextNode.status.in_(LESBAR if mit_archivierten else ("active",)),
            )
        )).scalars().all())
    vorher, nachher = termin_nachbarn(termine, slot.id, lesbar, anlegen_erlaubt=darf_bearbeiten)
    def lesen(n):
        return None if n is None else TerminNachbar(**n.__dict__)
    return TerminNav(vorher=lesen(vorher), nachher=lesen(nachher))


# ── Lesen und Ändern einer Stunde (0.42) ─────────────────────────────────────

#: Was die lesenden Planungsrouten zeigen: aktiv und vom Lebenszyklus archiviert (F11).
#: Geändert wird nur Aktives (`zugang_zur_stunde`).
LESBAR: tuple[str, ...] = ("active", "archived")


async def _darf_stunde_aendern(lesson: ContextNode, user: JwtPayload, db: AsyncSession) -> None:
    """Schranke der schreibenden Stundenrouten — dieselbe Regel wie `darf_bearbeiten`.

    403 auch für Mitglieder einer nicht mehr aktuellen Gruppe (S3): Der Entwurf zeigt sich
    dort im Lesezustand, und ein Speichern daran vorbei soll nicht gelingen.
    """
    if not await zugang_zur_stunde(lesson, user, db):
        raise HTTPException(status_code=403, detail="Diese Stunde lässt sich nur noch lesen")


# ── DELETE /planning/lessons/{node_id} (0.42.4) ─────────────────────────────


@router.delete("/lessons/{node_id}", status_code=204)
async def delete_lesson(
    node_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    """Löscht einen Stundenentwurf — endgültig, die Oberfläche fragt vorher.

    **Wer:** nur die Eigentümerin, und nur solange sie die Stunde ändern darf
    (`zugang_zur_stunde`). Mitlehrkräfte ändern mit, löschen aber nicht (Plan 0.42.4, F1).

    **Was nicht:** eine nachbereitete Stunde (409, F2). Sie hält fest, was unterrichtet wurde;
    die Begriffe der Gruppe im Schüler-Chat stützen sich darauf.

    **Was mitgeht:** Der Termin verliert den Entwurf und behält Thema und Einheit; Chats
    verlieren den Stundenbezug (FK `SET NULL`), ein Parkplatz-Eintrag verschwindet (`CASCADE`).
    Die Reihenfolge in der Einheit schließt sich: Die Nachfolgerin folgt danach der Vorgängerin.
    """
    lesson = await db.get(ContextNode, node_id)
    if lesson is None or lesson.content_type != "unterrichtsstunde" or lesson.status not in LESBAR:
        raise HTTPException(status_code=404, detail="Stunde nicht gefunden")
    await _darf_stunde_aendern(lesson, user, db)
    if lesson.owner_pseudonym != user.sub:
        raise HTTPException(
            status_code=403,
            detail="Löschen kann nur, wer die Stunde angelegt hat. Vom Termin lösen kannst du sie.",
        )

    slots = (await db.execute(
        sa.select(LessonSlot).where(LessonSlot.stunde_node_id == node_id)
    )).scalars().all()
    if any(s.nachbereitet_at is not None for s in slots):
        raise HTTPException(
            status_code=409,
            detail="Diese Stunde ist nachbereitet und hält fest, was unterrichtet wurde. "
                   "Sie lässt sich nicht löschen.",
        )

    # Reihenfolge schließen: `a follows b` heißt, b ist die Vorgängerin von a.
    folgt = (await db.execute(
        sa.select(ContextEdge.from_node_id, ContextEdge.to_node_id).where(
            ContextEdge.relation == "follows",
            sa.or_(ContextEdge.from_node_id == node_id, ContextEdge.to_node_id == node_id),
        )
    )).all()
    vorgaenger = [b for a, b in folgt if a == node_id]
    nachfolger = [a for a, b in folgt if b == node_id]
    for neu_von in nachfolger:
        for neu_nach in vorgaenger:
            if neu_von == neu_nach:
                continue
            schon = (await db.execute(
                sa.select(ContextEdge.id).where(
                    ContextEdge.from_node_id == neu_von,
                    ContextEdge.to_node_id == neu_nach,
                    ContextEdge.relation == "follows",
                )
            )).first()
            if schon is None:
                db.add(ContextEdge(from_node_id=neu_von, to_node_id=neu_nach, relation="follows", metadata_={}))

    # Der Termin ändert sich sichtbar — der Stand soll das zeigen (`expected_updated_at`).
    jetzt = datetime.now(timezone.utc)
    for s in slots:
        s.stunde_node_id = None
        s.updated_at = jetzt
    await db.flush()
    await db.delete(lesson)
    await db.commit()
    logger.info("stunde_geloescht pseudonym=%s stunde=%s termine=%d", user.sub, node_id, len(slots))


# ── GET /planning/lessons/{node_id} ──────────────────────────────────────────


@router.get("/lessons/{node_id}", response_model=LessonRead)
async def get_lesson(
    node_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    lesson = await db.get(ContextNode, node_id)
    # Auch archiviert lesbar (0.42, F11): Der Lebenszyklus archiviert Stunden zum
    # Schuljahresende; das Archiv der Planung öffnet sie hier im Lesezustand.
    if lesson is None or lesson.status not in LESBAR or lesson.content_type != "unterrichtsstunde":
        raise HTTPException(status_code=404, detail="Stunde nicht gefunden")

    group_id = lesson.write_scope_group_id
    if group_id is None:
        raise HTTPException(status_code=422, detail="Stunde hat keine Gruppe")
    # Mitgliedschaft **oder** Eigentum; ändern nur Mitglieder einer aktuellen Gruppe an
    # einer aktiven Stunde (`zugang_zur_stunde`).
    darf_bearbeiten = await zugang_zur_stunde(lesson, user, db)

    # Übergeordnete UE
    ue_edge_result = await db.execute(
        sa.select(ContextEdge).where(
            ContextEdge.from_node_id == node_id,
            ContextEdge.relation == "part_of",
        )
    )
    ue_edge = ue_edge_result.scalar_one_or_none()
    ue_ctx: LessonUeContext | None = None
    unit_id: UUID | None = None
    if ue_edge:
        unit_id = ue_edge.to_node_id
        ue_node = await db.get(ContextNode, unit_id)
        if ue_node:
            ue_ctx = LessonUeContext(
                id=ue_node.id,
                titel=ue_node.title,
                farbe=(ue_node.metadata_ or {}).get("farbe", 0),
                kapitel_ersetzt=(await _kapitel_felder(db, ue_node.id))["kapitel_archiviert"],
            )

    # Slot-Kontext
    slot_result = await db.execute(
        sa.select(LessonSlot).where(LessonSlot.stunde_node_id == node_id)
    )
    slot = slot_result.scalar_one_or_none()
    slot_ctx: LessonSlotContext | None = None
    if slot:
        slot_ctx = LessonSlotContext(
            id=slot.id,
            date=slot.date,
            start_period=slot.start_period,
            periods=slot.periods,
            verfuegbare_min=slot.periods * 45,
            nachbereitet_at=slot.nachbereitet_at,
            nachbereitet_auto=slot.nachbereitet_auto,
        )

    nav = await _build_lesson_nav(
        db, node_id, unit_id, mit_archivierten=lesson.status == "archived")
    termine = await _termin_nav(db, slot, darf_bearbeiten=darf_bearbeiten,
                                mit_archivierten=lesson.status == "archived")
    meta = lesson.metadata_ or {}

    # Jahrgang der Gruppe (gleiche Quelle wie die Curriculum-Anzeige) — für die
    # editionsbewusste IK/PK-Auswahl in der Stundenplanung. Kursstufe → None.
    resolved_curricula = await resolve_group_curricula(db, group_id)

    return LessonRead(
        id=lesson.id,
        titel=lesson.title,
        stundenziel=meta.get("stundenziel"),
        phasen=meta.get("phasen", []),
        refs=meta.get("refs", []),
        refs_dismissed=[str(x) for x in meta.get("refs_dismissed", [])],
        ue=ue_ctx,
        slot=slot_ctx,
        nav=nav,
        termine=termine,
        group_id=group_id,
        subject_id=lesson.subject_id,
        grade=resolved_curricula.grade,
        darf_bearbeiten=darf_bearbeiten,
        updated_at=lesson.updated_at,
        begriffe_vorschlag=vorschlag_zur_anzeige(lesson.title, meta),
        begriffe_vorschlagen=bool(settings.begriffe_model) and lesson.subject_id is not None and darf_bearbeiten,
        kopie_von=meta.get("kopie_von"),
        notiz_aus_vorlage=meta.get("notiz_aus_vorlage") or None,
        geaendert_ueber=meta.get("geaendert_ueber") or None,
        # Dieselbe Regel wie `DELETE /planning/lessons/{id}` (0.42.4): eigene, änderbare,
        # nicht nachbereitete Stunde.
        darf_loeschen=darf_bearbeiten and lesson.owner_pseudonym == user.sub
        and not (slot is not None and slot.nachbereitet_at is not None),
    )


# ── POST /planning/lessons/{node_id}/begriffe-vorschlagen (0.18) ─────────────


@router.post("/lessons/{node_id}/begriffe-vorschlagen", response_model=dict)
async def begriffe_vorschlagen_endpunkt(
    node_id: UUID,
    erzwingen: bool = False,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    """Begriffe der Stunde aus ihren Phasentexten vorschlagen (Knopf in der Leiste).

    Ist der abgelegte Vorschlag noch aktuell, läuft ohne `erzwingen` kein neuer Aufruf.
    `fehler` (`budget`, `zeit`, `kein_modell`, `kein_fach`, `antwort`, `abgelehnt` …) sagt,
    warum es keinen neuen gibt — der bisherige bleibt dann stehen.
    """
    lesson = await db.get(ContextNode, node_id)
    if lesson is None or lesson.status != "active" or lesson.content_type != "unterrichtsstunde":
        raise HTTPException(status_code=404, detail="Stunde nicht gefunden")
    if lesson.write_scope_group_id is None:
        raise HTTPException(status_code=422, detail="Stunde hat keine Gruppe")
    await _darf_stunde_aendern(lesson, user, db)

    ergebnis = await begriffe_vorschlagen(db, node_id, user, erzwingen=erzwingen)
    lesson = await db.get(ContextNode, node_id, populate_existing=True)
    return {
        "vorschlag": vorschlag_zur_anzeige(lesson.title, lesson.metadata_ or {}),
        "fehler": ergebnis.get("fehler"),
    }


# ── PATCH /planning/lessons/{node_id} ────────────────────────────────────────


@router.patch("/lessons/{node_id}", response_model=dict)
async def patch_lesson(
    node_id: UUID,
    payload: LessonUpdate,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    lesson = await db.get(ContextNode, node_id)
    if lesson is None or lesson.status != "active" or lesson.content_type != "unterrichtsstunde":
        raise HTTPException(status_code=404, detail="Stunde nicht gefunden")

    group_id = lesson.write_scope_group_id
    if group_id is None:
        raise HTTPException(status_code=422, detail="Stunde hat keine Gruppe")
    await _darf_stunde_aendern(lesson, user, db)

    # Vor dem Snapshot: Ein abgelehnter Schreibversuch soll keinen Wiederherstellungspunkt
    # erzeugen — sonst füllt ein Client mit veraltetem Stand den Verlauf mit Einträgen,
    # hinter denen keine Änderung steht.
    vorbedingung.pruefe(lesson.updated_at, payload.expected_updated_at, "Diese Stunde")

    if payload.phasen is not None:
        for phase in payload.phasen:
            try:
                phase.validate_prio()
            except ValueError as e:
                raise HTTPException(status_code=422, detail=str(e))

    await create_snapshot(db, group_id, reason="edit", created_by=user.sub)

    vektor_vorher = eingabe_ohne_aliase(lesson)
    now = datetime.now(timezone.utc)
    if payload.titel is not None:
        alter_titel = lesson.title
        lesson.title = payload.titel
        # ⚠️ Die Jahresplanung zeigt das Thema des Termins (`lesson_slots.thema`), nicht den
        # Titel des Entwurfs. Übernommen wurde es nur beim Anlegen; danach blieb ein
        # umbenannter Entwurf in der Übersicht beim alten Namen — oder bei „Thema eingeben …“,
        # wenn der Termin keins hatte. Von Hand nachziehen ging nicht: Mit verknüpfter Stunde ist
        # das Thema ein Link (Befund Prod, Jan 01.11.2026). Jetzt folgt es dem Titel, sofern es
        # leer ist oder noch den alten Titel trägt — ein bewusst anderes Thema bleibt stehen.
        await db.execute(
            sa.update(LessonSlot)
            .where(
                LessonSlot.stunde_node_id == lesson.id,
                sa.or_(LessonSlot.thema.is_(None), sa.func.btrim(LessonSlot.thema) == "",
                       LessonSlot.thema == alter_titel),
            )
            .values(thema=payload.titel, updated_at=datetime.now(timezone.utc))
        )

    meta = dict(lesson.metadata_ or {})
    # Speichert die Lehrkraft im Editor, hat sie die Änderung des KI-Programms gesehen (0.75, BC F3).
    meta.pop("geaendert_ueber", None)
    if payload.stundenziel is not None:
        meta["stundenziel"] = payload.stundenziel
    if payload.phasen is not None:
        # `exclude_none=False` schreibt eine fehlende Kennung als `"id": null` in
        # die Metadaten — deshalb wird sie hier vergeben und nicht erst dort
        # bemerkt, wo etwas auf sie zeigt.
        # Felder, die der Planer nicht kennt (Nachbereitung, Streichen, Übertragen),
        # übernimmt der Server aus dem gespeicherten Stand — `uebernimm_zusatzfelder`.
        meta["phasen"] = sichere_phasen_kennungen(uebernimm_zusatzfelder(
            [p.model_dump(exclude_none=False, mode="json") for p in payload.phasen],
            meta.get("phasen"),
        ))
    if payload.refs is not None:
        refs = await nur_aliase_des_knotens(db, payload.refs)
        meta["refs"] = [r.model_dump(mode="json") for r in refs]
    if payload.refs_dismissed is not None:
        meta["refs_dismissed"] = [str(rid) for rid in payload.refs_dismissed]
    if payload.notiz_aus_vorlage_entfernen:
        meta.pop("notiz_aus_vorlage", None)

    lesson.metadata_ = meta
    lesson.updated_at = now
    await synchronisiere_materialkanten(db, lesson.id, meta)
    # Titel und `refs` stehen im Vektor der Stunde, die Phasen nicht (`embedding_input`).
    veraltet = vektor_veraltet(lesson, vektor_vorher)
    await db.commit()
    if veraltet:
        await enqueue_embedding_job(lesson.id, db)

    # Der neue Stand gehört in die Antwort: Ein Client mit Vorbedingung braucht ihn für
    # den nächsten Schreibversuch. Ohne ihn müsste er nach jedem Schreiben neu lesen —
    # und in der Lücke dazwischen wäre er wieder veraltet.
    #
    # Seit 0.13 (P3) auch Phasen und Stundenziel, **so wie gespeichert** — mit den
    # Kennungen, die `sichere_phasen_kennungen` neuen Phasen vergeben hat, und den
    # Feldern, die `uebernimm_zusatzfelder` übernommen hat. Dieselbe Form wie
    # `GET /planning/lessons/{id}`. Ein Client, der sich den Serverstand merkt (das
    # Obsidian-Plugin, `uplan_server_hash`), kennt sonst die Kennungen seiner neuen
    # Phasen nicht und hielte den nächsten Abgleich für eine Änderung auf dem Server.
    return {
        "ok": True,
        "updated_at": now,
        "phasen": meta.get("phasen", []),
        "stundenziel": meta.get("stundenziel"),
    }


# ── POST /planning/slots/{slot_id}/review ────────────────────────────────────


@router.post("/slots/{slot_id}/review", response_model=ReviewResultRead, status_code=200)
async def create_review(
    slot_id: UUID,
    payload: ReviewCreate,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    slot = await db.get(LessonSlot, slot_id)
    if slot is None:
        raise HTTPException(status_code=404, detail="Slot nicht gefunden")
    await require_group_teacher(slot.group_id, user, db)
    if slot.stunde_node_id is None:
        raise HTTPException(status_code=409, detail="Slot hat keine Stunde")
    if slot.nachbereitet_at is not None:
        raise HTTPException(status_code=409, detail="Slot bereits nachbereitet")

    from app.planning.review_service import complete_review

    try:
        result = await complete_review(
            db,
            slot_id,
            group_id=slot.group_id,
            phasen_status=payload.phasen_status,
            reflexion=payload.reflexion,
            refs_offen=payload.refs_offen,
        )
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))

    return ReviewResultRead(
        engagements_written=result.engagements_written,
        engagements_skipped=result.engagements_skipped,
        refs_offen=result.refs_offen,
        open_phases=result.open_phases,
    )


# ── DELETE /planning/slots/{slot_id}/review ───────────────────────────────────


@router.delete("/slots/{slot_id}/review", response_model=dict)
async def undo_review_endpoint(
    slot_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    slot = await db.get(LessonSlot, slot_id)
    if slot is None:
        raise HTTPException(status_code=404, detail="Slot nicht gefunden")
    await require_group_teacher(slot.group_id, user, db)
    if slot.nachbereitet_at is None:
        raise HTTPException(status_code=409, detail="Slot ist nicht nachbereitet")

    from app.planning.review_service import undo_review

    deleted = await undo_review(db, slot_id, group_id=slot.group_id)
    return {"ok": True, "deleted_engagements": deleted}


# ── GET /planning/groups/{group_id}/review-status ────────────────────────────


@router.get("/groups/{group_id}/review-status", response_model=list[ReviewStatusItem])
async def get_review_status(
    group_id: int,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    """Vergangene Slots mit Stunde, die noch nicht nachbereitet wurden."""
    await require_group_teacher(group_id, user, db)

    from datetime import date as date_type
    today = date_type.today()

    result = await db.execute(
        sa.select(LessonSlot).where(
            LessonSlot.group_id == group_id,
            LessonSlot.stunde_node_id.is_not(None),
            LessonSlot.kategorie.in_(["unterricht", "vertretung"]),
            LessonSlot.date < today,
            im_schuljahr(),
        ).order_by(LessonSlot.date.desc())
    )
    slots = result.scalars().all()

    items: list[ReviewStatusItem] = []
    for slot in slots:
        stunde = await db.get(ContextNode, slot.stunde_node_id)
        items.append(
            ReviewStatusItem(
                slot_id=slot.id,
                date=slot.date,
                stunde_node_id=slot.stunde_node_id,
                titel=stunde.title if stunde else None,
                nachbereitet_auto=slot.nachbereitet_auto,
            )
        )
    return items


# ── GET /planning/lessons/{node_id}/export ────────────────────────────────────


@router.get("/lessons/{node_id}/export")
async def export_lesson(
    node_id: UUID,
    format: str = "md",  # md | pdf | docx | odt
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    from fastapi.responses import Response

    lesson = await db.get(ContextNode, node_id)
    if lesson is None or lesson.status not in LESBAR or lesson.content_type != "unterrichtsstunde":
        raise HTTPException(status_code=404, detail="Stunde nicht gefunden")

    group_id = lesson.write_scope_group_id
    if group_id is None:
        raise HTTPException(status_code=422, detail="Stunde hat keine Gruppe")
    # Lesen genügt (0.42): Wer die Stunde im Archiv sieht, darf sie auch exportieren.
    await zugang_zur_stunde(lesson, user, db)

    from app.planning.lesson_export import build_lesson_export, export_markdown, export_office, export_pdf

    data = await build_lesson_export(db, node_id)

    if format == "md":
        content = export_markdown(data)
        filename = f"{data.datum}-{data.gruppe_slug}-{data.titel_slug}.md"
        return Response(
            content=content.encode("utf-8"),
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    elif format == "pdf":
        content = await export_pdf(data)
        filename = f"{data.datum}-{data.gruppe_slug}-{data.titel_slug}.pdf"
        return Response(
            content=content,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    elif format in ("docx", "odt"):
        # Seit 0.39 über Pandoc, mit der schulweiten Vorlage wie in der Werkstatt.
        from app.export import pandoc
        from app.export import templates as export_templates
        from app.export.document import EXPORT_MIME

        try:
            content = await export_office(
                db, data, format, reference_doc=export_templates.vorlage(format),
            )
        except pandoc.PandocUnavailable:
            raise HTTPException(status_code=503, detail="Office-Export ist auf diesem Server nicht verfügbar.")
        except pandoc.PandocError as exc:
            raise HTTPException(status_code=422, detail=f"Export fehlgeschlagen: {exc}")
        filename = f"{data.datum}-{data.gruppe_slug}-{data.titel_slug}.{format}"
        return Response(
            content=content,
            media_type=EXPORT_MIME[format],
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    else:
        raise HTTPException(status_code=422, detail=f"Unbekanntes Format: {format}")


# ── POST /planning/lessons/{node_id}/copy (0.42) ─────────────────────────────


@router.post("/lessons/{node_id}/copy", response_model=StundeKopiertRead, status_code=201)
async def copy_lesson(
    node_id: UUID,
    payload: StundeKopieren,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    """Stunde als Vorlage in eine Einheit einer aktuellen Gruppe desselben Fachs kopieren.

    Wer die Stunde lesen darf, darf sie kopieren (F9) — auch aus dem Archiv (F11). Was
    mitkommt und was nicht, steht in `app/planning/kopieren.py`; was an der Kopie anders ist
    als an der Quelle, nennt `meldungen`. Ohne Termin: Die Zuordnung geschieht im Planer.
    """
    quelle = await db.get(ContextNode, node_id)
    if quelle is None or quelle.status not in LESBAR or quelle.content_type != "unterrichtsstunde":
        raise HTTPException(status_code=404, detail="Stunde nicht gefunden")
    await zugang_zur_stunde(quelle, user, db)  # 403 ohne Lesezugang

    fach_id = quelle.subject_id
    if fach_id is None and quelle.write_scope_group_id is not None:
        alte = await db.get(Group, quelle.write_scope_group_id)
        fach_id = alte.subject_id if alte else None
    ziel = await kopieren.pruefe_ziel(db, payload.gruppe_id, fach_id, user)
    einheit = await kopieren.zieleinheit(db, ziel, payload.einheit_id, payload.neue_einheit)

    meldungen: list[kopieren.Meldung] = []
    stunde = await kopieren.kopiere_stunde(db, quelle, ziel, einheit, meldungen)
    stunde_id, titel, einheit_id, gruppe_id = stunde.id, stunde.title, einheit.id, ziel.gruppe.id
    await db.commit()
    await enqueue_embedding_job(stunde_id, db)
    if payload.einheit_id is None:
        await enqueue_embedding_job(einheit_id, db)
    return StundeKopiertRead(
        id=stunde_id,
        titel=titel,
        gruppe_id=gruppe_id,
        einheit_id=einheit_id,
        einheit_neu=payload.einheit_id is None,
        meldungen=kopieren.meldungen_als_dicts(meldungen),
    )


# ── POST /planning/units/{node_id}/copy (0.42) ───────────────────────────────


@router.post("/units/{node_id}/copy", response_model=EinheitKopiertRead, status_code=201)
async def copy_unit(
    node_id: UUID,
    payload: EinheitKopieren,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    """Einheit samt Stunden in eine aktuelle Gruppe desselben Fachs kopieren — ohne Termine.

    Eine Transaktion: Entweder entsteht die Einheit mit allen Stunden oder nichts. Kopiert
    werden die Stunden, die man lesen darf — als Lehrkraft der Gruppe alle, sonst die eigenen
    (wie das Archiv sie zeigt). Lesen darf die Einheit, wer Lehrkraft der Gruppe ist, wem sie
    gehört oder wer eigene Stunden darin hat.
    """
    quelle = await db.get(ContextNode, node_id)
    if quelle is None or quelle.status not in LESBAR or quelle.content_type != "unterrichtseinheit":
        raise HTTPException(status_code=404, detail="Unterrichtseinheit nicht gefunden")
    stunden = await kopieren.lesbare_stunden_der_einheit(db, quelle, user)
    try:
        await zugang_zur_stunde(quelle, user, db)
    except HTTPException:
        if not stunden:
            raise

    fach_id = quelle.subject_id
    if fach_id is None and quelle.write_scope_group_id is not None:
        alte = await db.get(Group, quelle.write_scope_group_id)
        fach_id = alte.subject_id if alte else None
    ziel = await kopieren.pruefe_ziel(db, payload.gruppe_id, fach_id, user)

    meldungen: list[kopieren.Meldung] = []
    einheit, neue = await kopieren.kopiere_einheit(db, quelle, stunden, ziel, meldungen)
    einheit_id, titel, gruppe_id = einheit.id, einheit.title, ziel.gruppe.id
    neue_ids = [s.id for s in neue]
    await db.commit()
    for nid in (einheit_id, *neue_ids):
        await enqueue_embedding_job(nid, db)
    return EinheitKopiertRead(
        id=einheit_id,
        titel=titel,
        gruppe_id=gruppe_id,
        stunden=len(neue_ids),
        meldungen=kopieren.meldungen_als_dicts(meldungen),
    )


# ── GET /planning/groups ──────────────────────────────────────────────────────


class FachKurzRead(BaseModel):
    id: int
    slug: str
    name: str
    # Bildungsplan-Kürzel, z. B. "CH", "M" — daraus baut das Obsidian-Plugin den
    # vorbelegten Ordnernamen.
    fach_code: str | None


class PlanungsgruppeRead(BaseModel):
    id: int
    # `Group.anzeigename`, wie `GroupOut.name` in `/groups/me` — nicht der rohe Name.
    name: str
    # Der selbst vergebene Anzeigename allein (oder None) — das Menü „Planung“ (0.42) nimmt
    # ihn, sonst baut es aus Fach und Klasse eine Beschriftung statt der Schulkonto-Kennung.
    display_name: str | None = None
    fach: FachKurzRead | None
    # Der tatsächliche Jahrgang, dieselbe Regel wie die Curriculum-Auswahl
    # (`groups.jahrgang.jahrgang_aus`), nicht nur die von Hand gesetzte Festlegung.
    jahrgang: int | None
    # Anzeigenamen der Quellklassen, sortiert; leer bei Kursen ohne Klassenverband.
    klassen: list[str]
    # Wie `aktuell` in `/groups/me` (`ist_aktuell`).
    aktuell: bool
    # Slots im laufenden Schuljahr (`beginn`..`ende` aus `school_year.yaml`).
    termine: int


class PlanungsgruppenRead(BaseModel):
    items: list[PlanungsgruppeRead]


@router.get("/groups", response_model=PlanungsgruppenRead)
async def list_planungsgruppen(
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    """Die Unterrichtsgruppen, in denen der Nutzer **Lehrkraft** ist — für Zugangstoken.

    Genau die Gruppen, für die `require_group_teacher` durchließe. `/groups/me` reicht
    dafür nicht: Es liefert jede Mitgliedschaft ohne `role_in_group`, vom Fach nur die
    Kennung und als Jahrgang nur die Festlegung. Das Obsidian-Plugin müsste je Kandidat
    eine Probe schicken (Plan *Unterrichtsgruppen-Liste*, G1).

    ⚠️ **Der Filter ist die Zugriffsregel** — wie bei `mein-tag`. Fällt er weg oder wird
    er gelockert, sieht die Lehrkraft fremde Gruppen. Kein Admin-Sonderfall.

    **Eine feste Zahl von Abfragen**, nicht eine je Gruppe: Gruppen mit Fach, Quellklassen,
    Belege fürs laufende Schuljahr, Termine — vier, ob zwei Gruppen oder zwanzig.
    """
    cfg = load_school_year()
    eigene = sa.select(GroupMembership.group_id).where(
        mitglied(user.sub, "teacher"),
    )
    paare = (
        await db.execute(
            sa.select(Group, Subject)
            .outerjoin(Subject, Subject.id == Group.subject_id)
            .where(Group.id.in_(eigene), Group.type == "teaching_group")
        )
    ).all()
    ids = [g.id for g, _ in paare]

    # Quellklassen aller Gruppen auf einmal: roher Name für die Jahrgangsregel (wie in
    # der Curriculum-Auflösung), Anzeigename für die Liste.
    roh: dict[int, list[str]] = {}
    anzeige: dict[int, list[str]] = {}
    if ids:
        klassengruppe = sa.orm.aliased(Group)
        for gid, name, display in (
            await db.execute(
                sa.select(
                    GroupSourceClass.group_id, klassengruppe.name, klassengruppe.display_name
                )
                .join(klassengruppe, klassengruppe.id == GroupSourceClass.class_group_id)
                .where(GroupSourceClass.group_id.in_(ids))
            )
        ).all():
            roh.setdefault(gid, []).append(name)
            anzeige.setdefault(gid, []).append(display or name)

    # Wer eine Quellklasse hat, steht schon in `roh` — dieselbe Menge, die
    # `gruppen_mit_quellklasse` lieferte, ohne eine fünfte Abfrage.
    beleg = await gruppen_mit_beleg(db, ids, cfg)
    termine: dict[int, int] = {}
    if ids:
        termine = dict(
            (
                await db.execute(
                    sa.select(LessonSlot.group_id, sa.func.count())
                    .where(
                        LessonSlot.group_id.in_(ids),
                        LessonSlot.date.between(cfg.beginn, cfg.ende),
                    )
                    .group_by(LessonSlot.group_id)
                )
            ).all()
        )

    items = [
        PlanungsgruppeRead(
            id=g.id,
            name=g.anzeigename,
            display_name=g.display_name,
            fach=(
                FachKurzRead(id=f.id, slug=f.slug, name=f.name, fach_code=f.fach_code)
                if f is not None
                else None
            ),
            jahrgang=jahrgang_aus(g, roh.get(g.id, []), schuljahr_ende=cfg.ende.year),
            klassen=sorted(anzeige.get(g.id, [])),
            aktuell=ist_aktuell(g, beleg, cfg, set(roh)),
            termine=termine.get(g.id, 0),
        )
        for g, f in paare
    ]
    items.sort(key=lambda gruppe: gruppe.name.casefold())
    return PlanungsgruppenRead(items=items)


# ── GET /planning/archive (0.42) ──────────────────────────────────────────────


class ArchivFachRead(BaseModel):
    id: int
    slug: str
    name: str
    icon: str | None
    color: str | None


class ArchivGruppeRead(BaseModel):
    id: int
    name: str
    fach: ArchivFachRead | None
    # `mitglied`: noch Lehrkraft, Gruppe nicht mehr aktuell — alles der Gruppe;
    # `eigentum`: nur die eigenen Einheiten und Stunden.
    zugang: str
    schuljahr: str | None
    einheiten: int
    stunden: int


class ArchivGruppenRead(BaseModel):
    items: list[ArchivGruppeRead]


class ArchivStundeRead(BaseModel):
    id: UUID
    titel: str
    stundenziel: str | None
    datum: date | None
    nachbereitet: bool
    archiviert: bool
    slot_id: UUID | None = None
    eigen: bool = False


class ArchivEinheitRead(BaseModel):
    id: UUID
    titel: str
    farbe: int
    schuljahr: str | None
    archiviert: bool
    stunden: list[ArchivStundeRead]
    kapitel_ersetzt: bool = False  # Kapitel aus einem ersetzten Curriculum (0.45)


class ArchivInhaltRead(BaseModel):
    gruppe: ArchivGruppeRead
    einheiten: list[ArchivEinheitRead]
    ohne_einheit: list[ArchivStundeRead]


def _archiv_fach(fach) -> ArchivFachRead | None:
    if fach is None:
        return None
    return ArchivFachRead(id=fach.id, slug=fach.slug, name=fach.name, icon=fach.icon, color=fach.color)


@router.get("/archive", response_model=ArchivGruppenRead)
async def list_archiv(
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    """Gruppen im Archiv der Planung (`app/planning/archiv.py`) — immer lesend."""
    gruppen = await archiv.archiv_gruppen(db, user)
    return ArchivGruppenRead(items=[
        ArchivGruppeRead(
            id=a.gruppe.id, name=a.gruppe.anzeigename, fach=_archiv_fach(a.fach), zugang=a.zugang,
            schuljahr=a.schuljahr, einheiten=a.einheiten, stunden=a.stunden,
        )
        for a in gruppen
    ])


@router.get("/archive/groups/{group_id}", response_model=ArchivInhaltRead)
async def get_archiv_gruppe(
    group_id: int,
    schuljahr: str | None = None,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    """Einheiten und Stunden einer Gruppe im Archiv, dazu „Stunden ohne Einheit“.

    404 ohne Zugang — ob es die Gruppe gibt, verrät die Antwort nicht.

    `?schuljahr=2026/27` zeigt nur dieses Jahr (Q, Schritt 2). Der Planer eines Kursstufenkurses
    verweist so auf das erste Jahr; die Gruppe ist dann noch aktuell und steht nicht in der
    Archivliste, der Zugang ist derselbe.
    """
    from app.planning.calendar import ist_schuljahr

    if schuljahr is not None and not ist_schuljahr(schuljahr):
        raise HTTPException(status_code=422, detail="Schuljahr in der Form 2026/27 angeben")
    gruppe = await db.get(Group, group_id)
    zugang = (
        await archiv.archiv_zugang(db, group_id, user)
        if gruppe is not None and gruppe.type == "teaching_group" else None
    )
    if zugang is None:
        raise HTTPException(status_code=404, detail="Nicht im Archiv")
    fach = await db.get(Subject, gruppe.subject_id) if gruppe.subject_id else None
    inhalt = await archiv.archiv_inhalt(db, gruppe, fach, zugang, user, schuljahr=schuljahr)
    return _inhalt_read(inhalt)


@router.get("/groups/{group_id}/inhalt", response_model=ArchivInhaltRead)
async def get_gruppen_inhalt(
    group_id: int,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    """Einheitenansicht des Planers (0.42.3): Einheiten mit Stunden, mit oder ohne Termin.

    Dieselbe Aufbereitung wie im Archiv, aber für die eigene Gruppe und nur Aktives — so
    erscheinen auch Stunden, auf die kein Termin zeigt (etwa Kopien).
    """
    gruppe = await require_group_teacher(group_id, user, db)
    fach = await db.get(Subject, gruppe.subject_id) if gruppe.subject_id else None
    inhalt = await archiv.archiv_inhalt(db, gruppe, fach, archiv.MITGLIED, user, stati=("active",))
    return _inhalt_read(inhalt)


@router.get("/groups/{group_id}/absprachen")
async def get_gruppen_absprachen(
    group_id: int,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
) -> dict:
    """Absprachen mit anderen Fächern an den Kapiteln der Einheiten (0.64, AY Teil 2, Teil B):
    je Einheit (`id`) das Kapitel und seine Absprachen samt Zeitprüfung. Nur lesend."""
    from app.context.absprachen import absprachen_der_kapitel

    gruppe = await require_group_teacher(group_id, user, db)
    fach = await db.get(Subject, gruppe.subject_id) if gruppe.subject_id else None
    inhalt = await archiv.archiv_inhalt(db, gruppe, fach, archiv.MITGLIED, user, stati=("active",))
    kapitel_je_einheit = {}
    for e in inhalt.einheiten:
        kid, _ = await _kapitel_ref(db, e.id)
        if kid is not None:
            kapitel_je_einheit[str(e.id)] = str(kid)
    daten = await absprachen_der_kapitel(db, set(kapitel_je_einheit.values()), user)
    return {ue: daten[kid] for ue, kid in kapitel_je_einheit.items() if kid in daten}


def _inhalt_read(inhalt: archiv.ArchivInhalt) -> ArchivInhaltRead:
    def stunde(s):
        return ArchivStundeRead(**s.__dict__)

    gruppe = inhalt.gruppe
    return ArchivInhaltRead(
        gruppe=ArchivGruppeRead(
            id=gruppe.id, name=gruppe.anzeigename, fach=_archiv_fach(inhalt.fach), zugang=inhalt.zugang,
            schuljahr=max((e.schuljahr for e in inhalt.einheiten if e.schuljahr), default=None),
            einheiten=len(inhalt.einheiten),
            stunden=sum(len(e.stunden) for e in inhalt.einheiten) + len(inhalt.ohne_einheit),
        ),
        einheiten=[
            ArchivEinheitRead(
                id=e.id, titel=e.titel, farbe=e.farbe, schuljahr=e.schuljahr,
                archiviert=e.archiviert, stunden=[stunde(s) for s in e.stunden],
                kapitel_ersetzt=e.kapitel_ersetzt,
            )
            for e in inhalt.einheiten
        ],
        ohne_einheit=[stunde(s) for s in inhalt.ohne_einheit],
    )


# ── GET /planning/mein-tag ────────────────────────────────────────────────────


class StundeAmTagRead(BaseModel):
    slot_id: UUID
    group_id: int
    gruppe: str
    # Für den Absprung in die Planung: die Route lautet
    # `/subjects/{slug}/groups/{id}/planner`. Ohne den Slug baut die Oberfläche einen
    # toten Link — oder muss das Fach in einer zweiten Runde nachschlagen.
    subject_slug: str | None
    # Icon und Farbe des Fachs — die Zeile trägt sie am Anfang, damit sich der Tag
    # überfliegen lässt, ohne jeden Gruppennamen zu lesen.
    subject_icon: str | None
    subject_color: str | None
    # Das Fach entscheidet mit, welcher Stundenassistent zuerst angeboten wird (0.15, F7).
    subject_id: int | None = None
    start_period: int | None
    periods: int
    stunde: str
    kategorie: str
    thema: str | None
    hat_entwurf: bool
    # Ohne die Id lässt sich der Weg in den Stundenentwurf nicht bauen.
    stunde_node_id: UUID | None
    ue_node_id: UUID | None
    ue_titel: str | None
    anpassung_noetig: bool


class TagRead(BaseModel):
    datum: date
    ist_heute: bool
    stunden: list[StundeAmTagRead]
    # Nur bei leerem Tag: warum. `wochenende` | `ferien` | `feiertag` |
    # `unterrichtsfrei` | `kein_unterricht` | `ausserhalb_schuljahr`.
    grund: str | None = None


class MeinTagRead(BaseModel):
    heute: TagRead
    naechster: TagRead | None
    # Ob die Lehrkraft überhaupt Unterrichtsgruppen hat, und ob darin geplant ist.
    # ⚠️ **Die dritte Lage.** „Heute kein Unterricht" und „noch nichts geplant" sind
    # verschiedene Auskünfte: Die erste ist eine Feststellung, die zweite eine
    # Aufforderung. Ohne diese beiden Angaben könnte die Oberfläche sie nicht trennen.
    hat_gruppen: bool
    hat_planung: bool


@router.get("/mein-tag", response_model=MeinTagRead)
async def get_mein_tag(
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    """Die eigenen Stunden für heute und den nächsten Schultag — für die Startseite.

    **Eine Abfrage, nicht eine je Gruppe.** Eine Lehrkraft hat schnell zehn Gruppen;
    zehn Rundreisen für eine Seite, die beim Anmelden sofort dastehen soll, wären die
    falsche Bauform. Gefiltert wird über die Lehrkraft-Mitgliedschaften — **nicht**
    über `require_group_teacher` je Gruppe, das gäbe es hier gar nicht zu prüfen.

    ⚠️ **Der Filter ist die Zugriffsregel.** Fällt er weg, stehen die Stunden fremder
    Kolleg:innen auf der eigenen Startseite. Ein Wächtertest hält das fest.

    Geholt werden nur die Slots **zweier Tage**, nicht das Schuljahr: Anders als beim
    „Jetzt"-Block braucht die Startseite keinen Fortschritt einer Einheit, nur den Tag.
    """
    cfg = load_school_year()
    heute = date.today()
    naechster = mein_tag_modul.naechster_schultag(heute, cfg)
    tage = [d for d in (heute, naechster) if d is not None]

    eigene = sa.select(GroupMembership.group_id).where(
        mitglied(user.sub, "teacher"),
    )
    zeilen = await db.execute(
        sa.select(
            LessonSlot, Group.name, Group.display_name,
            Subject.slug, Subject.icon, Subject.color, Subject.id,
        )
        .join(Group, Group.id == LessonSlot.group_id)
        .outerjoin(Subject, Subject.id == Group.subject_id)
        .where(LessonSlot.group_id.in_(eigene), LessonSlot.date.in_(tage))
    )
    slots: list[LessonSlot] = []
    namen: dict[int, str] = {}
    faecher: dict[int, tuple[str | None, str | None, str | None, int | None]] = {}
    for slot, name, anzeige, fach_slug, fach_icon, fach_farbe, fach_id in zeilen.all():
        slots.append(slot)
        namen[slot.group_id] = anzeige or name
        faecher[slot.group_id] = (fach_slug, fach_icon, fach_farbe, fach_id)

    auswahl = mein_tag_modul.waehle(slots, heute, cfg)

    # Einheitstitel in einer Abfrage — sonst eine je Stunde.
    ue_ids = {
        s.ue_node_id
        for tag in (auswahl.heute, auswahl.naechster)
        if tag is not None
        for s in tag.stunden
        if s.ue_node_id is not None
    }
    titel: dict[UUID, str] = {}
    if ue_ids:
        res = await db.execute(
            sa.select(ContextNode.id, ContextNode.title).where(ContextNode.id.in_(ue_ids))
        )
        titel = {nid: t for nid, t in res.all()}

    def als_tag(tag) -> TagRead:
        return TagRead(
            datum=tag.datum,
            ist_heute=tag.ist_heute,
            grund=tag.grund,
            stunden=[
                StundeAmTagRead(
                    slot_id=s.slot_id,
                    group_id=s.group_id,
                    gruppe=namen.get(s.group_id, ""),
                    subject_slug=faecher.get(s.group_id, (None, None, None, None))[0],
                    subject_icon=faecher.get(s.group_id, (None, None, None, None))[1],
                    subject_color=faecher.get(s.group_id, (None, None, None, None))[2],
                    subject_id=faecher.get(s.group_id, (None, None, None, None))[3],
                    start_period=s.start_period,
                    periods=s.periods,
                    stunde=s.stundenbezeichnung,
                    kategorie=s.kategorie,
                    thema=s.thema,
                    hat_entwurf=s.hat_entwurf,
                    stunde_node_id=s.stunde_node_id,
                    ue_node_id=s.ue_node_id,
                    ue_titel=titel.get(s.ue_node_id) if s.ue_node_id else None,
                    anpassung_noetig=s.anpassung_noetig,
                )
                for s in tag.stunden
            ],
        )

    # Zwei billige Zahlen statt einer Vermutung in der Oberfläche.
    gruppen_anzahl = await db.scalar(
        sa.select(sa.func.count()).select_from(eigene.subquery())
    )
    planung_vorhanden = await db.scalar(
        sa.select(sa.literal(True))
        .where(sa.exists(sa.select(LessonSlot.id).where(LessonSlot.group_id.in_(eigene))))
    )

    return MeinTagRead(
        heute=als_tag(auswahl.heute),
        naechster=als_tag(auswahl.naechster) if auswahl.naechster else None,
        hat_gruppen=bool(gruppen_anzahl),
        hat_planung=bool(planung_vorhanden),
    )


# ── GET /planning/mein-tag/schueler ───────────────────────────────────────────


class FachAmTagRead(BaseModel):
    """Eine Stunde, wie Schüler:innen sie sehen.

    ⚠️ **Ein eigenes Modell, kein gefiltertes.** Thema, Unterrichtseinheit und
    Stundenentwurf sind Material der Lehrkraft (`docs/user/datenschutz.md`, „Was
    Schüler:innen mitbekommen"). Sie hier wegzulassen wäre eine Zusage, die jeder
    spätere Umbau von `StundeAmTagRead` unbemerkt brechen könnte — ein Feld ergänzt,
    und es steht in beiden Antworten. Zwei getrennte Modelle können das nicht: Was
    hier nicht steht, lässt sich nicht durchreichen.
    """

    group_id: int
    # Aus Schülersicht **ist** die Unterrichtsgruppe das Fach (CLAUDE.md,
    # Fachbegriff-Tabelle). Angezeigt wird deshalb ihr Anzeigename.
    fach: str
    subject_slug: str | None
    subject_icon: str | None
    subject_color: str | None
    start_period: int | None
    periods: int
    stunde: str
    # Ein Wort oder nichts — siehe `mein_tag.SCHUELER_HINWEISE`. **Nicht** die rohe
    # Kategorie: `puffer` ist Planungsvokabular und ginge niemanden sonst etwas an.
    hinweis: str | None


class SchuelerTagRead(BaseModel):
    datum: date
    ist_heute: bool
    faecher: list[FachAmTagRead]
    grund: str | None = None


class MeinTagSchuelerRead(BaseModel):
    heute: SchuelerTagRead
    naechster: SchuelerTagRead | None
    hat_gruppen: bool


@router.get("/mein-tag/schueler", response_model=MeinTagSchuelerRead)
async def get_mein_tag_schueler(
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(get_current_user),
):
    """Die heutigen Fächer — die Startseite aus Schülersicht.

    Gleiche Auswahlregel wie bei der Lehrkraft (`mein_tag.waehle`), **anderer
    Ausschnitt**: Fach, Stunde und im Ausnahmefall ein Wort dazu. Kein Thema, kein
    Entwurf, keine Unterrichtseinheit.

    ⚠️ **Die Freigabe wird hier serverseitig gelesen, nicht in der Oberfläche.** Für die
    Fachübersicht filtert das Frontend (`myGroups.freigegebeneGruppen`) — das genügt
    dort, weil die Liste ohnehin nur Namen trägt. Hier ginge es um den **Stundenplan**
    einer nicht freigegebenen Gruppe; der hat in der Antwort nichts verloren, auch nicht
    ungenutzt im JSON. Gelesen wird `student_visible` nur im Erprobungsbetrieb
    (`STUDENT_SUBJECTS_OPT_IN`) — dieselbe Bedingung wie überall sonst.
    """
    cfg = load_school_year()
    heute = date.today()
    naechster = mein_tag_modul.naechster_schultag(heute, cfg)
    tage = [d for d in (heute, naechster) if d is not None]

    eigene = sa.select(GroupMembership.group_id).where(
        mitglied(user.sub, "student"),
    )

    bedingungen = [LessonSlot.group_id.in_(eigene), LessonSlot.date.in_(tage)]
    if settings.student_subjects_opt_in:
        bedingungen.append(Group.student_visible.is_(True))

    zeilen = await db.execute(
        sa.select(
            LessonSlot, Group.name, Group.display_name,
            Subject.slug, Subject.icon, Subject.color,
        )
        .join(Group, Group.id == LessonSlot.group_id)
        .outerjoin(Subject, Subject.id == Group.subject_id)
        .where(*bedingungen)
    )
    slots: list[LessonSlot] = []
    namen: dict[int, str] = {}
    faecher: dict[int, tuple[str | None, str | None, str | None]] = {}
    for slot, name, anzeige, fach_slug, fach_icon, fach_farbe in zeilen.all():
        slots.append(slot)
        namen[slot.group_id] = anzeige or name
        faecher[slot.group_id] = (fach_slug, fach_icon, fach_farbe)

    auswahl = mein_tag_modul.waehle(slots, heute, cfg)

    def als_tag(tag) -> SchuelerTagRead:
        return SchuelerTagRead(
            datum=tag.datum,
            ist_heute=tag.ist_heute,
            grund=tag.grund,
            faecher=[
                FachAmTagRead(
                    group_id=s.group_id,
                    fach=namen.get(s.group_id, ""),
                    subject_slug=faecher.get(s.group_id, (None, None, None))[0],
                    subject_icon=faecher.get(s.group_id, (None, None, None))[1],
                    subject_color=faecher.get(s.group_id, (None, None, None))[2],
                    start_period=s.start_period,
                    periods=s.periods,
                    stunde=s.stundenbezeichnung,
                    hinweis=s.schueler_hinweis,
                )
                for s in tag.stunden
            ],
        )

    gruppen_anzahl = await db.scalar(
        sa.select(sa.func.count()).select_from(eigene.subquery())
    )

    return MeinTagSchuelerRead(
        heute=als_tag(auswahl.heute),
        naechster=als_tag(auswahl.naechster) if auswahl.naechster else None,
        hat_gruppen=bool(gruppen_anzahl),
    )


# ── Persönlicher Ausfall (Paket 5, AP4) ───────────────────────────────────────


class AusfallRequest(BaseModel):
    datum: date
    # `gruppe` = nur diese Unterrichtsgruppe, `tag` = alle Gruppen der Lehrkraft an
    # diesem Datum. Fortbildung und Krankheit gelten nicht je Fach (Jan, 24.09.2026).
    reichweite: str = "gruppe"
    group_id: Optional[int] = None
    notiz: Optional[str] = None


class AusfallRead(BaseModel):
    betroffen: int
    slot_ids: list[UUID]
    # ⚠️ **Wie viele der Stunden etwas Geplantes trugen.** Nur dann gibt es eine
    # Entscheidung zu treffen (Inhalte entfallen · verschieben · umplanen). Ohne diese
    # Zahl fragte die Oberfläche auch nach einem leeren Tag — eine Aufgabe, die es nicht
    # gibt, und der Hinweis verlöre seine Bedeutung.
    mit_inhalt: int = 0


@router.post("/absences", response_model=AusfallRead, status_code=201)
async def ausfall_eintragen(
    payload: AusfallRequest,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    """Einen persönlichen Ausfall eintragen — für eine Gruppe oder den ganzen Tag.

    ⚠️ **Markiert, entscheidet aber nichts.** Was aus dem Ausfall folgt — Inhalte
    entfallen lassen, Stunden verschieben, umplanen —, hängt am Fach, an der Einheit und
    am Rest des Halbjahres. Das ist Arbeit der Lehrkraft; die Oberfläche bietet die drei
    Wege danach an (AP5).
    """
    try:
        ergebnis = await umplanung.ausfall_eintragen(
            db, user, datum=payload.datum, reichweite=payload.reichweite,
            group_id=payload.group_id, notiz=payload.notiz,
        )
    except umplanung.UmplanungsFehler as fehler:
        raise HTTPException(fehler.status, fehler.detail) from None
    return AusfallRead(
        betroffen=ergebnis.betroffen,
        slot_ids=ergebnis.slot_ids,
        mit_inhalt=ergebnis.mit_inhalt,
    )


@router.delete("/absences", response_model=AusfallRead)
async def ausfall_zuruecknehmen(
    # ⚠️ Als Query-Parameter, nicht als Rumpf: Ein DELETE mit Body ist zulässig, aber
    # manche Proxys entfernen ihn unterwegs — und die drei Angaben sind Skalare.
    datum: date,
    reichweite: str = "gruppe",
    group_id: Optional[int] = None,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    """Einen eingetragenen Ausfall zurücknehmen.

    ⚠️ **Nimmt alle *eigenen* Ausfälle dieses Tages mit** — auch einzeln gesetzte
    (entschieden 24.09.2026, F4). Nach dem Schreiben ist nicht mehr unterscheidbar, ob
    ein Slot über „ganzer Tag" oder einzeln markiert wurde. Die Oberfläche sagt das
    vorher; hier steht es, damit es niemand für ein Versehen hält.

    Ausfälle aus dem Stundenplan bleiben unberührt: Sie gehören dem Abgleich.
    """
    try:
        ergebnis = await umplanung.ausfall_zuruecknehmen(
            db, user, datum=datum, reichweite=reichweite, group_id=group_id,
        )
    except umplanung.UmplanungsFehler as fehler:
        raise HTTPException(fehler.status, fehler.detail) from None
    return AusfallRead(betroffen=ergebnis.betroffen, slot_ids=ergebnis.slot_ids)


# ── Hinweise aus dem Stundenplan (Päckchen F, Schritt 5) ──────────────────────


class StundenplanHinweisRead(BaseModel):
    art: str
    slot_id: UUID
    datum: date
    start_period: int
    text: str
    ziel_id: Optional[UUID] = None
    ziel_datum: Optional[date] = None
    ziel_start_period: Optional[int] = None
    zurueck_moeglich: bool = False
    bleiben_moeglich: bool = False


@router.get("/groups/{group_id}/stundenplan-hinweise", response_model=list[StundenplanHinweisRead])
async def stundenplan_hinweise_lesen(
    group_id: int,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    """Was der Stundenplan-Abgleich in dieser Gruppe gemeldet hat und noch offen ist."""
    from app.planning.hinweise import stundenplan_hinweise

    await require_group_teacher(group_id, user, db)
    slots = (
        await db.execute(
            sa.select(LessonSlot).where(LessonSlot.group_id == group_id, im_schuljahr())
        )
    ).scalars().all()
    return [
        StundenplanHinweisRead(
            art=h.art, slot_id=h.slot_id, datum=h.datum, start_period=h.start_period,
            text=h.text, ziel_id=h.ziel_id, ziel_datum=h.ziel_datum,
            ziel_start_period=h.ziel_start_period,
            zurueck_moeglich=h.zurueck_moeglich, bleiben_moeglich=h.bleiben_moeglich,
        )
        for h in stundenplan_hinweise(slots)
    ]
