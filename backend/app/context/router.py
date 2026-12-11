"""CRUD-API für context_nodes.

Minimalimplementierung für KS-Phase-1 und -2-Tests.
Sichtbarkeitsfilter werden in KS-Phase-3 um group_memberships-Prüfung erweitert.
"""

import io
import logging
import re
from datetime import date, datetime, timedelta, timezone
from uuid import UUID

from fastapi import (
    APIRouter, BackgroundTasks, Depends, File, HTTPException, Query, Response, UploadFile,
)
from sqlalchemy import and_, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

import sqlalchemy as sa

from sqlalchemy.exc import IntegrityError
from pydantic import BaseModel, Field, field_validator

from app.auth.dependencies import get_current_user, require_any_role, require_role
from app.auth.jwt import JwtPayload
from app.context.leitlinien import LEITLINIEN_TYPEN, pruefe_leitlinie
from app.context.schemas import (
    ContextAnchorCreate,
    ContextAnchorRead,
    ContextEdgeRead,
    ContextEdgeCreate,
    ContextNodeCreate,
    ContextNodeRead,
    ContextNodeUpdate,
    ContextNodeTitleUpdate,
    NeighborhoodResponse,
    ArchivedReferenceRead,
    ContextNodeCopyRequest,
    NodeReferenzRead,
    BausteinVerwalten,
    EinsatzortRead,
    AufmerksamkeitRead,
    FachabschnittRead,
    MeinBausteinRead,
    MeineBausteineRead,
    ChatContextNodeAdd,
    ChatContextNodeRead,
    anzeige_felder,
    ContextSearchRequest,
    SearchEnvelope,
    CurriculumRead,
    CurriculumMetaUpdate,
    BegriffeAufloesenAnfrage,
    QuerverweisRead,
    QuerverweiseAnfrage,
    CurriculumDraftConfirmed,
    CurriculumCreate,
    FachplanTreeRead,
    BandRead,
    LeitideeRead,
    IkKompetenzRead,
    PkGruppeRead,
    PkKompetenzRead,
    DateiErgebnisRead,
    FachbegriffImportBericht,
    KollisionRead,
    KollisionsZeileRead,
    ZielZaehlung,
)
from app.context.verlaufsplan import pruefe_eigener_weg
from app.context.curriculum_entwurf import (
    CURRICULUM_TYPEN, ENTWURF, LESBARE_STATUS, darf_entwurf_bearbeiten, darf_entwurf_lesen, darf_loeschen, darf_schreiben,
    darf_veroeffentlichen, erbe_entwurf, fachvorsitz_zugeordnet, pruefe_anlegen, pruefe_entwurf_bearbeiten,
    pruefe_entwurf_lesen,
    pruefe_kante, pruefe_kein_zurueckholen, pruefe_nur_als_ganzes, pruefe_statuswechsel, schreibrecht, wer_veroeffentlicht,
)

#: 403 am Curriculum (0.45): Mit Fachvorsitz-Gruppe ändern Veröffentlichtes nur Vorsitz und Admins.
_NUR_VORSITZ = ("Keine Berechtigung zum Bearbeiten dieses Curriculums. Für Änderungen an einem "
                "veröffentlichten Curriculum: „Als Entwurf kopieren“.")
from app.context import aliase as aliase_modul
from app.context import fachbegriffe_kollision
from app.context.editions import BP_STATUS_CURRICULUM, KUENFTIG, aktive_bp_version, gilt_ab_schuljahr
from app.context.embedding import (
    eingabe_mit_aliasen,
    enqueue_embedding_job,
    vektor_veraltet_mit_aliasen,
)
from app.context.grades import parse_grade_band
from app.context.meine_bausteine import (
    herkunft,
    lade_einsatzorte,
    lade_meine_bausteine,
    zaehle_aufmerksamkeit,
)
from app.context.metadata import validate_node_content, validate_node_metadata
from app.context.scope_gruppen import pruefe_scopes
from app.context.taxonomy import (
    validate_content_type,
    validate_unterrichtsstunde_metadata,
)
from app.context.retrieval import VALID_SCOPE_ANCHOR_TYPES
from app.context.filters import Knotenfilter, wende_an
from app.context.visibility import read_scope_clause
from app.preferences.service import anzeige_limit
from app.planning.schemas import BEGRIFF_TYPEN
from app.db.models import (
    Assistant,
    AssistantContextAnchor,
    ChatContextNode,
    ContextEdge,
    ContextNode,
    Conversation,
    Group,
    GroupMembership,
    Subject,
)
from app.db.session import get_db
from app.auth.vorschau import eigenes_zaehlt, mitglied

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/context", tags=["context"])

_TEACHER_OR_ADMIN = require_any_role(["teacher", "admin"])


async def _check_anchor_permission(
    assistant_id: int,
    db: AsyncSession,
    current_user: JwtPayload,
) -> Assistant:
    """Laedt den Assistenten und prueft Schreibrecht (Eigentuemer oder Admin)."""
    assistant = await db.get(Assistant, assistant_id)
    if assistant is None:
        raise HTTPException(status_code=404, detail="Assistent nicht gefunden")
    if "admin" not in current_user.roles and (
        assistant.created_by != current_user.sub or not eigenes_zaehlt(current_user.sub)
    ):
        raise HTTPException(status_code=403, detail="Keine Berechtigung")
    return assistant


async def _check_write_permission(
    node: ContextNode, user: JwtPayload, db: AsyncSession
) -> None:
    """403 wenn weder Admin noch Owner noch Gruppen-Lehrkraft (bei write_scope='group')
    noch Fachschaft (bei write_scope='subject').

    ⚠️ **Die Fachschaft fehlte hier bis 0.15.1.** Import und Editor vergeben für
    Fachschaftsgut `write_scope = subject`; geprüft wurde aber nur `group`. Ändern konnten
    die Begriffe einer Fachschaft damit nur Admins — wer selbst Admin ist, bemerkte es nie.
    """
    # Curriculum, Kapitel, Lernsequenz (0.45): eine eigene Regel (`curriculum_entwurf.schreibrecht`)
    # — Entwurf für die Fachschaft, Veröffentlichtes mit Fachvorsitz-Gruppe nur für den Vorsitz.
    # Vor allen anderen Zweigen: Weder Eigentum noch der allgemeine Fachschaftszweig umgehen sie.
    if node.content_type in CURRICULUM_TYPEN:
        if node.status == ENTWURF:
            await pruefe_entwurf_bearbeiten(db, node.subject_id, user)  # 404/403 (0.52)
        if not await darf_schreiben(db, node.status, node.subject_id, user):
            raise HTTPException(status_code=403, detail=_NUR_VORSITZ)
        return
    if "admin" in user.roles:
        return
    if node.owner_pseudonym == user.sub and eigenes_zaehlt(user.sub):
        return
    if (
        node.write_scope == "subject"
        and node.subject_id is not None
        and "teacher" in user.roles
    ):
        from app.context.service import fachschafts_faecher

        if node.subject_id in await fachschafts_faecher(db, user.sub):
            return
    if (
        node.write_scope in ("group", "group_teachers")
        and node.write_scope_group_id is not None
        and "teacher" in user.roles
    ):
        result = await db.execute(
            sa.select(sa.literal(1)).where(
                GroupMembership.group_id == node.write_scope_group_id,
                mitglied(user.sub, "teacher"),
            )
        )
        if result.scalar_one_or_none() is not None:
            return
    raise HTTPException(status_code=403, detail="Keine Berechtigung")


async def _check_read_permission(
    node: ContextNode, user: JwtPayload, db: AsyncSession
) -> None:
    """403 wenn der Knoten für die Nutzer:in nicht lesbar ist.

    `private` → **nur** Owner (auch Admins sehen fremde private Knoten NICHT — konsistent mit
    dem Listen-Filter `_read_scope_clause`); `group` → nur Gruppenmitglieder (Admin ausgenommen);
    `subject`/`school`/`global` → für alle eingeloggten Nutzer:innen lesbar. (Vorher prüfte der
    Lesepfad **nur** `private` → fremde group-Knoten waren per UUID lesbar/kopierbar — Audit #1.)
    """
    # Entwürfe lesen seit 0.52 alle Lehrkräfte (AZ; bis dahin nur die Fachschaft) — vor dem
    # Eigentum: Die direkte Adresse, die Umgebung und das Kopieren eines Knotens gehen alle hier
    # durch. Wer kopiert, braucht danach das Bearbeitungsrecht.
    if node.status == ENTWURF:
        pruefe_entwurf_lesen(user)
        return
    # Eigentum zählt in der Vorschau nicht (0.29) — wie in `read_scope_clause`.
    if node.owner_pseudonym == user.sub and eigenes_zaehlt(user.sub):
        return
    # Privat ist owner-only — bewusst VOR der Admin-Ausnahme, damit Admins fremde private
    # Knoten nicht lesen können (deckt sich mit `_read_scope_clause`, das private ausschließt).
    if node.read_scope == "private":
        raise HTTPException(status_code=403, detail="Keine Berechtigung")
    if "admin" in user.roles:
        return
    if node.read_scope in ("group", "group_teachers"):
        # ⚠️ `group_teachers` verlangt zusätzlich die Rolle — dieselbe Bedingung, die
        # `_check_write_permission` bei `group` schon hatte. Das Fehlen dieser Zeile hieß:
        # Schüler:innen lasen die Stundenentwürfe ihrer Lehrkraft (Befund 24.09.2026).
        if node.read_scope == "group_teachers" and "teacher" not in user.roles:
            raise HTTPException(status_code=403, detail="Keine Berechtigung")
        if node.read_scope_group_id is None:
            raise HTTPException(status_code=403, detail="Keine Berechtigung")
        result = await db.execute(
            sa.select(sa.literal(1)).where(
                GroupMembership.group_id == node.read_scope_group_id,
                mitglied(user.sub),
            )
        )
        if result.scalar_one_or_none() is None:
            raise HTTPException(status_code=403, detail="Keine Berechtigung")


def _read_scope_clause(user: JwtPayload):
    """SQL-Klausel für die lesbaren Knoten (Liste/Nachbarschaft).

    Die Regel selbst steht in :mod:`app.context.visibility` — sie gilt auch für die
    Suchschicht, und zwei Kopien einer Rechteprüfung driften auseinander (siehe dort).
    """
    return read_scope_clause(user.sub, user.roles)


def _check_curriculum_read_permission(tree: dict, user: JwtPayload) -> None:
    """Prüft Leseberechtigung anhand des tree-Dicts (read_scope + owner_pseudonym).

    **Nur `private` schränkt ein** — dieselbe Linie wie in `read_scope_clause`, wo
    `OFFENE_SCOPES` genau `global`, `school` und `subject` umfasst. Ein Curriculum ist
    kein Geheimnis (Entscheidung Jan, 21.09.2026).

    Bis zum 21.09.2026 stand hier ein zweiter Zweig: Bei `read_scope == 'subject'`
    wurden Schüler:innen abgewiesen, außer `CURRICULUM_VISIBLE_TO_STUDENTS` war gesetzt.
    Der Zweig war **wirkungslos** und irreführend zugleich. Wirkungslos, weil kein
    Curriculum diesen Scope trägt (Curricula sind `school`, Bildungsplan-Knoten
    `global`) und keine Stelle im Code ihn setzt. Irreführend, weil `subject` in
    `read_scope_clause` ein **offener** Scope ist: Ein so markierter Knoten wäre über
    jeden anderen Lesepfad ohnehin sichtbar gewesen. Die Variable war zudem in keiner
    `.env.example` und in keiner Doku genannt — wer sich auf sie verließ, verließ sich
    auf nichts.
    """
    if tree.get("read_scope", "school") == "private":
        if tree.get("owner_pseudonym") != user.sub:
            raise HTTPException(status_code=403, detail="Keine Berechtigung")


async def _require_curriculum_write(
    db: AsyncSession, curriculum_id: UUID, user: JwtPayload
) -> ContextNode:
    """Schreibrecht am Curriculum prüfen und den Knoten zurückgeben.

    Admin darf immer, sonst muss die Person Mitglied der `write_scope_group` sein — das
    ist die Fachschaft. Bis auf diese Stelle stand dieselbe Prüfung noch einmal wortgleich
    im Relink-Endpunkt; zwei Kopien einer Rechteprüfung driften irgendwann auseinander,
    und die Richtung, in die sie driften, merkt man erst zu spät.
    """
    if "teacher" not in user.roles and "admin" not in user.roles:
        raise HTTPException(status_code=403, detail="Nur für Lehrkräfte/Admins")

    node = await db.get(ContextNode, curriculum_id)
    if node is None or node.content_type != "curriculum" or node.status not in LESBARE_STATUS:
        raise HTTPException(status_code=404, detail="Curriculum nicht gefunden")
    if node.status == ENTWURF:
        await pruefe_entwurf_bearbeiten(db, node.subject_id, user)
    # Dieselbe Regel wie für Kapitel und Lernsequenzen (0.45). Bis dahin zählte hier nur die
    # eine Fachschaftsgruppe am Knoten, im allgemeinen Schreibrecht jede des Fachs.
    if not await darf_schreiben(db, node.status, node.subject_id, user):
        raise HTTPException(status_code=403, detail=_NUR_VORSITZ)
    return node


def _visibility_filter(query, user: JwtPayload, status_override=None):
    """Sichtbarkeitsfilter; status_override (ein Status oder mehrere) überschreibt den
    active-Default."""
    q = query.where(_read_scope_clause(user))
    if isinstance(status_override, (list, tuple)):
        q = q.where(ContextNode.status.in_(status_override))
    elif status_override is not None:
        q = q.where(ContextNode.status == status_override)
    else:
        q = q.where(ContextNode.status == "active")
    return q


async def _aliase_setzen(nodes, db: AsyncSession) -> None:
    """Hängt die weiteren Namen an die Knoten — für `ContextNodeRead.aliase`.

    Dasselbe Muster wie ``_schreibrechte_setzen``: eine Sammelabfrage, das Ergebnis als
    Attribut am ORM-Objekt, von dem Pydantic es liest.

    **Warum nicht als Beziehung mit `lazy="selectin"`.** Die läge auf *jeder*
    ContextNode-Abfrage — auch in Planer, Curriculum und Suche, wo Aliase niemanden
    interessieren. Hier zahlt nur, wer sie anzeigt: die Detailansicht und die
    Sammlungsliste.
    """
    nodes = list(nodes)
    if not nodes:
        return
    je_knoten = await aliase_modul.lade_viele(db, [n.id for n in nodes])
    for node in nodes:
        node.aliase = je_knoten.get(node.id, [])


async def _gilt_ab_setzen(nodes, db: AsyncSession) -> None:
    """``gilt_ab`` an Knoten einer kommenden Fassung (0.46): ab welchem Schuljahr sie für ihre
    Stufen gilt — ohne eigene Stufen (Fachplan) für die des Fachs."""
    kuenftige = [n for n in nodes if n.status == KUENFTIG and n.bp_version]
    if not kuenftige:
        return
    faecher = {n.subject_id for n in kuenftige if n.min_grade is None and n.subject_id}
    stufen = {}
    if faecher:
        stufen = {sid: (lo, hi) for sid, lo, hi in (await db.execute(
            sa.select(Subject.id, Subject.min_grade, Subject.max_grade).where(Subject.id.in_(faecher))
        )).all()}
    for n in kuenftige:
        lo, hi = (n.min_grade, n.max_grade) if n.min_grade is not None else stufen.get(n.subject_id, (None, None))
        n.gilt_ab = gilt_ab_schuljahr(n.bp_version, lo, hi)


async def _schreibrechte_setzen(nodes, user: JwtPayload, db: AsyncSession) -> None:
    """Setzt ``darf_schreiben`` auf jedem Knoten — dieselbe Regel wie ``_check_write_permission``.

    **Warum überhaupt.** Ohne die Auskunft bot die Oberfläche „Archivieren" und „Löschen"
    an jedem Knoten an; beim Klick antwortete das Backend mit 403, und die Liste verschluckte
    ihn. Von außen sah das aus, als täte der Knopf nichts (Roadmap M1, „Archivieren/Löschen
    funktioniert nicht"). Die Regel gehört ins Backend — die UI blendet nur aus, was ohnehin
    verweigert würde (Leitplanke 4 des Umsetzungsplans).

    **Warum als Sammelabfrage.** Der Gruppenfall braucht die Lehrkraft-Mitgliedschaften; sie
    einmal je Liste zu laden ist eine Abfrage, sie je Knoten zu prüfen wären hundert.
    """
    nodes = list(nodes)
    if not nodes:
        return

    ist_admin = "admin" in user.roles
    braucht_gruppen = not ist_admin and any(
        n.owner_pseudonym != user.sub
        and n.write_scope == "group"
        and n.write_scope_group_id is not None
        for n in nodes
    )

    eigene_gruppen: set[int] = set()
    if braucht_gruppen and "teacher" in user.roles:
        rows = await db.execute(
            sa.select(GroupMembership.group_id).where(
                mitglied(user.sub, "teacher"),
            )
        )
        eigene_gruppen = {gid for (gid,) in rows}

    # Fachschaftsgut (`write_scope = subject`) — auch hier einmal je Liste.
    eigene_fachschaften: set[int] = set()
    if (
        not ist_admin
        and "teacher" in user.roles
        and any(
            n.owner_pseudonym != user.sub
            and n.write_scope == "subject"
            and n.subject_id is not None
            for n in nodes
        )
    ):
        from app.context.service import fachschafts_faecher

        eigene_fachschaften = await fachschafts_faecher(db, user.sub)

    # Curriculum-Typen: dieselbe Regel wie `_check_write_permission` (0.45).
    curriculum_knoten = [n for n in nodes if n.content_type in CURRICULUM_TYPEN]
    if curriculum_knoten:
        from app.context.service import fachschafts_faecher

        fs = set() if ist_admin else await fachschafts_faecher(db, user.sub)
        zugeordnet = fachvorsitz_zugeordnet()

    eigenes = eigenes_zaehlt(user.sub)
    for node in nodes:
        if node.content_type in CURRICULUM_TYPEN:
            node.darf_schreiben = schreibrecht(node.status, node.subject_id, user.roles, fs, zugeordnet)
            continue
        node.darf_schreiben = (
            ist_admin
            or (eigenes and node.owner_pseudonym == user.sub)
            or (
                node.write_scope == "group"
                and node.write_scope_group_id in eigene_gruppen
            )
            or (
                node.write_scope == "subject"
                and node.subject_id in eigene_fachschaften
            )
        )


# ── GET /api/context/nodes ────────────────────────────────────────────────────
#
# Rollenoffen seit 09/2026 (ADR-019 F8). Wer was sehen darf, entscheidet allein
# `read_scope_clause` in `app.context.visibility` — dieselbe Regel, die Suche,
# Nachbarschaft und Detailansicht benutzen. Eine zweite, rollenbasierte Schranke
# hier wäre genau die Kopie, die dort im Modulkopf beschrieben ist: Sie driftet,
# und die Richtung merkt man erst, wenn sie wirkt.
#
# Nachgemessen beim Öffnen (09.09.2026): Bildungsplan und Curricula sind für
# Schüler:innen **schon vorher** lesbar gewesen — `/context/curricula/{id}`,
# `/curricula/by-subject/{id}` und `/fachplan/by-subject/{id}` hängen seit jeher an
# `get_current_user`, und die Knoten tragen `read_scope` `school`/`global`. Diese
# Öffnung legt also nichts frei, was verschlossen war.


