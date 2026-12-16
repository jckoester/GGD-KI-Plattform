"""Jahresverlaufspläne der Fachschaften (Päckchen BD, Schritt 4): Lesen, Rechte, Darstellung.

Ein Verlaufsplan ist ein `ContextNode` vom Typ `verlaufsplan` — je Fach (`subject_id`),
Jahrgangsstufe (`min_grade` = `max_grade`) und Schuljahr (`metadata.schuljahr`), höchstens einer
(Index `uq_context_nodes_verlaufsplan`, Alembic 0114). Seine Abschnitte stehen in
`metadata.abschnitte` als Reihenfolge und Dauer; die Daten rechnet
:mod:`app.planning.verlaufsplan_zeit` aus dem Kalender **seines** Schuljahrs
(:func:`app.planning.calendar.kalender_fuer`).

**Rechte** (BD F7, F8, F11):

- Lesen: alle Lehrkräfte und Admins. Schüler:innen bekommen die Endpunkte nicht (sie sind
  `teacher`/`admin`); der Knoten selbst ist `school` wie ein Curriculum (Jan, 25.11.2026).
- Anlegen, Bearbeiten, Beschließen, Löschen: die Fachschaft des Fachs und Admins —
  :func:`app.context.curriculum_entwurf.darf_entwurf_bearbeiten`, dieselbe Regel wie für
  Curriculum-Entwürfe. Beschließen darf jede Lehrkraft der Fachschaft (F8, Jan 25.11.2026).
- **Vergangene Schuljahre sind nur lesbar** (Archiv, F10).

Geschrieben wird nur über die Endpunkte in `verlaufsplan_router.py`. Der allgemeine PATCH-Weg
weist den Typ ab (:data:`EIGENE_WEGE`), sonst kämen Abschnitte ungeprüft in die Datenbank.
"""
from __future__ import annotations

from datetime import date
from typing import Optional
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.context.curriculum_entwurf import ENTWURF, darf_entwurf_bearbeiten
from app.context.curriculum_rahmen import stufen
from app.db.models import ContextEdge, ContextNode, Group, Subject
from app.planning.calendar import kalender_fuer, load_school_year
from app.planning.verlaufsplan_zeit import Planlage, lage

TYP = "verlaufsplan"
BESCHLOSSEN = "active"
#: Pläne, die es gibt (Entwurf oder beschlossen) — gelöschte nicht.
LESBAR = (ENTWURF, BESCHLOSSEN)
#: Planungsart (Schritt 7, Jan 25.11.2026): Abschnitte nennen Lernsequenzen (Vorgabe) oder Kapitel.
SEQUENZ, KAPITEL = "sequenz", "kapitel"
PLANUNGSARTEN = (SEQUENZ, KAPITEL)
#: Feld der Abschnitte je Planungsart, und welcher Knotentyp darin steht.
BEZUGSFELD = {SEQUENZ: "sequenz_ids", KAPITEL: "kapitel_ids"}
BEZUGSTYP = {SEQUENZ: "lernsequenz", KAPITEL: "kapitel"}
#: Typen, die nur ihre eigenen Endpunkte schreiben — der allgemeine PATCH-Weg weist sie ab.
EIGENE_WEGE = frozenset({TYP})


#: Variante (BJ, Alembic 0125): Name und Standardkennzeichen eines Plans. Bis Schritt 3 gibt es nur
#: die Standardvariante; sie trägt alle Pläne, die vor 0125 entstanden sind.
STANDARD_VARIANTE = "Standard"
STANDARD_META = {"variante": STANDARD_VARIANTE, "standard": True}


def titel(fach_name: str, stufe: int, schuljahr: str, variante: str, standard: bool) -> str:
    """Der Titel eines Plans: die Variante steht nur dabei, wenn sie nicht die Standardvariante ist."""
    basis = f"Jahresverlaufsplan {fach_name} Kl. {stufe} {schuljahr}"
    return basis if standard else f"{basis} ({variante})"


EIGENER_WEG = "Jahresverlaufspläne bearbeitest du in ihrer eigenen Ansicht in der Bibliothek."


