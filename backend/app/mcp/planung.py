"""Eigene Unterrichtsplanung über MCP lesen (0.75, Päckchen BC, Stufe 1).

Vier Werkzeuge um dieselben Lesefunktionen wie die Planungsassistenten im Chat
(`app.planning.assistant_tools`): `gruppen_finden`, `planung_lesen`, `einheit_lesen`,
`stunde_lesen`. Gruppe, Einheit und Stunde sind **ausdrückliche Angaben** — einen
Gesprächskontext wie im Chat gibt es hier nicht.

**Zugang** (Plan BC, Befund Schritt 1):
- Scope `planning:read` zusätzlich zu `curriculum:read` (`principal`).
- Nur **eigene Gruppen des laufenden Schuljahrs**: Lehrkraft der Gruppe (`require_group_teacher`)
  und `gruppe_ist_aktuell`. Die Funktionen der Assistenten vertrauen der Gruppe im Kontext — im
  Chat prüft das der Router, hier diese Hülle. Bei Einheit und Stunde zählt deren Gruppe.
- Kein Zugang heißt dieselbe Antwort wie „gibt es nicht“.

**Nachbereitung geht nicht hinaus** (Grundsatz, Jan 29.11.2026): `NACHBEREITUNG` fliegt aus jeder
Antwort, rekursiv — Reflexion, Notiz aus der Vorlage, Notiz am Termin, offene Kompetenzen. Der
Status einer Phase (erledigt/offen/gestrichen) darf hinaus (Jan, 30.11.2026).
"""
from __future__ import annotations

from typing import Any
from uuid import UUID

import sqlalchemy as sa
from fastapi import HTTPException
from mcp.server.mcpserver.exceptions import ToolError
from sqlalchemy.ext.asyncio import AsyncSession

#: Scope für das Lesen der eigenen Planung — derselbe wie für die REST-Schnittstelle.
SCOPE_LESEN = "planning:read"

#: Felder der Nachbereitung — fliegen aus jeder Antwort dieses Moduls.
NACHBEREITUNG = frozenset({"reflexion", "notiz_aus_vorlage", "note", "refs_offen"})


def ohne_nachbereitung(wert: Any) -> Any:
    if isinstance(wert, dict):
        return {k: ohne_nachbereitung(v) for k, v in wert.items() if k not in NACHBEREITUNG}
    if isinstance(wert, list):
        return [ohne_nachbereitung(v) for v in wert]
    return wert


PAT_HINWEIS = ("Mit einem Zugangstoken gibt es die Unterrichtsplanung über diese Schnittstelle nicht — "
              "nur, wenn die Lehrkraft das Programm per Anmeldung verbindet und dabei die Nutzungsvereinbarung "
              "bestätigt (in Claude Code: /mcp → Authenticate).")


def _scope(user) -> None:
    if (user.jti or "").startswith("pat:"):
        raise ToolError(PAT_HINWEIS)
    if SCOPE_LESEN not in (user.token_scopes or []):
        raise ToolError("Dieser Zugang darf die Unterrichtsplanung nicht lesen. Die Lehrkraft gibt das "
                        "beim Verbinden frei (Berechtigung „Unterrichtsplanung lesen“).")


def _id(roh, was: str) -> UUID:
    try:
        return UUID(str(roh))
    except (TypeError, ValueError):
        raise ToolError(f"Ungültige Kennung für {was}: {roh!r}.") from None


async def _gruppe(db: AsyncSession, user, group_id: int, was: str = "Gruppe"):
    """Eigene Unterrichtsgruppe des laufenden Schuljahrs — sonst „nicht gefunden“."""
    from app.groups.aktualitaet import gruppe_ist_aktuell
    from app.planning.permissions import require_group_teacher

    try:
        gruppe = await require_group_teacher(group_id, user, db)
    except HTTPException:
        raise ToolError(f"{was} nicht gefunden — nur eigene Unterrichtsgruppen (gruppen_finden).") from None
    if not await gruppe_ist_aktuell(db, gruppe):
        raise ToolError(f"{was} nicht gefunden — nur Gruppen des laufenden Schuljahrs; das Archiv bleibt "
                        f"in der Plattform.")
    return gruppe


def _kontext(db, user, group_id: int | None):
    from app.chat.tools import ToolContext

    return ToolContext(db=db, user=user, group_id=group_id, conversation_id=None)


def _ergebnis(aus):
    if isinstance(aus, dict) and aus.get("error"):
        raise ToolError(str(aus["error"]))
    return ohne_nachbereitung(aus)


async def gruppen_finden(db: AsyncSession, user) -> dict:
    """Die eigenen Unterrichtsgruppen des laufenden Schuljahrs."""
    from app.auth.vorschau import mitglied
    from app.db.models import Group, GroupMembership, Subject
    from app.groups.aktualitaet import gruppe_ist_aktuell

    _scope(user)
    zeilen = (await db.execute(
        sa.select(Group, Subject.name)
        .join(GroupMembership, GroupMembership.group_id == Group.id)
        .outerjoin(Subject, Subject.id == Group.subject_id)
        .where(Group.type == "teaching_group", GroupMembership.group_id == Group.id,
               mitglied(user.sub, "teacher"))
        .order_by(Group.name)
    )).all()
    gruppen = [{"gruppe_id": g.id, "name": g.display_name or g.name, "fach": fach, "jahrgang": g.jahrgang}
               for g, fach in zeilen if await gruppe_ist_aktuell(db, g)]
    return {"gruppen": gruppen,
            "hinweis": "Kennung gruppe_id für planung_lesen. Nur Gruppen des laufenden Schuljahrs."}


