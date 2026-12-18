"""Eigene Unterrichtsplanung über MCP lesen (0.75, Päckchen BC, Stufe 1). Erfordert TEST_DATABASE_URL.

Über die ASGI-App mit echtem Token wie `test_mcp_werkzeuge.py`. Geprüft werden Zugang (Scope,
eigene Gruppe, laufendes Schuljahr), der Weg Gruppe → Plan → Einheit → Stunde und dass keine
Nachbereitung hinausgeht (Gegenprobe: sie steht in der Datenbank).
"""
import json
import uuid
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI

from app.auth import tokens
from app.db.models import ContextEdge, ContextNode, Group, GroupMembership, GroupSourceClass, LessonSlot, \
    PseudonymAudit, Subject
from app.mcp.auth import SCOPE
from app.mcp.planung import NACHBEREITUNG
from app.mcp.server import einhaengen, lebenszyklus
from app.planning.calendar import load_school_year

pytestmark = pytest.mark.asyncio

T = uuid.uuid4().hex[:6]
LK = f"mcpp-{T}"
FREMD = f"mcpf-{T}"
HOST = "ki.schule.test"
KOPF = {"accept": "application/json, text/event-stream", "content-type": "application/json"}
GEHEIM = f"Geheime Reflexion {T}"


@pytest_asyncio.fixture
async def db(db_session):
    async def _flush():
        await db_session.flush()

    # Commit bleibt ein Flush, damit der Test zurückgerollt wird. Ein abgewiesener Schreibaufruf
    # rollt zurück — hier hieße das: die Welt des Tests weg; die Prüfungen laufen vor jedem
    # Schreiben. ⚠️ Von Hand zurücksetzen, nicht über `monkeypatch`: Dessen Abbau läuft erst nach
    # dem von `db_session` — dessen `rollback()` wäre dann ein Flush und der Test bliebe stehen.
    db_session.commit = db_session.rollback = _flush
    yield db_session
    del db_session.commit, db_session.rollback


@pytest_asyncio.fixture
async def welt(db):
    cfg = load_school_year()
    fach = Subject(slug=f"mp-{T}", name=f"Physik {T}", fach_code=f"Q{T[:4]}".upper())
    db.add_all([fach, PseudonymAudit(pseudonym=LK, role="teacher", roles=["teacher"], grade=None)])
    await db.flush()

    def gruppe(name, **kw):
        return Group(name=name, slug=f"{name}-{T}".lower().replace(" ", "-"), type="teaching_group",
                     subject_id=fach.id, jahrgang=8, **kw)

    eigen = gruppe(f"8a Physik {T}", sso_group_id=f"sso-{T}")
    fremd = gruppe(f"8b Physik {T}", sso_group_id=f"sso2-{T}")
    klasse = Group(name=f"8c {T}", slug=f"8c-{T}", type="school_class")
    alt = gruppe(f"8c Physik alt {T}", created_at=datetime.combine(cfg.beginn - timedelta(days=400),
                                                                     datetime.min.time(), timezone.utc))
    db.add_all([eigen, fremd, klasse, alt])
    await db.flush()
    db.add_all([GroupSourceClass(group_id=alt.id, class_group_id=klasse.id),
                GroupMembership(group_id=eigen.id, pseudonym=LK, role_in_group="teacher"),
                GroupMembership(group_id=alt.id, pseudonym=LK, role_in_group="teacher"),
                GroupMembership(group_id=fremd.id, pseudonym=FREMD, role_in_group="teacher")])

    def knoten(typ, titel, g, meta):
        return ContextNode(category="artifact", content_type=typ, title=titel, status="active",
                           owner_pseudonym=LK, read_scope="group_teachers", write_scope="group_teachers",
                           read_scope_group_id=g.id, write_scope_group_id=g.id, subject_id=fach.id,
                           metadata_=meta)

    einheit = knoten("unterrichtseinheit", "Optik", eigen, {"schuljahr": cfg.schuljahr})
    stunde = knoten("unterrichtsstunde", "Licht und Schatten", eigen, {
        "stundenziel": "Schatten erklären", "reflexion": GEHEIM,
        "notiz_aus_vorlage": {"text": GEHEIM}, "refs_offen": ["x"],
        "phasen": [{"id": "p1", "name": "Einstieg", "dauer_min": 10, "prio": "kern", "status": "erledigt"}]})
    fremde_stunde = knoten("unterrichtsstunde", "Fremd", fremd, {})
    alte_stunde = knoten("unterrichtsstunde", "Alt", alt, {})
    db.add_all([einheit, stunde, fremde_stunde, alte_stunde])
    await db.flush()
    db.add(ContextEdge(from_node_id=stunde.id, to_node_id=einheit.id, relation="part_of"))
    tag = max(cfg.beginn, date.today())
    db.add(LessonSlot(group_id=eigen.id, date=tag, start_period=1, periods=1, halbjahr=1,
                      ue_node_id=einheit.id, stunde_node_id=stunde.id, thema="Schatten", note=GEHEIM))
    await db.flush()
    return {"eigen": eigen, "fremd": fremd, "alt": alt, "einheit": einheit, "stunde": stunde,
            "fremde_stunde": fremde_stunde, "alte_stunde": alte_stunde}


