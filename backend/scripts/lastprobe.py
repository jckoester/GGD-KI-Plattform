"""Lastprobe: ein Klassensatz und der Curricula-Tag (Plan „Lastmessung“, Todo QywegE).

Misst, was viele gleichzeitige Chats mit der Plattform machen: Zeit bis zum ersten Wort, Dauer der
Antwort, Fehler — und daneben die Verbindungen der Datenbank. Fünf Befehle:

    konten     Messkonten anlegen wie bei einer Anmeldung (Konto, Budget und Team beim Proxy) und
               Sitzungen ausstellen (Ablauf nach `--stunden`, Vorgabe 6). Die Sitzungen stehen in
               `data/lastprobe/sitzungen.json` (Rechte 600).
    lauf       Ein Szenario fahren: `klasse` (Schüler:innen im freien Chat) oder `curricula`
               (Lehrkräfte im Assistenten „Curriculum-Entwurf“). `--sturm` startet alle zugleich.
               Schreibt `data/lastprobe/<szenario>-<zeit>.jsonl` und gibt die Auswertung aus.
    auswerten  Eine Messdatei auswerten.
    attrappe   Aus einer Proxy-Config eine Attrappe machen: jedes Chat- und Systemmodell antwortet
               mit festem Text nach `--verzoegerung` Sekunden, ohne Anbieter und ohne Kosten.
               Einbettungen und Bilder bleiben, wie sie sind; der Jugendschutz entfällt.
    entfernen  Alle Messkonten löschen — lokal und beim Proxy, mit der Kontolöschung der Plattform
               — und die Sitzungsdatei.

Die Konten heißen `lasttest-s01…` (Schüler:innen, Klasse 8) und `lasttest-l01…` (Lehrkräfte); ihr
Pseudonym entsteht wie jedes andere aus `SCHOOL_SECRET`. `entfernen` rechnet die Pseudonyme
deshalb nach und braucht keine Liste.

⚠️ **Nicht als Testchat.** Ein Testchat (`is_test`) überspringt die Krisen-Erkennung und den
Klassifikator der Aufgaben-Weiterleitung — beide gehören zur Last. Mit `--testchat` geht es
trotzdem. Statistik und Kosten der Messkonten verschwinden mit `entfernen`.

Aufruf auf dem Server (im Container `backend`, gegen ihn selbst):
    docker compose exec backend python scripts/lastprobe.py konten
    docker compose exec backend python scripts/lastprobe.py lauf klasse --basis http://localhost:8000
    docker compose exec backend python scripts/lastprobe.py entfernen

Lokal mit Attrappe: siehe `docs/dev/lastprobe.md`.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import random
import sys
import time
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

PRAEFIX = "lasttest"
#: So viele Konten je Rolle rechnet `entfernen` nach — mehr legt `konten` nicht an.
HOECHSTZAHL = 200
KLASSE = "8"

SCHUELER_FRAGEN = [
    "Kannst du mir erklären, wie man einen Bruch kürzt?",
    "Was ist der Unterschied zwischen Wetter und Klima?",
    "Wie funktioniert die Fotosynthese? Bitte einfach erklärt.",
    "Ich verstehe das Present Perfect nicht. Wann benutzt man es?",
    "Was war die Ursache des Dreißigjährigen Krieges?",
    "Wie rechne ich den Flächeninhalt eines Trapezes aus?",
    "Was ist ein Atom und woraus besteht es?",
    "Kannst du mir helfen, eine Einleitung für eine Erörterung zu schreiben?",
    "Warum ist der Himmel blau?",
    "Wie lerne ich am besten Vokabeln?",
]
LEHRKRAFT_FRAGEN = [
    "Welche Kompetenzen des Bands sind in diesem Curriculum noch nicht verknüpft?",
    "Schlag mir für das erste Kapitel Einträge mit passenden Kompetenzen vor.",
    "Wie viele Stunden sind verplant, und wie viele bleiben frei?",
    "Wo wären Absprachen mit anderen Fächern sinnvoll?",
    "Prüfe, ob die Reihenfolge der Kapitel zum Bildungsplan passt.",
    "Welche Leitperspektiven kommen in diesem Curriculum vor, welche fehlen?",
]

#: Szenario → (Rolle, Personen, Anlauf in s, Dauer in s, Pause zwischen Nachrichten in s)
SZENARIEN = {
    "klasse": ("student", 30, 60, 600, (30, 90)),
    # Höchstens zwei Lehrkräfte je Fach arbeiten zugleich: realistisch 30, obere Grenze 50 (Jan, 10.12.2026)
    "curricula": ("teacher", 30, 300, 1200, (60, 180)),
}


#: Modell des Proxys → Anbieter und seine Grenze in Anfragen je Sekunde (Prod, Jan 10.12.2026; IONOS
#: docs.ionos.com/cloud/ai/ai-model-hub/how-tos/rate-limits: 5/s, kurzzeitig 10/s; Mistral je Modell, auf
#: Anfrage erhöhbar). Was hier fehlt, erscheint als „nicht zugeordnet“.
ANBIETER = {
    "chat-standard": "Mistral Small 2603",
    "chat-komplex": "Mistral Large 4",
    "system-vorschlag": "IONOS",
    "system-moderation": "IONOS",
    "embedding-standard": "IONOS",
}
#: Anbieter → (Dauergrenze, Spitze) in Anfragen je Sekunde
GRENZEN = {"IONOS": (5.0, 10.0), "Mistral Small 2603": (1.67, 1.67), "Mistral Large 4": (16.67, 16.67)}
#: Der Jugendschutz fragt IONOS direkt (nicht über den Proxy, also nicht im Kostenprotokoll) —
#: einmal am Ende jeder gestreamten Antwort dieser Modelle. Er wird daraus geschätzt.
MIT_JUGENDSCHUTZ = ("chat-standard", "chat-komplex")


# --------------------------------------------------------------------------- Konten

def externe_ids(rolle: str, anzahl: int) -> list[str]:
    kuerzel = "s" if rolle == "student" else "l"
    return [f"{PRAEFIX}-{kuerzel}{i:02d}" for i in range(1, anzahl + 1)]


def _verzeichnis() -> Path:
    from app.core.paths import aufloesen

    return aufloesen(os.environ.get("LASTPROBE_DIR") or "data/lastprobe")


def _sitzungsdatei() -> Path:
    return _verzeichnis() / "sitzungen.json"


async def konten(schueler: int, lehrkraefte: int, stunden: float) -> None:
    from app.auth.audit import upsert_pseudonym_audit
    from app.auth.base import NormalizedIdentity
    from app.auth.dependencies import get_jwt_service
    from app.auth.pseudonym import pseudonymize
    from app.config import settings
    from app.db.session import AsyncSessionLocal
    from app.litellm.user_service import ensure_litellm_team_membership, ensure_litellm_user

    if max(schueler, lehrkraefte) > HOECHSTZAHL:
        sys.exit(f"Höchstens {HOECHSTZAHL} Konten je Rolle.")
    ablauf = int((datetime.now(timezone.utc) + timedelta(hours=stunden)).timestamp())
    jwt = get_jwt_service()
    sitzungen = []
    async with AsyncSessionLocal() as db:
        for rolle, anzahl in (("student", schueler), ("teacher", lehrkraefte)):
            for ext in externe_ids(rolle, anzahl):
                ident = NormalizedIdentity(external_id=ext, roles=[rolle],
                                           grade=KLASSE if rolle == "student" else None)
                pseudonym = pseudonymize(ext, settings.school_secret)
                alt_rolle, alt_klasse = await upsert_pseudonym_audit(db, pseudonym, ident)
                await db.commit()
                await ensure_litellm_user(db, pseudonym, ident.roles, ident.grade,
                                          old_role=alt_rolle, old_grade=alt_klasse)
                await ensure_litellm_team_membership(pseudonym, ident.roles, ident.grade)
                await db.commit()
                token, _ = jwt.issue(pseudonym, ident.roles, ident.grade, exp=ablauf)
                sitzungen.append({"person": ext, "rolle": rolle, "token": token})
    datei = _sitzungsdatei()
    datei.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(datei.parent, 0o700)
    datei.write_text(json.dumps(sitzungen))
    os.chmod(datei, 0o600)
    print(f"{schueler} Schüler:innen, {lehrkraefte} Lehrkräfte angelegt; Sitzungen bis "
          f"{datetime.fromtimestamp(ablauf):%d.%m. %H:%M} in {datei}")


async def entfernen() -> None:
    import sqlalchemy as sa

    from app.auth.pseudonym import pseudonymize
    from app.chat.image_store import unlink_paths
    from app.config import settings
    from app.datenschutz.kontoloeschung import loesche_konto_beim_proxy, loesche_konto_lokal
    from app.db.models import PseudonymAudit
    from app.db.session import AsyncSessionLocal
    from app.litellm.client import LiteLLMClient

    alle = {pseudonymize(ext, settings.school_secret)
            for rolle in ("student", "teacher") for ext in externe_ids(rolle, HOECHSTZAHL)}
    client = LiteLLMClient()
    n = 0
    try:
        async with AsyncSessionLocal() as db:
            zeilen = (await db.execute(sa.select(PseudonymAudit.pseudonym, PseudonymAudit.litellm_key)
                                       .where(PseudonymAudit.pseudonym.in_(alle)))).all()
            for pseudonym, schluessel in zeilen:
                await loesche_konto_beim_proxy(client, pseudonym, schluessel)
                pfade = await loesche_konto_lokal(db, pseudonym)
                await db.commit()
                unlink_paths(pfade)
                n += 1
    finally:
        await client.close()
    _sitzungsdatei().unlink(missing_ok=True)
    print(f"{n} Messkonten gelöscht.")


# --------------------------------------------------------------------------- Lauf

def erstes_wort(zeile: str) -> str | None:
    """Text eines Stream-Abschnitts (`data: {…choices…}`) — sonst None."""
    if not zeile.startswith("data: {"):
        return None
    try:
        daten = json.loads(zeile[6:])
    except ValueError:
        return None
    for wahl in daten.get("choices") or []:
        text = (wahl.get("delta") or {}).get("content")
        if text:
            return text
    return None


@dataclass
class Messung:
    art: str
    rolle: str
    person: str
    nr: int
    start: float
    erstes_wort: float | None = None
    dauer: float | None = None
    status: int | None = None
    fehler: str | None = None
    zeichen: int = 0


async def _eine_nachricht(client, basis: str, person: dict, nr: int, verlauf: list, gespraech: dict,
                          ziel: dict, testchat: bool, t0: float) -> Messung:
    """Namensprüfung wie im Browser, dann die Nachricht; misst beides."""
    frage = verlauf[-1]["content"]
    m = Messung("chat", person["rolle"], person["person"], nr, time.monotonic() - t0)
    try:
        await client.post(f"{basis}/pii/scan", json={"text": frage})
    except Exception:  # Die Prüfung ist im Browser abschaltbar — ihr Fehler stoppt nichts
        pass
    koerper = {"messages": verlauf, "is_test": testchat}
    if gespraech.get("id"):
        koerper["conversation_id"] = gespraech["id"]
    else:
        koerper |= ziel
    anfang = time.monotonic()
    antwort = []
    try:
        async with client.stream("POST", f"{basis}/chat", json=koerper) as r:
            m.status = r.status_code
            if r.status_code != 200:
                m.fehler = (await r.aread()).decode(errors="replace")[:300]
            else:
                gespraech["id"] = r.headers.get("X-Conversation-Id") or gespraech.get("id")
                async for zeile in r.aiter_lines():
                    if zeile.startswith("event: fehler"):
                        m.fehler = "event: fehler"
                    text = erstes_wort(zeile)
                    if text:
                        if m.erstes_wort is None:
                            m.erstes_wort = time.monotonic() - anfang
                        antwort.append(text)
    except Exception as e:  # Zeitüberschreitung, abgebrochene Verbindung
        m.fehler = f"{type(e).__name__}: {e}"[:300]
    m.dauer = time.monotonic() - anfang
    m.zeichen = sum(map(len, antwort))
    verlauf.append({"role": "assistant", "content": "".join(antwort) or "…"})
    return m


async def _person(person: dict, basis: str, szenario: str, sturm: bool, ziel: dict, testchat: bool,
                  t0: float, ende: float, ausgabe, zufall: random.Random) -> None:
    import httpx

    rolle, _, anlauf, _, (pause_min, pause_max) = SZENARIEN[szenario]
    fragen = SCHUELER_FRAGEN if rolle == "student" else LEHRKRAFT_FRAGEN
    if not sturm:
        await asyncio.sleep(zufall.uniform(0, anlauf))
    verlauf: list = []
    gespraech: dict = {}
    zeit = httpx.Timeout(300, connect=15)
    async with httpx.AsyncClient(cookies={"session": person["token"]}, timeout=zeit, verify=False) as client:
        nr = 0
        while time.monotonic() < ende:
            nr += 1
            verlauf.append({"role": "user", "content": zufall.choice(fragen)})
            m = await _eine_nachricht(client, basis, person, nr, verlauf, gespraech, ziel, testchat, t0)
            ausgabe(m)
            if sturm:
                return
            await asyncio.sleep(zufall.uniform(pause_min, pause_max))


async def _beobachte_datenbank(ausgabe, t0: float, stopp: asyncio.Event) -> None:
    """Jede Sekunde die Verbindungen zur eigenen Datenbank (ohne die eigene)."""
    import sqlalchemy as sa

    from app.db.session import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        while not stopp.is_set():
            zeilen = (await db.execute(sa.text(
                "SELECT coalesce(state, '?'), count(*) FROM pg_stat_activity "
                "WHERE datname = current_database() AND pid <> pg_backend_pid() GROUP BY 1"))).all()
            await db.rollback()
            ausgabe({"art": "db", "t": round(time.monotonic() - t0, 1), **{z: n for z, n in zeilen}})
            try:
                await asyncio.wait_for(stopp.wait(), timeout=1)
            except asyncio.TimeoutError:
                pass


async def _ziel(szenario: str, assistent: int | None, curriculum: str | None) -> dict:
    """Was eine neue Konversation trägt: im Szenario `curricula` Assistent und Curriculum."""
    if szenario != "curricula":
        return {}
    import sqlalchemy as sa

    from app.db.models import Assistant, ContextNode, Group
    from app.db.session import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        if assistent is None:
            kandidaten = (await db.execute(sa.select(Assistant).where(Assistant.status == "active")
                                           .order_by(Assistant.id))).scalars()
            assistent = next((a.id for a in kandidaten if "curriculum_planning" in (a.tool_groups or [])), None)
        if curriculum is None:   # ein veröffentlichtes Curriculum eines Fachs mit Fachschaft
            curriculum = (await db.execute(sa.select(ContextNode.id).join(
                Group, sa.and_(Group.subject_id == ContextNode.subject_id, Group.type == "subject_department"))
                .where(ContextNode.content_type == "curriculum", ContextNode.status == "active")
                .order_by(ContextNode.title).limit(1))).scalar()
    if assistent is None or curriculum is None:
        sys.exit("Kein Assistent mit Fähigkeit curriculum_planning oder kein veröffentlichtes Curriculum eines "
                 "Fachs mit Fachschaft — mit --assistent / --curriculum angeben.")
    return {"assistant_id": assistent, "curriculum_node_id": str(curriculum)}


async def _in_die_fachschaft(curriculum: str, personen: list[dict]) -> str:
    """Am Curricula-Tag arbeitet jede Lehrkraft in ihrer Fachschaft — der Assistent verlangt das.
    Die Mitgliedschaft geht mit `entfernen` (Kontolöschung) wieder."""
    import sqlalchemy as sa
    from sqlalchemy.dialects.postgresql import insert

    from app.auth.pseudonym import pseudonymize
    from app.config import settings
    from app.db.models import ContextNode, Group, GroupMembership
    from app.db.session import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        gruppe = (await db.execute(sa.select(Group).join(ContextNode, ContextNode.subject_id == Group.subject_id)
                                   .where(ContextNode.id == curriculum, Group.type == "subject_department")
                                   .limit(1))).scalar()
        if gruppe is None:
            sys.exit("Das Fach des Curriculums hat keine Fachschaft.")
        for p in personen:
            await db.execute(insert(GroupMembership).values(
                group_id=gruppe.id, pseudonym=pseudonymize(p["person"], settings.school_secret),
                herkunft="manuell").on_conflict_do_nothing())
        await db.commit()
        return gruppe.name


async def _proxy_anfragen(von: datetime, bis: datetime, t_von: float) -> list[dict]:
    """Die Anfragen beim Proxy im Zeitfenster des Laufs, aus seinem Kostenprotokoll — alle, nicht nur
    die der Messkonten: Der Anbieter zählt auch die übrigen."""
    import httpx

    from app.config import settings

    await asyncio.sleep(20)   # Der Proxy schreibt sein Protokoll gesammelt, nicht sofort
    tage = {"start_date": f"{von:%Y-%m-%d}", "end_date": f"{bis + timedelta(days=1):%Y-%m-%d}", "summarize": "false"}
    async with httpx.AsyncClient(timeout=60, verify=settings.litellm_verify_ssl) as client:
        r = await client.get(f"{settings.litellm_proxy_url.rstrip('/')}/spend/logs", params=tage,
                             headers={"Authorization": f"Bearer {settings.litellm_master_key}"})
        r.raise_for_status()
    aus = []
    for z in r.json():
        start = datetime.fromisoformat(str(z["startTime"]).replace("Z", "+00:00"))
        if start.tzinfo is None:
            start = start.replace(tzinfo=timezone.utc)
        if not (von <= start <= bis):
            continue
        ende = datetime.fromisoformat(str(z.get("endTime") or z["startTime"]).replace("Z", "+00:00"))
        if ende.tzinfo is None:
            ende = ende.replace(tzinfo=timezone.utc)
        aus.append({"art": "proxy", "modell": z.get("model_group") or z.get("model") or "?",
                    "t": round(t_von + (start - von).total_seconds(), 2),
                    "t_ende": round(t_von + (ende - von).total_seconds(), 2)})
    return aus


async def lauf(szenario: str, basis: str, sturm: bool, personen: int | None, dauer: int | None,
               assistent: int | None, curriculum: str | None, testchat: bool, saat: int) -> Path:
    rolle, vorgabe, _, vorgabe_dauer, _ = SZENARIEN[szenario]
    datei = _sitzungsdatei()
    if not datei.exists():
        sys.exit("Keine Sitzungen — erst `konten`.")
    alle = [p for p in json.loads(datei.read_text()) if p["rolle"] == rolle]
    auswahl = alle[: personen or vorgabe]
    if len(auswahl) < (personen or vorgabe):
        print(f"⚠️ nur {len(auswahl)} Konten mit Rolle {rolle}")
    ziel = await _ziel(szenario, assistent, curriculum)
    if ziel:
        print(f"Fachschaft: {await _in_die_fachschaft(ziel['curriculum_node_id'], auswahl)}")
    basis = basis.rstrip("/")
    ziel_datei = _verzeichnis() / f"{szenario}{'-sturm' if sturm else ''}-{datetime.now():%Y-%m-%d_%H%M%S}.jsonl"
    kopf = {"art": "lauf", "szenario": szenario, "sturm": sturm, "personen": len(auswahl), "basis": basis,
            "ziel": ziel, "testchat": testchat, "beginn": datetime.now().isoformat(timespec="seconds")}
    t0 = time.monotonic()
    beginn_utc = datetime.now(timezone.utc)
    ende = t0 + (dauer or vorgabe_dauer)
    zufall = random.Random(saat)
    with ziel_datei.open("w") as f:
        def ausgabe(eintrag) -> None:
            f.write(json.dumps(asdict(eintrag) if isinstance(eintrag, Messung) else eintrag) + "\n")
            f.flush()
            if isinstance(eintrag, Messung):
                zeichen = "✗" if eintrag.fehler else "·"
                print(zeichen, end="", flush=True)

        ausgabe(kopf)
        stopp = asyncio.Event()
        beobachter = asyncio.create_task(_beobachte_datenbank(ausgabe, t0, stopp))
        await asyncio.gather(*(_person(p, basis, szenario, sturm, ziel, testchat, t0, ende, ausgabe,
                                       random.Random(zufall.random())) for p in auswahl))
        stopp.set()
        await beobachter
        print("\nKostenprotokoll des Proxys …", flush=True)
        try:
            for e in await _proxy_anfragen(beginn_utc, datetime.now(timezone.utc), 0.0):
                ausgabe(e)
        except Exception as e:   # Die Messung selbst ist gelaufen — nur die Auszählung fehlt
            print(f"⚠️ Kostenprotokoll nicht lesbar: {type(e).__name__}: {e}")
    return ziel_datei


# --------------------------------------------------------------------------- Auswertung

def spitze(zeiten: list[float], fenster: float) -> float:
    """Höchste Rate in Anfragen je Sekunde über ein gleitendes Fenster von `fenster` Sekunden."""
    s = sorted(zeiten)
    best, links = 0, 0
    for rechts, t in enumerate(s):
        while t - s[links] >= fenster:
            links += 1
        best = max(best, rechts - links + 1)
    return best / fenster


def anbieterlast(eintraege: list[dict]) -> dict:
    """Je Anbieter: Anfragen, Spitze über 1 s, 10 s und 60 s, Grenze. Der Jugendschutz ist geschätzt."""
    zeiten: dict = defaultdict(list)
    modelle: Counter = Counter()
    for e in eintraege:
        if e.get("art") != "proxy":
            continue
        modelle[e["modell"]] += 1
        zeiten[ANBIETER.get(e["modell"], "nicht zugeordnet")].append(e["t"])
        if e["modell"] in MIT_JUGENDSCHUTZ:
            modelle["system-moderation (geschätzt)"] += 1
            zeiten[ANBIETER["system-moderation"]].append(e.get("t_ende", e["t"]))
    aus = {}
    for anbieter, t in sorted(zeiten.items()):
        aus[anbieter] = {"anfragen": len(t), "1s": spitze(t, 1), "10s": spitze(t, 10), "60s": spitze(t, 60),
                         "grenze": GRENZEN.get(anbieter)}
    return {"modelle": dict(modelle), "anbieter": aus}


def perzentil(werte: list[float], p: float) -> float | None:
    """Nächstgelegener Rang — bei wenigen Werten ehrlicher als Interpolation."""
    if not werte:
        return None
    s = sorted(werte)
    return s[max(0, math.ceil(p / 100 * len(s)) - 1)]


@dataclass
class Bericht:
    anfragen: int = 0
    fehler: dict = field(default_factory=dict)
    erstes_wort: dict = field(default_factory=dict)
    dauer: dict = field(default_factory=dict)
    db_hoechst: dict = field(default_factory=dict)
    proxy: dict = field(default_factory=dict)


def auswerten(eintraege: list[dict]) -> Bericht:
    chats = [e for e in eintraege if e.get("art") == "chat"]
    b = Bericht(anfragen=len(chats))
    b.fehler = dict(Counter(_fehlerart(e) for e in chats if e.get("fehler") or e.get("status") != 200))
    for name, werte in (("erstes_wort", [e["erstes_wort"] for e in chats if e.get("erstes_wort") is not None]),
                        ("dauer", [e["dauer"] for e in chats if e.get("dauer") is not None and not e.get("fehler")])):
        setattr(b, name, {"n": len(werte), "median": perzentil(werte, 50), "p95": perzentil(werte, 95),
                          "max": max(werte) if werte else None})
    hoechst: dict = defaultdict(int)
    for e in eintraege:
        if e.get("art") == "db":
            gesamt = 0
            for zustand, n in e.items():
                if zustand in ("art", "t"):
                    continue
                hoechst[zustand] = max(hoechst[zustand], n)
                gesamt += n
            hoechst["gesamt"] = max(hoechst["gesamt"], gesamt)
    b.db_hoechst = dict(hoechst)
    b.proxy = anbieterlast(eintraege)
    return b


def _fehlerart(e: dict) -> str:
    if e.get("status") and e["status"] != 200:
        return f"HTTP {e['status']}"
    return (e.get("fehler") or "?").split(":")[0]


def _s(x) -> str:
    return "—" if x is None else f"{x:.1f} s"


def bericht_text(b: Bericht) -> str:
    zeilen = [f"Anfragen: {b.anfragen}, davon fehlerhaft: {sum(b.fehler.values())}"]
    for art, n in sorted(b.fehler.items(), key=lambda x: -x[1]):
        zeilen.append(f"  {art}: {n}")
    for name, titel in (("erstes_wort", "Erstes Wort"), ("dauer", "Ganze Antwort")):
        w = getattr(b, name)
        zeilen.append(f"{titel}: Median {_s(w.get('median'))}, 95 % {_s(w.get('p95'))}, "
                      f"höchstens {_s(w.get('max'))} (n = {w.get('n', 0)})")
    if b.db_hoechst:
        zeilen.append("Datenbank, höchstens gleichzeitig: " + ", ".join(
            f"{z} {n}" for z, n in sorted(b.db_hoechst.items(), key=lambda x: -x[1])))
    if b.proxy.get("modelle"):
        zeilen.append("Beim Proxy: " + ", ".join(f"{m} {n}" for m, n in sorted(b.proxy["modelle"].items())))
        for anbieter, w in b.proxy["anbieter"].items():
            grenze = w["grenze"]
            ueber = ""
            if grenze:
                dauer, spitze_ = grenze
                if w["1s"] > spitze_ or w["10s"] > dauer:
                    ueber = "  ⚠️ über der Grenze"
                grenze_text = f"Grenze {dauer:g}/s" + (f", Spitze {spitze_:g}/s" if spitze_ != dauer else "")
            else:
                grenze_text = "Grenze unbekannt"
            zeilen.append(f"  {anbieter}: {w['anfragen']} Anfragen; Spitze {w['1s']:g}/s in 1 s, "
                          f"{w['10s']:.1f}/s über 10 s, {w['60s']:.2f}/s über 60 s ({grenze_text}){ueber}")
    return "\n".join(zeilen)


def lies(datei: Path) -> list[dict]:
    return [json.loads(z) for z in datei.read_text().splitlines() if z.strip()]


# --------------------------------------------------------------------------- Attrappe

ATTRAPPE_TEXT = ("Das ist eine Antwort der Attrappe für die Lastprobe. Sie kommt ohne Anbieter aus, "
                 "kostet nichts und ist ungefähr so lang wie eine kurze echte Antwort im Unterricht. ") * 4


def attrappe(config: dict, verzoegerung: float, verzoegerung_system: float = 1.0) -> dict:
    """Jedes Chat-Modell → feste Antwort nach `verzoegerung` s, jedes Systemmodell (Titel, Klassifikator,
    Moderation) nach `verzoegerung_system` s; Einbettung und Bild bleiben."""
    neu = dict(config)
    modelle = []
    for m in config.get("model_list") or []:
        name = m.get("model_name", "")
        if name.startswith(("embedding", "bild")):
            modelle.append(m)
            continue
        modelle.append({**m, "litellm_params": {"model": "openai/attrappe", "api_key": "attrappe",
                                                "mock_response": ATTRAPPE_TEXT,
                                                "mock_delay": verzoegerung_system if name.startswith("system")
                                                else verzoegerung}})
    neu["model_list"] = modelle
    # Der Jugendschutz fragt den Anbieter selbst (`classifier_model`) und schreibt seine
    # Statusdatei — beides soll die Attrappe nicht. Er fehlt in der Messung (siehe docs/dev/lastprobe.md).
    neu.pop("guardrails", None)
    return neu


# --------------------------------------------------------------------------- Aufruf

def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="befehl", required=True)
    k = sub.add_parser("konten")
    k.add_argument("--schueler", type=int, default=30)
    k.add_argument("--lehrkraefte", type=int, default=50)
    k.add_argument("--stunden", type=float, default=6)
    l_ = sub.add_parser("lauf")
    l_.add_argument("szenario", choices=sorted(SZENARIEN))
    l_.add_argument("--basis", default="http://localhost:8000", help="Backend ohne /api, oder https://…/api")
    l_.add_argument("--sturm", action="store_true", help="alle zugleich, je eine Nachricht")
    l_.add_argument("--personen", type=int)
    l_.add_argument("--dauer", type=int, help="Sekunden (Vorgabe je Szenario)")
    l_.add_argument("--assistent", type=int)
    l_.add_argument("--curriculum")
    l_.add_argument("--testchat", action="store_true", help="als Testchat (ohne Krisen-Erkennung und Klassifikator)")
    l_.add_argument("--saat", type=int, default=1)
    a = sub.add_parser("auswerten")
    a.add_argument("datei", type=Path)
    t = sub.add_parser("attrappe")
    t.add_argument("--aus", type=Path, required=True)
    t.add_argument("--nach", type=Path, required=True)
    t.add_argument("--verzoegerung", type=float, default=6, help="Chat-Modelle, Sekunden")
    t.add_argument("--verzoegerung-system", type=float, default=1, help="Systemmodelle, Sekunden")
    sub.add_parser("entfernen")
    args = p.parse_args()

    if args.befehl == "konten":
        asyncio.run(konten(args.schueler, args.lehrkraefte, args.stunden))
    elif args.befehl == "lauf":
        datei = asyncio.run(lauf(args.szenario, args.basis, args.sturm, args.personen, args.dauer,
                                 args.assistent, args.curriculum, args.testchat, args.saat))
        print(f"Messung: {datei}")
        print(bericht_text(auswerten(lies(datei))))
    elif args.befehl == "auswerten":
        print(bericht_text(auswerten(lies(args.datei))))
    elif args.befehl == "attrappe":
        import yaml

        args.nach.write_text(yaml.safe_dump(attrappe(yaml.safe_load(args.aus.read_text()), args.verzoegerung,
                                                                 args.verzoegerung_system),
                                            allow_unicode=True, sort_keys=False))
        print(f"Attrappe: {args.nach}")
    elif args.befehl == "entfernen":
        asyncio.run(entfernen())


if __name__ == "__main__":
    main()