async def planung_lesen(db: AsyncSession, user, gruppe_id: int, halbjahr: int | None,
                        von: str | None, bis: str | None) -> dict:
    """Termine (Slots) der Gruppe mit Einheit, Thema und Kategorie, dazu die Bilanz der Einheiten."""
    from app.planning.assistant_tools import _handle_get_lesson_slots, _handle_get_plan_balance

    _scope(user)
    await _gruppe(db, user, gruppe_id)
    ctx = _kontext(db, user, gruppe_id)
    args = {k: v for k, v in (("halbjahr", halbjahr), ("von", von), ("bis", bis)) if v is not None}
    return {"termine": _ergebnis(await _handle_get_lesson_slots(args, ctx)),
            "bilanz": _ergebnis(await _handle_get_plan_balance({}, ctx))}


async def _knoten_der_gruppe(db, user, kennung, typ: str, was: str):
    from app.db.models import ContextNode

    knoten = await db.get(ContextNode, _id(kennung, was))
    if knoten is None or knoten.content_type != typ or knoten.write_scope_group_id is None:
        raise ToolError(f"{was} nicht gefunden.")
    await _gruppe(db, user, knoten.write_scope_group_id, was)
    return knoten


async def einheit_lesen(db: AsyncSession, user, einheit_id: str) -> dict:
    """Eine Unterrichtseinheit: Kapitel des Curriculums, Termine, Stunden."""
    from app.planning.assistant_tools import _handle_get_unit_detail

    _scope(user)
    e = await _knoten_der_gruppe(db, user, einheit_id, "unterrichtseinheit", "Einheit")
    return _ergebnis(await _handle_get_unit_detail({"unit_node_id": str(e.id)},
                                                   _kontext(db, user, e.write_scope_group_id)))


async def stunde_lesen(db: AsyncSession, user, stunde_id: str) -> dict:
    """Ein Stundenentwurf: Titel, Stundenziel, Phasen (mit Status), Kompetenzen und Begriffe."""
    from app.planning.assistant_tools import _handle_get_lesson_detail

    _scope(user)
    s = await _knoten_der_gruppe(db, user, stunde_id, "unterrichtsstunde", "Stunde")
    return _ergebnis(await _handle_get_lesson_detail({"node_id": str(s.id)},
                                                     _kontext(db, user, s.write_scope_group_id)))


async def kapitel_lesen(db: AsyncSession, user, gruppe_id: int) -> dict:
    """Die Kapitel der Curricula, die zur Gruppe gehören — für `einheit_anlegen` (Stufe 2)."""
    from app.planning.assistant_tools import _handle_get_curriculum_chapters

    _scope(user)
    await _gruppe(db, user, gruppe_id)
    return _ergebnis(await _handle_get_curriculum_chapters({}, _kontext(db, user, gruppe_id)))


async def umplanung_lesen(db: AsyncSession, user, gruppe_id: int, anlass: str, termin_ids: list[str] | None) -> dict:
    """Grundlage für `plan_umbauen`: betroffene Termine, Vorrat, Bilanz, offene Phasen."""
    from app.planning.assistant_tools import _handle_get_reflow_context

    _scope(user)
    await _gruppe(db, user, gruppe_id)
    args = {"trigger": anlass, **({"slot_ids": termin_ids} if termin_ids else {})}
    return _ergebnis(await _handle_get_reflow_context(args, _kontext(db, user, gruppe_id)))


_ANDERER = {"verlegung_zurueckgenommen": "ursprung"}


async def abgleich_lesen(db: AsyncSession, user, gruppe_id: int) -> dict:
    """Was der Stundenplan-Abgleich in dieser Gruppe gemeldet hat und in der Planung noch offen ist.

    Nur lesen (Schritt 6, Entscheidung 16.12.2026): Die Änderungen trägt die Lehrkraft selbst ein.
    """
    from app.db.models import LessonSlot
    from app.planning.hinweise import stundenplan_hinweise
    from app.planning.schuljahr_fenster import im_schuljahr

    _scope(user)
    await _gruppe(db, user, gruppe_id)
    slots = (await db.execute(
        sa.select(LessonSlot).where(LessonSlot.group_id == gruppe_id, im_schuljahr())
    )).scalars().all()
    return _ergebnis({
        "hinweise": [
            {
                "art": h.art,
                "termin_id": str(h.slot_id),
                "datum": h.datum.isoformat(),
                "stunde": h.start_period,
                "text": h.text,
                # Bei einer zurückgenommenen Verlegung ist der andere Termin der Ursprung.
                **({f"{_ANDERER.get(h.art, 'ziel')}_termin_id": str(h.ziel_id),
                    f"{_ANDERER.get(h.art, 'ziel')}_datum": h.ziel_datum.isoformat(),
                    f"{_ANDERER.get(h.art, 'ziel')}_stunde": h.ziel_start_period} if h.ziel_id else {}),
            }
            for h in stundenplan_hinweise(slots)
        ],
        "hinweis": "Die Plattform benachrichtigt niemanden. Offen ist, was hier steht; geklärt ist es, "
                   "sobald der Inhalt verschoben oder die Folge geklärt ist. Änderungen trägt die "
                   "Lehrkraft über ausfall_eintragen oder plan_umbauen ein.",
    })