@router.get("/nodes", response_model=list[ContextNodeRead])
async def list_nodes(
    q: str | None = Query(default=None),
    category: str | None = Query(default=None),
    content_type: list[str] | None = Query(default=None),
    status: list[str] | None = Query(
        default=None,
        description="Status, auch mehrfach. Ohne Angabe `active` — mit `bp_version` zusätzlich "
                    "`upcoming` (kommende Fassung, 0.46): Wer eine Fassung nennt, arbeitet an ihr.",
    ),
    subject_slug: str | None = Query(default=None),
    subject_id: int | None = Query(default=None, description="Direkte Subject-ID-Filterung"),
    mit_bezugsfaechern: bool = Query(
        default=False,
        description="Mit `subject_id`: auch Knoten der Bezugsfächer dieses Fachs (subjects.yaml)",
    ),
    subject_id_or_global: int | None = Query(
        default=None,
        description="Knoten dieses Fachs ODER fach­unabhängige (subject_id IS NULL)",
    ),
    group_id: int | None = Query(default=None),
    grade: int | None = Query(default=None, ge=1, le=13, description="Jahrgangsstufe"),
    bp_version: str | None = Query(default=None, description="BP-Versionsfilter, z. B. '2016' oder '2016.V2'"),
    owner: str | None = Query(default=None),
    exclude_content_type: list[str] | None = Query(
        default=None,
        description="content_types, die ausgeschlossen werden (z. B. BP-Curriculum-Typen "
                    "in der freien /knowledge-Liste). NULL-Typen bleiben erhalten.",
    ),
    limit: int | None = Query(default=None, ge=1, le=500, description="Maximale Anzahl Ergebnisse"),
    offset: int | None = Query(default=None, ge=0, description="Versatz für Pagination"),
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(get_current_user),
):
    if owner is not None and owner != "me":
        raise HTTPException(status_code=400, detail="owner muss 'me' sein")

    # Die Feldfilter stehen in `app.context.filters` — dieselbe Übersetzung benutzt die
    # Aufzählung der Suchschicht (ADR-017). Zwei Fassungen derselben Bedingungen gäben
    # irgendwann verschiedene Antworten auf dieselbe Frage.
    # Bezugsfächer löst der Server auf, nicht der Client: Welche Fächer ein Fach mitliest,
    # steht an einer Stelle (`bezugsfaecher_von`) — dieselbe Regel wie im Chat (0.16).
    # Gebraucht von der Begriffssuche der Kompetenzleiste (0.17).
    subject_ids: tuple[int, ...] = ()
    if mit_bezugsfaechern and subject_id is not None:
        from app.context.service import bezugsfaecher_von

        subject_ids = (subject_id, *await bezugsfaecher_von(db, subject_id))
        subject_id = None

    if status:
        status_filter = status[0] if len(status) == 1 else tuple(status)
    else:
        status_filter = BP_STATUS_CURRICULUM if bp_version else None
    query = _visibility_filter(select(ContextNode), user, status_override=status_filter)
    query = wende_an(query, Knotenfilter(
        q=q,
        category=category,
        content_type=tuple(content_type or ()),
        exclude_content_type=tuple(exclude_content_type or ()),
        subject_id=subject_id,
        subject_ids=subject_ids,
        subject_id_or_global=subject_id_or_global,
        subject_slug=subject_slug,
        group_id=group_id,
        grade=grade,
        bp_version=bp_version,
        owner_pseudonym=user.sub if owner == "me" else None,
    ))

    # id als stabiler Tiebreaker → deterministische Reihenfolge für Pagination
    # (created_at allein hat bei gleichzeitig importierten/geseedeten Knoten viele Ties).
    query = query.order_by(ContextNode.created_at.desc(), ContextNode.id)
    if offset is not None:
        query = query.offset(offset)
    if limit is not None:
        query = query.limit(limit)

    result = await db.execute(query)
    nodes = result.scalars().all()
    await _schreibrechte_setzen(nodes, user, db)
    # Die Sammlungen von `methode` und `sozialform` zeigen die Spalte „Andere
    # Bezeichnungen"; seit Migration 0057 kommt sie nicht mehr aus den Metadaten.
    await _aliase_setzen(nodes, db)
    await _gilt_ab_setzen(nodes, db)
    return nodes


# ── GET /api/context/nodes/{id}/neighborhood ────────────────────────────────


@router.get("/nodes/{node_id}/neighborhood", response_model=NeighborhoodResponse)
async def get_neighborhood(
    node_id: UUID,
    depth: int = Query(default=2, ge=1, le=3),
    relation: list[str] | None = Query(default=None),
    category: list[str] | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(get_current_user),
):
    # Startknoten laden und prüfen
    node = await db.get(ContextNode, node_id)
    if node is None or node.status == "deleted":
        raise HTTPException(status_code=404, detail="Baustein nicht gefunden")
    await _check_read_permission(node, user, db)

    # Recursive CTE für bidirektionale Traversierung
    neighborhood_cte = text("""
        WITH RECURSIVE nb AS (
            SELECT id, 0 AS depth
              FROM context_nodes WHERE id = :node_id
            UNION
            SELECT
                CASE WHEN e.from_node_id = nb.id THEN e.to_node_id
                     ELSE e.from_node_id END,
                nb.depth + 1
              FROM nb
              JOIN context_edges e
                ON e.from_node_id = nb.id OR e.to_node_id = nb.id
              JOIN context_nodes n
                ON n.id = CASE WHEN e.from_node_id = nb.id
                               THEN e.to_node_id ELSE e.from_node_id END
             WHERE nb.depth < :depth
               AND n.status = 'active'
        )
        SELECT DISTINCT id FROM nb
    """)
    result = await db.execute(neighborhood_cte, {"node_id": str(node_id), "depth": depth})
    neighbor_ids = [row[0] for row in result.fetchall()]

    # Knoten laden + Sichtbarkeitsfilter anwenden (group-Knoten nur eigener Gruppen, Audit #1)
    nodes_query = select(ContextNode).where(
        ContextNode.id.in_(neighbor_ids),
        ContextNode.status == "active",
        _read_scope_clause(user),
    )
    if category:
        nodes_query = nodes_query.where(ContextNode.category.in_(category))
    nodes = (await db.execute(nodes_query)).scalars().all()
    visible_ids = {n.id for n in nodes}

    # Kanten zwischen sichtbaren Knoten laden
    edges_query = select(ContextEdge).where(
        ContextEdge.from_node_id.in_(visible_ids),
        ContextEdge.to_node_id.in_(visible_ids),
    )
    if relation:
        edges_query = edges_query.where(ContextEdge.relation.in_(relation))
    edges = (await db.execute(edges_query)).scalars().all()

    return NeighborhoodResponse(nodes=nodes, edges=edges)


# ── GET /api/context/nodes/{id}/archived-references ────────────────────────


@router.get(
    "/nodes/{node_id}/archived-references",
    response_model=list[ArchivedReferenceRead],
)
async def get_archived_references(
    node_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(get_current_user),
):
    # Startknoten laden
    node = await db.get(ContextNode, node_id)
    if node is None or node.status == "deleted":
        raise HTTPException(status_code=404, detail="Baustein nicht gefunden")
    await _check_read_permission(node, user, db)

    sql = text("""
        SELECT
            n.id,
            n.title,
            n.category,
            n.content_type,
            n.archived_at,
            n.bp_version,
            s.min_grade,
            s.max_grade,
            e.relation,
            (
                SELECT s.id FROM context_edges se
                  JOIN context_nodes s ON s.id = se.from_node_id
                 WHERE se.to_node_id = n.id
                   AND se.relation = 'supersedes'
                   AND s.status = 'active'
                 LIMIT 1
            ) AS suggested_successor_id
          FROM context_edges e
          JOIN context_nodes n ON n.id = e.to_node_id
          LEFT JOIN subjects s ON s.id = n.subject_id
         WHERE e.from_node_id = :node_id
           AND n.status IN ('archived', 'upcoming')  -- auch kommende Fassung (0.46)
    """)
    result = await db.execute(sql, {"node_id": str(node_id)})

    # ⚠️ **Ein Grund nur, wo es einen gibt.** Archiviert heißt an einem
    # Bildungsplan-Knoten dreierlei (gemessen am Bestand, 26.09.2026): abgelöst, alte
    # `bp_id`-Schreibweise, oder eine Edition, die für dieses Fach noch nicht gilt.
    # Nur den letzten kann der Fahrplan erklären — bei den anderen bleibt es bei der
    # neutralen Auskunft, statt eine Begründung zu erfinden.
    referenzen = []
    for row in result.mappings().all():
        daten = dict(row)
        bp_version = daten.pop("bp_version", None)
        min_grade, max_grade = daten.pop("min_grade", None), daten.pop("max_grade", None)
        daten["gilt_ab"] = (
            gilt_ab_schuljahr(bp_version, min_grade, max_grade) if bp_version else None
        )
        referenzen.append(ArchivedReferenceRead(**daten))
    return referenzen


# ── POST /api/context/nodes/{id}/copy ───────────────────────────────────────


