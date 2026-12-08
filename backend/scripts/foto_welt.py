"""Foto-Welt: eine eigene Datenbank für die Bildschirmfotos (Päckchen BL Teil B, Schritt 9).

Nicht direkt aufrufen, sondern über `scripts/bildschirmfotos/umgebung.sh` — das setzt die Umgebung
(Foto-Datenbank, eigene Konten, eigene Datenordner, keine Einbettungen) und prüft, dass die
Datenbank „foto“ im Namen trägt. Die Dev-Datenbank bleibt unberührt.

    aufbauen   Datenbank von leer: Migrationen, Fächer, Bildungsplan Chemie und Mathematik,
               Methodik, Assistenten, Konten (data/foto/test_users.yaml), Unterrichtsgruppen.
    backend    das Backend der Foto-Umgebung, die Uhr auf „heute“ der Fotos (time-machine).
    fuellen    Szenen-Daten über die echten Schnittstellen, mit echter Anmeldung (im Prozess,
               ohne laufenden Server): Fachbegriffe, Curriculum Chemie 8 (veröffentlicht),
               Jahresverlaufsplan, Planer der 8b mit Einheiten, Stundenentwurf und Nachbereitung,
               Werkstatt, eigener Assistent mit Bewertungen.

Inhalt nach F18–F21 (Jan, 08.12.2026): Chemie 8b als roter Faden, Mathematik 6a für die Schüler-
Szene, erfundene Namen. Die Chat-Antworten werden später einmal aufgenommen (kostet, vorher fragen).
"""
from __future__ import annotations

import asyncio
import os
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import sqlalchemy as sa  # noqa: E402
import yaml  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402
from sqlalchemy.ext.asyncio import create_async_engine  # noqa: E402

BACKEND = Path(__file__).resolve().parent.parent
WURZEL = BACKEND.parent
DATEN = WURZEL / "scripts" / "bildschirmfotos" / "daten"
FOTO_DATEN = Path(os.environ.get("FOTO_DATEN", WURZEL / "data" / "foto"))
PY = sys.executable

#: Die Personen der Fotos (F21) — erfunden. `gruppen` wie vom Schulkonto.
KONTEN = [
    {"username": "anna.berger", "display_name": "Anna Berger", "roles": ["teacher"], "grade": None,
     "sso_groups": ["FS.Chemie", "FS.Mathematik", "unterricht.8b.Chemie", "unterricht.6a.Mathematik",
                    "Klasse.8b", "Klasse.6a"]},
    {"username": "mia.k", "display_name": "Mia K.", "roles": ["student"], "grade": "6",
     "sso_groups": ["Klasse.6a", "unterricht.6a.Mathematik"]},
    {"username": "jonas.t", "display_name": "Jonas T.", "roles": ["student"], "grade": "8",
     "sso_groups": ["Klasse.8b", "unterricht.8b.Chemie"]},
    {"username": "admin.foto", "display_name": "Verwaltung", "roles": ["admin", "teacher"], "grade": None,
     "sso_groups": []},
]

#: Unterrichtsgruppen entstehen beim Login nicht von selbst (seit 0071 nur angeboten) — vorher anlegen.
GRUPPEN = [
    {"name": "8b Chemie", "slug": "8b-chemie", "fach": "chemie", "sso": "unterricht.8b.chemie", "jahrgang": 8},
    {"name": "6a Mathematik", "slug": "6a-mathematik", "fach": "mathematik", "sso": "unterricht.6a.mathematik",
     "jahrgang": 6},
]


def _pruefe_umgebung(passwort: bool = True) -> str:
    url = os.environ.get("DATABASE_URL", "")
    try:
        datenbank = make_url(url).database or ""
    except Exception:  # noqa: BLE001 — leere oder kaputte Adresse
        datenbank = ""
    if "foto" not in datenbank:
        sys.exit("DATABASE_URL zeigt nicht auf eine Foto-Datenbank — bitte über umgebung.sh starten.")
    if passwort and not os.environ.get("FOTO_PASSWORT"):
        sys.exit("FOTO_PASSWORT setzen.")
    return url


def _lauf(befehl: list[str], cwd: Path) -> None:
    print("→", " ".join(str(b) for b in befehl[1:]))
    subprocess.run(befehl, cwd=cwd, check=True, env=os.environ.copy())


# ── aufbauen ─────────────────────────────────────────────────────────────────

