"""UP-6 Schritt 2: Typisierte Plan-Operationen + atomarer Executor.

Der Verschiebe-Assistent (UP-6 Schritt 3) und spätere UI-Bulk-Aktionen wenden eine
Liste typisierter Operationen an. Validierung ist all-or-nothing: schlägt eine Prüfung
fehl, wird **nichts** geschrieben (Fehlerliste zurück). Andernfalls: ein Snapshot
(`reason='reflow'`) davor, dann alle Operationen in **einer** Transaktion.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from itertools import takewhile
from typing import Annotated, Literal, Union
from uuid import UUID

import sqlalchemy as sa
from pydantic import BaseModel, Field, TypeAdapter
from sqlalchemy.ext.asyncio import AsyncSession

from app.context.embedding import eingabe_ohne_aliase, enqueue_embedding_job, vektor_veraltet
from app.planning.ausfall import AUSFALL, setze_kategorie
from app.planning.jetzt import NICHT_GEHALTEN
from app.db.models import ContextNode, LessonSlot, ParkedLessonContent
from app.planning.einordnung import ordne_entwurf_ein
from app.planning.material_edges import synchronisiere_materialkanten
from app.planning.reflow_service import _is_fixpunkt
from app.planning.snapshots import create_snapshot
from app.planning import zuordnung

VALID_KATEGORIEN: frozenset[str] = frozenset(
    {"unterricht", "pruefung", "puffer", "ausfall", "vertretung"}
)


# ── Operationstypen (Discriminated Union über 'op') ──────────────────────────


class MoveContent(BaseModel):
    op: Literal["move_content"]
    from_slot_id: UUID
    to_slot_id: UUID


class UnparkContent(BaseModel):
    """Geparkten Inhalt zurück in die Jahresplanung holen (AP3, 22.09.2026).

    Der Gegenweg zum Umhängen: Was beim Wechsel des Wochenmusters keinen Termin fand,
    liegt auf dem Parkplatz (`ParkedLessonContent`). Von dort kommt es entweder hierüber
    zurück — auf einen freien Termin — oder es wird durch Kürzen aufgesaugt
    (`transfer_phases`, `shorten_phase`, `strike_phase`) und danach verworfen.

    **Nur auf einen leeren Termin.** Slot und Inhalt stehen 1:1; auf einen belegten
    abzulegen überschriebe den einen mit dem anderen, und das kaskadiert.
    """

    op: Literal["unpark_content"]
    parkplatz_id: UUID
    to_slot_id: UUID


class SwapContent(BaseModel):
    op: Literal["swap_content"]
    slot_a: UUID
    slot_b: UUID


class SetTopic(BaseModel):
    op: Literal["set_topic"]
    slot_id: UUID
    thema: str | None = None


class SetUnit(BaseModel):
    op: Literal["set_unit"]
    slot_id: UUID
    unit_node_id: UUID | None = None


class SetCategory(BaseModel):
    op: Literal["set_category"]
    slot_id: UUID
    kategorie: str


class CancelLesson(BaseModel):
    """Ein Termin fällt aus (0.15, Päckchen A Schritt 8).

    ⚠️ **Gemessen, dann gebaut.** Bis 0.15 hieß „diese Stunde fällt aus" für das Modell
    `set_category{…,'ausfall'}` — und soll der Stoff weiter, zusätzlich `move_content`. In 15
    Läufen (11.10.2026) verschob es einmal nur und ließ den Quelltermin `unterricht`, dreimal
    setzte es `puffer` — beides zählt weiter als gehaltene Stunde. Eine Operation, die nach
    der Handlung heißt, statt nach dem Feld, das sie setzt; `set_category` nimmt `ausfall`
    seitdem nicht mehr an — ein Weg, nicht zwei.

    Ohne `nachruecken` bleiben Thema, Einheit und Entwurf am Termin (zur Nachvollziehbarkeit,
    wie beim Ausfall aus der Planungsansicht). **`nachruecken`** (Jan, 11.10.2026, nach
    Messung 2): Der Inhalt und alle folgenden Unterrichtsstunden rücken eins weiter, bis
    zum ersten freien Termin — die Regeln in `_nachrueck_kette`. „Fällt aus, alles eins nach
    hinten" waren bis dahin bis zu elf Operationen; in Messung 2 reichten die Runden dafür
    nicht, und der Ausfall blieb liegen.
    """

    op: Literal["cancel_lesson"]
    slot_id: UUID
    nachruecken: bool = False


class MarkNeedsAdjustment(BaseModel):
    op: Literal["mark_needs_adjustment"]
    slot_id: UUID
    value: bool = True


class TransferPhases(BaseModel):
    op: Literal["transfer_phases"]
    from_lesson_id: UUID
    to_lesson_id: UUID
    phase_ids: list[str]


class ShortenPhase(BaseModel):
    op: Literal["shorten_phase"]
    lesson_id: UUID
    phase_id: str
    dauer_min: int = Field(..., ge=1, le=480)


class StrikePhase(BaseModel):
    op: Literal["strike_phase"]
    lesson_id: UUID
    phase_id: str


PlanOperation = Annotated[
    Union[
        MoveContent, SwapContent, SetTopic, SetUnit, SetCategory, CancelLesson,
        MarkNeedsAdjustment, TransferPhases, ShortenPhase, StrikePhase,
        UnparkContent,
    ],
    Field(discriminator="op"),
]

_OPS_ADAPTER: TypeAdapter[list[PlanOperation]] = TypeAdapter(list[PlanOperation])


def parse_operations(raw: list[dict]) -> list[PlanOperation]:
    """Parst rohe Dicts in typisierte Operationen (wirft pydantic ValidationError)."""
    return _OPS_ADAPTER.validate_python(raw)


@dataclass
class ExecutionResult:
    applied: int
    errors: list[str] = field(default_factory=list)
    snapshot_id: str | None = None
    # ⚠️ **Hinweise sind keine Fehler.** Die Operationen bleiben angewandt; sie gehen
    # nur ans Modell zurück, damit es nachbessern kann, und stehen im Verlauf.
    hinweise: list[str] = field(default_factory=list)


# ── Helpers ──────────────────────────────────────────────────────────────────


def _has_content(slot: LessonSlot) -> bool:
    return bool(slot.ue_node_id or slot.stunde_node_id or slot.thema)


def _slot_ids(op: BaseModel) -> list[UUID]:
    return [getattr(op, f) for f in ("from_slot_id", "to_slot_id", "slot_a", "slot_b", "slot_id")
            if getattr(op, f, None) is not None]


def _lesson_ids(op: BaseModel) -> list[UUID]:
    return [getattr(op, f) for f in ("from_lesson_id", "to_lesson_id", "lesson_id")
            if getattr(op, f, None) is not None]


async def _validate(
    db: AsyncSession, group_id: int, ops: list[PlanOperation],
    slots: dict[UUID, LessonSlot], lessons: dict[UUID, ContextNode],
    parked: dict[UUID, ParkedLessonContent] | None = None,
) -> list[str]:
    errors: list[str] = []

    def slot_ok(sid: UUID, ctx: str) -> LessonSlot | None:
        s = slots.get(sid)
        if s is None:
            errors.append(f"{ctx}: Slot {sid} gehört nicht zur Gruppe")
        return s

    # Simulierte Belegung für move/swap (Reihenfolge berücksichtigt).
    occ = {sid: _has_content(s) for sid, s in slots.items()}

    for i, op in enumerate(ops):
        ctx = f"op[{i}] {op.op}"
        for sid in _slot_ids(op):
            s = slot_ok(sid, ctx)
            if s is not None and s.pinned:
                errors.append(f"{ctx}: Slot {sid} ist gepinnt (unantastbar)")
        for lid in _lesson_ids(op):
            if lid not in lessons:
                errors.append(f"{ctx}: Stunde {lid} nicht gefunden")

        if isinstance(op, MoveContent):
            src, dst = slots.get(op.from_slot_id), slots.get(op.to_slot_id)
            if dst is not None and dst.kategorie in NICHT_GEHALTEN:
                errors.append(f"{ctx}: Ziel ist ausgefallen oder verlegt — nimmt keinen Inhalt auf")
            if dst is not None and occ.get(op.to_slot_id):
                errors.append(f"{ctx}: Ziel-Slot ist belegt")
            if src is not None and not occ.get(op.from_slot_id):
                errors.append(f"{ctx}: Quell-Slot hat keinen Inhalt")
            if src is not None and dst is not None:
                occ[op.from_slot_id] = False
                occ[op.to_slot_id] = True
        elif isinstance(op, SwapContent):
            a, b = slots.get(op.slot_a), slots.get(op.slot_b)
            for s, other in ((a, b), (b, a)):
                if s is not None and s.kategorie in NICHT_GEHALTEN and other is not None and occ.get(other.id):
                    errors.append(f"{ctx}: Ausfall-Slot {s.id} nimmt keinen Inhalt auf")
            if a is not None and b is not None:
                occ[op.slot_a], occ[op.slot_b] = occ.get(op.slot_b), occ.get(op.slot_a)
        elif isinstance(op, SetUnit):
            s = slots.get(op.slot_id)
            if s is not None and s.kategorie in NICHT_GEHALTEN and op.unit_node_id is not None:
                errors.append(f"{ctx}: Ausfall-Slot nimmt keine UE auf")
            # Die ID kommt vom Modell — nur Einheiten dieser Gruppe (`zuordnung.py`).
            fehler = await zuordnung.fehler_fuer(db, group_id, "ue_node_id", op.unit_node_id)
            if fehler:
                errors.append(f"{ctx}: {fehler}")
        elif isinstance(op, SetTopic):
            s = slots.get(op.slot_id)
            if s is not None and s.kategorie in NICHT_GEHALTEN and op.thema:
                errors.append(f"{ctx}: Ausfall-Slot nimmt kein Thema auf")
        elif isinstance(op, CancelLesson):
            s = slots.get(op.slot_id)
            if op.nachruecken and s is not None and occ.get(op.slot_id):
                kette, grenze = _nachrueck_kette(s, slots.values(), lambda x: bool(occ.get(x.id)))
                if kette is None:
                    bis = (f"vor dem Fixpunkt am {grenze.date:%d.%m.%Y}" if grenze is not None
                           else "bis zum Halbjahresende")
                    errors.append(
                        f"{ctx}: Nachrücken geht nicht — {bis} ist kein Termin frei, der Stoff "
                        "fiele hinten heraus. Erst Platz schaffen (Thema streichen, Stunden "
                        "zusammenlegen) oder ohne nachruecken eintragen und selbst verteilen."
                    )
                else:
                    occ[op.slot_id] = False
                    occ[kette[-1].id] = True
        elif isinstance(op, SetCategory):
            if op.kategorie == AUSFALL:
                errors.append(f"{ctx}: Einen Ausfall trägt cancel_lesson{{slot_id}} ein, nicht set_category.")
            elif op.kategorie not in VALID_KATEGORIEN:
                errors.append(f"{ctx}: ungültige Kategorie {op.kategorie!r}")
        elif isinstance(op, UnparkContent):
            eintrag = (parked or {}).get(op.parkplatz_id)
            if eintrag is None:
                errors.append(f"{ctx}: Parkplatz-Eintrag {op.parkplatz_id} nicht gefunden")
            dst = slots.get(op.to_slot_id)
            if dst is not None and dst.kategorie in NICHT_GEHALTEN:
                errors.append(f"{ctx}: Ziel ist ausgefallen oder verlegt — nimmt keinen Inhalt auf")
            if dst is not None and occ.get(op.to_slot_id):
                # E10: Sonst überschreibt der eine Inhalt den anderen, und das kaskadiert.
                # Mit Datum, weil beim Umplanen aus dem Parkplatz genau der Termin die
                # Auskunft ist, die zur nächsten Wahl führt.
                errors.append(f"{ctx}: Der Termin am {dst.date} ist belegt")
            if dst is not None:
                occ[op.to_slot_id] = True
        elif isinstance(op, (ShortenPhase, StrikePhase, TransferPhases)):
            _validate_phase_op(op, lessons, errors, ctx)

    return errors


def _phase_ids(lesson: ContextNode | None) -> set[str]:
    if lesson is None:
        return set()
    return {str(p.get("id")) for p in (lesson.metadata_ or {}).get("phasen", [])}


def _validate_phase_op(op, lessons, errors, ctx):
    if isinstance(op, TransferPhases):
        src = lessons.get(op.from_lesson_id)
        have = _phase_ids(src)
        for pid in op.phase_ids:
            if pid not in have:
                errors.append(f"{ctx}: Phase {pid} nicht in Quellstunde")
    else:  # Shorten/Strike
        lesson = lessons.get(op.lesson_id)
        if lesson is not None and op.phase_id not in _phase_ids(lesson):
            errors.append(f"{ctx}: Phase {op.phase_id} nicht in Stunde")


# ── Anwenden ─────────────────────────────────────────────────────────────────


def _apply_move(src: LessonSlot, dst: LessonSlot) -> None:
    dst.ue_node_id, dst.stunde_node_id, dst.thema = src.ue_node_id, src.stunde_node_id, src.thema
    src.ue_node_id = src.stunde_node_id = src.thema = None
    src.anpassung_noetig = False


def _nachrueck_kette(
    quelle: LessonSlot, slots, belegt,
) -> tuple[list[LessonSlot] | None, LessonSlot | None]:
    """Über welche Termine der Inhalt eines ausfallenden Termins eins weiter rückt.

    Die Regeln sind die des Verschiebe-Assistenten (`config/prompts/verschiebe_assistent.md`):

    * **Fenster:** nach der Quelle, im selben Halbjahr, **bis vor den nächsten Fixpunkt**
      (gepinnt oder Prüfung, `_is_fixpunkt` — dieselbe Grenze wie `get_reflow_context`).
      Stoff rutscht nicht hinter eine Klassenarbeit.
    * **Mit rücken nur Unterrichtsstunden.** Ausfall, Vertretung und belegte Puffer bleiben,
      wie sie sind.
    * **Die Kette endet am ersten freien Termin** — einer leeren Unterrichtsstunde oder einem
      leeren Puffer; den verbraucht das Nachrücken (`_ruecke_nach`).

    Liefert ``(kette, None)`` mit der Quelle vorn und dem freien Termin hinten — oder
    ``(None, grenze)``, wenn vor dem Fixpunkt ``grenze`` (``None``: Halbjahresende) nichts
    frei ist. ``belegt``: Hat der Termin Inhalt? (Die Prüfung rechnet mit der simulierten
    Belegung des Stapels, das Anwenden mit dem Stand.)

    ⚠️ **Kein Parkplatz für den Überhang.** Umhängen parkt, was übrig bleibt; hier hieße das
    nach „Rückgängig" denselben Inhalt doppelt — der Snapshot kennt den Parkplatz nicht.
    """
    def schluessel(s: LessonSlot):
        return (s.date, s.start_period or 0)

    kette = [quelle]
    # **Das Halbjahr endet am ersten späteren Termin eines anderen Halbjahrs** (Q, 22.12.2026).
    # `halbjahr` ist nur 1 oder 2; ein Kursstufenkurs hat zwei erste Halbjahre in zwei
    # Schuljahren. Bis Q zählten alle späteren Termine mit gleicher Nummer — aus dem zweiten
    # Halbjahr heraus also auch das erste des nächsten Schuljahrs.
    folgende = list(takewhile(
        lambda s: s.halbjahr == quelle.halbjahr,
        sorted((s for s in slots if schluessel(s) > schluessel(quelle)), key=schluessel),
    ))
    for s in folgende:
        if _is_fixpunkt(s):
            return None, s
        if s.kategorie == "unterricht" or (s.kategorie == "puffer" and not belegt(s)):
            kette.append(s)
            if not belegt(s):
                return kette, None
    return None, None


def _ruecke_nach(kette: list[LessonSlot]) -> list[str]:
    """Rückt den Inhalt entlang der Kette eins weiter — vom Ende her, jedes Ziel ist dann leer.

    Ein verbrauchter Puffer wird Unterricht. Landet ein **Entwurf** in einem Termin anderer
    Länge (Doppel- statt Einzelstunde), markiert „Anpassung nötig" ihn — eine 90′-Planung
    passt nicht stillschweigend in 45 Minuten. Die Hinweise sagen dem Modell, was geschah:
    In Messung 1 meldete es „alles nach hinten verschoben", als das Thema noch am Ausfall stand.
    """
    anpassen = []
    puffer = kette[-1] if kette[-1].kategorie == "puffer" else None
    for vorher, ziel in reversed(list(zip(kette, kette[1:]))):
        markiert = vorher.anpassung_noetig
        _apply_move(vorher, ziel)
        if ziel.kategorie == "puffer":
            setze_kategorie(ziel, "unterricht", herkunft="assistent")
        if ziel.stunde_node_id is not None and ziel.periods != vorher.periods:
            anpassen.append(ziel)
        ziel.anpassung_noetig = markiert or ziel in anpassen
    hinweise = [
        f"Nachgerückt: {' → '.join(f'{s.date:%d.%m.}' for s in kette)} — "
        f"{len(kette) - 1} Termin(e) eins weiter; der letzte war frei."
    ]
    if puffer is not None:
        hinweise.append(f"Der Puffer am {puffer.date:%d.%m.} ist dabei verbraucht — jetzt Unterricht.")
    if anpassen:
        hinweise.append(
            "Entwurf in einem Termin anderer Länge, als „Anpassung nötig“ markiert: "
            + ", ".join(f"{s.date:%d.%m.} ({s.periods} Std.)" for s in anpassen)
        )
    return hinweise


def _apply_swap(a: LessonSlot, b: LessonSlot) -> None:
    a.ue_node_id, b.ue_node_id = b.ue_node_id, a.ue_node_id
    a.stunde_node_id, b.stunde_node_id = b.stunde_node_id, a.stunde_node_id
    a.thema, b.thema = b.thema, a.thema


def _mutate_phases(lesson: ContextNode, fn) -> None:
    meta = dict(lesson.metadata_ or {})
    # ⚠️ Jede Phase **kopieren**, bevor `fn` sie ändert. Bis 0.13 änderte `fn` die
    # gespeicherten Dicts an Ort und Stelle — dieselben Objekte, die SQLAlchemy als
    # „alten Wert" hält. Alt und neu waren damit gleich, es wurde kein UPDATE
    # geschrieben, und der nächste Ladevorgang holte den alten Stand zurück: Streichen
    # und Kürzen durch den Assistenten meldeten Erfolg und hinterließen nichts
    # (gemessen 03.10.2026 in zwei Sitzungen). `_apply_transfer` kopiert schon so.
    meta["phasen"] = fn([dict(p) if isinstance(p, dict) else p for p in meta.get("phasen", [])])
    lesson.metadata_ = meta


def _apply_transfer(src: ContextNode, dst: ContextNode, phase_ids: list[str]) -> None:
    src_meta = dict(src.metadata_ or {})
    src_phasen = list(src_meta.get("phasen", []))
    moved = [dict(p) for p in src_phasen if str(p.get("id")) in phase_ids]
    for p in moved:
        p["status"] = "geplant"
        p["uebertrag_von"] = str(src.id)
    # An den Anfang der Folgestunde.
    dst_meta = dict(dst.metadata_ or {})
    dst_meta["phasen"] = moved + list(dst_meta.get("phasen", []))
    # refs_offen der Quelle als refs der Zielstunde mitführen (dedupliziert) — **so, wie sie
    # in der Quelle stehen**. Bis 0.17 wurde jeder als `{"node_id", "typ": "ik"}` übertragen:
    # ein Begriff stand danach als Kompetenz da, und jeder Eintrag ohne Titel zeigte in der
    # Leiste seine Kennung. Nur ein offener ref, der in der Quelle fehlt, bleibt beim alten Rest.
    src_offen = list(src_meta.get("refs_offen", []))
    if src_offen:
        existing = {str(r.get("node_id")) for r in dst_meta.get("refs", [])}
        quelle = {str(r.get("node_id")): r for r in src_meta.get("refs", []) if isinstance(r, dict)}
        carried = [
            dict(quelle.get(str(nid)) or {"node_id": str(nid), "typ": "ik"})
            for nid in src_offen if str(nid) not in existing
        ]
        dst_meta["refs"] = list(dst_meta.get("refs", [])) + carried
        src_meta["refs_offen"] = []
    # Übertragene Phasen aus der Quelle entfernen.
    src_meta["phasen"] = [p for p in src_phasen if str(p.get("id")) not in phase_ids]
    src.metadata_ = src_meta
    dst.metadata_ = dst_meta


async def apply_operations(
    db: AsyncSession, group_id: int, ops: list[PlanOperation], *,
    summary: str, created_by: str | None = None,
) -> ExecutionResult:
    """Validiert und wendet die Operationen atomar an (Snapshot davor)."""
    slot_ids = {sid for op in ops for sid in _slot_ids(op)}
    lesson_ids = {lid for op in ops for lid in _lesson_ids(op)}

    # Nachrücken berührt Termine, die keine Operation nennt — dann alle der Gruppe.
    welche = (
        LessonSlot.group_id == group_id
        if any(isinstance(op, CancelLesson) and op.nachruecken for op in ops)
        else sa.and_(LessonSlot.group_id == group_id, LessonSlot.id.in_(slot_ids or {None}))
    )
    slots = {s.id: s for s in (await db.execute(sa.select(LessonSlot).where(welche))).scalars().all()}
    lessons = {
        n.id: n
        for n in (
            await db.execute(
                sa.select(ContextNode).where(ContextNode.id.in_(lesson_ids or {None}))
            )
        ).scalars().all()
    }

    parkplatz_ids = {op.parkplatz_id for op in ops if isinstance(op, UnparkContent)}
    parked = {
        e.id: e
        for e in (
            await db.execute(
                sa.select(ParkedLessonContent).where(
                    ParkedLessonContent.group_id == group_id,
                    ParkedLessonContent.id.in_(parkplatz_ids or {None}),
                )
            )
        ).scalars().all()
    }

    errors = await _validate(db, group_id, ops, slots, lessons, parked)
    if errors:
        return ExecutionResult(applied=0, errors=errors)

    snap = await create_snapshot(db, group_id, reason="reflow", label=summary, created_by=created_by)
    # Eine Übertragung trägt offene `refs` in die Zielstunde — die stehen in ihrem Vektor.
    vektor_vorher = {
        lid: eingabe_ohne_aliase(n) for lid, n in lessons.items()
        if n.content_type == "unterrichtsstunde"
    }

    nachrueck_hinweise: list[str] = []
    for op in ops:
        if isinstance(op, MoveContent):
            _apply_move(slots[op.from_slot_id], slots[op.to_slot_id])
        elif isinstance(op, SwapContent):
            _apply_swap(slots[op.slot_a], slots[op.slot_b])
        elif isinstance(op, SetTopic):
            slots[op.slot_id].thema = op.thema
        elif isinstance(op, SetUnit):
            slots[op.slot_id].ue_node_id = op.unit_node_id
            await ordne_entwurf_ein(db, slots[op.slot_id])
        elif isinstance(op, SetCategory):
            # ⚠️ **Die Herkunft wandert mit der Kategorie.** Setzt der Assistent einen
            # Ausfall, gehört er nicht dem Stundenplan — sonst überschriebe der nächste
            # Abgleich ihn lautlos. Verlässt der Slot den Ausfall wieder, müssen die
            # Angaben weg: Ein zurückgebliebenes `ausfall_vorher` führte beim nächsten
            # Zurücknehmen auf eine Kategorie, die niemand gesetzt hat.
            setze_kategorie(slots[op.slot_id], op.kategorie, herkunft="assistent")
        elif isinstance(op, CancelLesson):
            quelle = slots[op.slot_id]
            setze_kategorie(quelle, AUSFALL, herkunft="assistent")
            if op.nachruecken and _has_content(quelle):
                kette, _ = _nachrueck_kette(quelle, slots.values(), _has_content)
                nachrueck_hinweise += _ruecke_nach(kette) if kette else [
                    f"Am {quelle.date:%d.%m.} ist nichts nachgerückt — kein freier Termin mehr."]
        elif isinstance(op, MarkNeedsAdjustment):
            slots[op.slot_id].anpassung_noetig = op.value
        elif isinstance(op, UnparkContent):
            eintrag, ziel = parked[op.parkplatz_id], slots[op.to_slot_id]
            ziel.ue_node_id = eintrag.ue_node_id
            ziel.stunde_node_id = eintrag.stunde_node_id
            ziel.thema = eintrag.thema
            await ordne_entwurf_ein(db, ziel)
            # Der Termin ist ein anderer als der ursprüngliche — was dort geplant war,
            # passt nicht ungeprüft. Denselben Marker setzt das Umhängen selbst.
            ziel.anpassung_noetig = True
            await db.delete(eintrag)
        elif isinstance(op, TransferPhases):
            _apply_transfer(lessons[op.from_lesson_id], lessons[op.to_lesson_id], op.phase_ids)
        elif isinstance(op, ShortenPhase):
            def _shorten(phasen, _op=op):
                for p in phasen:
                    if str(p.get("id")) == _op.phase_id:
                        p["dauer_min"], p["kuerzung"] = _op.dauer_min, True
                return phasen
            _mutate_phases(lessons[op.lesson_id], _shorten)
        elif isinstance(op, StrikePhase):
            def _strike(phasen, _op=op):
                for p in phasen:
                    if str(p.get("id")) == _op.phase_id:
                        p["status"], p["kuerzung"] = "gestrichen", True
                return phasen
            _mutate_phases(lessons[op.lesson_id], _strike)

    # Materialkanten für **alle** beteiligten Stunden nachziehen, nicht nur für die
    # der phasenverändernden Operationen. `TransferPhases` betrifft zwei Knoten
    # (Quelle verliert, Ziel gewinnt), und eine künftige Operation, die Material
    # anfasst, ist damit von vornherein abgedeckt — der Abgleich ist ohnehin
    # ein No-op, wenn sich nichts geändert hat.
    for lesson in lessons.values():
        await synchronisiere_materialkanten(db, lesson.id, lesson.metadata_)

    hinweise = nachrueck_hinweise + await _pruefe_halben_umzug(db, group_id, ops)

    veraltet = [lid for lid, vorher in vektor_vorher.items() if vektor_veraltet(lessons[lid], vorher)]
    await db.commit()
    for lid in veraltet:
        await enqueue_embedding_job(lid, db)
    return ExecutionResult(
        applied=len(ops), errors=[], snapshot_id=str(snap.id), hinweise=hinweise
    )


async def _pruefe_halben_umzug(
    db: AsyncSession, group_id: int, ops: list[PlanOperation]
) -> list[str]:
    """Meldet, wenn ein `set_topic` den Inhalt zerrissen hat.

    ⚠️ **Der Fall, der das nötig machte** (beobachtet 24.09.2026): Nach „Stunden
    verschieben" stand am Zieltermin nur das Thema — Unterrichtseinheit und
    Stundenentwurf blieben am ausgefallenen Termin. Das Modell hatte `set_topic` gewählt,
    wo `move_content` gemeint war. Verboten war es nicht, und niemand merkte es: Die
    Lehrkraft sah die Stunde am neuen Termin stehen und konnte sie dort nicht bearbeiten.

    **Eine bessere Werkzeugbeschreibung macht das unwahrscheinlicher, nicht unmöglich.**
    Diese Prüfung sorgt dafür, dass das Ergebnis nicht *unbemerkt* bleibt.

    Bewusst eng geschnitten: „Ein ausgefallener Termin trägt noch Inhalt" allein ist der
    **Normalfall** direkt nach einem Ausfall — die Zuordnung bleibt für die
    Nachvollziehbarkeit erhalten. Ein Hinweis darauf wäre Rauschen und entwertete die
    Fälle, die zählen. Gemeldet wird nur die Kombination: ein `set_topic` **und** ein
    ausgefallener Termin mit demselben Thema, der Einheit oder Entwurf noch hält.
    """
    themen = {
        (op.thema or "").strip()
        for op in ops
        if isinstance(op, SetTopic) and (op.thema or "").strip()
    }
    if not themen:
        return []

    # ⚠️ **Eigene Abfrage, nicht die geladenen Slots.** `apply_operations` lädt nur, was
    # die Operationen **nennen** — der zurückgebliebene Quelltermin steht gerade nicht
    # darin, denn das `set_topic` betraf ja das Ziel. Der erste Entwurf dieser Prüfung
    # sah deshalb nie etwas und meldete nie etwas; der Test war rot, und zu Recht.
    zurueckgeblieben = [
        s for s in (
            await db.execute(
                sa.select(LessonSlot).where(
                    LessonSlot.group_id == group_id,
                    LessonSlot.kategorie.in_(NICHT_GEHALTEN),
                )
            )
        ).scalars().all()
        if (s.thema or "").strip() in themen
        and (s.ue_node_id is not None or s.stunde_node_id is not None)
    ]
    if not zurueckgeblieben:
        return []
    return [
        f"Am ausgefallenen Termin {s.date} bleiben Unterrichtseinheit bzw. "
        f"Stundenentwurf von \u201e{(s.thema or '').strip()}\u201c zurück — `set_topic` "
        "hat nur die Überschrift gesetzt. Für eine Verlegung ist `move_content` "
        "richtig: Es nimmt Thema, Einheit und Entwurf mit."
        for s in zurueckgeblieben
    ]
