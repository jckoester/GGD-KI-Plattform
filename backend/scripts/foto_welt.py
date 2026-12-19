"""Foto-Welt: eine eigene Datenbank für die Bildschirmfotos (Päckchen BL Teil B, Schritt 9).

Nicht direkt aufrufen, sondern über `scripts/bildschirmfotos/umgebung.sh` — das setzt die Umgebung
(Foto-Datenbank, eigene Konten, eigene Datenordner, keine Einbettungen) und prüft, dass die
Datenbank „foto“ im Namen trägt. Die Dev-Datenbank bleibt unberührt.

    aufbauen   Datenbank von leer: Migrationen, Fächer, Bildungsplan Chemie und Mathematik,
               Methodik, Assistenten, Konten (data/foto/test_users.yaml), Unterrichtsgruppen.
    backend    das Backend der Foto-Umgebung, die Uhr auf „heute“ der Fotos (time-machine).
    zeitstempel  rückt, was die Datenbank selbst mit dem echten Datum gestempelt hat, in die Zeit der
               Fotos — nach der Aufnahme, vor dem Fotografieren.
    fuellen    Szenen-Daten über die echten Schnittstellen, mit echter Anmeldung (im Prozess,
               ohne laufenden Server): Fachbegriffe, Curriculum Chemie 8 (veröffentlicht, dazu ein
               Entwurf), Jahresverlaufsplan, Planer der 8b mit Einheiten, Parallelklasse 8c ohne
               Einheiten, Stundenentwurf und Nachbereitung, Werkstatt, eigener Assistent mit
               Bewertungen, ein verbundenes KI-Programm; für die Hilfe außerdem eigene Bausteine,
               ein Ausfall, Termine der 6a, Überhang in der 8c, die Chemie-AG mit Beitrittscode,
               ein Bild-Assistent, Curricula Physik und Biologie Klasse 8.
    Stundenplan: ohne WebUntis, aus scripts/foto_stundenplan.py (nur in diesem Prozess). Die Kennungen für die Adressen der Szenen
               schreibt es nach data/foto/kennungen.json.

Inhalt nach F18–F21 (Jan, 08.12.2026): Chemie 8b als roter Faden, Mathematik 6a für die Schüler-
Szene, erfundene Namen. Die Chat-Antworten nimmt das Foto-Werkzeug auf (`fotografieren.mjs
--aufnehmen`, F20), nicht dieses Skript.
"""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# Die Bereiche melden sich beim Import ihres Moduls an; ohne diese Zeilen übernähme der Vorlauf nichts.
import app.budget.konfiguration  # noqa: E402,F401
import app.planning.calendar  # noqa: E402,F401
from app.core.betreiber_konfiguration import laden_vor_skript  # noqa: E402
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
     "sso_groups": ["FS.Chemie", "FS.Mathematik", "unterricht.8b.Chemie", "unterricht.8c.Chemie",
                    "unterricht.6a.Mathematik", "Klasse.8b", "Klasse.8c", "Klasse.6a"]},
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
    # 8c: Parallelklasse ohne Einheiten — für „Einheiten anlegen“ aus dem Plan der Fachschaft (U6).
    {"name": "8c Chemie", "slug": "8c-chemie", "fach": "chemie", "sso": "unterricht.8c.chemie", "jahrgang": 8},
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


def _bildungsplan_importieren(fach: str) -> None:
    """Der Bildungsplan-Import braucht das Schuljahr aus der Datenbank, und die Konfiguration lädt er
    nicht selbst. Deshalb lädt dieser Vorlauf sie und führt das Skript dann in demselben Prozess aus.
    Datenbank aus DATABASE_URL; Lauf aus der Wurzel, wie das Skript es verlangt."""
    code = (
        "import runpy, sys\n"
        f"sys.path.insert(0, {str(BACKEND)!r})\n"
        "import app.budget.konfiguration, app.planning.calendar\n"
        "from app.core.betreiber_konfiguration import laden_vor_skript\n"
        "laden_vor_skript()\n"
        f"sys.argv = ['import_bildungsplan.py', '--fach', {fach!r}]\n"
        f"runpy.run_path({str(WURZEL / 'scripts' / 'import_bildungsplan.py')!r}, run_name='__main__')\n"
    )
    _lauf([PY, "-c", code], WURZEL)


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
    # Die Betreiber-Konfiguration kommt erst nach dem Schema in die frisch angelegte Datenbank.
    _lauf([PY, "-c", "import app.budget.konfiguration, app.planning.calendar; from app.core.betreiber_konfiguration import laden_vor_skript; laden_vor_skript()"], BACKEND)
    _lauf([PY, "scripts/seed_subjects.py"], BACKEND)
    _lauf([PY, "scripts/seed_exchange_rate.py", "--rate", "1.08"], BACKEND)
    # Physik und Biologie für Querverweise und Vernetzung (Hilfe). Die Reihenfolge zählt: Ein
    # Querverweis wird nur angelegt, wenn sein Ziel schon eingespielt ist.
    for fach in ("M", "PH", "BIO", "CH"):
        _bildungsplan_importieren(fach)
    _lauf([PY, "scripts/seed_methodik.py"], BACKEND)
    # Die mitgelieferten Assistenten, wie bei einer neuen Schule (nicht die Dev-Auswahl).
    _lauf([PY, "scripts/seed_assistants.py", "--config", str(WURZEL / "config/assistants.example.yaml")], BACKEND)
    _konten_schreiben()
    await _gruppen_anlegen(url)
    print("Aufgebaut. Weiter: umgebung.sh fuellen")


