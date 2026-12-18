"""Eigene Unterrichtsplanung über MCP ändern (0.75, Päckchen BC, Stufe 2).

Die **schreibenden Funktionen der Planungsassistenten** (F2, Jan 29.11.2026), dazu die
Nachbereitung — die schreibt ein Programm, lesen kann es sie nie (Grundsatz). Jede Funktion ruft
dieselbe Handler-Funktion wie der Chat (`app.planning.assistant_tools`); hier steht nur die Hülle.

**Sicherung (F3):**
1. *Kennzeichnung:* Während des Aufrufs steht `snapshots.HERKUNFT_MCP` auf dem Namen des Programms —
   jeder Snapshot heißt dann `mcp` mit dem Programm im Label. Stunden und Einheiten, die der Aufruf
   geändert oder angelegt hat, tragen `metadata.geaendert_ueber` (Programm, Zeitpunkt), bis die
   Lehrkraft die Stunde im Editor speichert.
2. *Zurücknehmbar:* Die Handler legen ihren Snapshot schon an (wie im Chat). `rueckgaengig` nimmt
   nur zurück, wenn die **letzte** Änderung der Gruppe über ein KI-Programm kam (Befund Schritt 1,
   Punkt 2) — sonst nähme ein Programm eine Änderung im Browser zurück.
3. *Grenzen:* Scope `planning:write`, nur eigene Gruppen des laufenden Schuljahrs (wie beim Lesen),
   höchstens `SCHREIBEN_JE_STUNDE` Aufrufe je Verbindung (Drossel-Eimer `mcp_schreiben`), Feldlängen
   prüfen die Handler wie im Chat.

Gelöscht wird nichts: Ein Werkzeug zum Löschen von Stunden oder Einheiten gibt es nicht.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from uuid import UUID

import sqlalchemy as sa
from mcp.server.mcpserver.exceptions import ToolError
from sqlalchemy.ext.asyncio import AsyncSession

from app.mcp.planung import PAT_HINWEIS, _gruppe, _id, _kontext, _knoten_der_gruppe
from app.planning import umplanung

SCOPE_AENDERN = "planning:write"
#: Marke an Stunden und Einheiten, die ein KI-Programm geändert hat.
MARKE = "geaendert_ueber"


def _scope(user) -> None:
    """Berechtigung und Drossel (F3): höchstens 60 schreibende Aufrufe je Verbindung und Stunde."""
    from fastapi import HTTPException

    from app.ratelimit.drossel import pruefe

    if (user.jti or "").startswith("pat:"):
        raise ToolError(PAT_HINWEIS)
    if SCOPE_AENDERN not in (user.token_scopes or []):
        raise ToolError("Dieser Zugang darf die Unterrichtsplanung nicht ändern. Die Lehrkraft gibt das "
                        "beim Verbinden frei (Berechtigung „Unterrichtsplanung ändern“).")
    try:
        pruefe("mcp_schreiben", f"mcp:{user.jti}", [])
    except HTTPException:
        raise ToolError("Zu viele Änderungen über diese Verbindung in der letzten Stunde. Bitte später "
                        "weitermachen.") from None


async def programm(db: AsyncSession, user) -> str:
    """Name des Programms hinter dem Zugang: der OAuth-Client oder der Name des Zugangstokens."""
    from app.db.models import OAuthClient, PersonalAccessToken

    kennung = user.jti or ""
    if kennung.startswith("pat:"):
        try:
            zeile = await db.get(PersonalAccessToken, UUID(kennung[4:]))
        except ValueError:
            zeile = None
        return (zeile.name if zeile else None) or "KI-Programm"
    client = await db.get(OAuthClient, kennung) if kennung else None
    return ((client.metadaten or {}).get("client_name") if client else None) or "KI-Programm"


@contextmanager
def _herkunft(name: str):
    from app.planning.snapshots import HERKUNFT_MCP

    marke = HERKUNFT_MCP.set(name)
    try:
        yield
    finally:
        HERKUNFT_MCP.reset(marke)


async def _markieren(db: AsyncSession, group_id: int, seit: datetime, name: str) -> None:
    """Stunden und Einheiten der Gruppe, die seit `seit` geändert oder angelegt wurden."""
    from app.db.models import ContextNode

    knoten = (await db.execute(sa.select(ContextNode).where(
        ContextNode.write_scope_group_id == group_id,
        ContextNode.content_type.in_(("unterrichtsstunde", "unterrichtseinheit")),
        sa.or_(ContextNode.updated_at >= seit, ContextNode.created_at >= seit)))).scalars().all()
    jetzt = datetime.now(timezone.utc).isoformat()
    for k in knoten:
        k.metadata_ = {**(k.metadata_ or {}), MARKE: {"programm": name, "am": jetzt}}
    if knoten:
        await db.commit()


async def _ausfuehren(db: AsyncSession, user, group_id: int, handler, args: dict) -> dict:
    from app.mcp.planung import _ergebnis

    _scope(user)
    await _gruppe(db, user, group_id)
    name = await programm(db, user)
    # Etwas Spielraum: `created_at` stellt die Datenbank, `seit` die Anwendung.
    seit = datetime.now(timezone.utc) - timedelta(seconds=2)
    from fastapi import HTTPException

    try:
        with _herkunft(name):
            aus = await handler(args, _kontext(db, user, group_id))
    except (HTTPException, ValueError) as e:
        await db.rollback()
        raise ToolError(str(getattr(e, "detail", None) or e)) from None
    if isinstance(aus, dict) and (aus.get("error") or aus.get("ok") is False):
        await db.rollback()
        raise ToolError(str(aus.get("error") or "; ".join(map(str, aus.get("errors") or [])) or aus))
    # Die Handler committen nicht alle selbst (im Chat tut es der Router).
    await db.commit()
    await _markieren(db, group_id, seit, name)
    return _ergebnis(aus)


# ── Die Werkzeuge ────────────────────────────────────────────────────────────


async def einheit_anlegen(db, user, gruppe_id: int, titel: str, kapitel_id: str | None, farbe: int | None):
    from app.planning.assistant_tools import _handle_create_teaching_unit as h
    args = {"titel": titel, **({"kapitel_node_id": kapitel_id} if kapitel_id else {}),
            **({"farbe": farbe} if farbe is not None else {})}
    return await _ausfuehren(db, user, gruppe_id, h, args)


async def termine_zuordnen(db, user, einheit_id: str, termin_ids: list[str]):
    from app.planning.assistant_tools import _handle_assign_slots_to_unit as h
    e = await _knoten_der_gruppe(db, user, einheit_id, "unterrichtseinheit", "Einheit")
    return await _ausfuehren(db, user, e.write_scope_group_id, h,
                             {"unit_node_id": str(e.id), "slot_ids": termin_ids})


async def stunde_einplanen(db, user, stunde_id: str, termin_id: str):
    from app.planning.assistant_tools import _handle_stunde_einplanen as h
    s = await _knoten_der_gruppe(db, user, stunde_id, "unterrichtsstunde", "Stunde")
    return await _ausfuehren(db, user, s.write_scope_group_id, h, {"node_id": str(s.id), "slot_id": termin_id})


async def themen_setzen(db, user, gruppe_id: int, themen: list[dict]):
    from app.planning.assistant_tools import _handle_set_slot_topics as h
    return await _ausfuehren(db, user, gruppe_id, h, {"items": themen})


async def kategorie_setzen(db, user, gruppe_id: int, termin_id: str, kategorie: str):
    from app.planning.assistant_tools import _handle_set_slot_category as h
    return await _ausfuehren(db, user, gruppe_id, h, {"slot_id": termin_id, "kategorie": kategorie})


async def stunden_anlegen(db, user, einheit_id: str, stunden: list[dict]):
    from app.planning.assistant_tools import _handle_create_lessons as h
    e = await _knoten_der_gruppe(db, user, einheit_id, "unterrichtseinheit", "Einheit")
    return await _ausfuehren(db, user, e.write_scope_group_id, h, {"unit_node_id": str(e.id), "items": stunden})


async def stunde_schreiben(db, user, stunde_id: str, phasen: list[dict], stundenziel: str | None,
                           refs: list[dict] | None):
    from app.planning.assistant_tools import _handle_update_lesson_phases as h
    s = await _knoten_der_gruppe(db, user, stunde_id, "unterrichtsstunde", "Stunde")
    args = {"node_id": str(s.id), "phasen": phasen, **({"stundenziel": stundenziel} if stundenziel is not None else {}),
            **({"refs": refs} if refs is not None else {})}
    return await _ausfuehren(db, user, s.write_scope_group_id, h, args)


def _datum(roh: str, was: str):
    from datetime import date

    try:
        return date.fromisoformat(roh)
    except (TypeError, ValueError):
        raise ToolError(f"Ungültiges Datum für {was}: {roh!r}. Erwartet: JJJJ-MM-TT.") from None


async def _umplanen(db: AsyncSession, user, gruppe_id: int, aufruf):
    """Der gemeinsame Weg der Umplanungen über MCP (Schritt 6): Zugang, Herkunft, Fehler.

    Die Regeln stehen in `app.planning.umplanung`, dieselben wie in der Oberfläche. Hier
    kommt nur hinzu, dass der Stand als Änderung eines KI-Programms gesichert wird.
    """
    _scope(user)
    await _gruppe(db, user, gruppe_id)
    name = await programm(db, user)
    try:
        with _herkunft(name):
            return await aufruf()
    except umplanung.UmplanungsFehler as e:
        await db.rollback()
        raise ToolError(e.detail) from None


def _reichweite(reichweite: str) -> str:
    if reichweite not in ("gruppe", "tag"):
        raise ToolError("Reichweite muss gruppe oder tag sein: gruppe = diese Unterrichtsgruppe, "
                        "tag = alle eigenen Gruppen an diesem Tag.")
    return reichweite


async def ausfall_eintragen(db, user, gruppe_id: int, datum: str, reichweite: str, notiz: str | None):
    """Einen eigenen Ausfall eintragen. Markiert nur — was daraus folgt, entscheidet die Lehrkraft."""
    tag = _datum(datum, "den Ausfall")
    if notiz is not None and len(notiz) > 500:
        raise ToolError("Der Grund ist zu lang (höchstens 500 Zeichen).")
    e = await _umplanen(db, user, gruppe_id, lambda: umplanung.ausfall_eintragen(
        db, user, datum=tag, reichweite=_reichweite(reichweite), group_id=gruppe_id, notiz=notiz))
    return {"betroffen": e.betroffen, "mit_inhalt": e.mit_inhalt,
            "termin_ids": [str(i) for i in e.slot_ids],
            "hinweis": "Stunden mit geplanten Inhalten brauchen eine Entscheidung der Lehrkraft "
                       "(entfallen lassen, verschieben oder umplanen): plan_umbauen."
            if e.mit_inhalt else None}


async def ausfall_zuruecknehmen(db, user, gruppe_id: int, datum: str, reichweite: str):
    """Die eigenen Ausfälle dieses Tages zurücknehmen — auch einzeln gesetzte."""
    tag = _datum(datum, "die Rücknahme")
    e = await _umplanen(db, user, gruppe_id, lambda: umplanung.ausfall_zuruecknehmen(
        db, user, datum=tag, reichweite=_reichweite(reichweite), group_id=gruppe_id))
    return {"betroffen": e.betroffen, "termin_ids": [str(i) for i in e.slot_ids]}


async def verlegung_eintragen(db, user, gruppe_id: int, termin_id: str, ziel_datum: str, ziel_stunde: int,
                              notiz: str | None):
    """Eine Stunde auf einen anderen Termin derselben Gruppe verlegen. Der Inhalt bleibt, wo er ist."""
    from app.db.models import LessonSlot

    _scope(user)
    slot = await db.get(LessonSlot, _id(termin_id, "den Termin"))
    if slot is None or slot.group_id != gruppe_id:
        raise ToolError("Termin nicht gefunden — nur Termine der eigenen Gruppe (planung_lesen).")
    tag = _datum(ziel_datum, "das Ziel")
    if ziel_stunde < 1:
        raise ToolError("Die Stunde des Ziels muss mindestens 1 sein.")
    e = await _umplanen(db, user, gruppe_id, lambda: umplanung.verlegung_eintragen(
        db, user, ursprung_id=slot.id, ziel_datum=tag, ziel_start_period=ziel_stunde, notiz=notiz))
    return {"ursprung_id": str(e.ursprung_id), "ziel_id": str(e.ziel_id), "ziel_neu": e.ziel_neu,
            "hinweis": "Der Inhalt bleibt am Ursprung. Ihn zieht plan_umbauen (Operation verlegen) auf den Ziel-Termin."
            if not e.ziel_neu else
            "Am Zieltermin gab es keine Stunde; eine leere wurde angelegt. Den Inhalt zieht plan_umbauen dorthin."}


async def zusatztermin_anlegen(db, user, gruppe_id: int, datum: str, stunde: int, notiz: str | None):
    """Eine zusätzliche, leere Stunde anlegen, z. B. bei Vertretung. Den Inhalt plant die Lehrkraft."""
    tag = _datum(datum, "den Termin")
    if stunde < 1:
        raise ToolError("Die Stunde muss mindestens 1 sein.")
    sid = await _umplanen(db, user, gruppe_id, lambda: umplanung.zusatztermin_anlegen(
        db, user, group_id=gruppe_id, datum=tag, start_period=stunde, notiz=notiz))
    return {"termin_id": str(sid)}


async def plan_umbauen(db, user, gruppe_id: int, operationen: list[dict], zusammenfassung: str):
    from app.planning.assistant_tools import _handle_apply_plan_operations as h
    return await _ausfuehren(db, user, gruppe_id, h, {"operations": operationen, "summary": zusammenfassung})


async def einheiten_aus_verlaufsplan(db, user, gruppe_id: int, auslassen: list[int] | None,
                                     umbenennen: list[dict] | None):
    from app.planning.assistant_tools import _handle_verlaufsplan_einheiten_anlegen as h
    args = {**({"auslassen": auslassen} if auslassen else {}), **({"umbenennen": umbenennen} if umbenennen else {})}
    return await _ausfuehren(db, user, gruppe_id, h, args)


async def verlaufsplan_anlegen_zuruecknehmen(db, user, gruppe_id: int, lauf_id: str | None):
    from app.planning.assistant_tools import _handle_verlaufsplan_anlegen_zuruecknehmen as h
    return await _ausfuehren(db, user, gruppe_id, h, {"lauf_id": lauf_id} if lauf_id else {})


async def rueckgaengig(db, user, gruppe_id: int):
    """Die letzte Änderung zurücknehmen — nur, wenn sie über ein KI-Programm kam."""
    from app.db.models import SlotPlanSnapshot
    from app.planning.assistant_tools import ZURUECKGENOMMEN, _handle_undo_last_change as h

    _scope(user)
    await _gruppe(db, user, gruppe_id)
    letzte = next((s for s in (await db.execute(
        sa.select(SlotPlanSnapshot)
        .where(SlotPlanSnapshot.group_id == gruppe_id, SlotPlanSnapshot.reason != "restore")
        .order_by(SlotPlanSnapshot.created_at.desc()).limit(20))).scalars()
        if not (s.payload or {}).get(ZURUECKGENOMMEN)), None)
    if letzte is None:
        raise ToolError("Es gibt keine Änderung zum Zurücknehmen.")
    if letzte.reason != "mcp":
        raise ToolError("Die letzte Änderung kam aus der Plattform, nicht aus einem KI-Programm — zurücknehmen "
                        "kann sie die Lehrkraft im Planer (Verlauf).")
    return await _ausfuehren(db, user, gruppe_id, h, {})


async def nachbereitung_eintragen(db, user, termin_id: str, phasen_status: dict[str, str],
                                  reflexion: str | None, offene_kompetenzen: list[str] | None):
    """Wie „Nachbereiten“ im Planer. Die Antwort nennt nur, was offen blieb — die Nachbereitung selbst
    geht nicht hinaus."""
    from app.db.models import LessonSlot
    from app.planning.review_service import complete_review

    _scope(user)
    slot = await db.get(LessonSlot, _id(termin_id, "den Termin"))
    if slot is None:
        raise ToolError("Termin nicht gefunden.")
    await _gruppe(db, user, slot.group_id, "Termin")
    if slot.stunde_node_id is None:
        raise ToolError("Der Termin hat keine Stunde.")
    if slot.nachbereitet_at is not None:
        raise ToolError("Der Termin ist schon nachbereitet; ändern lässt sich das im Planer.")
    if reflexion is not None and len(reflexion) > 5000:
        raise ToolError("Die Reflexion ist zu lang (höchstens 5000 Zeichen).")
    name = await programm(db, user)
    seit = datetime.now(timezone.utc) - timedelta(seconds=2)
    try:
        with _herkunft(name):
            ergebnis = await complete_review(
                db, slot.id, group_id=slot.group_id, phasen_status=phasen_status, reflexion=reflexion,
                refs_offen=[_id(k, "eine Kompetenz") for k in offene_kompetenzen or []])
    except ValueError as e:
        await db.rollback()
        raise ToolError(str(e)) from None
    await _markieren(db, slot.group_id, seit, name)
    return {"ok": True, "offene_phasen": ergebnis.open_phases,
            "hinweis": "Nachbereitung eingetragen; zurücknehmen kann sie die Lehrkraft im Planer."}