#: Weitere Typen ohne allgemeinen Schreibweg, je mit ihrer Meldung. Hilfe-Abschnitte (BI, 0.69)
#: schreibt nur der Abgleich beim Start; eine Änderung hier überschriebe das nächste Update.
FREMDE_EIGENE_WEGE = {
    "hilfe_abschnitt": "Hilfe-Abschnitte kommen aus den Hilfeseiten und lassen sich hier nicht ändern.",
}


def pruefe_eigener_weg(content_type: str | None) -> None:
    """422 für die allgemeinen Schreibwege (Anlegen, PATCH, Verwalten, Kopieren, Löschen):
    Abschnitte, Status und Kanten des Plans prüft nur `verlaufsplan_router.py`. Dasselbe Tor
    sperrt die Typen aus :data:`FREMDE_EIGENE_WEGE`."""
    from fastapi import HTTPException

    if content_type in EIGENE_WEGE:
        raise HTTPException(status_code=422, detail=EIGENER_WEG)
    if content_type in FREMDE_EIGENE_WEGE:
        raise HTTPException(status_code=422, detail=FREMDE_EIGENE_WEGE[content_type])


def planungsart(plan_oder_meta) -> str:
    """Planungsart eines Plans. Pläne ohne Angabe stammen von vor Schritt 7 und nennen Kapitel."""
    meta = plan_oder_meta.metadata_ if isinstance(plan_oder_meta, ContextNode) else plan_oder_meta
    art = (meta or {}).get("planungsart")
    return art if art in PLANUNGSARTEN else KAPITEL


def aktuelles_schuljahr() -> str:
    return load_school_year().schuljahr


def ist_archiviert(plan: ContextNode) -> bool:
    """Ein Plan eines vergangenen Schuljahrs: nur noch lesbar (F10).

    „2025/26“ < „2026/27“ gilt auch als Zeichenkette — das Format ist fest (`ist_schuljahr`).
    """
    return (plan.metadata_ or {}).get("schuljahr", "") < aktuelles_schuljahr()


async def darf_bearbeiten(db: AsyncSession, plan_oder_fach, user) -> bool:
    fach = plan_oder_fach.subject_id if isinstance(plan_oder_fach, ContextNode) else plan_oder_fach
    return await darf_entwurf_bearbeiten(db, fach, user)


async def fachschaftsgruppe(db: AsyncSession, subject_id: int) -> Optional[int]:
    """Die erste Fachschaftsgruppe des Fachs — `write_scope_group_id` wie beim Import.

    Geschrieben wird trotzdem nach :func:`darf_bearbeiten` (jede Fachschaftsgruppe des Fachs);
    die Gruppe am Knoten ist nur der Pflichtwert des Scopes `subject`.
    """
    return (await db.execute(
        sa.select(Group.id).where(Group.type == "subject_department", Group.subject_id == subject_id)
        .order_by(Group.id).limit(1)
    )).scalar_one_or_none()


async def lade(db: AsyncSession, plan_id: UUID) -> Optional[ContextNode]:
    plan = await db.get(ContextNode, plan_id)
    if plan is None or plan.content_type != TYP or plan.status not in LESBAR:
        return None
    return plan


async def satz(db: AsyncSession, plan: ContextNode) -> list[ContextNode]:
    """Alle Varianten des Plans: Fach, Stufe und Schuljahr gleich (Päckchen BJ, F4). Der Beschluss
    gilt für den ganzen Satz, nicht je Variante."""
    meta = plan.metadata_ or {}
    return list((await db.execute(
        sa.select(ContextNode).where(
            ContextNode.content_type == TYP, ContextNode.status.in_(LESBAR),
            ContextNode.subject_id == plan.subject_id, ContextNode.min_grade == plan.min_grade,
            ContextNode.metadata_["schuljahr"].as_string() == meta.get("schuljahr"),
        ).order_by(ContextNode.created_at)
    )).scalars().all())


async def satz_zuruecksetzen(db: AsyncSession, plan: ContextNode) -> None:
    """Hat der Satz mehrere Varianten und ist beschlossen, geht er zurück auf Entwurf (F4): nach
    jeder Änderung an einer Variante oder dem Anlegen einer neuen. Ein einzelner Plan bleibt beim
    Beschluss (F8)."""
    satz_ = await satz(db, plan)
    if len(satz_) < 2:
        return
    for p in satz_:
        if p.status == BESCHLOSSEN:
            p.status = ENTWURF
            p.metadata_ = {k: v for k, v in (p.metadata_ or {}).items() if k != "beschlossen_am"}