# ── fuellen ──────────────────────────────────────────────────────────────────

#: Stundenplan der 8b (F18, Jan 08.12.): Chemie hat zwei Stunden, als Doppelstunde dienstags 3./4.
RASTER_8B = [{"weekday": 1, "start_period": 3, "periods": 2}]
#: Die 6a Mathematik: montags 1./2., mittwochs 3. — wie der Foto-Stundenplan (ohne die 14-tägliche
#: Freitagsstunde, die zeigt das Wochenmuster als Vorschlag).
RASTER_6A = [{"weekday": 0, "start_period": 1, "periods": 2}, {"weekday": 2, "start_period": 3, "periods": 1}]
#: Die Mittwochsstunde der 6a, die der Foto-Stundenplan auf Freitag verlegt (`foto_stundenplan.py`).
VERLEGT_6A = date(2027, 6, 2)
#: Die Parallelklasse 8c: donnerstags 5./6., Termine ohne Einheiten.
RASTER_8C = [{"weekday": 3, "start_period": 5, "periods": 2}]
#: „Heute“ der Fotos: der wievielte Termin der Einheit Redoxreaktionen. Davor liegt eine
#: nachbereitete Stunde, heute steht ein Entwurf (Jan, 08.12.: Reihenfolge realistisch, das Datum
#: passend — die Uhr des Foto-Backends stellt `time-machine`, nicht der Plan).
HEUTE_TERMIN = 1
#: Uhrzeit von „heute“ — vor der Stunde, damit „Heute“ auf der Startseite die Doppelstunde zeigt.
HEUTE_UHRZEIT = (7, 45)
HEUTE_DATEI = FOTO_DATEN / "heute.txt"
#: Kennungen der Datenbank für die Adressen der Szenen (`{id:curriculum}` in szenen.yaml).
KENNUNGEN_DATEI = FOTO_DATEN / "kennungen.json"
#: Nutzungsvereinbarung für die Schnittstelle (U2): Ohne sie bietet die Zustimmung die Planung nicht an.
NUTZUNGSVEREINBARUNG = ("Mit der Verbindung liest dein KI-Programm deine Unterrichtsplanung und darf sie, wenn du "
                        "es erlaubst, ändern. Trage keine Namen von Schülerinnen und Schülern in die Planung ein.")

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


async def _entwurf(anna: _Sitzung, cid: str) -> str:
    """U5: der Entwurf, an dem die Fachschaft arbeitet — eine Kopie des geltenden Curriculums."""
    kopie = await anna("POST", f"/context/curricula/{cid}/copy")
    print("Curriculum Chemie 8: Entwurf als Kopie")
    return str(kopie["id"])


async def _weitere_curricula(verwaltung: _Sitzung) -> dict:
    """Physik und Biologie Klasse 8 (Hilfe: Querverweis, Vernetzung). Anna ist in keiner der beiden
    Fachschaften; anlegen und veröffentlichen darf die Verwaltung. Physik zuerst — die Absprache
    der Biologie zeigt auf ein Physik-Kapitel."""
    ids = {}
    for name, datei in (("curriculum_ph", "curriculum_PH_8.yaml"), ("curriculum_bio", "curriculum_BIO_8.yaml")):
        ids[name] = cid = (await verwaltung("POST", "/context/curricula/import",
                                json={"yaml": (DATEN / datei).read_text(encoding="utf-8")}))["id"]
        await verwaltung("PATCH", f"/context/curricula/{cid}", json={"quelle": "Beispiel der Foto-Welt"})
        await verwaltung("POST", f"/context/curricula/{cid}/publish")
    print("Curricula Physik und Biologie Klasse 8 veröffentlicht")
    return ids


def _std(k: dict) -> int:
    return int((k.get("metadata") or {}).get("std") or k.get("std") or 4)


#: Klassenarbeiten der 8b (Jan, 08.12.2026) — Termine mit Kategorie „pruefung“.
KLASSENARBEITEN = [date(2026, 12, 8), date(2027, 6, 8)]