@router.post(
    "/nodes/{node_id}/copy",
    response_model=ContextNodeRead,
    status_code=201,
)
async def copy_node(
    node_id: UUID,
    payload: ContextNodeCopyRequest,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    # Quellknoten laden
    source = await db.get(ContextNode, node_id)
    if source is None or source.status == "deleted":
        raise HTTPException(status_code=404, detail="Baustein nicht gefunden")
    # Nur lesbare Quellknoten dürfen kopiert werden (sonst Exfiltration per UUID, Audit #1).
    await _check_read_permission(source, user, db)
    # Ein Entwurf wird nicht einzeln kopiert (0.45): Die Kopie wäre `active` und machte seinen
    # Inhalt vor dem Veröffentlichen für alle sichtbar.
    if source.status == ENTWURF:
        raise HTTPException(status_code=422, detail="Teile eines Entwurfs lassen sich nicht einzeln kopieren.")
    # Planung hat ihren eigenen Weg (0.42, F8): Diese Kopie nähme Gruppe, Termine und
    # Nachbereitung unverändert mit und hängte die Stunde in keine Einheit.
    from app.context.taxonomy import PLANUNG_CONTENT_TYPES

    pruefe_eigener_weg(source.content_type)  # Jahresverlaufsplan (BD): eigene Endpunkte
    if source.content_type in PLANUNG_CONTENT_TYPES:
        raise HTTPException(
            status_code=422,
            detail="Planung kopierst du im Planer oder im Archiv der Planung.",
        )

    # Neuen Knoten anlegen
    new_node = ContextNode(
        category=source.category,
        content_type=source.content_type,
        title=source.title,
        content=source.content,
        metadata_=source.metadata_,
        owner_pseudonym=user.sub,
        read_scope=source.read_scope,
        write_scope=source.write_scope,
        read_scope_group_id=payload.read_scope_group_id or source.read_scope_group_id,
        write_scope_group_id=payload.write_scope_group_id or source.write_scope_group_id,
        valid_until=payload.valid_until,
        schuljahr=payload.schuljahr or source.schuljahr,
        status="active",
    )
    db.add(new_node)
    await db.commit()
    await db.refresh(new_node)
    await enqueue_embedding_job(new_node.id, db)
    return new_node


# ── „Meine Bausteine" (AP7) ──────────────────────────────────────────────────
#
# ⚠️ **Diese beiden Routen müssen vor `/nodes/{node_id}` stehen.** FastAPI prüft in
# Deklarationsreihenfolge; stünden sie danach, versuchte `/nodes/mine` zuerst,
# „mine" als UUID zu lesen, und antwortete mit 422 statt mit der Liste. Der Test
# `test_meine_bausteine.py` hält die Reihenfolge fest.
#
# Rollenoffen (`get_current_user` statt `_TEACHER_OR_ADMIN`): Der eigene Bestand
# ist für alle Rollen einsehbar — für Schüler:innen ist die Seite neben der Suche
# die einzige Wissensgraph-Fläche (ADR-019 F8, Notiz-Knotentyp-UI A4). Die
# Sichtbarkeitsregel ist hier allein der Eigentümer; `visibility.py` braucht es
# nicht, weil niemand Fremdes zu sehen bekommt.


@router.get("/nodes/mine", response_model=MeineBausteineRead)
async def list_meine_bausteine(
    content_type: str | None = Query(default=None, description="Typ-Filter"),
    nur_aufmerksamkeit: bool = Query(
        default=False, description="Nur Bausteine, die Aufmerksamkeit brauchen"
    ),
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(get_current_user),
):
    ist_lehrkraft = "teacher" in user.roles
    abschnitte = await lade_meine_bausteine(
        db,
        user.sub,
        ist_lehrkraft=ist_lehrkraft,
        content_type=content_type,
        nur_aufmerksamkeit=nur_aufmerksamkeit,
    )

    # „Eingesetzt in" ist Lehrkraft-Sache (A4): Bei Schüler:innen gibt es keine
    # Unterrichtsplanung, die etwas einsetzen könnte — die Abfrage liefe leer.
    einsatzorte = {}
    if ist_lehrkraft:
        einsatzorte = await lade_einsatzorte(
            db, [b.node.id for a in abschnitte for b in a.bausteine]
        )

    return MeineBausteineRead(
        abschnitte=[
            FachabschnittRead(
                subject_id=a.subject_id,
                fach=a.fach,
                anzahl=len(a.bausteine),
                bausteine=[
                    MeinBausteinRead(
                        id=b.node.id,
                        title=b.node.title,
                        category=b.node.category,
                        content_type=b.node.content_type,
                        status=b.node.status,
                        valid_until=b.node.valid_until,
                        updated_at=b.node.updated_at,
                        kategorien=b.kategorien,
                        herkunft=herkunft(b.node),
                        eingesetzt_in=[
                            EinsatzortRead(id=o.id, titel=o.titel, content_type=o.content_type)
                            for o in einsatzorte.get(b.node.id, ())
                        ],
                    )
                    for b in a.bausteine
                ],
            )
            for a in abschnitte
        ],
        gesamt=sum(len(a.bausteine) for a in abschnitte),
        aufmerksamkeit=AufmerksamkeitRead(
            **vars(
                await zaehle_aufmerksamkeit(db, user.sub, ist_lehrkraft=ist_lehrkraft)
            )
        ),
    )


@router.get("/nodes/mine/zaehlung", response_model=AufmerksamkeitRead)
async def zaehle_meine_bausteine(
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(get_current_user),
):
    """Nur die Zählwerte — für den Sidebar-Zähler, der auf jeder Seite hängt.

    Dieselbe Funktion wie oben: Der Banner und der Zähler zeigen dieselbe Zahl,
    weil sie aus derselben Abfrage stammen, nicht weil zwei Wege zufällig
    übereinstimmen.
    """
    zahlen = await zaehle_aufmerksamkeit(
        db, user.sub, ist_lehrkraft="teacher" in user.roles
    )
    return AufmerksamkeitRead(**vars(zahlen))


# ── GET /api/context/nodes/{id} ─────────────────────────────────────────────────

@router.get("/nodes/{node_id}", response_model=ContextNodeRead)
async def get_node(
    node_id: UUID,
    db: AsyncSession = Depends(get_db),
    # Rollenoffen (AP7): Der Riegel ist `_check_read_permission`, nicht die Rolle.
    # Sie erlaubt zuerst den eigenen Knoten, weist `private` von Fremden ab — auch
    # Admins — und verlangt bei `group` die Mitgliedschaft. Dieselbe Menge liefert
    # die Suche Schüler:innen ohnehin schon; dass ausgerechnet die Detailansicht
    # 403 gab, war die Unstimmigkeit. Ohne sie führt der Zeilenklick in „Meine
    # Bausteine" für Schüler:innen ins Leere (Notiz-Knotentyp-UI A4).
    user: JwtPayload = Depends(get_current_user),
):
    node = await db.get(ContextNode, node_id)
    if node is None or node.status == "deleted":
        raise HTTPException(status_code=404, detail="Baustein nicht gefunden")
    await _check_read_permission(node, user, db)
    await _schreibrechte_setzen([node], user, db)
    await _aliase_setzen([node], db)
    await _gilt_ab_setzen([node], db)
    return node


# ── POST /api/context/nodes ────────────────────────────────────────────────────

@router.post("/nodes", response_model=ContextNodeRead, status_code=201)
async def create_node(
    payload: ContextNodeCreate,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    pruefe_eigener_weg(payload.content_type)  # Jahresverlaufsplan (BD): eigene Endpunkte
    try:
        validate_content_type(payload.category, payload.content_type)
        validate_node_metadata(payload.content_type, payload.metadata_)
        validate_node_content(payload.content_type, payload.content, payload.metadata_)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    if payload.status == ENTWURF:  # Teil eines Curriculum-Entwurfs (0.45)
        pruefe_anlegen(payload.content_type, payload.status)
        await pruefe_entwurf_bearbeiten(db, payload.subject_id, user)
    # Leitlinien der Schule (0.50, AT F2): nur Admins legen an; Kürzel Pflicht und eindeutig.
    if payload.content_type in LEITLINIEN_TYPEN:
        if "admin" not in user.roles:
            raise HTTPException(status_code=403, detail="Leitlinien der Schule pflegt die Administration.")
        try:
            payload.metadata_ = await pruefe_leitlinie(db, payload.content_type, payload.metadata_)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))

    # Absprachen mit anderen Fächern am Kapitel (0.63, AY Teil 2).
    if payload.content_type == "kapitel":
        from app.context.absprachen import pruefe_absprachen

        try:
            payload.metadata_ = await pruefe_absprachen(db, "kapitel", payload.metadata_, payload.subject_id)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))

    # Scope und Trägergruppe müssen zusammenpassen — Pflicht **und** Art. Die Regel
    # steht in `scope_gruppen.py`, weil sie hier und beim Ändern gilt; bis 09/2026
    # stand nur die Pflichtprüfung hier und fehlte beim Ändern ganz.
    try:
        await pruefe_scopes(
            db,
            read_scope=payload.read_scope,
            read_gruppen_id=payload.read_scope_group_id,
            write_scope=payload.write_scope,
            write_gruppen_id=payload.write_scope_group_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    abgrenzen = await _pruefe_kollisionen(
        db, typ=payload.content_type, subject_id=payload.subject_id, titel=payload.title,
        aliase=payload.aliase, abgrenzung_zu=payload.abgrenzung_zu, user=user,
    )

    node = ContextNode(
        category=payload.category,
        content_type=payload.content_type,
        title=payload.title,
        content=payload.content,
        metadata_=payload.metadata_,
        # Autorenschaft immer serverseitig aus dem JWT — kein Client-Override (Audit #1).
        owner_pseudonym=user.sub,
        read_scope=payload.read_scope,
        write_scope=payload.write_scope,
        read_scope_group_id=payload.read_scope_group_id,
        write_scope_group_id=payload.write_scope_group_id,
        assistant_id=payload.assistant_id,
        subject_id=payload.subject_id,
        min_grade=payload.min_grade,
        max_grade=payload.max_grade,
        valid_until=payload.valid_until,
        schuljahr=payload.schuljahr,
        status=payload.status,
    )
    db.add(node)
    await db.flush()
    # Vor dem Commit **und** vor dem Embedding-Job: Der baut seinen Eingabetext bei
    # `methode` und `operator` aus den Aliasen; stünden sie noch nicht da, entstünde ein
    # Vektor ohne sie und niemand merkte es.
    await aliase_modul.setze(db, node.id, payload.aliase)
    if abgrenzen:
        db.add_all(_abgrenzungskanten(node.id, abgrenzen))
    await db.commit()
    await db.refresh(node)

    # Embedding-Job
    await enqueue_embedding_job(node.id, db)

    await _aliase_setzen([node], db)
    return node


async def _pruefe_kollisionen(
    db: AsyncSession,
    *,
    typ: str | None,
    subject_id: int | None,
    titel: str,
    aliase: list[str],
    abgrenzung_zu: list[UUID],
    user: JwtPayload,
    node: ContextNode | None = None,
) -> list[UUID]:
    """Fachbegriffe über Fachgrenzen (0.16, F7) — dieselbe Regel wie im Import.

    Trägt ein anderes Fach schon einen Begriff desselben Namens, gibt es den neuen nur mit
    Abgrenzung: Sonst **409** mit den vorhandenen Einträgen, die Oberfläche fragt nach. Beim
    Ändern zählt nur, was die Änderung **neu** schafft — eine Kollision aus der Zeit vor 0.16
    blockiert keine Bearbeitung; sie steht in der Bestandsliste.

    Gibt die Ziele zurück, zu denen eine Abgrenzungskante anzulegen ist — nur lesbare, aktive
    Fachbegriffe, sonst **422**.
    """
    if typ not in fachbegriffe_kollision.TYPEN:
        return []
    ohne = node.id if node is not None else None
    gleiche = await fachbegriffe_kollision.kollisionen(
        db, subject_id=subject_id, titel=titel, aliase=aliase, ohne=ohne)
    vorher: set[UUID] = set()
    if node is not None:
        vorher = {k.node_id for k in await fachbegriffe_kollision.kollisionen(
            db, subject_id=node.subject_id, titel=node.title,
            aliase=await aliase_modul.lade(db, node.id), ohne=ohne)}
    neu = [k for k in gleiche if k.sperrend and k.node_id not in vorher]
    schon = (await fachbegriffe_kollision.abgegrenzt(db, node.id, [k.node_id for k in neu])
             if node is not None else set())
    fehlt = [k for k in neu if k.node_id not in schon and k.node_id not in set(abgrenzung_zu)]
    if fehlt:
        raise HTTPException(status_code=409, detail={
            "grund": "kollision",
            "nachricht": (
                "Diesen Begriff führt schon ein anderes Fach: "
                + "; ".join(k.als_text() for k in fehlt)
                + ". Ein zweiter Eintrag braucht eine klare Abgrenzung — sonst verweise auf "
                "den vorhandenen."
            ),
            "kollisionen": [_kollision_read(k).model_dump(mode="json") for k in fehlt],
        })

    ziele = [z for z in dict.fromkeys(abgrenzung_zu) if z not in schon and z != ohne]
    if ziele:
        gueltig = set((await db.execute(
            sa.select(ContextNode.id).where(
                ContextNode.id.in_(ziele),
                ContextNode.status == "active",
                ContextNode.content_type.in_(fachbegriffe_kollision.TYPEN),
                read_scope_clause(user.sub, user.roles),
            )
        )).scalars())
        if set(ziele) - gueltig:
            raise HTTPException(status_code=422, detail=(
                "Abgrenzen lässt sich nur von einem aktiven Fachbegriff, den du lesen darfst."))
    return ziele


def _abgrenzungskanten(von: UUID, ziele: list[UUID]) -> list[ContextEdge]:
    """Die Kanten aus ``abgrenzung_zu`` — wie eine Zeile unter `## Abgrenzung`, ohne Hinweis;
    den trägt man im Verknüpfen-Dialog nach."""
    return [ContextEdge(from_node_id=von, to_node_id=z, relation="related_to",
                        metadata_={"art": fachbegriffe_kollision.ABGRENZUNG})
            for z in ziele]


# ── PATCH /api/context/nodes/{id} ─────────────────────────────────────────────

@router.patch("/nodes/{node_id}", response_model=ContextNodeRead)
async def update_node(
    node_id: UUID,
    payload: ContextNodeUpdate,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    node = await db.get(ContextNode, node_id)
    if node is None or node.status == "deleted":
        raise HTTPException(status_code=404, detail="Baustein nicht gefunden")
    await _check_write_permission(node, user, db)
    pruefe_eigener_weg(node.content_type)  # Jahresverlaufsplan (BD): eigene Endpunkte

    update_data = payload.model_dump(exclude_unset=True, by_alias=False)
    pruefe_eigener_weg(update_data.get("content_type"))

    # Die Bildungsplan-Edition eines Curriculums ist kein Etikett: Sie bestimmt, gegen
    # welche Edition die IK-/PK-Verweise aufgelöst wurden. Über diesen generischen Weg
    # ließe sie sich mitsamt dem ganzen Metadaten-Dict überschreiben — die Verweise zeigten
    # danach still auf Knoten, die es in der neuen Edition anders oder gar nicht gibt.
    # Der geprüfte Weg ist `POST /curricula/{id}/relink`.
    if node.content_type == "curriculum" and "metadata_" in update_data:
        alt = (node.metadata_ or {}).get("bp_version")
        neu = (update_data["metadata_"] or {}).get("bp_version")
        if neu != alt:
            raise HTTPException(
                status_code=422,
                detail=(
                    "Die Bildungsplan-Edition eines Curriculums lässt sich hier nicht "
                    "ändern. Nutze „Auf neue Edition aktualisieren“ (relink)."
                ),
            )

        # Band des Bildungsplans (0.46, Schritt 8): nur eines, das die Stufen berührt.
        if band := (update_data["metadata_"] or {}).get("band"):
            from app.context.curriculum_abdeckung import baender_fuer

            gefunden, kandidaten = await baender_fuer(db, node.subject_id, alt, node.min_grade, node.max_grade, band)
            if gefunden is None or gefunden.schluessel != band:
                raise HTTPException(status_code=422, detail=(
                    f"„{band}“ ist kein Band des Bildungsplans für diese Stufen."
                    + (f" Möglich: {', '.join(b.schluessel for b in kandidaten)}." if kandidaten else "")))

    # Der Typ kann im selben Aufruf mitgeändert werden — dann gilt der neue.
    typ_danach = update_data.get("content_type", node.content_type)
    try:
        if "metadata_" in update_data:
            validate_node_metadata(typ_danach, update_data["metadata_"])
            # ⚠️ Der Stundenentwurf hat ein verschachteltes Phasen-Schema, das die
            # Feldliste nicht abbildet — geprüft hat es bislang **nur** der Planner.
            # Über diesen allgemeinen Weg ließ sich ein kaputter Verlaufsplan schreiben,
            # den der Planner danach nicht mehr darstellen kann.
            if typ_danach == "unterrichtsstunde":
                validate_unterrichtsstunde_metadata(update_data["metadata_"] or {})
            # Begriffe und Fachmethoden am Eintrag (0.44, AQ): dasselbe Format wie im Import,
            # gleich, ob der Editor oder ein anderer Weg schreibt.
            if typ_danach == "lernsequenz" and update_data["metadata_"]:
                from app.context.curriculum_begriffe import eintraege_normalisieren

                update_data["metadata_"] = eintraege_normalisieren(update_data["metadata_"])
            # Rahmenangaben (0.46, E20): geprüft und bereinigt, gleich, wer schreibt.
            if typ_danach == "curriculum" and update_data["metadata_"] and "rahmen" in update_data["metadata_"]:
                from app.context.curriculum_rahmen import rahmen_normalisieren

                update_data["metadata_"] = {**update_data["metadata_"],
                                            "rahmen": rahmen_normalisieren(update_data["metadata_"]["rahmen"])}
        if "content" in update_data:
            validate_node_content(
                typ_danach,
                update_data["content"],
                update_data.get("metadata_", node.metadata_),
            )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    # Leitlinien der Schule (0.50, AT F2): Auch wer einen eigenen Baustein in eine Leitlinie
    # umwandelt, braucht die Admin-Rolle; das Kürzel gilt nach der Änderung.
    if typ_danach in LEITLINIEN_TYPEN:
        if "admin" not in user.roles:
            raise HTTPException(status_code=403, detail="Leitlinien der Schule pflegt die Administration.")
        if "metadata_" in update_data or typ_danach != node.content_type:
            try:
                update_data["metadata_"] = await pruefe_leitlinie(
                    db, typ_danach, update_data.get("metadata_", node.metadata_), node.id,
                    vorher=node.metadata_ if node.content_type == typ_danach else None)
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc))

    # Absprachen mit anderen Fächern am Kapitel (0.63, AY Teil 2), geprüft im Stand danach.
    if typ_danach == "kapitel" and "metadata_" in update_data:
        from app.context.absprachen import pruefe_absprachen

        try:
            update_data["metadata_"] = await pruefe_absprachen(
                db, "kapitel", update_data["metadata_"], update_data.get("subject_id", node.subject_id))
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))

    # Scope und Trägergruppe müssen auch nach einer Teiländerung zusammenpassen.
    # Maßgeblich ist der Stand **danach**: Wer nur den Scope schickt, behält die
    # bisherige Gruppe — und genau diese Paarung war bis 09/2026 ungeprüft. Die
    # Pflichtprüfung gab es nur beim Anlegen; hier schlug ein fehlender Gruppen-Bezug
    # als IntegrityError durch, also als 500 ohne Hinweis.
    try:
        await pruefe_scopes(
            db,
            read_scope=update_data.get("read_scope", node.read_scope),
            read_gruppen_id=update_data.get(
                "read_scope_group_id", node.read_scope_group_id
            ),
            write_scope=update_data.get("write_scope", node.write_scope),
            write_gruppen_id=update_data.get(
                "write_scope_group_id", node.write_scope_group_id
            ),
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    # `archived_at` gehört zum Status und wird nicht vom Client gesetzt. Ohne dieses
    # Mitführen blieb die Spalte beim Archivieren **leer**: Die Archivansicht zeigte kein
    # Datum, und der Löschfrist-Lauf (ADR-013) hätte nie eine Frist berechnen können —
    # ein Knoten ohne `archived_at` wird von ihm bewusst nie angefasst.
    pruefe_statuswechsel(node.status, update_data.get("status"))  # 0.45: Entwurf nur über „Veröffentlichen“
    pruefe_kein_zurueckholen(node.content_type, node.status, update_data.get("status"))
    pruefe_nur_als_ganzes(node.content_type, node.status, update_data.get("status"))  # 5.1c
    if "status" in update_data and update_data["status"] != node.status:
        if update_data["status"] == "archived":
            node.archived_at = datetime.now(timezone.utc)
        elif update_data["status"] == "active":
            # Reaktiviert: Die Uhr der Aufbewahrungsfrist beginnt beim nächsten
            # Archivieren neu, sie läuft nicht im Hintergrund weiter.
            node.archived_at = None

    # Die Aliase liegen in einer eigenen Tabelle — sie dürfen nicht als Attribut auf
    # den Knoten gesetzt werden. `None` heißt „nicht angefasst", `[]` heißt „alle weg".
    neue_aliase = update_data.pop("aliase", None)
    abgrenzung_zu = update_data.pop("abgrenzung_zu", None) or []

    # Nur bei Fachbegriffen und nur, wenn sich ein Name oder das Fach ändert — sonst kann
    # keine neue Kollision entstehen, und jeder andere Knoten bliebe ohne Zusatzabfrage.
    abgrenzen: list[UUID] = []
    if typ_danach in fachbegriffe_kollision.TYPEN and (
        {"title", "subject_id", "content_type"} & set(update_data) or neue_aliase is not None
    ):
        abgrenzen = await _pruefe_kollisionen(
            db, typ=typ_danach, subject_id=update_data.get("subject_id", node.subject_id),
            titel=update_data.get("title", node.title),
            aliase=(neue_aliase if neue_aliase is not None
                    else await aliase_modul.lade(db, node.id)),
            abgrenzung_zu=abgrenzung_zu, user=user, node=node,
        )

    # Ein Fachbegriff ohne Fach findet weder das Curriculum noch die Planung (0.44): Wer das
    # Fach leeren will, meint es nicht — der Baustein-Editor schickte `null`, wenn keine
    # eigene Fachschaft gewählt war.
    if (typ_danach in BEGRIFF_TYPEN and "subject_id" in update_data
            and update_data["subject_id"] is None and node.subject_id is not None):
        raise HTTPException(status_code=422, detail="Ein Fachbegriff braucht ein Fach.")

    # Umbenennen eines Begriffs: Der alte Titel bleibt als Alias (0.44, AQ, E12) — nach der
    # Kollisionsprüfung, die nur neue Namen prüfen soll; den alten trug der Begriff schon.
    if typ_danach in BEGRIFF_TYPEN and "title" in update_data:
        basis = neue_aliase if neue_aliase is not None else await aliase_modul.lade(db, node.id)
        nachher = aliase_modul.mit_altem_titel(basis, node.title, update_data["title"])
        if nachher != aliase_modul.bereinige(basis) or neue_aliase is not None:
            neue_aliase = nachher

    # Felder, aus denen der Eingabetext des Vektors entsteht (`_build_embedding_input`); ein
    # geänderter Scope oder ein neues `valid_until` gehören nicht dazu. `aliase` schon: Bei
    # `methode` und `operator` stehen sie im Eingabetext. Ebenso der Typ.
    eingabe_beruehrt = bool({"content", "title", "metadata_", "content_type"} & set(update_data)
                            or neue_aliase is not None)
    vektor_vorher = await eingabe_mit_aliasen(db, node) if eingabe_beruehrt else None

    for field, value in update_data.items():
        # metadata_ → DB-Spalte 'metadata'
        attr = field if field != "metadata_" else "metadata_"
        setattr(node, attr, value)

    if neue_aliase is not None:
        await aliase_modul.setze(db, node.id, neue_aliase)
    if abgrenzen:
        db.add_all(_abgrenzungskanten(node.id, abgrenzen))

    # Manuelle Titeländerung sperrt den Titel gegen einen BP-Re-Import (C1).
    if "title" in update_data:
        node.title_locked = True

    # Geänderter Text: den alten Vektor verwerfen, bevor neu eingebettet wird (0.17). Bis
    # dahin blieb er stehen, wenn das Einbetten scheiterte — der Backfill nimmt nur Knoten
    # ohne Vektor und holte ihn nie nach — oder wenn der Knoten danach keine Substanz mehr
    # hatte (`enqueue_embedding_job` kehrt dann früh zurück).
    if eingabe_beruehrt:
        await vektor_veraltet_mit_aliasen(db, node, vektor_vorher)

    await db.commit()
    await db.refresh(node)

    # ⚠️ Der Vektor muss der Änderung folgen. Bis AP5a wurde `enqueue_embedding_job` nur
    # beim **Anlegen** und Kopieren gerufen: Wer eine Definition überarbeitete, änderte
    # den Text, nicht den Vektor — der Baustein blieb thematisch unter seiner alten
    # Fassung auffindbar, ohne jeden Hinweis. Betroffen sind nur die Felder des
    # Eingabetexts (`eingabe_beruehrt` oben); ein geänderter Scope kostet keinen Modellaufruf.
    if eingabe_beruehrt:
        await enqueue_embedding_job(node.id, db)

    await _aliase_setzen([node], db)

    return node


@router.patch("/nodes/{node_id}/title", response_model=ContextNodeRead)
async def update_node_title(
    node_id: UUID,
    payload: ContextNodeTitleUpdate,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(require_role("admin")),
):
    """Korrigiert NUR den Titel eines (importierten) BP-Knotens und sperrt ihn gegen den
    Re-Import (C1). Admin-only — die BP-Curriculum-Daten sind schulweit/global."""
    node = await db.get(ContextNode, node_id)
    if node is None or node.status == "deleted":
        raise HTTPException(status_code=404, detail="Baustein nicht gefunden")
    vektor_vorher = await eingabe_mit_aliasen(db, node)
    if node.content_type in BEGRIFF_TYPEN:
        await aliase_modul.behalte_alten_titel(db, node, payload.title)  # E12
    node.title = payload.title
    node.title_locked = True
    # Bei vielen Typen steht der Titel im Vektor (bis 0.17 zog dieser Weg ihn nicht nach).
    veraltet = await vektor_veraltet_mit_aliasen(db, node, vektor_vorher)
    await db.commit()
    if veraltet:
        await enqueue_embedding_job(node.id, db)
    await db.refresh(node)
    return node


# ── POST /api/context/nodes/{id}/reaktivieren ─────────────────────────────────


# Die Vorgabe steht in `app/context/ablauf.py` und wird beim Anlegen als
# `before_insert`-Regel am Modell angewandt (04.09.2026). Die Reaktivierung ist der
# zweite Aufrufer: Ein wegen abgelaufenem `valid_until` archivierter Knoten hätte
# sonst weiterhin ein Datum in der Vergangenheit.
from app.context.ablauf import vorgeschlagenes_ablaufdatum


@router.post("/nodes/{node_id}/reaktivieren", response_model=ContextNodeRead)
async def reaktiviere_node(
    node_id: UUID,
    db: AsyncSession = Depends(get_db),
    # Rollenoffen: `_check_write_permission` lässt die Eigentümerin durch, egal
    # welche Rolle sie hat. Wer seinen Baustein archivieren darf, darf ihn auch
    # zurückholen — sonst wäre das Archivieren eine Einbahnstraße.
    user: JwtPayload = Depends(get_current_user),
):
    """Holt einen archivierten Knoten zurück und setzt sein Ablaufdatum neu.

    Der Unterschied zu `PATCH {status: "active"}`: Ein Knoten, der wegen abgelaufenem
    `valid_until` automatisch archiviert wurde, hätte danach **immer noch** ein Datum in
    der Vergangenheit — der nächtliche Lauf würde ihn in derselben Nacht wieder
    einsammeln. Das Ablaufdatum gehört deshalb zur Reaktivierung, nicht daneben.
    """
    node = await db.get(ContextNode, node_id)
    if node is None or node.status == "deleted":
        raise HTTPException(status_code=404, detail="Baustein nicht gefunden")
    await _check_write_permission(node, user, db)

    if node.status != "archived":
        raise HTTPException(status_code=409, detail="Der Baustein ist nicht archiviert.")
    pruefe_kein_zurueckholen(node.content_type, node.status, "active")

    node.status = "active"
    node.archived_at = None
    node.valid_until = vorgeschlagenes_ablaufdatum(node.content_type)
    await db.commit()
    await db.refresh(node)
    await _schreibrechte_setzen([node], user, db)
    return node


# ── PATCH /api/context/nodes/{id}/verwalten ──────────────────────────────────


@router.patch("/nodes/{node_id}/verwalten", response_model=ContextNodeRead)
async def verwalte_node(
    node_id: UUID,
    payload: BausteinVerwalten,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(get_current_user),
):
    """Umbenennen, archivieren, Ablaufdatum setzen — die Aktionen aus „Meine Bausteine".

    **Warum ein eigener Endpunkt statt `PATCH /nodes/{id}`.** Der generische Weg
    ändert auch Scopes, Inhalt und Metadaten. Diese Seite steht allen Rollen offen;
    eine versehentlich auf `school` gestellte Sichtbarkeit veröffentlichte einen Text,
    den jemand für sich geschrieben hat. Der schmale Vertrag macht sichtbar, was
    Selbstverwaltung heißt, und kann sich nicht unbemerkt weiten — der generische
    Endpunkt bleibt unverändert teacher/admin.

    Der Rollenriegel entfällt, der Rechteriegel nicht: `_check_write_permission`
    lässt die Eigentümerin durch, sonst niemanden.
    """
    node = await db.get(ContextNode, node_id)
    if node is None or node.status == "deleted":
        raise HTTPException(status_code=404, detail="Baustein nicht gefunden")
    await _check_write_permission(node, user, db)
    pruefe_eigener_weg(node.content_type)  # Jahresverlaufsplan (BD): eigene Endpunkte

    vektor_vorher = await eingabe_mit_aliasen(db, node)
    if payload.title is not None:
        # Kollision über Fachgrenzen (0.16, F7) wie im Editor und beim Anlegen — bis 0.46 ließ
        # dieser Weg sie aus. Eine Abgrenzung lässt sich hier nicht angeben; dafür der Editor.
        if node.content_type in fachbegriffe_kollision.TYPEN and payload.title != node.title:
            try:
                await _pruefe_kollisionen(
                    db, typ=node.content_type, subject_id=node.subject_id, titel=payload.title,
                    aliase=await aliase_modul.lade(db, node.id), abgrenzung_zu=[], user=user, node=node)
            except HTTPException as e:
                if e.status_code == 409 and isinstance(e.detail, dict):
                    e.detail["nachricht"] += " Umbenennen mit Abgrenzung geht im Editor des Bausteins."
                raise
        if node.content_type in BEGRIFF_TYPEN:
            await aliase_modul.behalte_alten_titel(db, node, payload.title)  # E12
        node.title = payload.title
        # Wie im generischen Editor: Ein von Hand gesetzter Titel wird gegen den
        # BP-Re-Import gesperrt (C1).
        node.title_locked = True

    pruefe_statuswechsel(node.status, payload.status)  # 0.45: auch nicht als Eigentümerin
    pruefe_kein_zurueckholen(node.content_type, node.status, payload.status)
    pruefe_nur_als_ganzes(node.content_type, node.status, payload.status)  # 5.1c
    if payload.status is not None and payload.status != node.status:
        node.status = payload.status
        # `archived_at` trägt die Aufbewahrungsfrist (ADR-013). Ohne das Mitführen
        # bliebe die Spalte leer, und der Löschlauf fasste den Knoten nie an.
        node.archived_at = (
            datetime.now(timezone.utc) if payload.status == "archived" else None
        )

    if payload.valid_until_gesetzt:
        node.valid_until = payload.valid_until

    # Umbenennen ändert bei vielen Typen den Vektor (bis 0.17 zog dieser Weg ihn nicht nach).
    veraltet = await vektor_veraltet_mit_aliasen(db, node, vektor_vorher)
    await db.commit()
    if veraltet:
        await enqueue_embedding_job(node.id, db)
    await db.refresh(node)
    await _schreibrechte_setzen([node], user, db)
    return node


# ── DELETE /api/context/nodes/{id} ────────────────────────────────────────────

@router.delete("/nodes/{node_id}", status_code=204)
async def delete_node(
    node_id: UUID,
    force: bool = Query(
        default=False,
        description="Admin-Override: löscht trotz fremder Referenzen (Kaskade!).",
    ),
    db: AsyncSession = Depends(get_db),
    # Rollenoffen: Löschen des Eigenen ist Betroffenenrecht (ADR-019). Geschützt
    # bleibt es doppelt — `_check_write_permission` (nur Eigentümerin) und die
    # F7-Regel unten (fremde Verweise blockieren). `force` bleibt Admins vorbehalten.
    user: JwtPayload = Depends(get_current_user),
):
    """Löscht einen Knoten samt seiner `part_of`-Kinder.

    Gibt **409** zurück, wenn aktive Knoten **anderer** Eigentümer darauf verweisen
    (F7-Regel, ADR-019) — mit der Referenzliste im `detail`, damit die Oberfläche sie
    zeigen und Archivieren anbieten kann.
    """
    node = await db.get(ContextNode, node_id)
    if node is None or node.status == "deleted":
        raise HTTPException(status_code=404, detail="Baustein nicht gefunden")
    await _check_write_permission(node, user, db)
    # Ein Curriculum-Entwurf als Ganzes (0.45, E12): nicht jedes Mitglied der Fachschaft.
    if node.content_type == "curriculum" and not await darf_loeschen(db, node, user):
        raise HTTPException(status_code=403, detail=(
            "Einen Entwurf löschen die Person, die ihn angelegt hat, Fachvorsitzende und Admins."))

    # Planung hat ihren eigenen Weg (0.42.4), wie beim Kopieren: Dieser hier kennt weder die
    # Sperre für nachbereitete Stunden noch Termin und Reihenfolge der Einheit. Auch nicht mit
    # `force` — der Planer löscht Stunden (`DELETE /planning/lessons/{id}`) und Einheiten selbst.
    from app.context.taxonomy import PLANUNG_CONTENT_TYPES

    pruefe_eigener_weg(node.content_type)  # Jahresverlaufsplan (BD): eigene Endpunkte
    if node.content_type in PLANUNG_CONTENT_TYPES:
        raise HTTPException(
            status_code=422,
            detail="Planung löschst du im Planer: Stunden im Stundenentwurf oder unter „Einheiten“.",
        )

    # Rekursiv alle untergeordneten Knoten einsammeln: Kinder zeigen per
    # 'part_of'-Kante (from_node = Kind, to_node = Elternteil) auf ihr Elternteil.
    # So wird z. B. ein ganzes Curriculum (Curriculum → Kapitel → Lernsequenz)
    # in einem Rutsch gelöscht, statt verwaiste Knoten zu hinterlassen. Die
    # Kanten selbst verschwinden über ON DELETE CASCADE der FK-Constraints.
    to_delete: set[UUID] = {node_id}
    frontier: list[UUID] = [node_id]
    while frontier:
        current = frontier.pop()
        child_rows = await db.execute(
            sa.select(ContextEdge.from_node_id).where(
                ContextEdge.to_node_id == current,
                ContextEdge.relation == "part_of",
            )
        )
        for (child_id,) in child_rows:
            if child_id not in to_delete:
                to_delete.add(child_id)
                frontier.append(child_id)

    # ── F7: Archivieren vor Löschen (ADR-019) ────────────────────────────────
    # Zeigen **aktive Knoten anderer Eigentümer** auf diesen, ist Löschen die falsche
    # Aktion: Es reißt in fremde Planungen ein Loch, das dort niemand erklären kann.
    # Archivieren erhält die Kanten und ist reversibel — deshalb 409 statt 204, mit der
    # Liste der Referenzen als Begründung.
    #
    # Eigene Referenzen blockieren nicht: Wer sein Curriculum und das darin verlinkte
    # Blatt löscht, weiß, was er tut. Admins können mit `force=true` durchgreifen — dann
    # gilt wieder die Kaskade unten.
    if not force:
        # Verweise von außen auf den ganzen Teilbaum — nicht die eigenen Teile: Kapitel und
        # Lernsequenzen hängen per `part_of` am Curriculum und gehören oft einem anderen Eigentümer
        # (Import). Bis 0.63 zählten sie als „fremde Verweise“ und sperrten das Löschen (Jan, 27.11.2026).
        referenzen = (await db.execute(
            sa.select(ContextNode.id, ContextNode.title, ContextNode.content_type,
                      ContextEdge.relation, ContextNode.owner_pseudonym)
            .join(ContextEdge, ContextEdge.from_node_id == ContextNode.id)
            .where(
                ContextEdge.to_node_id.in_(list(to_delete)),
                ContextNode.status == "active",
                ContextNode.id.notin_(list(to_delete)),
            )
            .limit(200)
        )).all()
        fremde = list({r.id: r for r in referenzen if r.owner_pseudonym != user.sub}.values())
        if fremde:
            raise HTTPException(
                status_code=409,
                detail={
                    "grund": "referenziert",
                    "nachricht": (
                        f"{len(fremde)} aktive Bausteine anderer verweisen auf diesen. "
                        "Archivieren erhält die Verweise; Löschen würde sie brechen."
                    ),
                    "referenzen": [
                        NodeReferenzRead(
                            id=r.id, title=r.title, content_type=r.content_type,
                            relation=r.relation, fremd=True,
                        ).model_dump(mode="json")
                        for r in fremde
                    ],
                },
            )
    elif "admin" not in user.roles:
        raise HTTPException(
            status_code=403,
            detail="`force` ist Admins vorbehalten — sonst archivieren.",
        )

    for nid in to_delete:
        n = await db.get(ContextNode, nid)
        if n is not None:
            await db.delete(n)
    await db.commit()


# ── Context Anchors ────────────────────────────────────────────────────────

@router.get(
    "/assistants/{assistant_id}/anchors",
    response_model=list[ContextAnchorRead],
)
async def list_context_anchors(
    assistant_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: JwtPayload = Depends(get_current_user),
) -> list[ContextAnchorRead]:
    await _check_anchor_permission(assistant_id, db, current_user)

    result = await db.execute(
        sa.select(
            AssistantContextAnchor.assistant_id,
            AssistantContextAnchor.node_id,
            AssistantContextAnchor.role,
            ContextNode.title.label("node_title"),
            ContextNode.content_type.label("node_content_type"),
        )
        .join(ContextNode, ContextNode.id == AssistantContextAnchor.node_id)
        .where(AssistantContextAnchor.assistant_id == assistant_id)
    )
    rows = result.mappings().all()
    return [ContextAnchorRead(**dict(row)) for row in rows]


@router.post(
    "/assistants/{assistant_id}/anchors",
    response_model=ContextAnchorRead,
    status_code=201,
)
async def add_context_anchor(
    assistant_id: int,
    body: ContextAnchorCreate,
    db: AsyncSession = Depends(get_db),
    current_user: JwtPayload = Depends(get_current_user),
) -> ContextAnchorRead:
    await _check_anchor_permission(assistant_id, db, current_user)

    # Knoten laden und validieren
    node = await db.get(ContextNode, body.node_id)
    if node is None or node.status != "active":
        raise HTTPException(status_code=404, detail="Baustein nicht gefunden oder inaktiv")

    # Fuer retrieval_scope: nur strukturell sinnvolle Typen zulassen
    if body.role == "retrieval_scope" and node.content_type not in VALID_SCOPE_ANCHOR_TYPES:
        raise HTTPException(
            status_code=422,
            detail=(
                f"content_type '{node.content_type}' ist kein gueltiger retrieval_scope-Anker. "
                f"Erlaubt: {sorted(VALID_SCOPE_ANCHOR_TYPES)}"
            ),
        )

    anchor = AssistantContextAnchor(
        assistant_id=assistant_id,
        node_id=body.node_id,
        role=body.role,
    )
    db.add(anchor)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail="Anker bereits vorhanden")

    await db.commit()
    await db.refresh(node)

    return ContextAnchorRead(
        assistant_id=assistant_id,
        node_id=body.node_id,
        role=body.role,
        node_title=node.title,
        node_content_type=node.content_type,
    )