# ── Curriculum der Stufe ──────────────────────────────────────────────────────


async def curricula_der_stufe(db: AsyncSession, subject_id: int, stufe: int) -> list[dict]:
    """Die veröffentlichten Curricula des Fachs, die diese Stufe umfassen, mit ihren Kapiteln
    samt Lernsequenzen und den Wochenstunden der Stufe (`rahmen.wochenstunden`).

    Ein Band-Curriculum (7/8) gilt für beide Stufen; seine Kapitel stehen dann in beiden Plänen
    zur Wahl, und `band` sagt es dazu (BD F6).
    """
    curricula = (await db.execute(
        sa.select(ContextNode).where(
            ContextNode.content_type == "curriculum", ContextNode.status == "active",
            ContextNode.subject_id == subject_id,
            sa.or_(ContextNode.min_grade.is_(None), ContextNode.min_grade <= stufe),
            sa.or_(ContextNode.max_grade.is_(None), ContextNode.max_grade >= stufe),
        ).order_by(ContextNode.title)
    )).scalars().all()
    aus = []
    for cur in curricula:
        kapitel = (await db.execute(
            sa.select(ContextNode)
            .join(ContextEdge, ContextEdge.from_node_id == ContextNode.id)
            .where(ContextEdge.to_node_id == cur.id, ContextEdge.relation == "part_of",
                   ContextNode.content_type == "kapitel", ContextNode.status == "active")
            .order_by(ContextNode.metadata_["reihenfolge"].as_integer().nullslast(), ContextNode.title)
        )).scalars().all()
        sequenzen = await _sequenzen_je_kapitel(db, [k.id for k in kapitel])
        meta = cur.metadata_ or {}
        ws = ((meta.get("rahmen") or {}).get("wochenstunden") or {}).get(str(stufe))
        band = stufen(meta.get("jahrgangsstufe")) or (
            list(range(cur.min_grade, cur.max_grade + 1)) if cur.min_grade and cur.max_grade else [])
        aus.append({
            "id": str(cur.id), "titel": cur.title, "wochenstunden": ws,
            "band": len(band) > 1,
            "kapitel": [{"id": str(k.id), "titel": k.title, "std": _std((k.metadata_ or {}).get("std")),
                         "sequenzen": sequenzen.get(k.id, [])}
                        for k in kapitel],
        })
    return aus


async def _sequenzen_je_kapitel(db: AsyncSession, kapitel_ids: list[UUID]) -> dict[UUID, list[dict]]:
    """Die aktiven Lernsequenzen je Kapitel, in der Reihenfolge des Curriculums."""
    if not kapitel_ids:
        return {}
    zeilen = (await db.execute(
        sa.select(ContextEdge.to_node_id, ContextNode)
        .join(ContextNode, ContextNode.id == ContextEdge.from_node_id)
        .where(ContextEdge.to_node_id.in_(kapitel_ids), ContextEdge.relation == "part_of",
               ContextNode.content_type == "lernsequenz", ContextNode.status == "active")
        .order_by(ContextNode.metadata_["reihenfolge"].as_integer().nullslast(), ContextNode.title)
    )).all()
    aus: dict[UUID, list[dict]] = {}
    for kap_id, ls in zeilen:
        aus.setdefault(kap_id, []).append(
            {"id": str(ls.id), "titel": ls.title, "std": _std((ls.metadata_ or {}).get("std"))})
    return aus


def _std(wert) -> Optional[int]:
    try:
        return int(wert) if wert not in (None, "") else None
    except (TypeError, ValueError):
        return None


# ── Kanten auf Sequenzen oder Kapitel ─────────────────────────────────────────