def _verteilen(slots: list, kapitel: list[dict], ferien: list) -> list[tuple[str, object, list]]:
    """Die Termine in der Reihenfolge des Schuljahrs: (Art, Kapitel oder Titel, Termine).

    Wie eine Lehrkraft planen würde (Jan, 08.12.2026): zwei Klassenarbeiten, der letzte Termin vor
    allen Ferien und die beiden letzten vor den Sommerferien als Puffer; was dann noch frei ist, je
    ein Puffer nach einer Einheit. Die Kapitel der Reihe nach, ohne Überhang (eine Doppelstunde, die
    über das Kapitel hinausginge, gehört zum nächsten).
    """
    art: dict = {s.id: ("pruefung", "Klassenarbeit") for s in slots if s.date in KLASSENARBEITEN}
    vor_ferien = []
    for f in sorted(ferien, key=lambda f: f.von):
        davor = [s for s in slots if s.date < f.von]
        if davor and davor[-1].id not in art:
            vor_ferien.append(davor[-1].id)
    for sid in vor_ferien:
        art[sid] = ("puffer", "Puffer vor den Ferien")
    for s in slots[-2:]:
        art.setdefault(s.id, ("puffer", "Puffer vor den Sommerferien"))

    def bedarf(k):            # Termine je Kapitel, ohne Überhang
        return max(1, _std(k) // max(1, slots[0].periods))

    noetig = sum(bedarf(k) for k in kapitel)
    while len(slots) - len(art) < noetig and vor_ferien:   # reicht es nicht: spätere Ferienpuffer zuerst weg
        art.pop(vor_ferien.pop())
    nach_einheit = len(slots) - len(art) - noetig

    ablauf, offen = [], [(k, bedarf(k)) for k in kapitel]
    puffer_faellig = False
    for s in slots:
        if s.id in art:
            ablauf.append((*art[s.id], [s]))
            continue
        if puffer_faellig and nach_einheit > 0:
            ablauf.append(("puffer", "Puffer nach der Einheit", [s]))
            nach_einheit -= 1
            puffer_faellig = False
            continue
        if not offen:
            ablauf.append(("puffer", "Puffer", [s]))
            continue
        k, rest = offen[0]
        ablauf.append(("kapitel", k, [s]))
        offen[0] = (k, rest - 1)
        if rest == 1:
            offen.pop(0)
            puffer_faellig = True
    # Aufeinanderfolgende Termine gleicher Art und gleichen Inhalts zusammenfassen.
    zusammen: list[tuple[str, object, list]] = []
    for eintrag in ablauf:
        if zusammen and zusammen[-1][:2] == eintrag[:2]:
            zusammen[-1][2].extend(eintrag[2])
        else:
            zusammen.append((eintrag[0], eintrag[1], list(eintrag[2])))
    return zusammen


async def _termine_8b(anna: _Sitzung, kapitel: list[dict]) -> tuple[int, list[tuple[str, object, list]]]:
    """Stundenplan und Termine der 8b, verteilt wie im Alltag (`_verteilen`)."""
    from app.planning.calendar import load_school_year

    gid = (await _eine("SELECT id FROM groups WHERE slug = '8b-chemie'"))[0]
    for hj in (1, 2):
        await anna("PUT", f"/planning/groups/{gid}/pattern", json={"halbjahr": hj, "patterns": RASTER_8B})
    await anna("POST", f"/planning/groups/{gid}/slots/generate", json={"halbjahr": 1})
    # Das zweite Halbjahr bestätigt (nicht „vorläufig“): „heute“ der Fotos liegt im März.
    await anna("POST", f"/planning/groups/{gid}/slots/generate", json={"halbjahr": 2})
    slots = await _alle("SELECT id, date, periods FROM lesson_slots WHERE group_id = :g ORDER BY date, start_period",
                        g=gid)
    ablauf = _verteilen(slots, kapitel, load_school_year().ferien)
    zaehl = {a: sum(len(t) for x, _, t in ablauf if x == a) for a in ("kapitel", "pruefung", "puffer")}
    print(f"Termine 8b: {len(slots)} ({sum(s.periods for s in slots)} Stunden) — {zaehl['kapitel']} Unterricht, "
          f"{zaehl['pruefung']} Klassenarbeiten, {zaehl['puffer']} Puffer")
    return gid, ablauf


#: Hilfe „Überhang“: In der 8c bekommt „Stoffmenge - Mol“ (4 Std. laut Curriculum) drei Doppelstunden,
#: danach eine Klassenarbeit — die Hinweisleiste meldet 2 Stunden Überhang. Die 8b bleibt ohne.
UEBERHANG_8C = [date(2027, 6, 10), date(2027, 6, 17), date(2027, 6, 24)]
KLASSENARBEIT_8C = date(2027, 7, 1)


async def _ueberhang_8c(anna: _Sitzung, gid: int, kapitel: list[dict]) -> None:
    mol = next(k for k in kapitel if k["title"].startswith("Stoffmenge"))
    ue = (await anna("POST", f"/planning/groups/{gid}/units", json={
        "titel": mol["title"], "kapitel_node_id": str(mol["id"]), "farbe": 3}))["id"]
    slots = {s.date: s.id for s in await _alle("SELECT id, date FROM lesson_slots WHERE group_id = :g", g=gid)}
    for tag in UEBERHANG_8C:
        await anna("PATCH", f"/planning/slots/{slots[tag]}", json={"ue_node_id": ue})
    await anna("PATCH", f"/planning/slots/{slots[KLASSENARBEIT_8C]}",
               json={"kategorie": "pruefung", "thema": "Klassenarbeit"})
    print("8c: Einheit mit Überhang vor der Klassenarbeit")


async def _chemie_ag(anna: _Sitzung, jonas: _Sitzung) -> int:
    """Hilfe „Beitrittscode“: eine Gruppe, die nicht aus dem Schulkonto kommt — die Chemie-AG der
    Klassen 7–9. Die Lehrerin legt einen Code an, Jonas tritt damit bei. Angelegt wie eine von der
    Lehrkraft geführte Gruppe (ohne Schulkonto, Mitgliedschaft `eigen`) — die Oberfläche hat dafür
    nur den Weg über eine Klasse oder den Stundenplan."""
    fach = (await _eine("SELECT id FROM subjects WHERE slug = 'chemie'"))[0]
    pseudonym = (await _eine("SELECT pseudonym FROM group_memberships m JOIN groups g ON g.id = m.group_id "
                             "WHERE g.slug = '8b-chemie' AND m.role_in_group = 'teacher'"))[0]
    await _schreibe("INSERT INTO groups (name, slug, type, subject_id, student_visible) "
                    "VALUES ('Chemie-AG', 'chemie-ag', 'teaching_group', :f, true)", f=fach)
    gid = (await _eine("SELECT id FROM groups WHERE slug = 'chemie-ag'"))[0]
    await _schreibe("INSERT INTO group_memberships (group_id, pseudonym, role_in_group, herkunft) "
                    "VALUES (:g, :p, 'teacher', 'eigen')", g=gid, p=pseudonym)
    code = (await anna("POST", f"/groups/{gid}/join-code"))["code"]
    await jonas("POST", "/groups/join", json={"code": code})
    print("Chemie-AG mit Beitrittscode, ein Beitritt")
    return gid


async def _termine_6a(anna: _Sitzung) -> int:
    """Termine der 6a — sonst zeigt der Abgleich (Hilfe „Stundenplan“) für sie nur „keine Planung“."""
    gid = (await _eine("SELECT id FROM groups WHERE slug = '6a-mathematik'"))[0]
    for hj in (1, 2):
        await anna("PUT", f"/planning/groups/{gid}/pattern", json={"halbjahr": hj, "patterns": RASTER_6A})
        await anna("POST", f"/planning/groups/{gid}/slots/generate", json={"halbjahr": hj})
    # Hilfe „Stundenplan“, Hinweisliste im Planer: Die Mittwochsstunde, die der Foto-Stundenplan auf
    # Freitag verlegt, hat ein Thema — so meldet der Planer nach dem Abgleich „Verlegung offen“.
    sid = (await _eine("SELECT id FROM lesson_slots WHERE group_id = :g AND date = :d AND start_period = 3",
                       g=gid, d=VERLEGT_6A))[0]
    await anna("PATCH", f"/planning/slots/{sid}", json={"thema": "Brüche vergleichen"})
    print("Termine 6a: Stundenplan, Thema an der verlegten Stunde")
    return gid


async def _termine_8c(anna: _Sitzung) -> int:
    gid = (await _eine("SELECT id FROM groups WHERE slug = '8c-chemie'"))[0]
    for hj in (1, 2):
        await anna("PUT", f"/planning/groups/{gid}/pattern", json={"halbjahr": hj, "patterns": RASTER_8C})
        await anna("POST", f"/planning/groups/{gid}/slots/generate", json={"halbjahr": hj})
    print("Termine 8c: Stundenplan, noch ohne Einheiten")
    return gid


def _fachschaftsplan(ablauf: list[tuple[str, object, list]]) -> list[dict]:
    """Die Abschnitte des Fachschaftsplans aus dem Ablauf der Klasse — gröber als der Planer.

    Klassenarbeiten und Puffer vor den Ferien sind Sache der Lehrkraft; im Plan der Fachschaft
    zählen sie zur Spanne des Kapitels, in das sie fallen. Ein Kapitel ist ein Abschnitt von seinem
    ersten bis zu seinem letzten Termin; was zwischen zwei Kapiteln liegt, ein Puffer. Eine
    Doppelstunde je Woche: so viele Wochen wie Termine — so liegt die Leiste auf dem Planer.
    """
    folge = [(art, inhalt, t) for art, inhalt, ts in ablauf for t in ts]
    abschnitte: list[dict] = []
    i = 0
    while i < len(folge):
        art, inhalt, _ = folge[i]
        if art == "kapitel":
            letzter = max(j for j, (a, x, _) in enumerate(folge) if a == "kapitel" and x is inhalt)
            abschnitte.append({"titel": inhalt["title"], "wochen": letzter - i + 1,
                               "kapitel_ids": [str(inhalt["id"])]})
            i = letzter + 1
        else:
            j = i
            while j < len(folge) and folge[j][0] != "kapitel":
                j += 1
            abschnitte.append({"titel": "Puffer", "wochen": j - i, "puffer": True})
            i = j
    return abschnitte


async def _verlaufsplan(anna: _Sitzung, ablauf: list[tuple[str, object, list]]) -> str:
    from app.planning.calendar import load_school_year

    fach = (await _eine("SELECT id FROM subjects WHERE slug = 'chemie'"))[0]
    abschnitte = _fachschaftsplan(ablauf)
    plan = await anna("POST", "/context/verlaufsplaene", json={
        "subject_id": fach, "stufe": "8", "schuljahr": load_school_year().schuljahr,
        "planungsart": "kapitel", "abschnitte": abschnitte})
    await anna("POST", f"/context/verlaufsplaene/{plan['id']}/beschliessen")
    print(f"Jahresverlaufsplan Chemie 8: {len(abschnitte)} Abschnitte, beschlossen")
    return str(plan["id"])


async def _einheiten(anna: _Sitzung, gid: int, ablauf: list[tuple[str, object, list]]) -> None:
    einheiten: dict = {}
    for art, inhalt, termine in ablauf:
        if art == "kapitel":
            if inhalt["id"] not in einheiten:
                einheiten[inhalt["id"]] = (await anna("POST", f"/planning/groups/{gid}/units", json={
                    "titel": inhalt["title"], "kapitel_node_id": str(inhalt["id"]),
                    "farbe": len(einheiten) % 8}))["id"]
            felder = {"ue_node_id": einheiten[inhalt["id"]]}
        else:
            felder = {"kategorie": art, "thema": inhalt}
        for s in termine:
            await anna("PATCH", f"/planning/slots/{s.id}", json=felder)
    print(f"Planer 8b: {len(einheiten)} Einheiten")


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


async def _stunden(anna: _Sitzung, gid: int, redox: dict, vergangen: list, kommend: list) -> dict:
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
    ids: dict = {}
    if oxidation:
        ids["begriff_oxidation"] = str(oxidation.id)
    if vergangen:
        s = vergangen[-1]
        stunde = await anna("POST", f"/planning/slots/{s.id}/lesson", json={})
        await anna("PATCH", f"/planning/lessons/{stunde['id']}", json={
            "titel": "Metalle reagieren mit Sauerstoff", "stundenziel": "Die Oxidation als Reaktion mit Sauerstoff "
            "beschreiben und mit einer Reaktionsgleichung darstellen.", "phasen": phasen, "refs": refs})
        await anna("POST", f"/planning/slots/{s.id}/review", json={
            "phasen_status": {"p1": "erledigt", "p2": "erledigt", "p3": "erledigt", "p4": "offen"},
            "reflexion": "Versuch hat gut geklappt; Übung zu Eisen in die nächste Stunde."})
        ids["stunde_vorher"] = str(stunde["id"])
        print(f"Stunde am {s.date:%d.%m.}: Entwurf und Nachbereitung")
    if kommend:
        s = kommend[0]
        stunde = await anna("POST", f"/planning/slots/{s.id}/lesson", json={})
        await anna("PATCH", f"/planning/lessons/{stunde['id']}", json={
            "titel": "Reduktion — der Sauerstoff wird abgegeben", "stundenziel": "Reduktion als Umkehrung der "
            "Oxidation erkennen; Redoxreaktion als Sauerstoffübertragung beschreiben.",
            "phasen": [{**p, "id": f"n{i}"} for i, p in enumerate(phasen[:3], 1)], "refs": refs})
        ids["stunde_heute"] = str(stunde["id"])
        print(f"Stunde am {s.date:%d.%m.}: Entwurf")
    return ids


async def _werkstatt(anna: _Sitzung) -> str:
    blatt = await anna("POST", "/artifacts/document", json={"title": "Arbeitsblatt: Oxidation von Metallen",
                                                            "markdown": ARBEITSBLATT})
    print("Werkstatt: Arbeitsblatt")
    return str(blatt["id"])


async def _eigener_assistent(anna: _Sitzung) -> int:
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
    return a["id"]


#: Das KI-Programm der Lehrkraft (U2, F23): neutraler Name, kein fremdes Programm auf den Fotos.
KI_PROGRAMM = "Mein KI-Programm"
KI_RUECKSPRUNG = "http://localhost:33418/callback"
KI_SCOPES = ["curriculum:read", "planning:read", "planning:write"]


async def _ki_programm(anna: _Sitzung) -> str:
    """U2: ein verbundenes KI-Programm — der ganze OAuth-Weg wie mit einem echten Programm
    (Registrierung, Anfrage, Zustimmung, Code gegen Token). Gibt die Client-Kennung zurück; mit
    ihr erzeugt das Foto-Werkzeug die frische Anfrage für die Zustimmungsseite (gilt 10 Minuten)."""
    import base64
    import hashlib
    import secrets
    from urllib.parse import parse_qs, urlsplit

    from app.config import settings

    pruefer = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(pruefer.encode()).digest()).rstrip(b"=").decode()
    r = await anna.c.post("/register", json={
        "client_name": KI_PROGRAMM, "redirect_uris": [KI_RUECKSPRUNG], "token_endpoint_auth_method": "none",
        "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"],
        "scope": " ".join(KI_SCOPES)})
    r.raise_for_status()
    client = r.json()["client_id"]
    r = await anna.c.get("/authorize", params={
        "response_type": "code", "client_id": client, "redirect_uri": KI_RUECKSPRUNG, "state": "foto",
        "code_challenge": challenge, "code_challenge_method": "S256", "scope": " ".join(KI_SCOPES),
        "resource": settings.mcp_oeffentliche_url})
    anfrage = parse_qs(urlsplit(r.headers["location"]).query)["anfrage"][0]
    info = await anna("GET", "/oauth/anfrage", params={"anfrage": anfrage})
    weiter = (await anna("POST", "/oauth/entscheidung", json={
        "anfrage": anfrage, "zulassen": True, "scopes": KI_SCOPES,
        "nutzungsvereinbarung": (info.get("nutzungsvereinbarung") or {}).get("fassung")}))["weiter"]
    r = await anna.c.post("/token", data={
        "grant_type": "authorization_code", "code": parse_qs(urlsplit(weiter).query)["code"][0],
        "redirect_uri": KI_RUECKSPRUNG, "client_id": client, "code_verifier": pruefer,
        "resource": settings.mcp_oeffentliche_url})
    r.raise_for_status()
    print(f"KI-Programm verbunden: {KI_PROGRAMM}")
    return client