@asynccontextmanager
async def _verbunden(db, scopes, pat=False):
    @asynccontextmanager
    async def dieselbe():
        yield db

    app = FastAPI()
    server = einhaengen(app, aktiv=True, oeffentliche_url=f"https://{HOST}/api/mcp", sitzung=dieselbe)
    if pat:
        klartext, _ = await tokens.erzeuge(db, pseudonym=LK, name="Claude", scopes=scopes,
                                           gueltig_bis=datetime.now(timezone.utc) + timedelta(days=1),
                                           rollen=["teacher"])
    else:
        # Eine Verbindung wie nach der Zustimmung — die Planung gibt es nur per OAuth (0.75).
        from app.db.models import OAuthClient, PersonalAccessToken
        from app.mcp.oauth import Provider
        client = OAuthClient(client_id=f"c-{uuid.uuid4().hex[:8]}", metadaten={"client_name": "Claude"})
        db.add(client)
        await db.flush()
        verbindung = PersonalAccessToken(pseudonym=LK, name="Claude", token_hash=None, scopes=scopes,
                                         expires_at=datetime.now(timezone.utc) + timedelta(days=1),
                                         oauth_client_id=client.client_id)
        db.add(verbindung)
        await db.flush()
        klartext = Provider._token_paar(None, db, verbindung, scopes).access_token
        await db.flush()
    kopf = {**KOPF, "authorization": f"Bearer {klartext}"}
    async with lebenszyklus(server):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=f"https://{HOST}") as c:
            r = await c.post("/mcp", headers=kopf, json={"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {
                "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}}})
            kopf["mcp-protocol-version"] = r.json()["result"]["protocolVersion"]

            async def ruf(name, **argumente):
                r = await c.post("/mcp", headers=kopf, json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                                            "params": {"name": name, "arguments": argumente}})
                assert r.status_code == 200, r.text
                erg = r.json()["result"]
                text = erg["content"][0]["text"]
                assert GEHEIM not in text, f"Nachbereitung in der Antwort von {name}"
                assert LK not in text, f"Pseudonym in der Antwort von {name}"
                return (text if erg.get("isError") else json.loads(text)), bool(erg.get("isError"))

            yield ruf


async def test_weg_von_der_gruppe_zur_stunde(db, welt, monkeypatch):
    from app.context import search
    monkeypatch.setattr(search, "vektor_oder_none", _ohne_vektor)       # kein Aufruf nach außen

    async with _verbunden(db, [SCOPE, "planning:read"]) as ruf:
        g, fehler = await ruf("gruppen_finden")
        assert not fehler
        assert [x["gruppe_id"] for x in g["gruppen"]] == [welt["eigen"].id]     # nicht fremd, nicht alt

        plan, fehler = await ruf("planung_lesen", gruppe_id=welt["eigen"].id)
        assert not fehler, plan
        assert [t["thema"] for t in plan["termine"]] == ["Schatten"]
        assert str(welt["einheit"].id) in json.dumps(plan["bilanz"])

        e, fehler = await ruf("einheit_lesen", einheit_id=str(welt["einheit"].id))
        assert not fehler, e
        assert str(welt["stunde"].id) in json.dumps(e)

        s, fehler = await ruf("stunde_lesen", stunde_id=str(welt["stunde"].id))
        assert not fehler, s
        assert s["stundenziel"] == "Schatten erklären"
        assert s["phasen"][0]["status"] == "erledigt"          # Status darf hinaus (Jan, 30.11.)
        assert not any(f'"{f}"' in json.dumps(s) for f in NACHBEREITUNG)

    # Gegenprobe: Die Nachbereitung steht wirklich in der Datenbank.
    assert (await db.get(ContextNode, welt["stunde"].id)).metadata_["reflexion"] == GEHEIM


async def _ohne_vektor(*_a, **_k):
    return None


async def test_fremde_und_alte_gruppe_wie_nicht_gefunden(db, welt):
    async with _verbunden(db, [SCOPE, "planning:read"]) as ruf:
        for name, args in (("planung_lesen", {"gruppe_id": welt["fremd"].id}),
                           ("planung_lesen", {"gruppe_id": welt["alt"].id}),
                           ("stunde_lesen", {"stunde_id": str(welt["fremde_stunde"].id)}),
                           ("stunde_lesen", {"stunde_id": str(welt["alte_stunde"].id)}),
                           ("stunde_lesen", {"stunde_id": str(uuid.uuid4())}),
                           ("einheit_lesen", {"einheit_id": "kaputt"})):
            text, fehler = await ruf(name, **args)
            assert fehler and ("nicht gefunden" in text or "Ungültige" in text), (name, args, text)
            assert "Fremd" not in text and "Alt" not in text


async def test_ohne_scope_keine_planung(db, welt):
    async with _verbunden(db, [SCOPE]) as ruf:
        for name, args in (("gruppen_finden", {}), ("planung_lesen", {"gruppe_id": welt["eigen"].id}),
                           ("stunde_lesen", {"stunde_id": str(welt["stunde"].id)})):
            text, fehler = await ruf(name, **args)
            assert fehler and "Unterrichtsplanung lesen" in text, (name, text)


# ── Stufe 2: schreiben (0.75, BC) ──────────────────────────────────────────────────────

SCHREIBEN = [SCOPE, "planning:read", "planning:write"]


async def _snapshots(db, gid):
    from sqlalchemy import select

    from app.db.models import SlotPlanSnapshot
    return (await db.execute(select(SlotPlanSnapshot).where(SlotPlanSnapshot.group_id == gid)
                             .order_by(SlotPlanSnapshot.created_at))).scalars().all()


async def test_stunde_schreiben_gekennzeichnet_und_zuruecknehmbar(db, welt, monkeypatch):
    from app.context import search
    from app.planning.snapshots import create_snapshot
    monkeypatch.setattr(search, "vektor_oder_none", _ohne_vektor)
    sid = str(welt["stunde"].id)
    async with _verbunden(db, SCHREIBEN) as ruf:
        aus, fehler = await ruf("stunde_schreiben", stunde_id=sid, stundenziel="Neu", phasen=[
            {"id": "p1", "name": "Einstieg", "dauer_min": 10, "prio": "kern"},
            {"name": "Erarbeitung", "dauer_min": 25, "prio": "kern"}])
        assert not fehler, aus
        stunde = await db.get(ContextNode, welt["stunde"].id)
        await db.refresh(stunde)
        assert [p["name"] for p in stunde.metadata_["phasen"]] == ["Einstieg", "Erarbeitung"]
        assert stunde.metadata_["geaendert_ueber"]["programm"] == "Claude"
        assert stunde.metadata_["reflexion"] == GEHEIM                     # unberührt
        snap = (await _snapshots(db, welt["eigen"].id))[-1]
        assert (snap.reason, snap.label) == ("mcp", "Claude")

        aus, fehler = await ruf("rueckgaengig", gruppe_id=welt["eigen"].id)
        assert not fehler, aus
        await db.refresh(stunde)
        assert [p["name"] for p in stunde.metadata_["phasen"]] == ["Einstieg"]

        # Die letzte Änderung kam aus dem Browser: nicht über MCP zurücknehmen
        await create_snapshot(db, welt["eigen"].id, reason="edit", created_by=LK)
        await db.flush()
        text, fehler = await ruf("rueckgaengig", gruppe_id=welt["eigen"].id)
        assert fehler and "aus der Plattform" in text


async def test_schreiben_braucht_scope_und_eigene_gruppe(db, welt):
    async with _verbunden(db, [SCOPE, "planning:read"]) as ruf:
        text, fehler = await ruf("themen_setzen", gruppe_id=welt["eigen"].id, themen=[])
        assert fehler and "Unterrichtsplanung ändern" in text
    async with _verbunden(db, SCHREIBEN) as ruf:
        for gid in (welt["fremd"].id, welt["alt"].id):
            text, fehler = await ruf("einheit_anlegen", gruppe_id=gid, titel="X")
            assert fehler and "nicht gefunden" in text, text


async def test_einheit_anlegen_und_drossel(db, welt, monkeypatch):
    from sqlalchemy import select

    from app.ratelimit import config, store
    async with _verbunden(db, SCHREIBEN) as ruf:
        aus, fehler = await ruf("einheit_anlegen", gruppe_id=welt["eigen"].id, titel=f"Mechanik {T}")
        assert not fehler, aus
        neu = (await db.execute(select(ContextNode).where(ContextNode.title == f"Mechanik {T}"))).scalar_one()
        assert neu.metadata_["geaendert_ueber"]["programm"] == "Claude"
        k, fehler = await ruf("kapitel_lesen", gruppe_id=welt["eigen"].id)
        assert not fehler and "curricula" in k

        monkeypatch.setattr(config, "resolve", lambda bucket, rollen: (1, 3600.0) if bucket == "mcp_schreiben"
                            else (1000, 60.0))
        store.reset() if hasattr(store, "reset") else None
        await ruf("einheit_anlegen", gruppe_id=welt["eigen"].id, titel="eins")
        text, fehler = await ruf("einheit_anlegen", gruppe_id=welt["eigen"].id, titel="zwei")
        assert fehler and "Zu viele Änderungen" in text


async def test_nachbereitung_nur_hinein(db, welt):
    from sqlalchemy import select
    slot = (await db.execute(select(LessonSlot).where(LessonSlot.group_id == welt["eigen"].id))).scalar_one()
    notiz = f"Gut gelaufen {T}"
    async with _verbunden(db, SCHREIBEN) as ruf:
        aus, fehler = await ruf("nachbereitung_eintragen", termin_id=str(slot.id),
                                phasen_status={"p1": "erledigt"}, reflexion=notiz)
        assert not fehler, aus
        assert notiz not in json.dumps(aus)
        text, fehler = await ruf("nachbereitung_eintragen", termin_id=str(slot.id), phasen_status={})
        assert fehler and "schon nachbereitet" in text
    stunde = await db.get(ContextNode, welt["stunde"].id)
    await db.refresh(stunde)
    assert stunde.metadata_["reflexion"] == notiz


async def test_stunde_einplanen_wie_im_planer(db, welt):
    """Probe 30.11.: Ein Entwurf ohne Termin ließ sich nicht an den heutigen Termin hängen."""
    from app.db.models import SlotPlanSnapshot  # noqa: F401
    from app.planning.calendar import load_school_year
    cfg = load_school_year()
    g, einheit = welt["eigen"], welt["einheit"]
    tag = max(cfg.beginn, date.today()) + timedelta(days=1)

    def knoten(titel):
        return ContextNode(category="artifact", content_type="unterrichtsstunde", title=titel, status="active",
                           owner_pseudonym=LK, read_scope="group_teachers", write_scope="group_teachers",
                           read_scope_group_id=g.id, write_scope_group_id=g.id, subject_id=g.subject_id,
                           metadata_={"phasen": []})

    ohne = knoten(f"Spiegel {T}")
    andere_einheit = ContextNode(category="artifact", content_type="unterrichtseinheit", title="Akustik",
                                 status="active", owner_pseudonym=LK, read_scope="group_teachers",
                                 write_scope="group_teachers", read_scope_group_id=g.id,
                                 write_scope_group_id=g.id, subject_id=g.subject_id, metadata_={})
    db.add_all([ohne, andere_einheit])
    await db.flush()
    db.add(ContextEdge(from_node_id=ohne.id, to_node_id=einheit.id, relation="part_of"))

    def termin(**kw):
        return LessonSlot(group_id=g.id, start_period=2, periods=1, halbjahr=1, **kw)

    frei = termin(date=tag)
    vorbei = termin(date=date.today() - timedelta(days=3))
    fremd = termin(date=tag + timedelta(days=1), ue_node_id=andere_einheit.id)
    db.add_all([frei, vorbei, fremd])
    await db.flush()
    belegt = (await db.execute(__import__("sqlalchemy").select(LessonSlot).where(
        LessonSlot.stunde_node_id == welt["stunde"].id))).scalar_one()

    async with _verbunden(db, SCHREIBEN) as ruf:
        for slot, meldung in ((vorbei, "Vergangenheit"), (fremd, "anderen Unterrichtseinheit"),
                              (belegt, "schon einen Stundenentwurf")):
            text, fehler = await ruf("stunde_einplanen", stunde_id=str(ohne.id), termin_id=str(slot.id))
            assert fehler and meldung in text, text

        aus, fehler = await ruf("stunde_einplanen", stunde_id=str(ohne.id), termin_id=str(frei.id))
        assert not fehler, aus
        await db.refresh(frei)
        assert (frei.stunde_node_id, frei.ue_node_id, frei.thema) == (ohne.id, einheit.id, f"Spiegel {T}")
        await db.refresh(ohne)
        assert ohne.metadata_["geaendert_ueber"]["programm"] == "Claude"
        assert (await _snapshots(db, g.id))[-1].reason == "mcp"

        text, fehler = await ruf("stunde_einplanen", stunde_id=str(ohne.id), termin_id=str(fremd.id))
        assert fehler and "hängt schon" in text, text

        text, fehler = await ruf("stunde_einplanen", stunde_id=str(welt["fremde_stunde"].id), termin_id=str(frei.id))
        assert fehler and "nicht gefunden" in text


async def test_zugangstoken_bekommt_keine_planung(db, welt):
    """Ein Zugangstoken mit Planungs-Scopes (für REST angelegt) umginge die Nutzungsvereinbarung —
    über MCP gibt es die Planung nur per OAuth. Curricula liest es weiter."""
    from app.mcp.planung import PAT_HINWEIS
    async with _verbunden(db, SCHREIBEN, pat=True) as ruf:
        for name, argumente in (("gruppen_finden", {}),
                                ("einheit_anlegen", {"gruppe_id": welt["eigen"].id, "titel": "X"})):
            text, fehler = await ruf(name, **argumente)
            assert fehler and text.endswith(PAT_HINWEIS), (name, text)
        aus, fehler = await ruf("leitlinien")
        assert not fehler


async def _termin(db, gruppe, datum, **felder):
    slot = LessonSlot(group_id=gruppe.id, date=datum, start_period=1, periods=1, halbjahr=1, **felder)
    db.add(slot)
    await db.flush()
    return slot


async def test_ausfall_ueber_mcp_und_rueckgaengig(db, welt):
    """Schritt 6: Ein Ausfall über MCP kommt als Änderung des Programms in den Verlauf und lässt sich
    über rueckgaengig zurücknehmen — wie das Schreiben einer Stunde."""
    from sqlalchemy import select

    slot = (await db.execute(select(LessonSlot).where(LessonSlot.group_id == welt["eigen"].id))).scalar_one()
    async with _verbunden(db, SCHREIBEN) as ruf:
        aus, fehler = await ruf("ausfall_eintragen", gruppe_id=welt["eigen"].id,
                                datum=slot.date.isoformat(), reichweite="gruppe", notiz="Fortbildung")
        assert not fehler, aus
        assert aus["betroffen"] == 1 and aus["mit_inhalt"] == 1
        await db.refresh(slot)
        assert (slot.kategorie, slot.source, slot.anpassung_noetig) == ("ausfall", "manual", True)
        assert slot.note == "Fortbildung"
        snap = (await _snapshots(db, welt["eigen"].id))[-1]
        assert (snap.reason, snap.label) == ("mcp", "Claude")

        aus, fehler = await ruf("rueckgaengig", gruppe_id=welt["eigen"].id)
        assert not fehler, aus
        await db.refresh(slot)
        assert slot.kategorie == "unterricht"


async def test_verlegung_und_zusatztermin_ueber_mcp(db, welt):
    from datetime import timedelta as td

    slot = await _termin(db, welt["eigen"], date.today() + td(days=400))
    async with _verbunden(db, SCHREIBEN) as ruf:
        aus, fehler = await ruf("verlegung_eintragen", gruppe_id=welt["eigen"].id, termin_id=str(slot.id),
                                ziel_datum=(slot.date + td(days=1)).isoformat(), ziel_stunde=3)
        assert not fehler, aus
        assert aus["ziel_neu"] is True
        await db.refresh(slot)
        assert slot.kategorie == "verlegt" and str(slot.verlegt_auf_slot_id) == aus["ziel_id"]

        aus, fehler = await ruf("zusatztermin_anlegen", gruppe_id=welt["eigen"].id,
                                datum=(slot.date + td(days=2)).isoformat(), stunde=5, notiz="Vertretung")
        assert not fehler, aus
        assert aus["termin_id"]

        # Ein Termin einer fremden Gruppe ist für diese Verbindung nicht da.
        fremd = await _termin(db, welt["fremd"], slot.date)
        text, fehler = await ruf("verlegung_eintragen", gruppe_id=welt["eigen"].id, termin_id=str(fremd.id),
                                 ziel_datum=(slot.date + td(days=1)).isoformat(), ziel_stunde=2)
        assert fehler and "nicht gefunden" in text


async def test_abgleich_lesen_zeigt_offene_folgen(db, welt):
    slot = await _termin(db, welt["eigen"], date.today() + timedelta(days=401),
                         kategorie="ausfall", source="import", anpassung_noetig=True, thema="Titration")
    async with _verbunden(db, [SCOPE, "planning:read"]) as ruf:
        aus, fehler = await ruf("abgleich_lesen", gruppe_id=welt["eigen"].id)
        assert not fehler, aus
        arten = [(h["art"], h["termin_id"]) for h in aus["hinweise"]]
        assert ("ausfall_offen", str(slot.id)) in arten
        # Nur lesen: Ohne planning:write nimmt die Verbindung keine Änderung vor.
        text, fehler = await ruf("ausfall_zuruecknehmen", gruppe_id=welt["eigen"].id,
                                 datum=slot.date.isoformat())
        assert fehler and "nicht ändern" in text