async def bezugskanten_abgleichen(db: AsyncSession, plan: ContextNode) -> None:
    """`references` vom Plan auf jede genannte Sequenz bzw. jedes Kapitel — je nach Planungsart —,
    und nur auf diese (für BE und die Rückwege aus dem Curriculum). Unbekannte IDs bekommen keine
    Kante; sie bleiben im Plan stehen und erscheinen in der Bilanz als fremde Einheit."""
    art = planungsart(plan)
    feld = BEZUGSFELD[art]
    gewollt = {UUID(k) for a in (plan.metadata_ or {}).get("abschnitte", []) for k in a.get(feld) or []}
    if gewollt:
        gewollt = set((await db.execute(
            sa.select(ContextNode.id).where(ContextNode.id.in_(gewollt), ContextNode.content_type == BEZUGSTYP[art])
        )).scalars())
    vorhanden = {e.to_node_id: e for e in (await db.execute(
        sa.select(ContextEdge).where(ContextEdge.from_node_id == plan.id, ContextEdge.relation == "references")
    )).scalars()}
    for ziel, kante in vorhanden.items():
        if ziel not in gewollt:
            await db.delete(kante)
    for ziel in gewollt - vorhanden.keys():
        db.add(ContextEdge(from_node_id=plan.id, to_node_id=ziel, relation="references"))


# ── Planungsart wechseln (Schritt 7) ──────────────────────────────────────────


async def kapitel_der_sequenzen(db: AsyncSession, ids: set[str]) -> dict[str, str]:
    """Zu jeder Lernsequenz ihr Kapitel (`part_of`)."""
    if not ids:
        return {}
    zeilen = await db.execute(
        sa.select(ContextEdge.from_node_id, ContextEdge.to_node_id)
        .join(ContextNode, ContextNode.id == ContextEdge.to_node_id)
        .where(ContextEdge.from_node_id.in_([UUID(i) for i in ids]), ContextEdge.relation == "part_of",
               ContextNode.content_type == "kapitel"))
    return {str(s): str(k) for s, k in zeilen}


async def sequenzen_der_kapitel(db: AsyncSession, ids: set[str]) -> dict[str, list[str]]:
    """Zu jedem Kapitel seine aktiven Lernsequenzen, in Reihenfolge."""
    je = await _sequenzen_je_kapitel(db, [UUID(i) for i in ids])
    return {str(k): [s["id"] for s in liste] for k, liste in je.items()}


def umrechnen(abschnitte: list[dict], nach: str, *, kapitel_von: dict[str, str],
              sequenzen_von: dict[str, list[str]]) -> list[dict]:
    """Abschnitte auf die andere Planungsart umstellen (Jan, 25.11.2026: Wechsel erlaubt).

    - nach `kapitel`: jede Sequenz wird zu ihrem Kapitel, ohne Doppel — verlustfrei.
    - nach `sequenz`: jedes Kapitel wird zu allen seinen Sequenzen.

    Das Feld der alten Art bleibt stehen; es gilt nur das der Planungsart. Ein Zurückwechseln
    liest dann wieder das alte Feld nicht, sondern rechnet neu — die Abschnitte könnten sich
    seither geändert haben.
    """
    aus = []
    for a in abschnitte:
        if nach == KAPITEL:
            ids = [kapitel_von[s] for s in a.get("sequenz_ids") or [] if s in kapitel_von]
            aus.append({**a, "kapitel_ids": list(dict.fromkeys(ids))})
        else:
            ids = [s for k in a.get("kapitel_ids") or [] for s in sequenzen_von.get(k, [])]
            aus.append({**a, "sequenz_ids": list(dict.fromkeys(ids))})
    return aus


# ── Aus einem anderen Schuljahr übernehmen (Schritt 6) ────────────────────────


def _norm(t: Optional[str]) -> str:
    return (t or "").strip().casefold()