#: Eigene Bausteine der Lehrerin (Hilfe „Meine Bausteine“): (Kategorie, Typ, Titel, Inhalt).
BAUSTEINE = [
    ("document", "methodenblatt", "Versuchsprotokoll schreiben",
     "Ein Versuchsprotokoll hat fünf Teile: Frage, Material, Durchführung, Beobachtung, Auswertung.\n\n"
     "Beobachtung und Auswertung stehen getrennt: Erst wird notiert, was zu sehen war, dann gedeutet."),
    ("artifact", "aufgabe", "Aufgabe: Magnesium verbrennt",
     "Magnesiumband verbrennt mit grellem Licht zu einem weißen Pulver.\n\n"
     "1. Stelle die Wortgleichung und die Reaktionsgleichung auf.\n2. Begründe, warum das Produkt schwerer ist als das Band."),
]


async def _bausteine(anna: _Sitzung, fach: int) -> None:
    for kategorie, typ, titel, inhalt in BAUSTEINE:
        await anna("POST", "/context/nodes", json={"category": kategorie, "content_type": typ, "title": titel,
                                                   "content": inhalt, "subject_id": fach, "min_grade": 8,
                                                   "max_grade": 8})
    print(f"Eigene Bausteine: {len(BAUSTEINE)}")


async def _ausfall(anna: _Sitzung, gid: int, termin) -> None:
    """Hilfe „Ausfall“: eine Fortbildung auf einem Termin mit geplanten Inhalten — die Zeile zeigt
    dann „entfallen lassen · verschieben · umplanen“."""
    await anna("POST", "/planning/absences", json={"datum": termin.date.isoformat(), "reichweite": "gruppe",
                                                   "group_id": gid, "notiz": "Fortbildung"})
    print(f"Ausfall am {termin.date:%d.%m.}: Fortbildung")