@router.delete(
    "/assistants/{assistant_id}/anchors/{node_id}/{role}",
    status_code=204,
)
async def remove_context_anchor(
    assistant_id: int,
    node_id: UUID,
    role: str,
    db: AsyncSession = Depends(get_db),
    current_user: JwtPayload = Depends(get_current_user),
) -> None:
    await _check_anchor_permission(assistant_id, db, current_user)

    anchor = await db.get(
        AssistantContextAnchor, (assistant_id, node_id, role)
    )
    if anchor is None:
        raise HTTPException(status_code=404, detail="Anker nicht gefunden")
    await db.delete(anchor)
    await db.commit()


# ── KS-Phase-5 Chat Context Nodes ──────────────────────────────────────────


async def _get_conversation_or_403(
    conversation_id: UUID,
    user: JwtPayload,
    db: AsyncSession,
) -> None:
    """404 wenn Konversation nicht existiert, 403 wenn sie nicht dem Nutzer gehört.

    In der Vorschau nur Vorschau-Chats (`vorschau.darf_chat_sehen`): Seit 0.41 ist das Anheften
    dort erlaubt (`vorschau.ERLAUBT`) — es darf aber nie einen echten Chat der Lehrkraft treffen.
    """
    from app.auth import vorschau

    conv = await db.get(Conversation, conversation_id)
    if conv is None:
        raise HTTPException(status_code=404, detail="Konversation nicht gefunden")
    if not vorschau.darf_chat_sehen(conv, user):
        raise HTTPException(status_code=403, detail="Keine Berechtigung")


async def knoten_beim_anlegen_anheften(
    db: AsyncSession, chat_id: UUID, user: JwtPayload, node_ids: list[UUID]
) -> int:
    """Gepufferte Bausteine an eine eben angelegte Konversation heften — **vor** dem Kontextaufbau.

    Bis 0.41 heftete der Chat sie erst nach der ersten Antwort an (`POST …/nodes`, sobald die
    Konversation eine ID hatte); die erste Antwort sah sie nicht. Dieselben Regeln wie der
    Endpunkt: nur aktive und lesbare Knoten (rollenoffen seit 0.41). Was nicht passt, fällt still
    heraus. Committet nicht — das tut der Chat mit der Konversation.
    """
    zahl = 0
    for node_id in dict.fromkeys(node_ids):
        node = await db.get(ContextNode, node_id)
        if node is None or node.status != "active":
            continue
        try:
            await _check_read_permission(node, user, db)
        except HTTPException:
            continue
        db.add(ChatContextNode(chat_id=chat_id, node_id=node.id))
        zahl += 1
    if zahl:
        await db.flush()
    return zahl


@router.get(
    "/conversations/{conversation_id}/nodes",
    response_model=list[ChatContextNodeRead],
)
async def list_chat_context_nodes(
    conversation_id: UUID,
    db: AsyncSession = Depends(get_db),
    # Rollenoffen seit 0.41: Schüler:innen heften an, was sie lesen dürfen.
    user: JwtPayload = Depends(get_current_user),
):
    await _get_conversation_or_403(conversation_id, user, db)

    result = await db.execute(
        sa.select(ContextNode, ChatContextNode.added_at)
        .join(ChatContextNode, ChatContextNode.node_id == ContextNode.id)
        .where(
            ChatContextNode.chat_id == conversation_id,
            ContextNode.status == "active",
        )
        .order_by(ChatContextNode.added_at)
    )
    return [
        ChatContextNodeRead(
            node_id=node.id,
            category=node.category,
            title=node.title,
            content_type=node.content_type,
            added_at=added_at,
            **anzeige_felder(node),
        )
        for node, added_at in result.all()
    ]


@router.post(
    "/conversations/{conversation_id}/nodes",
    response_model=ChatContextNodeRead,
    status_code=201,
)
async def add_chat_context_node(
    conversation_id: UUID,
    payload: ChatContextNodeAdd,
    db: AsyncSession = Depends(get_db),
    # Rollenoffen seit 0.41: Schüler:innen heften an, was sie lesen dürfen.
    user: JwtPayload = Depends(get_current_user),
):
    await _get_conversation_or_403(conversation_id, user, db)

    # Knoten existiert und ist aktiv?
    node = await db.get(ContextNode, payload.node_id)
    if node is None or node.status != "active":
        raise HTTPException(status_code=404, detail="Baustein nicht gefunden oder inaktiv")

    # Sichtbarkeit prüfen (kein privater/fremd-gruppen Knoten, Audit #1)
    await _check_read_permission(node, user, db)

    existing = await db.get(ChatContextNode, (conversation_id, payload.node_id))
    if existing is not None:
        return ChatContextNodeRead(
            node_id=node.id,
            category=node.category,
            title=node.title,
            content_type=node.content_type,
            added_at=existing.added_at,
            **anzeige_felder(node),
        )

    entry = ChatContextNode(chat_id=conversation_id, node_id=payload.node_id)
    db.add(entry)
    await db.flush()
    await db.commit()

    return ChatContextNodeRead(
        node_id=node.id,
        category=node.category,
        title=node.title,
        content_type=node.content_type,
        added_at=entry.added_at,
        **anzeige_felder(node),
    )


@router.delete(
    "/conversations/{conversation_id}/nodes/{node_id}",
    status_code=204,
)
async def remove_chat_context_node(
    conversation_id: UUID,
    node_id: UUID,
    db: AsyncSession = Depends(get_db),
    # Rollenoffen seit 0.41: Schüler:innen heften an, was sie lesen dürfen.
    user: JwtPayload = Depends(get_current_user),
):
    await _get_conversation_or_403(conversation_id, user, db)

    entry = await db.get(ChatContextNode, (conversation_id, node_id))
    if entry is None:
        raise HTTPException(status_code=404, detail="Eintrag nicht gefunden")
    await db.delete(entry)
    await db.commit()


# ── Hilfesuche nach Sinn (0.82, Päckchen BN, E6) ───────────────────────


class HilfeTreffer(BaseModel):
    titel: str
    pfad: str


class HilfeSucheAntwort(BaseModel):
    treffer: list[HilfeTreffer]


@router.get("/hilfe-suche", response_model=HilfeSucheAntwort)
async def hilfe_suche(
    q: str = Query(..., min_length=3, max_length=200),
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(get_current_user),
):
    """Hilfe-Abschnitte nach Sinn — der zweite Teil der Suche in der Hilfe.

    Die Textsuche läuft im Browser; dieser Endpunkt kommt mit Enter oder bei wenigen
    Treffern dazu („Passt vielleicht auch“). Eine Einbettung je Anfrage auf das
    Systemkonto, Zweck ``hilfesuche``. Gefiltert nach Rolle wie die Hilfe im Chat; in der
    Vorschau gilt die simulierte Rolle. Ist das Einbettungsmodell nicht erreichbar: 503 —
    die Oberfläche zeigt dann nur die Textsuche.
    """
    from app.context.embedding import generate_embedding
    from app.context.search import Suchprofil, hilfe_nach_sinn

    try:
        vektor = await generate_embedding(q.strip(), zweck="hilfesuche")
    except Exception:
        logger.warning("Hilfesuche: Einbettung fehlgeschlagen", exc_info=True)
        raise HTTPException(status_code=503,
                            detail="Die Suche nach Sinn ist gerade nicht verfügbar.")
    profil = Suchprofil(pseudonym=user.sub, rollen=user.roles)
    treffer = await hilfe_nach_sinn(vektor, profil, db)
    return HilfeSucheAntwort(treffer=[HilfeTreffer(titel=t["titel"], pfad=t["pfad"]) for t in treffer])


# ── KS-Phase-5 Semantic Search ──────────────────────────────────────────


@router.post("/search", response_model=SearchEnvelope)
async def search_context_nodes(
    request: ContextSearchRequest,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(get_current_user),
):
    """Suche über sichtbare Knoten anhand eines Freitexts — als Ergebnisumschlag.

    Zwei Aufruferprofile teilen sich diesen Endpunkt:

    * **Vorschlagsfenster** (Suchknopf im Chat) — Identifikation und thematische Auswahl
      mit der Anzeigezahl aus dem Nutzerprofil. Dort ist die Trefferzahl eine Platzfrage.
    * **Suchseite** — dieselben Abschnitte großzügiger, plus die **Aufzählung**, sobald
      eine Facette gesetzt ist. Dann lautet die Frage „alle, die …", und darauf gehört
      eine Zahl statt einer stillschweigend gekürzten Liste.

    Die Facetten verfeinern das Ergebnis, sie sind keine Vorbedingung: Ohne sie liefert
    die Suchseite dasselbe wie der Suchknopf.
    """
    from app.chat.router import subject_of_conversation
    from app.context.filters import Knotenfilter
    from app.context.search import Suchprofil, aufzaehlung, suche
    from app.context.taxonomy import PLANUNG_CONTENT_TYPES

    # Ohne eigene Angabe die Anzeigezahl aus dem Nutzerprofil (Vorschlagsfenster).
    limit = request.limit or await anzeige_limit(db, user.sub)

    # Fachbezug nur aus einer Konversation, die der/die Suchende auch sehen darf — sonst
    # verriete die Trefferreihenfolge etwas über fremde Konversationen.
    subject_id = None
    if request.conversation_id is not None:
        conv = await db.get(Conversation, request.conversation_id)
        if conv is not None and conv.pseudonym == user.sub:
            subject_id = await subject_of_conversation(db, request.conversation_id)

    # Reihenfolge der Quellen: die Facette (sie filtert ohnehin), dann die gespeicherte
    # Konversation, zuletzt das Fach eines noch ungespeicherten Chats. Der letzte Fall
    # braucht keine Rechteprüfung — die Zahl kommt aus dem eigenen Browser und wirkt nur
    # auf die Sortierung; sichtbar wird dadurch kein Knoten, der es nicht ohnehin wäre.
    profil = Suchprofil(
        pseudonym=user.sub,
        rollen=user.roles,
        subject_id=request.subject_id or subject_id or request.conversation_subject_id,
        identifikation=limit,
        thematisch=limit,
        aufzaehlung=limit,
        grade=request.grade,
        ohne_typen=PLANUNG_CONTENT_TYPES if request.exclude_planning else (),
    )
    ergebnis = await suche(
        request.query, profil, db, nur_identifikation=request.identification_only
    )

    facetten = Knotenfilter(
        content_type=tuple(request.content_type or ()),
        subject_id=request.subject_id,
        grade=request.grade,
    )
    if request.content_type or request.subject_id or request.grade:
        ergebnis.aufzaehlung = await aufzaehlung(
            facetten, profil, db, gruppierung="fach"
        )

    return ergebnis


