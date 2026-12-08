"""Ein veröffentlichtes Curriculum archivieren (Hilfe-Durchsicht Teil D, Schritt 5; F4, Jan 07.12.2026).

Bis hierher gab es dafür keinen Knopf, obwohl das Veröffentlichen es verlangt: Gibt es für eine
Stufe und Fassung außer dem Original noch ein weiteres veröffentlichtes Curriculum, sperrt es mit
„archiviere es zuerst“ (`curriculum_veroeffentlichen._ersatz_klaeren`).

Archiviert wird der **ganze Baum** — Curriculum, Kapitel, Lernsequenzen —, genau wie beim Ersetzen
(`veroeffentlichen`). Daran erkennen Einheiten ihr Kapitel als „Bisheriges Kapitel (Curriculum
ersetzt)“ (`planning.router._kapitel_felder`), und Jahresverlaufspläne zeigen ihre Abschnitte als
„nicht mehr im Curriculum“. Nichts wird umgehängt oder gelöscht: Einheiten und Pläne behalten ihre
Bezüge; die Übersicht vorher nennt sie.

Recht: wie Ändern eines veröffentlichten Curriculums (`curriculum_entwurf.schreibrecht`) —
Fachvorsitz bzw. Fachschaft und Admins.
"""
from __future__ import annotations

from datetime import datetime, timezone

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.context.curriculum_veroeffentlichen import _knoten_ids
from app.core.audit import audit
from app.db.models import ContextEdge, ContextNode, Group


def _kapitel_ids(tree: dict) -> list:
    from uuid import UUID

    return [UUID(str(k["id"])) for k in tree.get("kapitel", [])]


async def uebersicht(db: AsyncSession, tree: dict) -> dict:
    """Was am Curriculum hängt: Einheiten dieses Schuljahrs an seinen Kapiteln (je Gruppe und
    Kapitel) und Jahresverlaufspläne, die Kapitel oder Lernsequenzen daraus nennen."""
    from app.planning.calendar import load_school_year

    kapitel = _kapitel_ids(tree)
    einheiten: list[dict] = []
    if kapitel:
        einheit = aliased(ContextNode)
        zeilen = (await db.execute(
            sa.select(Group.name, ContextNode.title)
            .select_from(ContextEdge)
            .join(einheit, einheit.id == ContextEdge.from_node_id)
            .join(ContextNode, ContextNode.id == ContextEdge.to_node_id)
            .outerjoin(Group, Group.id == einheit.write_scope_group_id)
            .where(ContextEdge.to_node_id.in_(kapitel),
                   ContextEdge.relation == "references",
                   einheit.content_type == "unterrichtseinheit",
                   einheit.status != "deleted",
                   einheit.metadata_["schuljahr"].astext == load_school_year().schuljahr))).all()
        einheiten = sorted(({"gruppe": g or "", "kapitel": k} for g, k in zeilen),
                           key=lambda z: (z["gruppe"], z["kapitel"]))

    plan = aliased(ContextNode)
    plaene = (await db.execute(
        sa.select(plan.id, plan.title, plan.metadata_["schuljahr"].astext).distinct()
        .select_from(ContextEdge)
        .join(plan, plan.id == ContextEdge.from_node_id)
        .where(ContextEdge.to_node_id.in_(_knoten_ids(tree)),
               ContextEdge.relation == "references",
               plan.content_type == "verlaufsplan",
               plan.status.in_(("draft", "active"))))).all()
    return {
        "einheiten": einheiten,
        "verlaufsplaene": sorted(({"id": str(i), "titel": t, "schuljahr": sj} for i, t, sj in plaene),
                                 key=lambda p: (p["schuljahr"] or "", p["titel"])),
    }


async def archivieren(db: AsyncSession, tree: dict, user) -> int:
    """Setzt Curriculum, Kapitel und Lernsequenzen auf `archived`; gibt die Zahl der Knoten zurück."""
    jetzt = datetime.now(timezone.utc)
    ergebnis = await db.execute(sa.update(ContextNode).where(
        ContextNode.id.in_(_knoten_ids(tree)), ContextNode.status == "active",
        ContextNode.content_type.in_(("curriculum", "kapitel", "lernsequenz")),
    ).values(status="archived", archived_at=jetzt))
    await audit(db, "admin", "curriculum_archived", akteur=user, ziel=("curriculum", tree["id"]),
                daten={"fach_id": tree.get("subject_id"), "knoten": ergebnis.rowcount})
    await db.flush()
    return ergebnis.rowcount