#: Hilfe „Bilder erzeugen“: ein Werkzeug der Schule für Lehrkräfte, mit der Bildart „Standard“.
BILD_ASSISTENT = {
    "name": "Bilder für den Unterricht",
    "description": "Erzeugt Bilder für Arbeitsblätter und Folien — Versuchsaufbauten, Alltagsszenen, Illustrationen.",
    "system_prompt": "Du erzeugst auf Wunsch Bilder für den Unterricht. Frage nach, wenn unklar ist, wofür das "
                     "Bild gebraucht wird. Keine Personen, die echt wirken, keine Logos.",
    "audience": "teacher", "scope": "teachers", "tool_groups": ["image_generation"],
    "image_kinds": ["standard"], "produces": ["image"],
}


async def _bild_assistent(verwaltung: _Sitzung) -> int:
    a = await verwaltung("POST", "/assistants", json=BILD_ASSISTENT)
    # Schulweit heißt: einreichen und freigeben — die Verwaltung tut beides.
    await verwaltung("POST", f"/assistants/{a['id']}/submit")
    await verwaltung("POST", f"/admin/assistants/{a['id']}/approve")
    print(f"Bild-Assistent: {BILD_ASSISTENT['name']}")
    return a["id"]


async def _nutzungsvereinbarung(verwaltung: _Sitzung) -> None:
    await verwaltung("PUT", "/admin/site-texts/nutzungsvereinbarung_mcp", json={"content": NUTZUNGSVEREINBARUNG})
    print("Nutzungsvereinbarung für KI-Programme hinterlegt")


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
    for tg, klasse in (("8b-chemie", "klasse.8b"), ("8c-chemie", "klasse.8c"), ("6a-mathematik", "klasse.6a")):
        await _schreibe("INSERT INTO group_source_classes (group_id, class_group_id) "
                        "SELECT g.id, k.id FROM groups g, groups k WHERE g.slug = :tg AND k.sso_group_id = :kl",
                        tg=tg, kl=klasse)
    for klasse, fach in (("klasse.8b", "mathematik"), ("klasse.8c", "mathematik"), ("klasse.6a", "chemie")):
        await _schreibe("INSERT INTO teacher_group_exclusions (pseudonym, class_group_id, subject_id) "
                        "SELECT :p, k.id, s.id FROM groups k, subjects s WHERE k.sso_group_id = :kl AND s.slug = :f",
                        p=pseudonym, kl=klasse, f=fach)
    # Freigegeben für die Schüler:innen — sonst fehlen ihnen Gruppe und Assistenten der Lehrkraft.
    for (gid,) in await _alle("SELECT id FROM groups WHERE type = 'teaching_group'"):
        await sitzungen["anna.berger"]("PATCH", f"/groups/teaching/{gid}/student-visible",
                                       json={"student_visible": True})
    print(f"Wie im Alltag: Einrichtung erledigt, {len(kennungen)} Neuigkeiten gelesen, keine offenen Gruppen, "
          "Gruppen freigegeben")