# ── KS-Phase-6 Curriculum Endpoints ──────────────────────────────────────


@router.get("/curricula/{curriculum_id}/export")
async def export_curriculum(
    curriculum_id: UUID,
    format: str = Query("yaml", pattern="^(yaml|pdf|docx|odt)$"),
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(get_current_user),
):
    """Exportiert ein Curriculum als YAML (Austausch), PDF (Lesen) oder DOCX/ODT (Weiterbearbeiten)."""
    from app.context.service import load_curriculum_tree
    from app.context.curriculum_export import build_curriculum_export_dict, render_curriculum_pdf

    tree = await load_curriculum_tree(db, curriculum_id)
    if not tree:
        raise HTTPException(status_code=404, detail="Curriculum nicht gefunden oder inaktiv")

    await _curriculum_lesen(db, tree, user)

    meta = tree.get("metadata", {})
    fach_code = meta.get("fach_code", "curriculum")
    jg = meta.get("jahrgangsstufe", "")
    from datetime import date
    date_str = date.today().isoformat()
    filename_base = f"curriculum_{fach_code}_{jg}_{date_str}".replace(" ", "_")

    if format == "yaml":
        import yaml
        from fastapi.responses import Response
        export_dict = await build_curriculum_export_dict(db, tree)
        yaml_text = yaml.safe_dump(export_dict, allow_unicode=True, sort_keys=False)
        return Response(
            content=yaml_text.encode("utf-8"),
            media_type="application/x-yaml",
            headers={"Content-Disposition": f'attachment; filename="{filename_base}.yaml"'},
        )
    elif format in ("docx", "odt"):
        # Seit 0.39 — über Pandoc, mit der schulweiten Vorlage wie in der Werkstatt.
        from fastapi.responses import Response
        from app.context.curriculum_export import render_curriculum_office
        from app.export import pandoc
        from app.export import templates as export_templates
        from app.export.document import EXPORT_MIME

        try:
            data = await render_curriculum_office(
                db, tree, format, reference_doc=export_templates.vorlage(format),
            )
        except pandoc.PandocUnavailable:
            raise HTTPException(status_code=503, detail="Office-Export ist auf diesem Server nicht verfügbar.")
        except pandoc.PandocError as exc:
            raise HTTPException(status_code=422, detail=f"Export fehlgeschlagen: {exc}")
        return Response(
            content=data,
            media_type=EXPORT_MIME[format],
            headers={"Content-Disposition": f'attachment; filename="{filename_base}.{format}"'},
        )
    else:
        from fastapi.responses import Response
        pdf_bytes = await render_curriculum_pdf(db, tree)
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{filename_base}.pdf"'},
        )


async def _curriculum_rechte(db: AsyncSession, tree: dict, user: JwtPayload) -> dict:
    """Was die Person am Curriculum darf — für Knöpfe und Hinweise (0.45, Schritt 4).

    `can_edit` nach `schreibrecht`; `darf_veroeffentlichen` nur bei Entwürfen, sonst `wer`;
    `darf_kopieren` („Als Entwurf kopieren“) für die Fachschaft an veröffentlichten Curricula;
    `offener_entwurf`: die schon begonnene Kopie (höchstens eine je Curriculum); `kopie_von`:
    das Curriculum, das ein Entwurf beim Veröffentlichen ersetzt.
    """
    status, fach = tree.get("status"), tree.get("subject_id")
    entwurf_recht = await darf_entwurf_bearbeiten(db, fach, user)
    aus = {
        "can_edit": await darf_schreiben(db, status, fach, user),
        "darf_veroeffentlichen": status == ENTWURF and await darf_veroeffentlichen(db, fach, user),
        "wer_veroeffentlicht": wer_veroeffentlicht(),
        "darf_kopieren": status == "active" and entwurf_recht,
        "darf_loeschen": await darf_loeschen(db, await db.get(ContextNode, tree["id"]), user),
        "offener_entwurf": None,
        "kopie_von": None,
    }
    if status == "active" and entwurf_recht:
        offen = await _offener_entwurf(db, tree["id"])
        aus["offener_entwurf"] = {"id": offen.id, "title": offen.title} if offen else None
    vorgaenger_id = (tree.get("metadata") or {}).get("kopie_von")
    if status == ENTWURF and vorgaenger_id:
        vorgaenger = await db.get(ContextNode, UUID(vorgaenger_id))
        if vorgaenger is not None and vorgaenger.status == "active":
            aus["kopie_von"] = {"id": vorgaenger.id, "title": vorgaenger.title}
    return aus


async def _offener_entwurf(db: AsyncSession, curriculum_id) -> ContextNode | None:
    from app.context.curriculum_entwurf import offener_entwurf

    return await offener_entwurf(db, curriculum_id)


async def _curriculum_lesen(db: AsyncSession, tree: dict, user: JwtPayload) -> None:
    """Lesen eines Curriculums prüfen — Scope und, bei Entwürfen, die Fachschaft (0.45).

    Jeder Weg, der einen Baum aus `load_curriculum_tree` ausliefert, geht hier durch; die
    Funktion lädt Entwürfe mit.
    """
    if tree.get("status") == ENTWURF:
        pruefe_entwurf_lesen(user)
    _check_curriculum_read_permission(tree, user)


async def _lesbares_curriculum(db: AsyncSession, curriculum_id: UUID, user: JwtPayload) -> ContextNode:
    """Den Curriculum-Knoten holen und das Lesen prüfen — ohne den ganzen Baum."""
    node = await db.get(ContextNode, curriculum_id)
    if node is None or node.content_type != "curriculum" or node.status not in LESBARE_STATUS:
        raise HTTPException(status_code=404, detail="Curriculum nicht gefunden oder inaktiv")
    await _curriculum_lesen(db, {
        "read_scope": node.read_scope, "owner_pseudonym": node.owner_pseudonym,
        "status": node.status, "subject_id": node.subject_id}, user)
    return node


@router.post("/querverweise", response_model=dict[str, list[QuerverweisRead]])
async def querverweise_lesen(
    payload: QuerverweiseAnfrage,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(get_current_user),
):
    """Querverweise des Bildungsplans in andere Fächer, je Kompetenz (AY Teil 1, Schritt 3).

    POST nur wegen der Länge der Liste (ein Fachplan hat bis zu 1.250 Kompetenzen) — der Weg
    liest nur und steht deshalb in `vorschau.ERLAUBT`. Ein Leserecht je Curriculum braucht es
    nicht: Die Funktion nimmt nur Bildungsplan-Knoten als Quelle und Ziel, die alle lesen
    dürfen; andere IDs übergeht sie. So deckt ein Weg Lesesicht, Bearbeitung (auch noch nicht
    gespeicherte Kompetenzen) und Bildungsplan-Ansicht ab. Die Fundstellen im anderen Fach
    (Schritt 5) folgen dem Leserecht der Person — Entwürfe nur, wer sie lesen darf.
    """
    from app.context.querverweise import querverweise

    return await querverweise(db, payload.kompetenz_ids, user,
                              nur_veroeffentlicht=payload.nur_veroeffentlicht)


@router.post("/curricula/{curriculum_id}/begriffe/aufloesen", response_model=list[dict])
async def begriffe_im_curriculum_aufloesen(
    curriculum_id: UUID,
    payload: BegriffeAufloesenAnfrage,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(get_current_user),
):
    """Namen gegen die Begriffe des Fachs abgleichen, wie `CurriculumRead.begriffe` (0.44, AQ).

    Für Namen, die im Editor neu dazukommen, und um nach dem Anlegen eines Begriffs neu zu
    prüfen — der Baum muss dafür nicht neu geladen werden.
    """
    from app.context.curriculum_begriffe import namen_aufloesen, namen_normalisieren

    node = await _lesbares_curriculum(db, curriculum_id, user)
    # Jeder Name für sich normalisiert, nicht zusammengefasst: Der Editor ordnet die Antwort
    # über Name und Fassung seinen Chips zu — auch „Oxidation“ und „oxidation“ aus zwei Einträgen.
    paare = list(dict.fromkeys(
        (e["name"], e.get("fassung")) for n in payload.namen for e in namen_normalisieren([n.model_dump()])))
    return await namen_aufloesen(db, user, node.subject_id, paare)


@router.get("/curricula/{curriculum_id}/begriffe/fehlend")
async def fehlende_begriffe_im_curriculum(
    curriculum_id: UUID,
    format: str = Query("json", pattern="^(json|txt|zip)$"),
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(get_current_user),
):
    """Begriffe, die das Curriculum nennt und die Bibliothek nicht kennt (0.44, AQ, Weg 2).

    `json`: `{fehlend: [{name, fassung, anzahl, kapitel}], mehrdeutig: [...]}` — dieselbe
    Auflösung wie `CurriculumRead.begriffe`, also für die lesende Person. `txt`: die schlichte
    Liste. `zip`: Markdown-Gerüste im Vault-Format für den Fachbegriffe-Upload (E7).
    """
    from datetime import date

    from fastapi.responses import Response

    from app.context.curriculum_begriffe import (
        begriffe_aufloesen, fehlende_begriffe, fehlliste_text, gerueste_zip,
    )
    from app.context.service import load_curriculum_tree

    tree = await load_curriculum_tree(db, curriculum_id)
    if not tree:
        raise HTTPException(status_code=404, detail="Curriculum nicht gefunden oder inaktiv")
    await _curriculum_lesen(db, tree, user)
    liste = fehlende_begriffe(tree, await begriffe_aufloesen(db, tree, user))
    if format == "json":
        return liste

    stand = date.today().isoformat()
    meta = tree.get("metadata") or {}
    basis = f"begriffe_fehlend_{meta.get('fach_code', 'curriculum')}_{meta.get('jahrgangsstufe', '')}_{stand}"
    basis = re.sub(r"[^A-Za-z0-9_.-]+", "_", basis)
    titel = tree.get("title") or ""
    if format == "txt":
        return Response(
            content=fehlliste_text(titel, liste, stand).encode("utf-8"),
            media_type="text/plain; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{basis}.txt"'},
        )
    fach = await db.get(Subject, tree["subject_id"]) if tree.get("subject_id") else None
    return Response(
        content=gerueste_zip(titel, fach.name if fach else "", liste, stand),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{basis}.zip"'},
    )


@router.get("/curricula/{curriculum_id}/fachmethoden", response_model=list[dict])
async def fachmethoden_vorschlaege(
    curriculum_id: UUID,
    q: str = Query("", max_length=200),
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(get_current_user),
):
    """Fachmethoden, die in den lesbaren Curricula des Fachs schon stehen (0.44, AQ, Punkt 10).

    Gegen auseinanderlaufende Schreibweisen: `[{name, anzahl}]`, je Name die häufigste
    Schreibweise, Treffer am Anfang zuerst, dann nach Häufigkeit.
    """
    from app.context.curriculum_begriffe import fachmethoden_des_fachs

    node = await _lesbares_curriculum(db, curriculum_id, user)
    return await fachmethoden_des_fachs(db, user, node.subject_id, q)


async def _entwurfsbaum(db: AsyncSession, curriculum_id: UUID, user: JwtPayload, status: str) -> dict:
    from app.context.service import load_curriculum_tree

    tree = await load_curriculum_tree(db, curriculum_id)
    if not tree:
        raise HTTPException(status_code=404, detail="Curriculum nicht gefunden oder inaktiv")
    await _curriculum_lesen(db, tree, user)
    if tree["status"] != status:
        raise HTTPException(status_code=409, detail=(
            "Das Curriculum ist kein Entwurf." if status == ENTWURF else "Das Curriculum ist nicht veröffentlicht."))
    return tree