async def _neue_datenbank(url: str) -> None:
    u = make_url(url)
    verwaltung = create_async_engine(u.set(database="postgres"), isolation_level="AUTOCOMMIT")
    async with verwaltung.connect() as c:
        await c.execute(sa.text(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = :d AND pid <> pg_backend_pid()"),
            {"d": u.database})
        await c.execute(sa.text(f'DROP DATABASE IF EXISTS "{u.database}"'))
        await c.execute(sa.text(f'CREATE DATABASE "{u.database}"'))
    await verwaltung.dispose()
    print(f"Datenbank {u.database} neu angelegt.")


def _konten_schreiben() -> None:
    import bcrypt

    hash_ = bcrypt.hashpw(os.environ["FOTO_PASSWORT"].encode(), bcrypt.gensalt()).decode()
    FOTO_DATEN.mkdir(parents=True, exist_ok=True)
    nutzer = [{**k, "password_hash": hash_} for k in KONTEN]
    (FOTO_DATEN / "test_users.yaml").write_text(
        "# Erzeugt von backend/scripts/foto_welt.py — nicht von Hand ändern.\n"
        + yaml.safe_dump({"users": nutzer}, allow_unicode=True, sort_keys=False), encoding="utf-8")
    print(f"Konten: {', '.join(k['username'] for k in KONTEN)}")


async def _gruppen_anlegen(url: str) -> None:
    engine = create_async_engine(url)
    async with engine.begin() as c:
        for g in GRUPPEN:
            fach = (await c.execute(sa.text("SELECT id FROM subjects WHERE slug = :s"), {"s": g["fach"]})).scalar_one()
            await c.execute(sa.text(
                "INSERT INTO groups (name, slug, type, subject_id, sso_group_id, jahrgang) "
                "VALUES (:n, :sl, 'teaching_group', :f, :sso, :j)"),
                {"n": g["name"], "sl": g["slug"], "f": fach, "sso": g["sso"], "j": g["jahrgang"]})
    await engine.dispose()
    print(f"Unterrichtsgruppen: {', '.join(g['name'] for g in GRUPPEN)}")


async def aufbauen() -> None:
    url = _pruefe_umgebung()
    await _neue_datenbank(url)
    _lauf([str(BACKEND / "venv/bin/alembic"), "upgrade", "head"], BACKEND)
    _lauf([PY, "scripts/seed_subjects.py"], BACKEND)
    _lauf([PY, "scripts/seed_exchange_rate.py", "--rate", "1.08"], BACKEND)
    for fach in ("CH", "M"):
        _lauf([PY, "scripts/import_bildungsplan.py", "--fach", fach], WURZEL)  # Datenbank aus DATABASE_URL
    _lauf([PY, "scripts/seed_methodik.py"], BACKEND)
    # Die mitgelieferten Assistenten, wie bei einer neuen Schule (nicht die Dev-Auswahl).
    _lauf([PY, "scripts/seed_assistants.py", "--config", str(WURZEL / "config/assistants.example.yaml")], BACKEND)
    _konten_schreiben()
    await _gruppen_anlegen(url)
    print("Aufgebaut. Weiter: umgebung.sh fuellen")


# ── fuellen ──────────────────────────────────────────────────────────────────

#: Stundenplan der 8b (F18, Jan 08.12.): Chemie hat zwei Stunden, als Doppelstunde dienstags 3./4.
RASTER_8B = [{"weekday": 1, "start_period": 3, "periods": 2}]
#: „Heute“ der Fotos: der wievielte Termin der Einheit Redoxreaktionen. Davor liegt eine
#: nachbereitete Stunde, heute steht ein Entwurf (Jan, 08.12.: Reihenfolge realistisch, das Datum
#: passend — die Uhr des Foto-Backends stellt `time-machine`, nicht der Plan).
HEUTE_TERMIN = 1
#: Uhrzeit von „heute“ — vor der Stunde, damit „Heute“ auf der Startseite die Doppelstunde zeigt.
HEUTE_UHRZEIT = (7, 45)
HEUTE_DATEI = FOTO_DATEN / "heute.txt"

ARBEITSBLATT = """# Oxidation von Metallen

**Klasse 8b · Chemie · Redoxreaktionen**

## Versuch: Kupferblech in der Brennerflamme

1. Halte ein blankes Kupferblech mit der Tiegelzange in die rauschende Brennerflamme.
2. Beobachte die Oberfläche und notiere die Farbe vorher und nachher.

| | vorher | nachher |
|---|---|---|
| Farbe | | |
| Oberfläche | | |

## Auswertung

Formuliere die Reaktionsgleichung:

$$\\ce{2 Cu + O2 -> 2 CuO}$$

Erkläre mit dem Begriff **Oxidation**, was an der Oberfläche geschieht.
"""


class _Sitzung:
    """Ein angemeldetes Konto — echte Anmeldung über den Testadapter, Cookie im Client."""

    def __init__(self, app, name: str):
        import httpx

        self.name = name
        self.c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://foto", timeout=120)

    async def anmelden(self) -> None:
        r = await self.c.post("/auth/login", json={"username": self.name, "password": os.environ["FOTO_PASSWORT"]})
        r.raise_for_status()

    async def __call__(self, methode: str, pfad: str, **kw):
        r = await self.c.request(methode, pfad, **kw)
        if r.status_code >= 400:
            raise RuntimeError(f"{self.name}: {methode} {pfad} → {r.status_code} {r.text[:400]}")
        return r.json() if r.content else None


async def _eine(sql: str, **p):
    from app.db.session import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        return (await db.execute(sa.text(sql), p)).first()


async def _alle(sql: str, **p):
    from app.db.session import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        return (await db.execute(sa.text(sql), p)).all()


async def _schreibe(sql: str, **p) -> None:
    from app.db.session import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        await db.execute(sa.text(sql), p)
        await db.commit()


async def _fachbegriffe(anna: _Sitzung) -> None:
    ordner = DATEN / "fachbegriffe"
    dateien = [("dateien", (p.name, p.read_bytes(), "text/markdown")) for p in sorted(ordner.glob("*.md"))]
    bericht = await anna("POST", "/context/fachbegriffe/import", params={"fach": "CH", "probelauf": "false"},
                         files=dateien)
    print(f"Fachbegriffe: {len(dateien)} Dateien eingespielt ({bericht.get('angelegt', bericht.get('neu', '?'))} neu)")


async def _curriculum(anna: _Sitzung) -> tuple[str, list[dict]]:
    text = (DATEN / "curriculum_CH_8.yaml").read_text(encoding="utf-8")
    cid = (await anna("POST", "/context/curricula/import", json={"yaml": text}))["id"]
    await anna("PATCH", f"/context/curricula/{cid}", json={"quelle": "Curriculum Chemie Klasse 8 (Beispiel)"})
    await anna("POST", f"/context/curricula/{cid}/publish")
    kapitel = (await anna("GET", f"/context/curricula/{cid}"))["kapitel"]
    print(f"Curriculum Chemie 8 veröffentlicht: {len(kapitel)} Kapitel")
    return cid, kapitel


def _std(k: dict) -> int:
    return int((k.get("metadata") or {}).get("std") or k.get("std") or 4)


async def _termine_8b(anna: _Sitzung, kapitel: list[dict]) -> tuple[int, list[tuple[dict, list]]]:
    """Stundenplan und Termine der 8b; die Kapitel der Reihe nach, je nach ihren Stunden."""
    gid = (await _eine("SELECT id FROM groups WHERE slug = '8b-chemie'"))[0]
    for hj in (1, 2):
        await anna("PUT", f"/planning/groups/{gid}/pattern", json={"halbjahr": hj, "patterns": RASTER_8B})
    await anna("POST", f"/planning/groups/{gid}/slots/generate", json={"halbjahr": 1})
    # Das zweite Halbjahr bestätigt (nicht „vorläufig“): „heute“ der Fotos liegt im März.
    await anna("POST", f"/planning/groups/{gid}/slots/generate", json={"halbjahr": 2})
    slots = await _alle("SELECT id, date, periods FROM lesson_slots WHERE group_id = :g ORDER BY date, start_period",
                        g=gid)
    zuteilung, pos = [], 0
    for k in kapitel:
        n, stunden = 0, 0
        # Kein Überhang: Eine Doppelstunde, die über das Kapitel hinausginge, bleibt beim nächsten —
        # 21 Stunden werden 20, nicht 22 (sonst zeigt jedes Foto des Planers die Überhang-Warnung).
        while pos + n < len(slots) and (stunden == 0 or stunden + slots[pos + n].periods <= _std(k)):
            stunden += slots[pos + n].periods
            n += 1
        zuteilung.append((k, slots[pos:pos + n]))
        pos += n
    print(f"Termine 8b: {len(slots)} ({sum(s.periods for s in slots)} Stunden), "
          f"davon {pos} für {len(kapitel)} Kapitel")
    return gid, zuteilung


async def _verlaufsplan(anna: _Sitzung, zuteilung: list[tuple[dict, list]]) -> None:
    """Der Verlaufsplan der Fachschaft nach derselben Verteilung wie der Planer — eine Doppelstunde
    je Woche, also so viele Wochen wie Termine."""
    from app.planning.calendar import load_school_year

    fach = (await _eine("SELECT id FROM subjects WHERE slug = 'chemie'"))[0]
    abschnitte = [{"titel": k["title"], "wochen": max(1, len(termine)), "kapitel_ids": [str(k["id"])]}
                  for k, termine in zuteilung]
    plan = await anna("POST", "/context/verlaufsplaene", json={
        "subject_id": fach, "stufe": "8", "schuljahr": load_school_year().schuljahr,
        "planungsart": "kapitel", "abschnitte": abschnitte})
    await anna("POST", f"/context/verlaufsplaene/{plan['id']}/beschliessen")
    print(f"Jahresverlaufsplan Chemie 8: {len(abschnitte)} Abschnitte, beschlossen")


async def _einheiten(anna: _Sitzung, gid: int, zuteilung: list[tuple[dict, list]]) -> None:
    for farbe, (k, termine) in enumerate(zuteilung):
        ue = await anna("POST", f"/planning/groups/{gid}/units",
                        json={"titel": k["title"], "kapitel_node_id": str(k["id"]), "farbe": farbe % 8})
        for s in termine:
            await anna("PATCH", f"/planning/slots/{s.id}", json={"ue_node_id": ue["id"]})
    print(f"Planer 8b: {len(zuteilung)} Einheiten")


def _heute_aus(termin_datum: date):
    from datetime import datetime
    from zoneinfo import ZoneInfo

    return datetime(termin_datum.year, termin_datum.month, termin_datum.day, *HEUTE_UHRZEIT,
                    tzinfo=ZoneInfo("Europe/Berlin"))


def gemerktes_heute():
    """„Heute“ der Fotos: FOTO_HEUTE (ISO-Zeitpunkt) oder, was `fuellen` gemerkt hat."""
    from datetime import datetime

    wert = os.environ.get("FOTO_HEUTE") or (HEUTE_DATEI.read_text().strip() if HEUTE_DATEI.exists() else "")
    return datetime.fromisoformat(wert) if wert else None


def uhr(zeitpunkt):
    """Die Uhr des Prozesses auf `zeitpunkt` stellen; sie läuft von dort weiter (Anmeldung, Sitzung)."""
    try:
        import time_machine
    except ImportError:
        sys.exit("time-machine fehlt: backend/venv/bin/pip install -r scripts/bildschirmfotos/requirements.txt")
    return time_machine.travel(zeitpunkt, tick=True)


async def _stunden(anna: _Sitzung, gid: int, redox: dict, vergangen: list, kommend: list) -> None:
    oxidation = await _eine("SELECT id, title FROM context_nodes WHERE content_type = 'begriff' "
                            "AND title = 'Oxidation' AND metadata->>'ab_klasse' = '8'")
    iks = await _alle(
        "SELECT DISTINCT ik.id, ik.title, ik.metadata->>'nr' AS nr FROM context_edges e "
        "JOIN context_nodes ls ON ls.id = e.from_node_id AND ls.content_type = 'lernsequenz' "
        "JOIN context_edges t ON t.from_node_id = ls.id AND t.to_node_id = :k AND t.relation = 'part_of' "
        "JOIN context_nodes ik ON ik.id = e.to_node_id AND ik.content_type = 'ik_kompetenz' "
        "WHERE e.relation = 'references' LIMIT 2", k=str(redox["id"]))
    refs = [{"node_id": str(i.id), "typ": "ik", "code": i.nr, "titel": i.title} for i in iks]
    if oxidation:
        refs.append({"node_id": str(oxidation.id), "typ": "concept", "titel": oxidation.title, "content_type": "begriff"})
    phasen = [
        {"id": "p1", "name": "Einstieg", "dauer_min": 10, "prio": "kern",
         "beschreibung": "Rostiger Nagel und blankes Kupferblech: Was ist mit den Metallen passiert?",
         "sozialform": {"typ": "text", "wert": "Unterrichtsgespräch"}},
        {"id": "p2", "name": "Versuch", "dauer_min": 25, "prio": "kern",
         "beschreibung": "Kupferblech in der Brennerflamme, Beobachtungen im Arbeitsblatt festhalten.",
         "sozialform": {"typ": "text", "wert": "Partnerarbeit"}},
        {"id": "p3", "name": "Auswertung", "dauer_min": 20, "prio": "kern",
         "beschreibung": "Reaktionsgleichung aufstellen; Oxidation als Reaktion mit Sauerstoff festhalten."},
        {"id": "p4", "name": "Übung", "dauer_min": 15, "prio": "uebung",
         "beschreibung": "Weitere Metalle: Magnesium und Eisen — Wortgleichung und Formelgleichung."},
    ]
    if vergangen:
        s = vergangen[-1]
        stunde = await anna("POST", f"/planning/slots/{s.id}/lesson", json={})
        await anna("PATCH", f"/planning/lessons/{stunde['id']}", json={
            "titel": "Metalle reagieren mit Sauerstoff", "stundenziel": "Die Oxidation als Reaktion mit Sauerstoff "
            "beschreiben und mit einer Reaktionsgleichung darstellen.", "phasen": phasen, "refs": refs})
        await anna("POST", f"/planning/slots/{s.id}/review", json={
            "phasen_status": {"p1": "erledigt", "p2": "erledigt", "p3": "erledigt", "p4": "offen"},
            "reflexion": "Versuch hat gut geklappt; Übung zu Eisen in die nächste Stunde."})
        print(f"Stunde am {s.date:%d.%m.}: Entwurf und Nachbereitung")
    if kommend:
        s = kommend[0]
        stunde = await anna("POST", f"/planning/slots/{s.id}/lesson", json={})
        await anna("PATCH", f"/planning/lessons/{stunde['id']}", json={
            "titel": "Reduktion — der Sauerstoff wird abgegeben", "stundenziel": "Reduktion als Umkehrung der "
            "Oxidation erkennen; Redoxreaktion als Sauerstoffübertragung beschreiben.",
            "phasen": [{**p, "id": f"n{i}"} for i, p in enumerate(phasen[:3], 1)], "refs": refs})
        print(f"Stunde am {s.date:%d.%m.}: Entwurf")


async def _werkstatt(anna: _Sitzung) -> None:
    await anna("POST", "/artifacts/document", json={"title": "Arbeitsblatt: Oxidation von Metallen",
                                                    "markdown": ARBEITSBLATT})
    print("Werkstatt: Arbeitsblatt")


async def _eigener_assistent(anna: _Sitzung) -> None:
    gid = (await _eine("SELECT id FROM groups WHERE slug = '8b-chemie'"))[0]
    fach = (await _eine("SELECT id FROM subjects WHERE slug = 'chemie'"))[0]
    a = await anna("POST", "/assistants", json={
        "name": "Redox-Trainer 8b", "description": "Übt Oxidation und Reduktion an Beispielen aus dem Unterricht.",
        "subject_id": fach, "audience": "student", "scope": "teaching_group", "scope_group_id": gid,
        "min_grade": 8, "max_grade": 8,
        "system_prompt": "Du hilfst Schülerinnen und Schülern der Klasse 8, Oxidation und Reduktion zu üben. "
                         "Stelle eine Aufgabe nach der anderen und gib Rückmeldung, ohne die Lösung vorwegzunehmen."})
    # Bewertungen als Wochenzähler (ohne Personenbezug); Zahlen erscheinen ab zehn je Rolle.
    montag = date.today() - timedelta(days=date.today().weekday())
    for w, (plus, minus) in enumerate([(9, 2), (7, 1), (5, 1)]):
        await _schreibe("INSERT INTO rating_counts (woche, assistant_id, modell, rolle, plus, minus) "
                        "VALUES (:w, :a, NULL, 'student', :p, :m)",
                        w=montag - timedelta(weeks=w), a=a["id"], p=plus, m=minus)
    print("Eigener Assistent: Redox-Trainer 8b mit Bewertungen")


async def _wie_im_alltag(sitzungen: dict[str, _Sitzung]) -> None:
    """Was ein frisches Konto zeigt, im Alltag aber längst erledigt ist: Einrichtungsdialog,
    Neuigkeiten, Gruppen-Vorschläge „Klasse × Fach“."""
    from app.neuigkeiten.quelle import alle

    kennungen = [n.id for n in alle()]
    for s in sitzungen.values():
        await s("PUT", "/einrichtung", json={"stand": "erledigt", "seite": 1})
        for k in kennungen:
            await s("POST", f"/neuigkeiten/{k}/gelesen")
    # Lehrkraft und Verwaltung sehen alle Bereiche (Darstellungsstufe 4) — sonst zeigt jede Seite
    # oberhalb der Stufe den Hinweis „noch nicht eingeblendet“.
    for name in ("anna.berger", "admin.foto"):
        await sitzungen[name]("PATCH", "/preferences", json={"ui_level": 4})
    # Die Unterrichtsgruppen stammen aus ihren Klassen; die übrigen Paare (8b × Mathematik,
    # 6a × Chemie) hat die Lehrkraft abgelehnt — so bleibt die Startseite ohne offene Entscheidung.
    pseudonym = (await _eine("SELECT pseudonym FROM group_memberships m JOIN groups g ON g.id = m.group_id "
                             "WHERE g.slug = '8b-chemie' AND m.role_in_group = 'teacher'"))[0]
    for tg, klasse in (("8b-chemie", "klasse.8b"), ("6a-mathematik", "klasse.6a")):
        await _schreibe("INSERT INTO group_source_classes (group_id, class_group_id) "
                        "SELECT g.id, k.id FROM groups g, groups k WHERE g.slug = :tg AND k.sso_group_id = :kl",
                        tg=tg, kl=klasse)
    for klasse, fach in (("klasse.8b", "mathematik"), ("klasse.6a", "chemie")):
        await _schreibe("INSERT INTO teacher_group_exclusions (pseudonym, class_group_id, subject_id) "
                        "SELECT :p, k.id, s.id FROM groups k, subjects s WHERE k.sso_group_id = :kl AND s.slug = :f",
                        p=pseudonym, kl=klasse, f=fach)
    print(f"Wie im Alltag: Einrichtung erledigt, {len(kennungen)} Neuigkeiten gelesen, keine offenen Gruppen")


async def fuellen() -> None:
    _pruefe_umgebung()
    from app.main import app

    sitzungen = {k["username"]: _Sitzung(app, k["username"]) for k in KONTEN}
    for s in sitzungen.values():
        await s.anmelden()        # legt Konten an und gleicht die Gruppen ab
    anna = sitzungen["anna.berger"]
    await _wie_im_alltag(sitzungen)
    await _fachbegriffe(anna)
    _cid, kapitel = await _curriculum(anna)
    gid, zuteilung = await _termine_8b(anna, kapitel)
    await _verlaufsplan(anna, zuteilung)
    await _einheiten(anna, gid, zuteilung)

    redox, termine = next((k, t) for k, t in zuteilung if k["title"].startswith("Redox"))
    heute = _heute_aus(termine[HEUTE_TERMIN].date)
    HEUTE_DATEI.write_text(heute.isoformat())
    print(f"Heute der Fotos: {heute:%a %d.%m.%Y %H:%M} (Einheit {redox['title']}, Termin {HEUTE_TERMIN + 1})")
    # Was ein Datum trägt (Nachbereitung, Bewertungswochen), entsteht schon in der Zeit der Fotos.
    with uhr(heute):
        await anna.anmelden()     # die Sitzung von eben ist in der Zeit der Fotos abgelaufen
        await _stunden(anna, gid, redox, termine[:HEUTE_TERMIN], termine[HEUTE_TERMIN:])
        await _werkstatt(anna)
        await _eigener_assistent(anna)
    print("Gefüllt.")


def backend() -> None:
    """Das Foto-Backend mit der Uhr auf „heute“ der Fotos (Port FOTO_PORT, Vorgabe 8100)."""
    import uvicorn

    zeitpunkt = gemerktes_heute()
    if zeitpunkt is None:
        sys.exit("Kein „heute“ bekannt — erst umgebung.sh fuellen (oder FOTO_HEUTE setzen).")
    print(f"Foto-Backend: heute = {zeitpunkt:%a %d.%m.%Y %H:%M}")
    with uhr(zeitpunkt):
        uvicorn.run("app.main:app", port=int(os.environ.get("FOTO_PORT", "8100")), timeout_graceful_shutdown=3)


if __name__ == "__main__":
    was = sys.argv[1] if len(sys.argv) > 1 else ""
    if was == "aufbauen":
        asyncio.run(aufbauen())
    elif was == "fuellen":
        asyncio.run(fuellen())
    elif was == "backend":
        _pruefe_umgebung(passwort=False)
        backend()
    else:
        sys.exit(__doc__)