def bezuege_abbilden(abschnitte: list[dict], curricula: list[dict], art: str = KAPITEL,
                     titel_alt: Optional[dict[str, str]] = None,
                     kapitel_alt: Optional[dict[str, str]] = None) -> tuple[list[dict], int]:
    """Die Kapitel bzw. Sequenzen eines alten Plans auf die Curricula von heute legen (Schritte 6, 7).

    Was noch im veröffentlichten Curriculum der Stufe steht, bleibt. Hat das Curriculum inzwischen
    eine neue Fassung (neue Knoten), findet es sich über den **gleichen Titel** wieder — nur bei
    genau einem Treffer, sonst wäre es geraten. Der Rest fällt weg und wird gezählt, damit die
    Oberfläche es sagen kann.

    Sequenzen heißen oft gleich („Einführung“, „Wiederholung“). Deshalb zuerst unter dem
    gleichnamigen Kapitel suchen (`kapitel_alt`: Titel des alten Kapitels je Sequenz), erst dann
    im ganzen Curriculum.
    """
    feld = BEZUGSFELD[art]
    titel_alt = titel_alt or {}
    kapitel_alt = kapitel_alt or {}
    if art == SEQUENZ:
        einheiten = [(sq, k["titel"]) for c in curricula for k in c["kapitel"] for sq in k.get("sequenzen") or []]
    else:
        einheiten = [(k, None) for c in curricula for k in c["kapitel"]]
    heute = {e["id"] for e, _ in einheiten}
    nach_titel: dict[str, list[str]] = {}
    nach_kapitel_titel: dict[tuple[str, str], list[str]] = {}
    for e, kap in einheiten:
        nach_titel.setdefault(_norm(e["titel"]), []).append(e["id"])
        if kap is not None:
            nach_kapitel_titel.setdefault((_norm(kap), _norm(e["titel"])), []).append(e["id"])

    entfallen = 0
    aus = []
    for a in abschnitte:
        ids = []
        for eid in a.get(feld) or []:
            eid = str(eid)
            if eid in heute:
                ids.append(eid)
                continue
            titel = _norm(titel_alt.get(eid))
            treffer = []
            if titel and eid in kapitel_alt:
                treffer = nach_kapitel_titel.get((_norm(kapitel_alt[eid]), titel), [])
            if len(treffer) != 1 and titel:
                treffer = nach_titel.get(titel, [])
            if len(treffer) == 1:
                ids.append(treffer[0])
            else:
                entfallen += 1
        aus.append({**a, feld: list(dict.fromkeys(ids))})
    return aus, entfallen


def kapitel_abbilden(abschnitte: list[dict], curricula: list[dict],
                     titel_alt: Optional[dict[str, str]] = None) -> tuple[list[dict], int]:
    """Kapitelgenau: :func:`bezuege_abbilden` für Kapitel."""
    return bezuege_abbilden(abschnitte, curricula, KAPITEL, titel_alt)


async def knotentitel(db: AsyncSession, ids: set[str], typ: str) -> dict[str, str]:
    """Titel von Kapiteln oder Sequenzen eines alten Plans — auch archivierter, für die
    Zuordnung per Titel."""
    if not ids:
        return {}
    zeilen = await db.execute(sa.select(ContextNode.id, ContextNode.title).where(
        ContextNode.id.in_([UUID(i) for i in ids]), ContextNode.content_type == typ))
    return {str(i): t for i, t in zeilen}


async def kapiteltitel_der_sequenzen(db: AsyncSession, ids: set[str]) -> dict[str, str]:
    """Zu jeder (auch archivierten) Sequenz der Titel ihres Kapitels."""
    eltern = await kapitel_der_sequenzen(db, ids)
    titel = await knotentitel(db, set(eltern.values()), "kapitel")
    return {s: titel[k] for s, k in eltern.items() if k in titel}


# ── Darstellung ───────────────────────────────────────────────────────────────


def _lage_dict(p: Planlage) -> dict:
    return {
        "unterrichtswochen": p.unterrichtswochen, "belegt": p.belegt, "frei": p.frei,
        "ueberhang": p.ueberhang,
        "abschnitte": [{
            "id": a.id, "nr": a.nr, "wochen": a.wochen, "von_woche": a.von_woche, "bis_woche": a.bis_woche,
            "beginn": a.beginn, "ende": a.ende, "ueber_ferien": a.ueber_ferien, "vor_ferien": a.vor_ferien,
            "halbjahreswechsel": a.halbjahreswechsel, "ausserhalb": a.ausserhalb, "stunden": a.stunden,
            "lang": a.lang, "puffer": a.puffer,
        } for a in p.abschnitte],
        "puffer_wochen": p.puffer_wochen,
        "ferienabschnitte": [{"von_woche": f.von_woche, "bis_woche": f.bis_woche, "wochen": f.wochen,
                              "endet_mit": f.endet_mit} for f in p.ferienabschnitte],
        "kapitel": [{"kapitel_id": k.kapitel_id, "titel": k.titel, "soll": k.soll, "geplant": k.geplant,
                     "wochen": k.wochen,
                     "sequenzen": [{"sequenz_id": x.sequenz_id, "titel": x.titel, "soll": x.soll,
                                    "geplant": x.geplant, "wochen": x.wochen} for x in k.sequenzen]}
                    for k in p.kapitel],
        "kapitel_ohne_abschnitt": p.kapitel_ohne_abschnitt,
        "sequenzen_ohne_abschnitt": p.sequenzen_ohne_abschnitt,
        # Ablaufleiste (zweiter Durchgang)
        "wochen": [{"nr": w.index, "montag": w.montag} for w in p.wochen],
        "ferien": [{"name": m.name, "von": m.von, "bis": m.bis, "nach_woche": m.nach_woche} for m in p.ferien],
        "halbjahr_ab_woche": p.halbjahr_ab_woche,
    }