@router.get("/curricula/{curriculum_id}/publish")
async def veroeffentlichen_uebersicht(
    curriculum_id: UUID,
    ersetzen: UUID | None = Query(default=None, description="Curriculum derselben Stufe, das der Entwurf ersetzen soll (0.64)."),
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    """Übersicht vor dem Veröffentlichen eines Entwurfs (0.45, Punkt 7) — warnt, sperrt nicht.
    `gleiche_stufe` nennt veröffentlichte Curricula derselben Stufe und Fassung (0.64)."""
    from app.context.curriculum_veroeffentlichen import uebersicht

    tree = await _entwurfsbaum(db, curriculum_id, user, ENTWURF)
    return {**await uebersicht(db, tree, user, ersetzen),
            "darf_veroeffentlichen": await darf_veroeffentlichen(db, tree["subject_id"], user),
            "wer_veroeffentlicht": wer_veroeffentlicht()}


@router.post("/curricula/{curriculum_id}/publish")
async def curriculum_veroeffentlichen(
    curriculum_id: UUID,
    ersetzen: UUID | None = Query(default=None, description="Curriculum derselben Stufe, das der Entwurf ersetzt (0.64)."),
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    """Veröffentlicht einen Entwurf (E9); eine Kopie ersetzt ihren Vorgänger (E15).

    Der einzige Weg aus dem Status `draft` — die allgemeinen PATCH-Wege weisen ihn ab. Je Fach,
    Stufe und Fassung gilt ein Curriculum (0.64): Gibt es schon eines, ersetzt der Entwurf es
    (`ersetzen`), sonst `409` mit den Curricula im `detail`.
    """
    from app.context.curriculum_veroeffentlichen import GleicheStufe, veroeffentlichen

    tree = await _entwurfsbaum(db, curriculum_id, user, ENTWURF)
    if not await darf_veroeffentlichen(db, tree["subject_id"], user):
        raise HTTPException(status_code=403, detail=f"Veröffentlichen dürfen: {wer_veroeffentlicht()}.")
    try:
        ergebnis = await veroeffentlichen(db, tree, user, ersetzen)
    except GleicheStufe as e:
        raise HTTPException(status_code=409, detail={
            "grund": "gleiche_stufe", "nachricht": str(e),
            "curricula": [{"id": str(c.id), "title": c.title} for c in e.curricula]}) from None
    await db.commit()
    return ergebnis


@router.get("/curricula/{curriculum_id}/archive")
async def archivieren_uebersicht(
    curriculum_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    """Übersicht vor dem Archivieren eines veröffentlichten Curriculums (Hilfe-Durchsicht D,
    Schritt 5): Einheiten dieses Schuljahrs an seinen Kapiteln und Jahresverlaufspläne, die es
    nennen — sie bleiben und zeigen danach, dass ihr Kapitel nicht mehr gilt."""
    from app.context.curriculum_archivieren import uebersicht

    tree = await _entwurfsbaum(db, curriculum_id, user, "active")
    return {**await uebersicht(db, tree),
            "darf_archivieren": await darf_schreiben(db, "active", tree["subject_id"], user),
            "wer_veroeffentlicht": wer_veroeffentlicht()}


@router.post("/curricula/{curriculum_id}/archive")
async def curriculum_archivieren(
    curriculum_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    """Archiviert ein veröffentlichtes Curriculum samt Kapiteln und Lernsequenzen. Recht wie
    Ändern eines veröffentlichten Curriculums (Fachvorsitz bzw. Fachschaft, Admins)."""
    from app.context.curriculum_archivieren import archivieren

    tree = await _entwurfsbaum(db, curriculum_id, user, "active")
    if not await darf_schreiben(db, "active", tree["subject_id"], user):
        raise HTTPException(status_code=403, detail=f"Archivieren dürfen: {wer_veroeffentlicht()}.")
    knoten = await archivieren(db, tree, user)
    await db.commit()
    return {"archiviert": knoten}


@router.get("/curricula/{curriculum_id}/history")
async def curriculum_verlauf_lesen(
    curriculum_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    """Verlauf für „Rückgängig“ (0.46): Zahl der Stände und Zeit des jüngsten."""
    from app.context.curriculum_verlauf import verlauf

    await _require_curriculum_write(db, curriculum_id, user)
    return await verlauf(db, curriculum_id, user.sub)


@router.post("/curricula/{curriculum_id}/history", status_code=201)
async def curriculum_sichern(
    curriculum_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    """Hält den Stand fest — der Editor ruft das vor jedem Speichern (0.46)."""
    from app.context.curriculum_verlauf import sichern, verlauf

    await _require_curriculum_write(db, curriculum_id, user)
    await sichern(db, curriculum_id, grund="editor", von=user.sub)
    await db.commit()
    return await verlauf(db, curriculum_id, user.sub)


@router.post("/curricula/{curriculum_id}/undo")
async def curriculum_zuruecknehmen(
    curriculum_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    """Nimmt die letzte Speicherung zurück (Editor oder Assistent, 0.46)."""
    from app.context.curriculum_verlauf import verlauf, zuruecknehmen

    node = await _require_curriculum_write(db, curriculum_id, user)
    ergebnis = await zuruecknehmen(db, node)
    await db.commit()
    return {"zurueckgenommen": ergebnis, **await verlauf(db, curriculum_id, user.sub)}


@router.post("/curricula/{curriculum_id}/copy", status_code=201)
async def curriculum_als_entwurf_kopieren(
    curriculum_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    """„Als Entwurf kopieren“ (E13): der Weg für Änderungen an einem veröffentlichten Curriculum.

    Für die Fachschaft und Admins. Die Kopie behält den Titel, gehört der kopierenden Person und
    ersetzt beim Veröffentlichen das Original. Höchstens ein offener Entwurf je Curriculum —
    sonst 409 mit dessen Kennung (`entwurf_id`), damit die Oberfläche dorthin führt.

    Auch aus einem **archivierten** Curriculum (Hilfe-Durchsicht D, 5.1b; ersetzt E16): Zurückholen
    lässt es sich nicht, aber als Vorlage für einen neuen Entwurf dienen. Der ersetzt beim
    Veröffentlichen das geltende Curriculum der Stufe, wenn man es wählt (0.64).
    """
    from app.context.relink import duplicate_curriculum

    alt = await db.get(ContextNode, curriculum_id)
    if alt is not None and alt.content_type == "curriculum" and alt.status == "archived":
        return await _archiviertes_kopieren(db, alt, user)
    tree = await _entwurfsbaum(db, curriculum_id, user, "active")
    if not await darf_entwurf_bearbeiten(db, tree["subject_id"], user):
        raise HTTPException(status_code=403, detail="Kopieren darf die Fachschaft des Fachs.")
    if (offen := await _offener_entwurf(db, curriculum_id)) is not None:
        raise HTTPException(status_code=409, detail={
            "message": "Zu diesem Curriculum gibt es schon einen Entwurf.", "entwurf_id": str(offen.id)})
    neu_id, _ = await duplicate_curriculum(db, curriculum_id, owner=user.sub, titel=tree["title"])
    await db.commit()
    return {"id": neu_id}


async def _archiviertes_kopieren(db: AsyncSession, alt: ContextNode, user: JwtPayload) -> dict:
    """Ein archiviertes Curriculum als neuen Entwurf kopieren (5.1b). Das Recht ist dasselbe wie
    beim Kopieren eines veröffentlichten; ein archiviertes zu lesen gibt es sonst nicht."""
    from app.context.relink import duplicate_curriculum

    if not await darf_entwurf_bearbeiten(db, alt.subject_id, user):
        raise HTTPException(status_code=403, detail="Kopieren darf die Fachschaft des Fachs.")
    if (offen := await _offener_entwurf_aus_archiv(db, alt.id)) is not None:
        raise HTTPException(status_code=409, detail={
            "message": "Aus diesem Curriculum gibt es schon einen Entwurf.", "entwurf_id": str(offen.id)})
    neu_id, _ = await duplicate_curriculum(db, alt.id, owner=user.sub, titel=alt.title, aus_archiv=True)
    await db.commit()
    return {"id": neu_id}


async def _offener_entwurf_aus_archiv(db: AsyncSession, curriculum_id) -> ContextNode | None:
    from app.context.curriculum_entwurf import offener_entwurf

    return await offener_entwurf(db, curriculum_id, schluessel="aus_archiv")


@router.get("/curricula/by-subject/{subject_id}/pk-coverage")
async def pk_abdeckung_route(
    subject_id: int,
    bp_version: str,
    entwuerfe: bool = False,
    format: str = Query("json", pattern="^(json|pdf)$"),
    nur_luecken: bool = False,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(get_current_user),
):
    """Abdeckung der PK einer Fassung über alle Curricula des Fachs in ihr (0.46, Schritt 9).

    `entwuerfe` wie bei der Bandabdeckung; `format=pdf` als PDF (`nur_luecken`: nur PK ohne
    Lernsequenz)."""
    from app.context.curriculum_baender import abdeckung_pdf, pk_abdeckung

    aus = await pk_abdeckung(db, subject_id, bp_version, await _lesbare_curricula(db, subject_id, user), entwuerfe)
    if format == "pdf":
        import re
        from datetime import date

        from fastapi.responses import Response

        fach = await db.get(Subject, subject_id)
        name = re.sub(r"[^\w.-]+", "_", f"pk_abdeckung_{fach.fach_code if fach else subject_id}_{bp_version}_{date.today()}")
        return Response(content=abdeckung_pdf(aus, fach.name if fach else "", nur_luecken),
                        media_type="application/pdf",
                        headers={"Content-Disposition": f'attachment; filename="{name}.pdf"'})
    return aus


@router.get("/curricula/{curriculum_id}/band")
async def curriculum_band(
    curriculum_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(get_current_user),
):
    """Band des Curriculums und die Bänder zur Wahl (0.46, Schritt 8) — die Auswahl im Editor.

    `baender_zur_wahl` ist nur gefüllt, wenn die Stufen mehrere Bänder berühren (Oberstufe:
    Basis- und Leistungsfach)."""
    from app.context.curriculum_abdeckung import _bp_version, baender_fuer
    from app.context.service import load_curriculum_tree

    tree = await load_curriculum_tree(db, curriculum_id)
    if not tree:
        raise HTTPException(status_code=404, detail="Curriculum nicht gefunden oder inaktiv")
    await _curriculum_lesen(db, tree, user)
    cur = await db.get(ContextNode, curriculum_id)
    bp = _bp_version(cur)
    if cur.subject_id is None or not bp:
        return {"band": None, "baender_zur_wahl": []}
    band, kandidaten = await baender_fuer(db, cur.subject_id, bp, cur.min_grade, cur.max_grade,
                                          (cur.metadata_ or {}).get("band"))
    return {"band": band.als_dict() if band else None,
            "baender_zur_wahl": [b.als_dict() for b in kandidaten] if len(kandidaten) > 1 else []}


@router.get("/curricula/{curriculum_id}/coverage")
async def curriculum_abdeckung(
    curriculum_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(get_current_user),
):
    """Abdeckung der Kompetenzen des Bands (0.45, Päckchen AP Teil A, Punkt 6).

    Je IK: `verknuepft`, `partiell` oder `fehlt` (bei fehlenden und partiellen mit den anderen
    veröffentlichten Curricula des Bands, die sie verknüpfen); je PK die Zahl der Lernsequenzen.
    Gespeicherter Stand — der Editor lädt nach dem Speichern neu.
    """
    from app.context.curriculum_abdeckung import abdeckung
    from app.context.service import load_curriculum_tree

    tree = await load_curriculum_tree(db, curriculum_id)
    if not tree:
        raise HTTPException(status_code=404, detail="Curriculum nicht gefunden oder inaktiv")
    await _curriculum_lesen(db, tree, user)
    return await abdeckung(db, tree)


@router.get("/leitlinien/{node_id}/uebersicht")
async def leitlinien_uebersicht_route(
    node_id: UUID,
    nur_veroeffentlicht: bool = False,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(require_any_role(["teacher", "admin"])),
):
    """Schulweite Übersicht einer Leitlinie oder Leitperspektive (0.53, Päckchen AU).

    Je Aspekt die Fundstellen in allen lesbaren Curricula, Entwürfe gekennzeichnet mitgezählt
    (F3); `nur_veroeffentlicht` zeigt den gültigen Stand. Nur Lehrkräfte und Admins (F2) — in
    der Vorschau sind die Rollen die einer Schüler:in, die Route ist dort also gesperrt.
    """
    from app.context.leitlinien_uebersicht import leitlinien_uebersicht

    aus = await leitlinien_uebersicht(db, node_id, user, nur_veroeffentlicht=nur_veroeffentlicht)
    if aus is None:
        raise HTTPException(status_code=404, detail="Leitlinie oder Leitperspektive nicht gefunden")
    return aus


@router.get("/curricula/{curriculum_id}", response_model=CurriculumRead)
async def get_curriculum(
    curriculum_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(get_current_user),
):
    """Gibt das vollständige Curriculum als verschachteltes Objekt zurück.

    `begriffe`: die Begriffe der Einträge, aufgelöst für die lesende Person (0.44, AQ).
    """
    from app.context.curriculum_begriffe import begriffe_aufloesen
    from app.context.service import load_curriculum_tree

    tree = await load_curriculum_tree(db, curriculum_id)
    if not tree:
        raise HTTPException(status_code=404, detail="Curriculum nicht gefunden oder inaktiv")

    await _curriculum_lesen(db, tree, user)

    return {
        **await _curriculum_rechte(db, tree, user),
        "id": tree["id"],
        "title": tree["title"],
        "metadata": tree["metadata"],
        "subject_id": tree["subject_id"],
        "write_scope_group_id": tree["write_scope_group_id"],
        "status": tree["status"],
        "kapitel": tree["kapitel"],
        "begriffe": await begriffe_aufloesen(db, tree, user),
        "vernetzung_schuljahr": _vernetzung_schuljahr(tree),
    }


def _vernetzung_schuljahr(tree: dict) -> str | None:
    """Schuljahr, ab dem die Fassung des Curriculums alle seine Stufen deckt (0.88.6) — für den
    Weg in die Vernetzung der Fächer. None, wenn sie es schon tut."""
    from app.context import vernetzung_zeit as vz
    from app.context.editions import aktuelles_schuljahr_start, ganz_ab, load_edition_schedule, load_subjects_config

    bp_version = (tree.get("metadata") or {}).get("bp_version")
    if not bp_version:
        return None
    jahr = ganz_ab(load_edition_schedule(load_subjects_config()), bp_version,
                   tree.get("min_grade"), tree.get("max_grade"), aktuelles_schuljahr_start())
    return vz.schuljahr_text(jahr) if jahr is not None else None


@router.get("/curricula/{curriculum_id}/absprachen")
async def get_curriculum_absprachen(
    curriculum_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(get_current_user),
) -> dict:
    """Absprachen mit anderen Fächern (0.63, AY Teil 2): je Kapitel die eigenen und die anderer
    Fächer, die hierher zeigen, dazu die an das Fach ohne Kapitel. Lesen wie das Curriculum."""
    from app.context.absprachen import absprachen_des_curriculums

    node = await _lesbares_curriculum(db, curriculum_id, user)
    return await absprachen_des_curriculums(db, node, user)


@router.patch("/curricula/{curriculum_id}", response_model=CurriculumRead)
async def update_curriculum_meta(
    curriculum_id: UUID,
    payload: CurriculumMetaUpdate,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(get_current_user),
):
    """Titel, Jahrgangsband und Quelle eines Curriculums ändern.

    Mehr geht hier bewusst nicht. Insbesondere bleibt `bp_version` unangetastet: Sie
    entscheidet, gegen welche Bildungsplan-Edition die IK-/PK-Verweise aufgelöst wurden,
    und ist deshalb kein Etikett, sondern Teil der Datenstruktur. Der geprüfte Weg auf eine
    neue Edition ist `POST /curricula/{id}/relink`.
    """
    from app.context.grades import parse_grade_band

    node = await _require_curriculum_write(db, curriculum_id, user)
    aenderungen = payload.model_dump(exclude_unset=True)

    if payload.title is not None:
        node.title = payload.title.strip()

    if payload.jahrgangsstufe is not None:
        neu = payload.jahrgangsstufe.strip()
        alt = (node.metadata_ or {}).get("jahrgangsstufe", "")
        if neu != alt:
            # Metadaten **zusammenführen**, nicht ersetzen: Ein neues Dict zuzuweisen
            # verlöre fach_code, fachplan_id, schulart — und bp_version.
            node.metadata_ = {**(node.metadata_ or {}), "jahrgangsstufe": neu}
            # Das Band ist auch strukturell hinterlegt (Editionsauflösung, Fachfilter).
            node.min_grade, node.max_grade = parse_grade_band(neu)
            await _import_keys_umschreiben(db, node, alt, neu)

    if "quelle" in aenderungen:
        # Hilfe-Durchsicht D, Schritt 5.4: frei änderbar wie der Titel; leer entfernt sie.
        quelle = (payload.quelle or "").strip()
        rest = {k: v for k, v in (node.metadata_ or {}).items() if k != "quelle"}
        node.metadata_ = {**rest, "quelle": quelle} if quelle else rest

    if aenderungen:
        await db.commit()

    from app.context.curriculum_begriffe import begriffe_aufloesen
    from app.context.service import load_curriculum_tree

    tree = await load_curriculum_tree(db, curriculum_id)
    return {
        "id": tree["id"],
        "title": tree["title"],
        "metadata": tree["metadata"],
        "subject_id": tree["subject_id"],
        "write_scope_group_id": tree["write_scope_group_id"],
        "status": tree["status"],
        "kapitel": tree["kapitel"],
        **await _curriculum_rechte(db, tree, user),
        "begriffe": await begriffe_aufloesen(db, tree, user),
    }


async def _import_keys_umschreiben(
    db: AsyncSession, node: ContextNode, alt: str, neu: str
) -> None:
    """`import_key` des Curriculums und seiner Kapitel/Lernsequenzen nachziehen.

    Warum das sein muss: Der Schlüssel enthält das Jahrgangsband und dient dem Anlegepfad
    als Idempotenz- bzw. Dublettenschlüssel. Bliebe er nach einer Umbenennung stehen,
    entstünde ein stiller Konflikt — wer später ein Curriculum für das **alte** Band
    anlegt, träfe auf dieses umbenannte hier und überschriebe es.

    ⚠️ **Es gibt zwei Schlüsselformate**, weil es zwei Anlegepfade gibt:

    * ``{fachplan_id}_{band}`` — `import_curriculum_from_draft` (YAML-/CLI-Import),
      Kapitel und Lernsequenzen hängen ihre Nummern hinten an;
    * ``new_{pseudonym}_{fach_code}_{band}_{bp_version}`` — `POST /curricula/new`, der Weg
      der Oberfläche. Hier steht das Band **in der Mitte**, und die Kapitel entstehen erst
      später im Editor und tragen gar keinen Schlüssel.

    Deshalb wird das Band als ganzes Segment zwischen Unterstrichen ersetzt, statt einen
    Präfix aus `fachplan_id` zu rekonstruieren: Das trägt beide Formate. Die Kinder werden
    anschließend über den **alten Schlüssel des Curriculums** als Präfix gefunden.
    """
    alt_schluessel = (node.metadata_ or {}).get("import_key") or ""
    if not alt_schluessel or not alt:
        return

    segmente = alt_schluessel.split("_")
    if alt not in segmente:
        # Unbekanntes Format — lieber nichts anfassen als etwas Falsches umschreiben.
        logger.warning(
            "import_key %r enthält das Band %r nicht als Segment — nicht umgeschrieben.",
            alt_schluessel, alt,
        )
        return
    neu_schluessel = "_".join(neu if s == alt else s for s in segmente)

    node.metadata_ = {**(node.metadata_ or {}), "import_key": neu_schluessel}

    # Kinder: bewusst in Python statt als UPDATE mit LIKE — `_` ist in LIKE ein
    # Platzhalter für ein beliebiges Zeichen, und die Schlüssel stecken voller
    # Unterstriche; ein LIKE-Präfix träfe damit auch fremde Curricula. Die Knotenzahl je
    # Curriculum ist klein.
    treffer = await db.execute(
        sa.select(ContextNode).where(
            ContextNode.content_type.in_(["kapitel", "lernsequenz"]),
            ContextNode.status == "active",
            ContextNode.metadata_["import_key"].isnot(None),
        )
    )
    for kind in treffer.scalars().all():
        schluessel = (kind.metadata_ or {}).get("import_key") or ""
        if not schluessel.startswith(f"{alt_schluessel}_"):
            continue
        kind.metadata_ = {
            **(kind.metadata_ or {}),
            "import_key": neu_schluessel + schluessel[len(alt_schluessel) :],
        }


@router.post("/curricula/{curriculum_id}/relink")
async def relink_curriculum_endpoint(
    curriculum_id: UUID,
    apply: bool = Query(default=False, description="false=Vorschau, true=anwenden"),
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(get_current_user),
):
    """Aktualisiert ein Curriculum auf die aktuelle Bildungsplan-Edition.

    ``apply=false`` liefert die Vorschau (Modus + je Kompetenz relink/outdated/current);
    ``apply=true`` wendet an — in-place, oder bei gespaltenem Jahrgangsband als migrierte
    **Kopie** (Original bleibt). Recht wie Curriculum-Bearbeitung: Admin oder Mitglied der
    ``write_scope_group``.
    """
    from app.context.relink import relink_curriculum

    await _require_curriculum_write(db, curriculum_id, user)

    result = await relink_curriculum(db, curriculum_id, apply, owner=user.sub)
    if result is None:
        raise HTTPException(status_code=404, detail="Curriculum nicht gefunden")
    return result


@router.get("/curricula/by-subject/{subject_id}", response_model=list[ContextNodeRead])
async def list_curricula_by_subject(
    subject_id: int,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(get_current_user),
):
    """Gibt alle Curriculum-Knoten eines Fachs zurück.

    Entwürfe (0.45) für Lehrkräfte und Admins (seit 0.52 alle, nicht nur die Fachschaft) — die
    Oberfläche markiert sie über `status`.
    """
    return await _lesbare_curricula(db, subject_id, user)


async def _lesbare_curricula(db: AsyncSession, subject_id: int, user: JwtPayload) -> list[ContextNode]:
    """Die Curricula eines Fachs, die die Person sieht, mit `darf_schreiben` und bei Entwürfen
    `zuletzt_geaendert` — für die Liste, die Übersicht nach Bändern und die Bandabdeckung."""
    status = ["active", ENTWURF] if darf_entwurf_lesen(user) else ["active"]
    result = await db.execute(
        sa.select(ContextNode).where(
            ContextNode.content_type == "curriculum",
            ContextNode.subject_id == subject_id,
            ContextNode.status.in_(status),
            sa.or_(
                ContextNode.read_scope.in_(["global", "school", "subject"]),
                sa.and_(
                    sa.literal(eigenes_zaehlt(user.sub)),
                    ContextNode.owner_pseudonym == user.sub,
                ),
            ),
        ).order_by(ContextNode.metadata_["jahrgangsstufe"])
    )
    curricula = result.scalars().all()
    # `darf_schreiben` nach der Curriculum-Regel (0.45) — die Marke „Bearbeitbar“ in der Liste.
    await _schreibrechte_setzen(curricula, user, db)
    # Entwürfe: letzte Änderung im ganzen Baum (E12) — ein Entwurf läuft nicht ab; wer die Liste
    # durchsieht (Fachschaft, Admins für alle Fächer), sieht, welcher liegen geblieben ist.
    entwuerfe = [c for c in curricula if c.status == ENTWURF]
    if entwuerfe:
        from app.context.curriculum_entwurf import letzte_aenderung

        stand = await letzte_aenderung(db, [c.id for c in entwuerfe])
        for c in entwuerfe:
            c.zuletzt_geaendert = stand.get(c.id, c.updated_at)
    return list(curricula)


@router.get("/curricula/by-subject/{subject_id}/overview")
async def curricula_nach_baendern(
    subject_id: int,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(get_current_user),
):
    """Die Curricula eines Fachs nach Fassung und Band des Bildungsplans (0.46, Schritt 8).

    Fassungen: erst geltende, dann kommende, dann ältere mit Curricula. Bänder aus den
    Bandüberschriften des Plans; Curricula ohne eindeutiges Band unter `nicht_zugeordnet`.
    """
    from app.context.curriculum_baender import uebersicht

    return await uebersicht(db, subject_id, await _lesbare_curricula(db, subject_id, user))


@router.get("/curricula/by-subject/{subject_id}/archived")
async def archivierte_curricula(
    subject_id: int,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    """Archivierte Curricula eines Fachs als Vorlagen für einen neuen Entwurf (Hilfe-Durchsicht D,
    5.1b). Nur für die, die kopieren dürfen (Fachschaft und Admins) — für alle anderen leer: Lesen
    lässt sich ein archiviertes Curriculum nicht, und anders als zum Kopieren braucht man die Liste
    nicht. Neueste zuerst; `entwurf_id`, wenn es aus ihm schon einen offenen Entwurf gibt."""
    if not await darf_entwurf_bearbeiten(db, subject_id, user):
        return []
    alte = (await db.execute(sa.select(ContextNode).where(
        ContextNode.content_type == "curriculum", ContextNode.status == "archived",
        ContextNode.subject_id == subject_id,
    ).order_by(ContextNode.archived_at.desc().nulls_last(), ContextNode.title))).scalars().all()
    entwuerfe = {}
    if alte:
        entwuerfe = {meta["aus_archiv"]: eid for eid, meta in (await db.execute(sa.select(
            ContextNode.id, ContextNode.metadata_).where(
            ContextNode.content_type == "curriculum", ContextNode.status == ENTWURF,
            ContextNode.metadata_["aus_archiv"].astext.in_([str(c.id) for c in alte])))).all()}
    return [{"id": c.id, "title": c.title, "jahrgangsstufe": (c.metadata_ or {}).get("jahrgangsstufe"),
             "bp_version": c.bp_version, "archived_at": c.archived_at,
             "entwurf_id": entwuerfe.get(str(c.id))} for c in alte]


@router.get("/curricula/by-subject/{subject_id}/band-coverage")
async def band_abdeckung_route(
    subject_id: int,
    bp_version: str,
    band: str,
    entwuerfe: bool = False,
    format: str = Query("json", pattern="^(json|pdf)$"),
    nur_luecken: bool = False,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(get_current_user),
):
    """Abdeckung der IK eines Bands über alle ihm zugeordneten Curricula (0.46, Schritt 8).

    `entwuerfe`: Entwürfe einbeziehen (nur, wen die Person sieht); ein Entwurf mit `kopie_von`
    ersetzt dann das Original. Gespeicherter Stand. `format=pdf` liefert dieselbe Liste als PDF
    (`nur_luecken` ohne die verknüpften).
    """
    from app.context.curriculum_baender import abdeckung_pdf, band_abdeckung

    curricula = await _lesbare_curricula(db, subject_id, user)
    aus = await band_abdeckung(db, subject_id, bp_version, band, curricula, entwuerfe)
    if aus is None:
        raise HTTPException(status_code=404, detail="Dieses Band gibt es in der Fassung nicht.")
    if format == "pdf":
        import re
        from datetime import date

        from fastapi.responses import Response

        fach = await db.get(Subject, subject_id)
        name = re.sub(r"[^\w.-]+", "_", f"abdeckung_{fach.fach_code if fach else subject_id}_{band}_{date.today()}")
        return Response(content=abdeckung_pdf(aus, fach.name if fach else "", nur_luecken),
                        media_type="application/pdf",
                        headers={"Content-Disposition": f'attachment; filename="{name}.pdf"'})
    return aus


# ── Curriculum aus vollständigem Entwurf anlegen: ENTFERNT ──────────────────
#
# Hier stand `POST /curricula` (`create_curriculum`). Entfernt am 2026-08-08, weil der
# Endpunkt drei Eigenschaften auf einmal hatte:
#
#  * **Er schrieb nichts.** Weder er noch `import_curriculum_from_draft` noch `get_db`
#    haben committet — die Session wurde ohne Commit geschlossen, also verworfen. Der
#    Aufrufer bekam eine 201 mit vollständigem Curriculum zurück, in der Datenbank stand
#    nichts.
#  * **Ihn rief niemand auf.** `createCurriculumFromDraft` in `api.js` gab es zwar, aber
#    keine Seite benutzte sie, und kein Test deckte den Endpunkt ab. Deshalb ist das nie
#    aufgefallen.
#  * **Es gab ihn doppelt.** Denselben Weg — vollständiger Entwurf rein, Curriculum raus —
#    geht `scripts/import_curriculum.py`, bewusst als Admin-Vorgang auf der Kommandozeile
#    (`docs/runbooks/curriculum-transfer.md`).
#
# Ein Commit nachzureichen hätte einen ungenutzten Schreibpfad tief in den Wissensgraph
# wiederbelebt, den jede Lehrkraft hätte aufrufen können. Wird ein Import über die
# Oberfläche gewünscht, gehört er neu entworfen — mit Vorschau, Rechteprüfung und
# Konfliktanzeige —, nicht aus diesem Stumpf wiederhergestellt.
#
# Unberührt: `POST /curricula/new` (leeres Curriculum) und danach der Editor — der Weg,
# den die Oberfläche tatsächlich geht.


# ── KS-Phase-6 Edge CRUD Endpoints ──────────────────────────────────────


@router.post("/edges", response_model=ContextEdgeRead, status_code=201)
async def create_edge(
    payload: ContextEdgeCreate,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    """Erstellt eine neue Kante zwischen zwei Knoten.

    **Berechtigung (UI-Notiz A8):** Wer den **Ausgangsknoten schreiben** darf und den
    **Zielknoten lesen** kann. Beides über dieselben Prüfungen wie überall sonst.

    ⚠️ Bis AP5b stand hier eine **eigene** Fassung der Schreibprüfung, und sie wich in
    drei Punkten ab: Admins kamen nicht durch, jede Gruppenmitgliedschaft genügte statt
    der Lehrkraft-Rolle, und die Lesbarkeit des Ziels wurde gar nicht geprüft. Genau die
    Sorte Doppelung, die AP1 bei den Ankertypen vorgefunden hat.
    """
    from app.db.models import ContextNode

    from_node = await db.get(ContextNode, payload.from_node_id)
    to_node = await db.get(ContextNode, payload.to_node_id)

    # Entwürfe (0.45) zählen mit — ihre Regel steht in den beiden Prüfungen darunter.
    if not from_node or from_node.status not in LESBARE_STATUS:
        raise HTTPException(status_code=404, detail=f"Ausgangsbaustein {payload.from_node_id} nicht gefunden")
    # Ziel auch eine Kompetenz der kommenden Fassung (0.46) — ein Curriculum für V3 entsteht,
    # bevor V3 gilt.
    if not to_node or to_node.status not in (*LESBARE_STATUS, KUENFTIG):
        raise HTTPException(status_code=404, detail=f"Zielbaustein {payload.to_node_id} nicht gefunden")

    await _check_write_permission(from_node, user, db)
    await _check_read_permission(to_node, user, db)
    # Eine Kante in einen Entwurf ändert ihn (ein frisches Kapitel wird Teil von ihm): Dafür
    # braucht es das Bearbeitungsrecht, nicht nur das Leserecht. Bis 0.52 hielt das die
    # Leseprüfung mit 404 ab — seither lesen alle Lehrkräfte Entwürfe (AZ).
    if to_node.status == ENTWURF:
        await pruefe_entwurf_bearbeiten(db, to_node.subject_id, user)
    await erbe_entwurf(db, from_node, to_node, payload.relation)  # frisches Kapitel → Entwurf
    pruefe_kante(from_node.status, to_node.status)

    # Prüfe ob Kante bereits existiert (idempotent)
    existing = await db.execute(
        sa.select(ContextEdge).where(
            ContextEdge.from_node_id == payload.from_node_id,
            ContextEdge.to_node_id == payload.to_node_id,
            ContextEdge.relation == payload.relation,
        )
    )
    existing_edge = existing.scalar_one_or_none()
    if existing_edge:
        return existing_edge
    
    # Kante erstellen
    edge = ContextEdge(
        from_node_id=payload.from_node_id,
        to_node_id=payload.to_node_id,
        relation=payload.relation,
        metadata_=payload.metadata_,
    )
    db.add(edge)
    await db.commit()
    await db.refresh(edge)
    return edge


@router.delete("/edges/{edge_id}", status_code=204)
async def delete_edge(
    edge_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    """Löscht eine Kante — nur die Kante, nie einen Knoten (UI-Notiz A8)."""
    edge = await db.get(ContextEdge, edge_id)
    if not edge:
        raise HTTPException(status_code=404, detail="Kante nicht gefunden")

    from_node = await db.get(ContextNode, edge.from_node_id)
    if not from_node or from_node.status not in LESBARE_STATUS:
        raise HTTPException(status_code=404, detail="Ausgangsbaustein nicht gefunden")

    await _check_write_permission(from_node, user, db)

    await db.delete(edge)
    await db.commit()


@router.get("/nodes/{node_id}/edges", response_model=list[ContextEdgeRead])
async def get_node_edges(
    node_id: UUID,
    relation: list[str] | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(get_current_user),
):
    """Gibt alle ausgehenden Kanten eines Knotens zurück."""
    # Prüfe ob Knoten existiert und sichtbar ist
    node = await db.get(ContextNode, node_id)
    if not node or node.status not in (*LESBARE_STATUS, KUENFTIG):  # Entwurf: Regel in _check_read_permission
        raise HTTPException(status_code=404, detail="Baustein nicht gefunden")
    
    # Sichtbarkeitsprüfung (privat/fremd-gruppen ausgeschlossen, Audit #1)
    await _check_read_permission(node, user, db)

    query = select(ContextEdge).where(
        ContextEdge.from_node_id == node_id,
    )
    if relation:
        query = query.where(ContextEdge.relation.in_(relation))
    
    edges = (await db.execute(query)).scalars().all()
    return edges


# ── KS-Phase-6 Curriculum Create Endpoint ──────────────────────────────────


@router.post("/curricula/new", response_model=ContextNodeRead, status_code=201)
async def create_curriculum_node(
    payload: CurriculumCreate,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    """Erstellt einen neuen leeren Curriculum-Knoten für den Editor (als Entwurf)."""
    from app.context.curriculum_entwurf import curriculum_anlegen
    import uuid as _uuid

    # Fachplan laden per Node-UUID — Pflicht (subject_id wird von dort abgeleitet)
    try:
        fachplan_uuid = _uuid.UUID(payload.fachplan_node_id)
    except ValueError:
        raise HTTPException(status_code=422, detail="fachplan_node_id ist keine gültige UUID")
    fachplan_node = await db.get(ContextNode, fachplan_uuid)
    if (not fachplan_node or fachplan_node.content_type != "fachplan"
            or fachplan_node.status not in BP_STATUS_CURRICULUM):  # auch kommende Fassung (0.46)
        raise HTTPException(
            status_code=422,
            detail=f"Für Fach {payload.fach_code} / BP-Version {payload.bp_version} ist kein Bildungsplan importiert",
        )
    curriculum = await curriculum_anlegen(
        db, fachplan_node, user, fach_code=payload.fach_code, schulart=payload.schulart,
        jahrgangsstufe=payload.jahrgangsstufe, bp_version=payload.bp_version, schule=payload.schule,
    )
    await db.commit()
    await db.refresh(curriculum)
    return curriculum


# ── Curriculum aus YAML (0.56, Päckchen BA) ──────────────────────────────────


class CurriculumYamlEingabe(BaseModel):
    """Der Text einer Curriculum-YAML und, wahlweise, das Curriculum, das der Entwurf beim
    Veröffentlichen ersetzen soll. Die Länge begrenzt schon hier; die genaue Grenze in Bytes
    prüft `curriculum_yaml.einlesen`."""
    yaml: str = Field(..., max_length=200_000)
    ersetzen: UUID | None = None


async def _yaml_import_nutzer(user: JwtPayload = Depends(_TEACHER_OR_ADMIN)) -> JwtPayload:
    """Lehrkraft oder Admin — und gedrosselt (Eimer `curriculum_import`, Prüfen und Anlegen
    zusammen). Erst die Rolle, dann die Drossel, wie beim Fachbegriff-Import."""
    from app.ratelimit.drossel import pruefe

    pruefe("curriculum_import", user.sub, user.roles)
    return user


async def _yaml_durchlauf(eingabe: CurriculumYamlEingabe, db: AsyncSession, user: JwtPayload,
                          speichern: bool) -> dict:
    from app.context.curriculum_yaml import KeinRecht, durchlauf

    try:
        return await durchlauf(db, eingabe.yaml, user, ersetzen=eingabe.ersetzen, speichern=speichern)
    except KeinRecht as e:
        raise HTTPException(status_code=403, detail=str(e)) from None


@router.post("/curricula/import/pruefen")
async def curriculum_yaml_pruefen(
    eingabe: CurriculumYamlEingabe,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_yaml_import_nutzer),
) -> dict:
    """Vorschau eines YAML-Imports: der echte Import als Entwurf, danach zurückgerollt (F4 a).

    Immer `200` mit `ok`, `fehler`, `warnungen`, Gliederung und den vorhandenen Curricula, die
    der Entwurf ersetzen könnte (F2) — auch bei Fehlern, damit die Oberfläche sie zeigt. `403`,
    wenn die Person in dem Fach keine Entwürfe anlegen darf.
    """
    # Kein Commit: Der Import lief in einem Savepoint, und den hat `durchlauf` verworfen.
    return await _yaml_durchlauf(eingabe, db, user, speichern=False)


@router.post("/curricula/import", status_code=201)
async def curriculum_yaml_importieren(
    eingabe: CurriculumYamlEingabe,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_yaml_import_nutzer),
) -> dict:
    """Legt aus der YAML einen **Entwurf** an — nie ein veröffentlichtes Curriculum, nie eine
    Änderung an einem vorhandenen (F1–F3). Mit `ersetzen` ersetzt der Entwurf beim
    Veröffentlichen das Original. `422` mit der Vorschau als `detail`, wenn sie Fehler hat."""
    ergebnis = await _yaml_durchlauf(eingabe, db, user, speichern=True)
    if not ergebnis["ok"]:
        raise HTTPException(status_code=422, detail=ergebnis)
    await db.commit()
    return ergebnis


# ── Curriculum-Vorlagen gesammelt (0.62, Päckchen BH) ─────────────────────────


class CurriculumStapelDatei(BaseModel):
    name: str = Field(..., max_length=255)
    yaml: str = Field(..., max_length=200_000)


class CurriculumStapelEingabe(BaseModel):
    """Viele Curriculum-YAMLs auf einmal — höchstens 60, zusammen höchstens 12 MB."""
    dateien: list[CurriculumStapelDatei] = Field(..., min_length=1, max_length=60)

    @field_validator("dateien")
    @classmethod
    def _gesamt(cls, v):
        from app.context.curriculum_stapel import MAX_BYTES_GESAMT

        if sum(len(d.yaml.encode("utf-8")) for d in v) > MAX_BYTES_GESAMT:
            raise ValueError("Die Dateien sind zusammen größer als 12 MB — bitte in mehreren Durchgängen.")
        return v


async def _stapel_nutzer(user: JwtPayload = Depends(require_role("admin"))) -> JwtPayload:
    """Nur Admins (F2) — und gedrosselt mit eigenem Eimer `curriculum_stapel` (F6)."""
    from app.ratelimit.drossel import pruefe

    pruefe("curriculum_stapel", user.sub, user.roles)
    return user


async def _stapel(eingabe: CurriculumStapelEingabe, db: AsyncSession, user: JwtPayload, speichern: bool) -> dict:
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from app.context.curriculum_stapel import stapel

    return await stapel(db, [(d.name, d.yaml) for d in eingabe.dateien], user, speichern=speichern,
                        tag=datetime.now(ZoneInfo("Europe/Berlin")).date())


@router.post("/curricula/import/stapel/pruefen")
async def curriculum_stapel_pruefen(
    eingabe: CurriculumStapelEingabe,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_stapel_nutzer),
) -> dict:
    """Vorschau eines Sammelimports: je Datei die Vorschau des Einzelimports und `art` — was
    entstünde (`neu`, `ersetzt`, `zusaetzlich`). Nichts bleibt in der Datenbank."""
    return await _stapel(eingabe, db, user, speichern=False)


@router.post("/curricula/import/stapel")
async def curriculum_stapel_importieren(
    eingabe: CurriculumStapelEingabe,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_stapel_nutzer),
) -> dict:
    """Legt aus jeder fehlerfreien Datei einen **Entwurf** an, jede für sich; Dateien mit
    Fehlern bleiben liegen und stehen mit ihren Fehlern in der Antwort (immer `200`)."""
    return await _stapel(eingabe, db, user, speichern=True)


# ── Fach-Code Lookup ─────────────────────────────────────────────────────────


@router.get("/subjects/by-code/{fach_code}")
async def get_subject_by_fach_code(
    fach_code: str,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
):
    """Löst einen Fach-Code (z.B. 'M', 'CH', 'ETH') zu subject_id und subject_slug auf.

    Match über die Spalte subjects.fach_code (aus config/subjects.yaml geseedet),
    case-insensitiv normalisiert auf Großschreibung — NICHT über den Slug.
    """
    row = await db.execute(
        sa.select(Subject.id, Subject.slug)
        .where(Subject.fach_code == fach_code.strip().upper())
        .limit(1)
    )
    result = row.fetchone()
    if not result:
        raise HTTPException(status_code=404, detail=f"Kein Fach mit fach_code '{fach_code}' gefunden")
    return {"subject_id": result[0], "subject_slug": result[1]}


# ── Bildungsplan Hierarchie Endpoint ────────────────────────────────────────


def _band_label(min_g: int, max_g: int, niveau: str) -> str:
    grade = f"Kl. {min_g}" if min_g == max_g else f"Kl. {min_g}–{max_g}"
    suffix = {"basis": " · Basis", "leistung": " · Leistung"}.get(niveau, "")
    return grade + suffix


@router.get("/subjects/{subject_id}/active-bp-version")
async def get_active_bp_version(
    subject_id: int,
    grade: int = Query(..., ge=1, le=13, description="Jahrgangsstufe"),
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(get_current_user),
):
    """Berechnet die für (Fach, Stufe, aktuelles Schuljahr) geltende ``bp_version``.

    Verbindet den Editions-Fahrplan (``subjects.yaml``) + Schuljahr
    (``school_year.yaml``) mit dem tatsächlich importierten Editionsbestand des
    Fachs. Für editionsbewusste Editor-Filter (IK-Autocomplete): die zurückgegebene
    ``bp_version`` ist der Filterwert für die Knotensuche; ``null`` = Fach hat keine
    versionierten Knoten → nicht filtern.
    """
    _bp = ContextNode.metadata_["bp_version"].astext
    rows = await db.execute(
        sa.select(_bp)
        .where(
            ContextNode.subject_id == subject_id,
            ContextNode.status == "active",
            _bp.isnot(None),
            _bp != "",
        )
        .distinct()
    )
    available = sorted({r[0] for r in rows.all() if r[0]})
    return {
        "bp_version": aktive_bp_version(grade, set(available)),
        "available": available,
    }


@router.get("/fachplan/by-subject/{subject_id}", response_model=FachplanTreeRead)
async def get_fachplan_by_subject(
    subject_id: int,
    min_grade: int | None = None,
    max_grade: int | None = None,
    niveau: str | None = None,
    bp_version: str | None = None,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(get_current_user),
):
    """Gibt die Bildungsplan-Hierarchie für ein Fach als verschachteltes Objekt zurück.

    Unterstützt mehrere Fachpläne pro Fach (verschiedene BP-Editionen). Wählt über
    bp_version gezielt eine Edition; ohne bp_version wird die aktuellste genommen.
    Filtert Leitideen/IK/PK nach Band (min_grade, max_grade, niveau).
    """
    # ── Verfügbare (aktive) BP-Versionen für dieses Fach ──────────────────────
    # Kommende Fassungen (`upcoming`, 0.46) stehen zur Auswahl, gewählt werden sie nur ausdrücklich.
    _bp_ver_col = ContextNode.metadata_["bp_version"].astext.label("bp_version")
    vers_result = await db.execute(
        sa.select(_bp_ver_col, ContextNode.status)
        .where(
            ContextNode.content_type == "fachplan",
            ContextNode.subject_id == subject_id,
            ContextNode.status.in_(BP_STATUS_CURRICULUM),
        )
        .distinct()
        .order_by(_bp_ver_col)
    )
    vers_rows = [(v, st) for v, st in vers_result.all() if v]
    available_versions = sorted({v for v, _ in vers_rows})
    aktive_versionen = {v for v, st in vers_rows if st == "active"}
    kuenftige_versionen = {v for v, st in vers_rows if st == KUENFTIG} - aktive_versionen

    # ── Default-Edition aus Fahrplan + Schuljahr berechnen ────────────────────
    # Ohne explizite bp_version und mit Stufenbezug (min_grade) wählt die
    # schuljahresabhängige Frontier die geltende Edition; sonst bleibt es bei der
    # neuesten aktiven (Verhalten wie bisher). Vor V3 ein No-Op (Frontier = V2).
    if not bp_version and min_grade is not None and aktive_versionen:
        bp_version = aktive_bp_version(min_grade, aktive_versionen) or bp_version

    # ── Fachplan laden (mehr-versionsfest) ────────────────────────────────────
    q = (
        sa.select(ContextNode)
        .where(
            ContextNode.content_type == "fachplan",
            ContextNode.subject_id == subject_id,
            # Ohne Angabe nur geltende Fassungen; eine kommende nur, wenn sie genannt ist.
            ContextNode.status.in_(BP_STATUS_CURRICULUM) if bp_version else ContextNode.status.in_(BP_STATUS_CURRICULUM),
        )
        .order_by(ContextNode.updated_at.desc())
    )
    if bp_version:
        q = q.where(ContextNode.metadata_["bp_version"].astext == bp_version)

    result = await db.execute(q.limit(1))
    fachplan_node = result.scalar_one_or_none()

    if not fachplan_node:
        return FachplanTreeRead(fachplan=None, leitideen=[], pk_gruppen=[], can_edit=False)

    # ── Band-Liste (DISTINCT über direkte Leitideen des Fachplans) ────────────
    bands_result = await db.execute(
        sa.select(ContextNode.min_grade, ContextNode.max_grade, ContextNode.niveau)
        .join(ContextEdge, ContextEdge.from_node_id == ContextNode.id)
        .where(
            ContextEdge.to_node_id == fachplan_node.id,
            ContextEdge.relation == "part_of",
            ContextNode.content_type == "leitidee",
            ContextNode.status.in_(BP_STATUS_CURRICULUM),
            ContextNode.min_grade.isnot(None),
        )
        .distinct()
        .order_by(ContextNode.min_grade, ContextNode.niveau)
    )
    bands = [
        BandRead(
            min_grade=r.min_grade,
            max_grade=r.max_grade,
            niveau=r.niveau,
            label=_band_label(r.min_grade, r.max_grade, r.niveau),
        )
        for r in bands_result.all()
    ]

    # Default-Band: erstes aus der Liste wenn keines übergeben
    if min_grade is None and bands:
        selected = bands[0]
        min_grade = selected.min_grade
        max_grade = selected.max_grade
        niveau = selected.niveau
    elif min_grade is not None:
        selected = next(
            (b for b in bands if b.min_grade == min_grade
             and b.max_grade == max_grade and b.niveau == (niveau or "regulär")),
            bands[0] if bands else None,
        )
    else:
        selected = None

    # ── Rekursiver Leitideen-Baum ─────────────────────────────────────────────
    async def _build_leitidee_subtree(parent_node: ContextNode) -> LeitideeRead:
        # IK-Kinder laden, nach Band gefiltert
        ik_q = (
            sa.select(ContextNode)
            .join(ContextEdge, ContextEdge.from_node_id == ContextNode.id)
            .where(
                ContextEdge.to_node_id == parent_node.id,
                ContextEdge.relation == "part_of",
                ContextNode.content_type == "ik_kompetenz",
                ContextNode.status.in_(BP_STATUS_CURRICULUM),
            )
            .order_by(
                sa.cast(ContextNode.metadata_["standard_nr"], sa.Integer).asc(),
                ContextNode.title,
            )
        )
        if min_grade is not None:
            ik_q = ik_q.where(
                ContextNode.min_grade == min_grade,
                ContextNode.max_grade == max_grade,
                ContextNode.niveau == (niveau or "regulär"),
            )
        ik_result = await db.execute(ik_q)
        ik_nodes = ik_result.scalars().all()

        ik_list = [
            IkKompetenzRead(
                id=n.id,
                title=n.title,
                min_grade=n.min_grade,
                max_grade=n.max_grade,
                niveau=n.niveau,
                metadata_=n.metadata_,
            )
            for n in ik_nodes
        ]

        # Unter-Leitideen laden, nach Band gefiltert
        unter_q = (
            sa.select(ContextNode)
            .join(ContextEdge, ContextEdge.from_node_id == ContextNode.id)
            .where(
                ContextEdge.to_node_id == parent_node.id,
                ContextEdge.relation == "part_of",
                ContextNode.content_type == "leitidee",
                ContextNode.status.in_(BP_STATUS_CURRICULUM),
            )
            .order_by(ContextNode.title)
        )
        if min_grade is not None:
            unter_q = unter_q.where(
                ContextNode.min_grade == min_grade,
                ContextNode.max_grade == max_grade,
                ContextNode.niveau == (niveau or "regulär"),
            )
        unter_result = await db.execute(unter_q)
        unter_nodes = unter_result.scalars().all()

        unter_list = [await _build_leitidee_subtree(n) for n in unter_nodes]

        return LeitideeRead(
            id=parent_node.id,
            title=parent_node.title,
            content=parent_node.content or None,
            min_grade=parent_node.min_grade,
            max_grade=parent_node.max_grade,
            niveau=parent_node.niveau,
            metadata_=parent_node.metadata_,
            ik_kompetenzen=ik_list,
            unter_leitideen=unter_list,
        )

    # Oberste Leitideen (direkte Kinder des Fachplans)
    top_ld_q = (
        sa.select(ContextNode)
        .join(ContextEdge, ContextEdge.from_node_id == ContextNode.id)
        .where(
            ContextEdge.to_node_id == fachplan_node.id,
            ContextEdge.relation == "part_of",
            ContextNode.content_type == "leitidee",
            ContextNode.status.in_(BP_STATUS_CURRICULUM),
        )
        .order_by(ContextNode.title)
    )
    if min_grade is not None:
        top_ld_q = top_ld_q.where(
            ContextNode.min_grade == min_grade,
            ContextNode.max_grade == max_grade,
            ContextNode.niveau == (niveau or "regulär"),
        )
    top_ld_result = await db.execute(top_ld_q)
    top_leitideen = top_ld_result.scalars().all()

    leitideen_list = [await _build_leitidee_subtree(n) for n in top_leitideen]

    # ── PK-Gruppen ────────────────────────────────────────────────────────────
    pk_gruppen_q = (
        sa.select(ContextNode)
        .join(ContextEdge, ContextEdge.from_node_id == ContextNode.id)
        .where(
            ContextEdge.to_node_id == fachplan_node.id,
            ContextEdge.relation == "part_of",
            ContextNode.content_type == "pk_gruppe",
            ContextNode.status.in_(BP_STATUS_CURRICULUM),
        )
        .order_by(ContextNode.title)
    )
    pk_gruppen_result = await db.execute(pk_gruppen_q)
    pk_gruppen_nodes = pk_gruppen_result.scalars().all()

    pk_gruppen_list = []
    for pg_node in pk_gruppen_nodes:
        pk_q = (
            sa.select(ContextNode)
            .join(ContextEdge, ContextEdge.from_node_id == ContextNode.id)
            .where(
                ContextEdge.to_node_id == pg_node.id,
                ContextEdge.relation == "part_of",
                ContextNode.content_type == "pk_kompetenz",
                ContextNode.status.in_(BP_STATUS_CURRICULUM),
            )
            .order_by(
                sa.cast(ContextNode.metadata_["standard_nr"], sa.Integer).asc(),
                ContextNode.title,
            )
        )
        pk_result = await db.execute(pk_q)
        pk_list = [
            PkKompetenzRead(id=n.id, title=n.title, metadata_=n.metadata_)
            for n in pk_result.scalars().all()
        ]
        pk_gruppen_list.append(
            PkGruppeRead(
                id=pg_node.id,
                title=pg_node.title,
                metadata_=pg_node.metadata_,
                pk_kompetenzen=pk_list,
            )
        )

    await _gilt_ab_setzen([fachplan_node], db)
    kuenftig_ab = {}
    if kuenftige_versionen:
        fach = await db.get(Subject, subject_id)
        lo, hi = (fach.min_grade, fach.max_grade) if fach else (None, None)
        kuenftig_ab = {v: gilt_ab_schuljahr(v, lo, hi) for v in sorted(kuenftige_versionen)}
    return FachplanTreeRead(
        fachplan=ContextNodeRead.model_validate(fachplan_node),
        leitideen=leitideen_list,
        pk_gruppen=pk_gruppen_list,
        can_edit=False,
        bands=bands,
        selected_band=selected,
        bp_version=fachplan_node.metadata_.get("bp_version", ""),
        available_versions=available_versions,
        kuenftige_versionen=kuenftig_ab,
    )




# ── Fachbegriffe hochladen (Paket 10, AP3) ───────────────────────────────────

async def _fachbegriffe_nutzer(
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
) -> JwtPayload:
    """Lehrkraft oder Admin — und gedrosselt.

    Reihenfolge mit Absicht: erst die Rolle, dann die Drossel. Wer gar nicht
    importieren darf, soll nicht den Zähler einer fremden Person füllen können.

    **Ein Zähler für Import und Export.** Beides sind Massenvorgänge derselben Person
    am selben Bestand; zwei Eimer wären zwei Zahlen, die niemand getrennt einstellen
    will.
    """
    from app.ratelimit.drossel import pruefe

    pruefe("fachbegriffe_import", user.sub, user.roles)
    return user


async def _fach_mit_schreibrecht(
    fach: str, db: AsyncSession, user: JwtPayload
) -> Subject:
    """Das Fach auflösen und das Schreibrecht darin prüfen (Entscheidung D2).

    ⚠️ **Strenger als `/curricula/new`.** Dort gilt: Gibt es zum Fach gar keine
    Fachschaftsgruppe, wird nicht geprüft. Hier wäre das sinnlos — der Import hängt
    seine Knoten an genau diese Gruppe (`write_scope = subject`) und meldete ohne sie
    jede Datei als übersprungen. Ein 403 mit Klartext ist ehrlicher als ein leerer
    Bericht. Admins bleiben ausgenommen — für jedes Fach, über die Admin-Seite
    `/settings/fachbegriffe` (0.15.2), auch ohne Fachschaftsgruppe (dann ändern die
    Einträge vorerst nur Admins, `fachbegriffe_import._schreibbereich`).
    """
    from app.context.service import is_subject_department_member

    schluessel = fach.strip().casefold()
    treffer = (await db.execute(
        sa.select(Subject).where(
            sa.or_(
                sa.func.lower(Subject.slug) == schluessel,
                sa.func.lower(Subject.fach_code) == schluessel,
                sa.func.lower(Subject.name) == schluessel,
            )
        ).order_by(Subject.id).limit(1)
    )).scalars().first()
    if treffer is None:
        raise HTTPException(status_code=404, detail=f"Fach „{fach}“ gibt es nicht.")
    if "admin" in user.roles:
        return treffer
    if not await is_subject_department_member(db, treffer.id, user.sub):
        # ⚠️ **Die Ursache gehört in die Meldung.** „Nur die Fachschaft kann das" liest
        # eine Chemielehrkraft als Widerspruch — sie *ist* in der Fachschaft, nur eben
        # nicht in der SSO-Gruppe, aus der die Plattform das ableitet. Ohne den Zusatz
        # sucht sie den Fehler bei sich und meldet einen Bug.
        raise HTTPException(
            status_code=403,
            detail=(
                f"Dafür braucht es die Fachschaftsgruppe von {treffer.name}. Die "
                "Plattform übernimmt sie aus dem Schulkonto; fehlt sie oder bist du "
                "nicht darin, hilft die Administration weiter."
            ),
        )
    return treffer


def _zaehlung(counter) -> list[ZielZaehlung]:
    return [ZielZaehlung(ziel=z, anzahl=n) for z, n in counter.most_common()]


def _kollision_read(k) -> KollisionRead:
    return KollisionRead(node_id=k.node_id, titel=k.titel, fach=k.fach, kennung=k.kennung,
                         art=k.beschreibung, sperrend=k.sperrend)


@router.post("/fachbegriffe/import", response_model=FachbegriffImportBericht)
async def importiere_fachbegriffe(
    hintergrund: BackgroundTasks,
    fach: str | None = Query(
        default=None,
        description="Kürzel, Slug oder Name des Fachs. Pflicht, außer bei `fach_aus_datei`; "
                    "dort nur die Vorgabe für Dateien ohne `fach:`.",
    ),
    fach_aus_datei: bool = Query(
        False,
        description="Nur Admins: Jede Datei geht in das Fach, das sie nennt (Admin-Seite).",
    ),
    probelauf: bool = Query(
        True, description="True: nichts schreiben, nur den Bericht liefern"
    ),
    ueberschreiben: list[str] = Query(
        default=[],
        description=(
            "Dateinamen (ohne `.md`), deren Knoten ersetzt werden sollen, obwohl sie "
            "seit dem letzten Import in der Oberfläche bearbeitet wurden. Mehrfach "
            "angeben. Leer = alle behalten."
        ),
    ),
    dateien: list[UploadFile] = File(..., description=".md, .svg oder ein .zip"),
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_fachbegriffe_nutzer),
) -> FachbegriffImportBericht:
    """Fachbegriffe und Stoffsteckbriefe einer Fachschaft einspielen.

    Derselbe Kern wie `scripts/seed_fachbegriffe.py` — hier mit einem Bündel aus dem
    Formular statt aus einem Ordner, gebunden an **ein** Fach und hinter einer
    Rechteprüfung. Admins können die Bindung lösen (`fach_aus_datei`); dann geht jede
    Datei in das Fach, das sie nennt.

    ⚠️ **`probelauf=true` ist die Vorgabe.** Der Weg über die Oberfläche zeigt erst
    den Bericht und fragt dann; ein Schreiblauf ist eine ausdrückliche Entscheidung,
    kein Vorgabewert. Die Transaktion wird im Probelauf verworfen — das ist die
    einzige Zusage, die der Bericht braucht, um dem echten Lauf zu entsprechen.
    """
    from app.context.fachbegriffe_import import importiere
    from app.context.fachbegriffe_upload import BuendelFehler, baue_buendel

    # **Fach aus der Datei** (Admin-Seite, 0.15.2): Die Bindung an ein Fach schützt die
    # Fachschaft — sie darf nur in ihr Fach. Einem Admin, der jedes Fach darf, nimmt sie
    # nur Arbeit ab, die die Datei schon getan hat. Die Fachseite bleibt gebunden, auch
    # für Admins: Dort steht ein Fach fest, und eine Datei mit anderem `fach:` ist dort
    # eher ein Versehen als eine Absicht.
    if fach_aus_datei and "admin" not in user.roles:
        raise HTTPException(
            status_code=403, detail="Das Fach aus der Datei übernehmen dürfen nur Admins."
        )
    if fach is None and not fach_aus_datei:
        raise HTTPException(status_code=422, detail="Es fehlt das Fach (`fach`).")

    fach_zeile = await _fach_mit_schreibrecht(fach, db, user) if fach else None
    # ⚠️ **Vor der Transaktionsentscheidung ablesen.** `rollback()` macht jedes Objekt
    # der Sitzung ungültig — auch das Fach. Ein `fach_zeile.name` danach löste ein
    # Nachladen aus, und das scheitert in asyncio. Der Probelauf wäre also genau der
    # Fall gewesen, der nie funktioniert.
    fach_name = fach_zeile.name if fach_zeile else ""
    fach_slug = fach_zeile.slug if fach_zeile else None

    hochgeladen = [(d.filename or "", await d.read()) for d in dateien]
    try:
        buendel, warnungen = baue_buendel(hochgeladen)
    except BuendelFehler as fehler:
        raise HTTPException(status_code=fehler.status, detail=fehler.text)

    # Ein Fach ohne Fachschaftsgruppe nimmt nur ein Admin an (Admin-Seite, 0.15.2) —
    # die Einträge ändern dann vorerst nur Admins. Lehrkräfte kommen ohne Gruppe gar
    # nicht bis hierher (`_fach_mit_schreibrecht`).
    bilanz = await importiere(
        db, buendel,
        # Gebunden an das Fach — oder, aus der Datei, nur als Vorgabe für Dateien ohne
        # `fach:`. Ohne Vorgabe werden die übersprungen; fachlos entsteht nichts.
        nur_fach=None if fach_aus_datei else fach_zeile,
        fach_vorgabe=fach_slug if fach_aus_datei else None,
        ueberschreiben=set(ueberschreiben),
        ohne_fachschaft="admin" in user.roles,
    )
    if probelauf:
        await db.rollback()
    else:
        await db.commit()
        logger.info(
            "Fachbegriff-Import %s durch %s: %d neu, %d aktualisiert, %d unverändert",
            fach_slug or "(Fach aus den Dateien)", user.sub, bilanz.neu, bilanz.aktualisiert,
            bilanz.unveraendert,
        )
        # ⚠️ **Gleich einbetten, nicht erst nachts** (0.14, F7). Der Import setzt
        # `embedding = NULL` und überließ das Neuberechnen dem Backfill um 3:15 Uhr — aus
        # der Zeit, als er ein Skript ohne Proxy war. Wer über die Oberfläche importiert
        # und gleich ausprobiert, fand seine neuen Begriffe in der Vorab-Suche nicht.
        # Alle Knoten des Laufs, nicht nur neue und geänderte: Wer schon einen Vektor
        # hat, fällt heraus, und einer, dem er seit früher fehlt, wird mitgenommen.
        # Eigene Sitzung am **selben** Engine wie die Anfrage — die ist danach zu.
        from app.crons.embedding_backfill_service import einbetten_nach_import

        hintergrund.add_task(
            einbetten_nach_import,
            [UUID(str(d.node_id)) for d in bilanz.dateien if d.node_id],
            async_sessionmaker(db.bind, class_=AsyncSession, expire_on_commit=False),
        )

    return FachbegriffImportBericht(
        probelauf=probelauf,
        fach=fach_name,
        neu=bilanz.neu,
        aktualisiert=bilanz.aktualisiert,
        unveraendert=bilanz.unveraendert,
        uebersprungen=bilanz.uebersprungen,
        kanten=bilanz.kanten,
        kanten_geaendert=bilanz.kanten_geaendert,
        neu_einzubetten=bilanz.neu_einzubetten,
        dateien=[
            DateiErgebnisRead(
                datei=d.datei, titel=d.titel, zustand=d.zustand, node_id=d.node_id,
                pruefstatus=d.pruefstatus, entwurf=d.entwurf, fach=d.fach,
            )
            for d in bilanz.dateien
        ],
        # Was am Bündel auffiel, steht vor dem, was am Inhalt auffiel: Eine abgelehnte
        # Abbildung erklärt die „SVG nicht gefunden"-Zeile, die darunter folgt.
        warnungen=[*warnungen, *bilanz.warnungen],
        vergebene_ids=bilanz.vergebene_ids,
        offene_ziele=_zaehlung(bilanz.offene_ziele),
        offene_fundstellen=_zaehlung(bilanz.offene_fundstellen),
        archivierte_ziele=_zaehlung(bilanz.archivierte_ziele),
        ueber_fachgrenzen=_zaehlung(bilanz.ueber_fachgrenzen),
        kollisionen=[
            KollisionsZeileRead(datei=z.datei, titel=z.titel, fach=z.fach,
                                gegen=_kollision_read(z.gegen), folge=z.folge)
            for z in bilanz.kollisionen
        ],
    )


@router.get("/fachbegriffe/export")
async def exportiere_fachbegriffe(
    fach: str = Query(..., description="Kürzel, Slug oder Name des Fachs"),
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_fachbegriffe_nutzer),
) -> Response:
    """Den Fachbegriffsbestand eines Fachs als Zip im Vault-Format (D1).

    **Der Rückweg.** Eine Fachschaft darf in Dateien pflegen *oder* in der Oberfläche;
    ohne Export wäre die zweite von jeder späteren Massenänderung abgeschnitten.

    Dieselbe Rechteprüfung wie beim Import — nicht, weil die Inhalte geheim wären (sie
    stehen für alle lesbar in der Sammlung), sondern weil Hin- und Rückweg dieselbe
    Zuständigkeit beschreiben: Es ist der Bestand **dieser** Fachschaft.
    """
    from app.context.fachbegriffe_export import als_zip, exportiere, hinweisdatei

    fach_zeile = await _fach_mit_schreibrecht(fach, db, user)
    slug = fach_zeile.slug
    dateien, bilanz = await exportiere(db, fach_zeile)
    dateien.append(hinweisdatei(bilanz))
    if bilanz.warnungen:
        logger.info("Fachbegriff-Export %s: %d Hinweise", slug, len(bilanz.warnungen))
    name = f"fachbegriffe_{slug}_{date.today().isoformat()}.zip"
    return Response(
        content=als_zip(dateien),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@router.get("/nodes/{node_id}/markdown")
async def knoten_als_markdown(
    node_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
) -> Response:
    """Einen Fachbegriff als Markdown-Datei — „herunterladen" in der Detailansicht.

    Ohne Drossel und ohne Fachschaftsprüfung: Das ist **eine** Datei, deren Inhalt in
    der Detailansicht ohnehin offen dasteht. Geprüft wird das Leserecht am Knoten, wie
    überall sonst auf diesem Weg.
    """
    from app.context.fachbegriffe_export import exportiere
    from app.context.fachbegriffe_import import TYPEN

    node = await db.get(ContextNode, node_id)
    if node is None or node.content_type not in TYPEN:
        raise HTTPException(
            status_code=404, detail="Kein Fachbegriff oder Stoffsteckbrief."
        )
    await _check_read_permission(node, user, db)
    if node.subject_id is None:
        raise HTTPException(status_code=422, detail="Der Eintrag hat kein Fach.")
    fach_zeile = await db.get(Subject, node.subject_id)

    dateien, _ = await exportiere(db, fach_zeile, nur=node.id)
    if not dateien:
        raise HTTPException(status_code=404, detail="Nichts zu exportieren.")
    datei = dateien[0]
    return Response(
        content=datei.inhalt,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{datei.pfad}"'},
    )


@router.get("/fachbegriffe/vorlage")
async def fachbegriff_vorlage(
    user: JwtPayload = Depends(_TEACHER_OR_ADMIN),
) -> Response:
    """Musterdateien zum Loslegen — zwei Fassungen eines Begriffs und ein Steckbrief.

    Ohne Fach und ohne Fachschaftsprüfung: Das ist eine Anleitung, kein Bestand. Wer
    wissen will, wie das Format aussieht, soll es ansehen können, bevor er irgendwo
    Mitglied ist.
    """
    from app.context.fachbegriffe_export import als_zip, vorlage

    return Response(
        content=als_zip(vorlage()),
        media_type="application/zip",
        headers={
            "Content-Disposition": 'attachment; filename="fachbegriffe-vorlage.zip"'
        },
    )