def _stundenplan_einhaengen() -> None:
    """Den Foto-Stundenplan statt WebUntis (scripts/foto_stundenplan.py) — für Kürzel, Wochenmuster,
    Abgleich. Ohne `WEBUNTIS_SERVER` (umgebung.sh setzt `foto`) bliebe er unbenutzt."""
    from foto_stundenplan import einhaengen

    einhaengen()


async def fuellen() -> None:
    _pruefe_umgebung()
    _stundenplan_einhaengen()
    from app.main import app

    sitzungen = {k["username"]: _Sitzung(app, k["username"]) for k in KONTEN}
    for s in sitzungen.values():
        await s.anmelden()        # legt Konten an und gleicht die Gruppen ab
    anna = sitzungen["anna.berger"]
    jonas = sitzungen["jonas.t"]
    await _wie_im_alltag(sitzungen)
    # Das Kürzel im Stundenplan (Hilfe „Stundenplan“): Anna Berger ist BER.
    await anna("PATCH", "/preferences", json={"webuntis_kuerzel": "BER"})
    await _nutzungsvereinbarung(sitzungen["admin.foto"])
    assistent_bild = await _bild_assistent(sitzungen["admin.foto"])
    await _fachbegriffe(anna)
    cid, kapitel = await _curriculum(anna)
    weitere = await _weitere_curricula(sitzungen["admin.foto"]) | {"assistent_bild": assistent_bild}
    gid, ablauf = await _termine_8b(anna, kapitel)
    kennungen = {"curriculum": cid, "gruppe_8b": gid,
                 "fach_chemie": (await _eine("SELECT id FROM subjects WHERE slug = 'chemie'"))[0],
                 "fach_biologie": (await _eine("SELECT id FROM subjects WHERE slug = 'biologie'"))[0],
                 "gruppe_6a": (await _eine("SELECT id FROM groups WHERE slug = '6a-mathematik'"))[0],
                 "verlaufsplan": await _verlaufsplan(anna, ablauf), **weitere}
    await _einheiten(anna, gid, ablauf)
    kennungen["gruppe_8c"] = await _termine_8c(anna)
    await _ueberhang_8c(anna, kennungen["gruppe_8c"], kapitel)
    await _termine_6a(anna)
    kennungen["curriculum_entwurf"] = await _entwurf(anna, cid)

    redox = next(k for k in kapitel if k["title"].startswith("Redox"))
    termine = [t for art, k, ts in ablauf if art == "kapitel" and k is redox for t in ts]
    heute = _heute_aus(termine[HEUTE_TERMIN].date)
    HEUTE_DATEI.write_text(heute.isoformat())
    print(f"Heute der Fotos: {heute:%a %d.%m.%Y %H:%M} (Einheit {redox['title']}, Termin {HEUTE_TERMIN + 1})")
    # Was ein Datum trägt (Nachbereitung, Bewertungswochen), entsteht schon in der Zeit der Fotos.
    with uhr(heute):
        await anna.anmelden()     # die Sitzung von eben ist in der Zeit der Fotos abgelaufen
        kennungen |= await _stunden(anna, gid, redox, termine[:HEUTE_TERMIN], termine[HEUTE_TERMIN:])
        kennungen["arbeitsblatt"] = await _werkstatt(anna)
        await _bausteine(anna, kennungen["fach_chemie"])
        kennungen["assistent_redox"] = await _eigener_assistent(anna)
        kennungen["oauth_client"] = await _ki_programm(anna)
        # In der Zeit der Fotos: Der Code gilt drei Tage ab „heute“, nicht ab dem Tag des Aufbaus.
        await jonas.anmelden()
        kennungen["gruppe_ag"] = await _chemie_ag(anna, jonas)
        # Der übernächste Termin der Einheit (der nächste ist die Klassenarbeit am 08.06.).
        await _ausfall(anna, gid, termine[HEUTE_TERMIN + 1])
    kennungen["kapitel_redox"] = str(redox["id"])
    KENNUNGEN_DATEI.write_text(json.dumps(kennungen, indent=2), encoding="utf-8")
    print(f"Kennungen für die Szenen: {KENNUNGEN_DATEI.name} ({', '.join(kennungen)})")
    print("Gefüllt.")