def kurz(plan: ContextNode, fach: Optional[Subject]) -> dict:
    meta = plan.metadata_ or {}
    return {
        "id": plan.id, "titel": plan.title, "subject_id": plan.subject_id,
        "fach": fach.name if fach else None, "stufe": plan.min_grade,
        "schuljahr": meta.get("schuljahr"), "status": plan.status,
        "variante": meta.get("variante"), "standard": meta.get("standard") is True,
        "beschlossen_am": meta.get("beschlossen_am"),
        "wochen": sum(int(a.get("wochen") or 0) for a in meta.get("abschnitte", [])),
        "planungsart": planungsart(meta),
        "archiviert": ist_archiviert(plan), "updated_at": plan.updated_at,
    }


async def voll(db: AsyncSession, plan: ContextNode, user) -> dict:
    """Der Plan mit Lage im Kalender, Curriculum der Stufe und den Rechten der Person."""
    meta = plan.metadata_ or {}
    fach = await db.get(Subject, plan.subject_id) if plan.subject_id else None
    curricula = await curricula_der_stufe(db, plan.subject_id, plan.min_grade) if plan.subject_id else []
    kapitel = [k for c in curricula for k in c["kapitel"]]
    wochenstunden = next((c["wochenstunden"] for c in curricula if c["wochenstunden"]), None)
    cfg = kalender_fuer(meta.get("schuljahr", ""))
    archiviert = ist_archiviert(plan)
    schreiben = not archiviert and await darf_bearbeiten(db, plan, user)
    return {
        **kurz(plan, fach),
        "abschnitte": meta.get("abschnitte", []),
        "curricula": curricula,
        "wochenstunden": wochenstunden,
        # Ohne Kalender des Schuljahrs nur Wochen, keine Daten
        "kalender_fehlt": cfg is None,
        "lage": _lage_dict(lage(meta.get("abschnitte", []), cfg, wochenstunden=wochenstunden, kapitel=kapitel,
                        planungsart=planungsart(meta)))
        if cfg else None,
        "varianten": [{"id": p.id, "variante": (p.metadata_ or {}).get("variante"),
                       "standard": (p.metadata_ or {}).get("standard") is True, "status": p.status}
                      for p in await satz(db, plan)],
        "darf_bearbeiten": schreiben,
        "darf_beschliessen": schreiben and plan.status == ENTWURF,
        # Übernehmen in ein späteres Schuljahr geht auch aus dem Archiv (F10, Schritt 6)
        "darf_uebernehmen": await darf_bearbeiten(db, plan, user),
        "aktuelles_schuljahr": aktuelles_schuljahr(),
        "absprachen": await _absprachen_der_kapitel(db, curricula, user, mit_pruefung=not archiviert),
    }


async def _absprachen_der_kapitel(db: AsyncSession, curricula: list[dict], user, *, mit_pruefung: bool) -> dict:
    """Absprachen mit anderen Fächern je Kapitel der Curricula dieser Stufe (0.64, AY Teil 2, Teil B),
    mit dem Ergebnis der Zeitprüfung — die rechnet mit den Plänen des **laufenden** Schuljahrs,
    deshalb ohne Prüfung bei archivierten Plänen."""
    from app.context.absprachen import absprachen_des_curriculums

    aus: dict = {}
    for c in curricula:
        node = await db.get(ContextNode, UUID(c["id"]))
        if node is None:
            continue
        for kid, k in (await absprachen_des_curriculums(db, node, user))["kapitel"].items():
            if not (k["eigene"] or k["von_aussen"]):
                continue
            if not mit_pruefung:
                for a in (*k["eigene"], *k["von_aussen"]):
                    a.pop("pruefung", None)
            aus[kid] = k
    return aus


def heute() -> date:
    return date.today()


# ── Für Programme: kompakt (BD Teil B, Schritt 6) ─────────────────────────────

NICHT_MEHR_IM_CURRICULUM = "nicht mehr im Curriculum"


def _iso(d) -> Optional[str]:
    return d.isoformat() if isinstance(d, date) else d


def kompakt(v: dict, *, titel_alt: dict[str, str] | None = None,
            kapitel_alt: dict[str, str] | None = None) -> dict:
    """Der Plan aus :func:`voll` für ein KI-Programm (MCP `verlaufsplan_lesen`, später der
    Jahresplan-Assistent): Abschnitte mit Wochen, Daten, Ferien und Bezügen **als Titel mit
    Kennung**, die Stundenbilanz je Kapitel und was noch fehlt. Ohne Rechte, Curricula-Baum,
    Ablaufleiste und Personenangaben — rein, ohne Datenbank.

    `titel_alt` (ID → Titel) und `kapitel_alt` (Sequenz → Titel ihres Kapitels) tragen die Titel
    von Bezügen, die nicht mehr im veröffentlichten Curriculum stehen (frühere Fassung, Archiv) —
    sonst sähe ein Programm bei einem Plan aus dem Vorjahr nur Kennungen. Solche Bezüge tragen
    `nicht_mehr_im_curriculum: true` (:func:`alte_titel` holt beides)."""
    titel_alt = titel_alt or {}
    kapitel_alt = kapitel_alt or {}
    titel: dict[str, str] = {}
    kapitel_von: dict[str, str] = {}
    for c in v.get("curricula") or []:
        for k in c.get("kapitel") or []:
            titel[str(k["id"])] = k["titel"]
            for s in k.get("sequenzen") or []:
                titel[str(s["id"])] = s["titel"]
                kapitel_von[str(s["id"])] = str(k["id"])

    def t(i) -> str:
        return titel.get(str(i)) or titel_alt.get(str(i)) or NICHT_MEHR_IM_CURRICULUM

    def bezug(i, **mehr) -> dict:
        aus = {"id": str(i), "titel": t(i), **mehr}
        if str(i) not in titel:
            aus["nicht_mehr_im_curriculum"] = True
        return aus

    art = v.get("planungsart") or KAPITEL
    lage = v.get("lage")
    lagen = (lage or {}).get("abschnitte") or []
    abschnitte = []
    for i, a in enumerate(v.get("abschnitte") or []):
        lg = lagen[i] if i < len(lagen) else {}
        eintrag: dict = {"nr": i + 1, "titel": a.get("titel") or "", "wochen": a.get("wochen")}
        if a.get("puffer"):
            eintrag["puffer"] = True
        elif art == SEQUENZ:
            eintrag["lernsequenzen"] = [
                bezug(s, kapitel=t(kapitel_von[str(s)]) if str(s) in kapitel_von
                      else kapitel_alt.get(str(s), NICHT_MEHR_IM_CURRICULUM))
                for s in a.get("sequenz_ids") or []]
        else:
            eintrag["kapitel"] = [bezug(k) for k in a.get("kapitel_ids") or []]
        if lg:
            eintrag.update({"von_woche": lg.get("von_woche"), "bis_woche": lg.get("bis_woche"),
                            "beginn": _iso(lg.get("beginn")), "ende": _iso(lg.get("ende"))})
            for feld in ("ueber_ferien", "vor_ferien", "halbjahreswechsel", "ausserhalb"):
                if lg.get(feld):
                    eintrag[feld] = lg[feld]
        if (a.get("notiz") or "").strip():
            eintrag["notiz"] = a["notiz"].strip()
        abschnitte.append(eintrag)

    aus = {
        "verlaufsplan_id": str(v["id"]), "titel": v.get("titel"), "fach": v.get("fach"), "stufe": v.get("stufe"),
        "schuljahr": v.get("schuljahr"), "status": "entwurf" if v.get("status") == ENTWURF else "beschlossen",
        "beschlossen_am": v.get("beschlossen_am"), "archiviert": v.get("archiviert", False),
        "planungsart": "sequenzgenau" if art == SEQUENZ else "kapitelgenau",
        "variante": v.get("variante"), "standard": bool(v.get("standard")),
        "varianten": [{"verlaufsplan_id": str(x["id"]), "variante": x["variante"], "standard": bool(x["standard"]),
                       "status": "entwurf" if x["status"] == ENTWURF else "beschlossen"}
                      for x in v.get("varianten") or []],
        "wochenstunden": v.get("wochenstunden"), "abschnitte": abschnitte,
        # Ein Band-Curriculum (7/8): „Soll“ gilt fürs ganze Band (wie `VerlaufsplanBilanz`)
        "band": any(c.get("band") for c in v.get("curricula") or []),
    }
    if lage is None:
        aus["hinweis"] = "Für dieses Schuljahr liegt der Kalender der Schule noch nicht vor; nur Wochen, keine Daten."
        return aus
    aus.update({
        "unterrichtswochen": lage.get("unterrichtswochen"), "verplant": lage.get("belegt"),
        "frei": lage.get("frei"), "nach_schuljahresende": lage.get("ueberhang"),
        "puffer_wochen": lage.get("puffer_wochen"),
        "ferien": [{"name": f["name"], "von": _iso(f["von"]), "bis": _iso(f["bis"]), "nach_woche": f["nach_woche"]}
                   for f in lage.get("ferien") or []],
        "halbjahr_ab_woche": lage.get("halbjahr_ab_woche"),
        "bilanz": [_bilanzzeile(k, art, titel, t) for k in lage.get("kapitel") or []],
        "kapitel_ohne_abschnitt": [t(k) for k in lage.get("kapitel_ohne_abschnitt") or []],
    })
    if art == SEQUENZ:
        aus["lernsequenzen_ohne_abschnitt"] = [t(s) for s in lage.get("sequenzen_ohne_abschnitt") or []]
    return aus