#: Tabellen, die `zeitstempel` nicht anfasst: Das Audit-Log ist nur anhängbar (Trigger), mit Absicht.
ZEITSTEMPEL_AUSGENOMMEN = frozenset({"audit_log", "alembic_version"})


async def zeitstempel() -> None:
    """Was die Datenbank selbst gestempelt hat (`now()` als Vorgabe), in die Zeit der Fotos rücken.

    Die Uhr von `time-machine` reicht nur in den Python-Prozess. Zeilen, deren Zeitpunkt der
    PostgreSQL-Server setzt — Chats und Nachrichten der Aufnahme, Bausteine, Gruppen … —, tragen
    das echte Datum; auf den Fotos stünde dann „09.12.2026“ neben dem „heute“ im Juni. Verschoben
    werden alle Zeitpunkte (keine Kalenderdaten wie der Tag einer Stunde), die auf den echten heutigen
    Tag fallen, um den Abstand bis „heute“ der Fotos. Nach der Aufnahme und vor dem Fotografieren.
    """
    url = _pruefe_umgebung(passwort=False)
    ziel = gemerktes_heute()
    if ziel is None:
        sys.exit("Kein „heute“ bekannt — erst umgebung.sh fuellen.")
    engine = create_async_engine(url)
    gesamt = 0
    async with engine.begin() as c:
        spalten = (await c.execute(sa.text(
            "SELECT table_name, column_name FROM information_schema.columns WHERE table_schema = 'public' "
            "AND data_type IN ('timestamp with time zone', 'timestamp without time zone') ORDER BY 1, 2"))).all()
        abstand = ziel - (await c.execute(sa.text("SELECT now()"))).scalar_one()
        for tabelle, spalte in spalten:
            if tabelle in ZEITSTEMPEL_AUSGENOMMEN:
                continue
            r = await c.execute(sa.text(
                f'UPDATE "{tabelle}" SET "{spalte}" = "{spalte}" + :d WHERE "{spalte}"::date = current_date'),
                {"d": abstand})
            gesamt += r.rowcount or 0
    await engine.dispose()
    print(f"Zeitstempel: {gesamt} Werte um {abstand.days} Tage auf „heute“ der Fotos ({ziel:%d.%m.%Y}) gerückt")


def backend() -> None:
    """Das Foto-Backend mit der Uhr auf „heute“ der Fotos (Port FOTO_PORT, Vorgabe 8100)."""
    import uvicorn

    zeitpunkt = gemerktes_heute()
    if zeitpunkt is None:
        sys.exit("Kein „heute“ bekannt — erst umgebung.sh fuellen (oder FOTO_HEUTE setzen).")
    print(f"Foto-Backend: heute = {zeitpunkt:%a %d.%m.%Y %H:%M}")
    _stundenplan_einhaengen()
    with uhr(zeitpunkt):
        uvicorn.run("app.main:app", port=int(os.environ.get("FOTO_PORT", "8100")), timeout_graceful_shutdown=3)


if __name__ == "__main__":
    was = sys.argv[1] if len(sys.argv) > 1 else ""
    if was != "aufbauen":  # aufbauen lädt nach dem Schema (siehe dort)
        laden_vor_skript()
    if was == "aufbauen":
        asyncio.run(aufbauen())
    elif was == "fuellen":
        asyncio.run(fuellen())
    elif was == "zeitstempel":
        asyncio.run(zeitstempel())
    elif was == "backend":
        _pruefe_umgebung(passwort=False)
        backend()
    else:
        sys.exit(__doc__)