def _bilanzzeile(k: dict, art: str, titel: dict, t) -> dict:
    """Eine Zeile der Bilanz. Bei sequenzgenauer Planung hängt `_sequenzbilanz` Sequenzen, die in
    keinem Kapitel des Curriculums stehen, einzeln an (`kapitel_id` = Kennung der Sequenz) — für
    ein Programm heißen sie dann auch so."""
    kid = str(k["kapitel_id"])
    werte = {"soll_stunden": k.get("soll"), "geplant_stunden": k.get("geplant"), "wochen": k.get("wochen")}
    if art == SEQUENZ and not k.get("titel") and kid not in titel:
        return {"lernsequenz": t(kid), "lernsequenz_id": kid, "nicht_mehr_im_curriculum": True, **werte}
    zeile = {"kapitel": k.get("titel") or t(kid), "kapitel_id": kid, **werte}
    if kid not in titel:
        zeile["nicht_mehr_im_curriculum"] = True
    return zeile


async def alte_titel(db: AsyncSession, v: dict) -> tuple[dict[str, str], dict[str, str]]:
    """Titel der Bezüge eines Plans, die nicht im veröffentlichten Curriculum stehen, für
    :func:`kompakt`: (ID → Titel, Sequenz → Titel ihres Kapitels). Liest auch archivierte Knoten."""
    bekannt = {str(k["id"]) for c in v.get("curricula") or [] for k in c.get("kapitel") or []} | {
        str(s["id"]) for c in v.get("curricula") or [] for k in c.get("kapitel") or [] for s in k.get("sequenzen") or []}
    art = v.get("planungsart") or KAPITEL
    feld = BEZUGSFELD[art]
    ids = {str(x) for a in v.get("abschnitte") or [] for x in a.get(feld) or []}
    ids |= {str(k["kapitel_id"]) for k in ((v.get("lage") or {}).get("kapitel") or [])}
    fremd = ids - bekannt
    if not fremd:
        return {}, {}
    titel = {**await knotentitel(db, fremd, "kapitel"), **await knotentitel(db, fremd, "lernsequenz")}
    kapitel = await kapiteltitel_der_sequenzen(db, fremd) if art == SEQUENZ else {}
    return titel, kapitel
