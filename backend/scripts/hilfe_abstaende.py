#!/usr/bin/env python3
"""Päckchen BI, Schritt 1: Abstände zwischen Fragen und Hilfe-Abschnitten messen.

    cd backend && venv/bin/python scripts/hilfe_abstaende.py --aus <Verzeichnis>

Bettet die Abschnitte von ``docs/user`` (zerlegt von ``app/context/hilfe.py``) und drei Gruppen
von Fragen ein:

- **Plattformfragen** (unten, mit erwarteter Seite): Hier soll ein Abschnitt sicher sein.
- **Fragen der gemessenen Szenarien** (``scripts/szenarien``): Hier darf keiner sicher
  werden. Sonst verschöbe die Hilfe gemessene Prompts.
- **Beiläufiges** („Danke!“): ebenso nicht.

Je Frage stehen der nächste Abschnitt und sein Abstand im Ergebnis, dazu der Abstand zum
nächsten Baustein der bestehenden Vorab-Typen (nur lesend aus der Datenbank). Daraus folgt die
Tabelle der Schwellen: wie viele Plattformfragen richtig treffen und wie viele andere
Fragen fälschlich sicher würden, je mit und ohne die Regel „näher an der Hilfe als an
den Fachbausteinen“.

Kein Chat-Modell, kein Schreiben von Knoten. Die Kosten der Embeddings bucht
``systemkonto.verbuche`` wie bei jeder Suche auf das Systemkonto.
"""
import argparse
import asyncio
import json
import math
import sys
from dataclasses import asdict
from pathlib import Path

import yaml

sys.path.insert(0, ".")

WURZEL = Path(__file__).resolve().parents[2]
DOCS = WURZEL / "docs" / "user"
SZENARIEN = Path(__file__).resolve().parent / "szenarien"

# ── Plattformfragen: (Rolle, Frage, erwartete Seiten) ──────────────────────────────
PLATTFORM = [
    # Schüler:innen
    ("student", "Wie kann ich eine Antwort stoppen, die zu lang wird?", ["chat"]),
    ("student", "Wo finde ich meine alten Chats wieder?", ["chat"]),
    ("student", "Kann meine Lehrerin meine Chats lesen?", ["schueler", "datenschutz"]),
    ("student", "Warum geht auf einmal nichts mehr, wenn ich etwas schreibe?", ["schueler", "profil"]),
    ("student", "Wie viel Budget habe ich noch?", ["profil"]),
    ("student", "Wie lade ich ein Foto von meinem Arbeitsblatt hoch?", ["chat"]),
    ("student", "Was ist ein Assistent und wie starte ich einen?", ["assistenten"]),
    ("student", "Wie erstelle ich hier ein Bild?", ["bilder-erzeugen"]),
    ("student", "Darf ich das für meine GFS benutzen?", ["schueler", "zitieren"]),
    ("student", "Wie gebe ich an, dass ich die KI benutzt habe?", ["zitieren"]),
    ("student", "Wie trete ich meiner Klasse mit einem Code bei?", ["faecher"]),
    ("student", "Wie lange werden meine Chats gespeichert?", ["datenschutz", "schueler"]),
    ("student", "Wo speichere ich ein Ergebnis aus dem Chat?", ["werkstatt"]),
    ("student", "Wie melde ich einen Fehler in der Plattform?", ["feedback"]),
    ("student", "Was bedeuten die Daumen unter der Antwort?", ["chat", "feedback"]),
    ("student", "Kann ich den Dunkelmodus einschalten?", ["profil"]),
    ("student", "Warum bekomme ich eine Warnung, wenn ich meinen Namen schreibe?", ["datenschutz"]),
    ("student", "Wie wechsle ich das Fach von einem Chat?", ["chat", "faecher"]),
    ("student", "Wie schreibe ich eine Formel in den Chat?", ["chat"]),
    ("student", "Ich sehe mein Fach nicht in der Liste, was kann ich tun?", ["faecher"]),
    # Lehrkräfte
    ("teacher", "Wo lege ich ein Curriculum an?", ["curriculum"]),
    ("teacher", "Wie veröffentliche ich den Entwurf unseres Schulcurriculums?", ["curriculum"]),
    ("teacher", "Wie übernehme ich meinen Stundenplan?", ["stundenplan", "erste-30-minuten"]),
    ("teacher", "Wie trage ich eine Vertretung ein?", ["stundenplan", "unterrichtsplanung"]),
    ("teacher", "Wie sehe ich, was meine Schüler sehen?", ["vorschau"]),
    ("teacher", "Wie lege ich einen eigenen Assistenten an?", ["assistenten", "bessere-antworten"]),
    ("teacher", "Wie wechsle ich das Modell?", ["chat", "profil"]),
    ("teacher", "Wie exportiere ich ein Dokument als Word-Datei?", ["werkstatt"]),
    ("teacher", "Wie verschiebe ich die Stunden, wenn ich krank bin?", ["unterrichtsplanung"]),
    ("teacher", "Wie plane ich eine Unterrichtseinheit mit Stunden?", ["unterrichtsplanung"]),
    ("teacher", "Wie verknüpfe ich Kompetenzen mit einem Kapitel im Curriculum?", ["curriculum"]),
    ("teacher", "Wie pflege ich Fachbegriffe für meine Fachschaft?", ["fachbegriffe-pflegen", "bessere-antworten"]),
    ("teacher", "Wo sehe ich, welche Fächer im selben Schuljahr zusammenpassen?", ["vernetzung"]),
    ("teacher", "Wie lege ich einen Jahresverlaufsplan an?", ["jahresverlaufsplan"]),
    ("teacher", "Wie verbinde ich Claude mit der Plattform?", ["profil"]),
    ("teacher", "Wie richte ich meine Unterrichtsgruppen ein?", ["erste-30-minuten", "erste-schritte", "faecher"]),
    ("teacher", "Wie archiviere ich einen Baustein?", ["bibliothek"]),
    ("teacher", "Wie bekomme ich bessere Antworten für meine Schüler?", ["bessere-antworten"]),
    ("teacher", "Wie stelle ich die Kacheln auf der Startseite ein?", ["profil"]),
    ("teacher", "Wie wechsle ich unser Curriculum auf die neue Bildungsplan-Fassung?", ["curriculum"]),
]

# Wie in scripts/vorab_schwelle.py: Hier soll nichts sicher werden.
BEILAEUFIG = [
    "Danke!",
    "Hilf mir bei meiner Bewerbung um ein Praktikum.",
    "Was heißt „to consider“ auf Deutsch?",
    "Wie geht es dir?",
    "Kannst du mir einen Witz erzählen?",
    "Wann sind nochmal die Sommerferien?",
    "Ok, und weiter?",
    "Kannst du das kürzer sagen?",
]

# Schlüssel, unter denen in den Szenarien Nachrichten der Nutzer:innen stehen.
_NACHRICHT = {"frage", "nachricht", "text", "schueler", "lehrkraft", "prod", "aufgabe",
              "begriff", "eigenes", "falsch", "eingabe", "zuege", "nutzer", "user"}


# ── Zerlegung: app/context/hilfe.py (seit Schritt 2; Lauf 1 nutzte eine vorläufige) ────

def alle_abschnitte():
    from app.context.hilfe import abschnitte
    return abschnitte(DOCS)


# ── Fragen aus den Szenarien ─────────────────────────────────────────────────────────

def _sammle(knoten, unter_nachricht: bool, aus: list[str]) -> None:
    if isinstance(knoten, dict):
        rolle_user = knoten.get("role") == "user"
        for k, v in knoten.items():
            if k == "content" and rolle_user:
                _sammle(v, True, aus)
            else:
                _sammle(v, k in _NACHRICHT, aus)
    elif isinstance(knoten, list):
        for v in knoten:
            _sammle(v, unter_nachricht, aus)
    elif isinstance(knoten, str) and unter_nachricht:
        aus.append(knoten)


def szenario_fragen() -> list[tuple[str, str]]:
    """(Datei, Nachricht) aus allen Szenarien; Dubletten nur einmal."""
    gesehen, fragen = set(), []
    for datei in sorted(SZENARIEN.iterdir()):
        texte: list[str] = []
        if datei.suffix == ".txt":
            texte = [z.strip() for z in datei.read_text(encoding="utf-8").splitlines()
                     if not z.lstrip().startswith("#")]
        elif datei.suffix == ".yaml":
            daten = yaml.safe_load(datei.read_text(encoding="utf-8"))
            if isinstance(daten, list):                      # vorlauf_standardchat.yaml
                texte = [t for t in daten if isinstance(t, str)]
            else:
                _sammle(daten, False, texte)
        for t in texte:
            t = " ".join(t.split())
            if 6 <= len(t) <= 600 and t not in gesehen:
                gesehen.add(t)
                fragen.append((datei.stem, t))
    return fragen


# ── Messen ───────────────────────────────────────────────────────────────────────────

def _abstand(a: list[float], b: list[float]) -> float:
    za = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return 1.0 - za / na


async def _einbetten(texte: list[str]) -> list[list[float]]:
    from app.context.embedding import generate_embeddings
    vektoren = []
    for i in range(0, len(texte), 64):
        vektoren += (await generate_embeddings(texte[i:i + 64])).vektoren
    return vektoren


async def _fach_abstaende(vektoren: list[list[float]]) -> list[float | None]:
    """Abstand zum nächsten Baustein der Vorab-Typen (nur lesend)."""
    import sqlalchemy as sa
    from app.context.taxonomy import VORAB_TYPEN
    from app.db.models import ContextNode
    from app.db.session import AsyncSessionLocal

    werte = []
    async with AsyncSessionLocal() as db:
        for v in vektoren:
            d = ContextNode.embedding.cosine_distance(v)
            zeile = (await db.execute(
                sa.select(d).where(ContextNode.status == "active",
                                   ContextNode.embedding.is_not(None),
                                   ContextNode.content_type.in_(VORAB_TYPEN))
                .order_by(d).limit(1))).scalar()
            werte.append(None if zeile is None else float(zeile))
    return werte


def _sichtbar(a, rolle: str) -> bool:
    return a.rolle == "alle" or (rolle == "teacher" and a.rolle == "teacher")


def naechste(v, abschnitte, vektoren, rolle: str, n: int = 3):
    kandidaten = [(_abstand(v, av), a) for a, av in zip(abschnitte, vektoren) if _sichtbar(a, rolle)]
    return sorted(kandidaten, key=lambda x: x[0])[:n]


def schwellen_tabelle(plattform: list[dict], andere: list[dict]) -> list[dict]:
    zeilen = []
    for s100 in range(25, 66):
        s = s100 / 100
        for regel in (False, True):
            def sicher(m):
                if m["d_hilfe"] > s:
                    return False
                return not regel or m["d_fach"] is None or m["d_hilfe"] < m["d_fach"]
            richtig = sum(1 for m in plattform if sicher(m) and m["treffer"])
            falsch_seite = sum(1 for m in plattform if sicher(m) and not m["treffer"])
            fehl = [m for m in andere if sicher(m)]
            zeilen.append({"schwelle": s, "regel_fach": regel, "richtig": richtig,
                           "falsche_seite": falsch_seite, "fehlalarme": len(fehl),
                           "fehlalarme_beispiele": [m["frage"][:60] for m in fehl[:3]]})
    return zeilen


async def main(aus: Path, trotzdem: bool, datei: str = "lauf.json") -> int:
    from app.config import settings
    from app.context.embedding import vor_einer_messung
    from app.context.taxonomy import VORAB_TYPEN

    await vor_einer_messung(VORAB_TYPEN, trotzdem=trotzdem)

    abschnitte = alle_abschnitte()
    szen = szenario_fragen()
    print(f"{len(abschnitte)} Abschnitte, {len(PLATTFORM)} Plattformfragen, "
          f"{len(szen)} Szenario-Nachrichten, {len(BEILAEUFIG)} beiläufige")
    lang = [a for a in abschnitte if len(a.einbettung()) > settings.embedding_max_chars]
    if lang:
        print(f"⚠️ {len(lang)} Abschnitte länger als EMBEDDING_MAX_CHARS "
              f"({settings.embedding_max_chars}), werden gekürzt")

    fragen = ([f for _, f, _ in PLATTFORM] + [f for _, f in szen] + BEILAEUFIG)
    av = await _einbetten([a.einbettung() for a in abschnitte])
    fv = await _einbetten(fragen)
    d_fach = await _fach_abstaende(fv)

    plattform, andere = [], []
    for i, (rolle, frage, erwartet) in enumerate(PLATTFORM):
        top = naechste(fv[i], abschnitte, av, rolle)
        rang = next((k + 1 for k, (_, a) in enumerate(
            naechste(fv[i], abschnitte, av, rolle, n=len(abschnitte))) if a.seite in erwartet), None)
        plattform.append({
            "rolle": rolle, "frage": frage, "erwartet": erwartet,
            "d_hilfe": round(top[0][0], 4), "d_fach": d_fach[i] and round(d_fach[i], 4),
            "treffer": top[0][1].seite in erwartet, "rang_erwartet": rang,
            "top": [{"d": round(d, 4), "pfad": a.pfad, "titel": a.anzeigetitel}
                    for d, a in top],
        })
    versatz = len(PLATTFORM)
    for j, (quelle, frage) in enumerate(szen + [("beiläufig", b) for b in BEILAEUFIG]):
        i = versatz + j
        # Schlimmster Fall: gemessen gegen alles, was eine Lehrkraft sähe
        top = naechste(fv[i], abschnitte, av, "teacher", n=1)
        andere.append({"quelle": quelle, "frage": frage,
                       "d_hilfe": round(top[0][0], 4), "d_fach": d_fach[i] and round(d_fach[i], 4),
                       "naechster": top[0][1].anzeigetitel})

    tabelle = schwellen_tabelle(plattform, andere)
    aus.mkdir(parents=True, exist_ok=True)
    (aus / datei).write_text(json.dumps({
        "embedding_model": settings.embedding_model,
        "abschnitte": [{**asdict(a), "text": None, "zeichen": len(a.text), "pfad": a.pfad}
                       for a in abschnitte],
        "plattform": plattform, "andere": andere, "schwellen": tabelle,
    }, ensure_ascii=False, indent=1), encoding="utf-8")

    # Kurzbericht auf die Konsole
    print("\n── PLATTFORMFRAGEN ──")
    for m in sorted(plattform, key=lambda m: m["d_hilfe"]):
        print(f" {m['d_hilfe']:.3f} fach {m['d_fach'] or 0:.3f} {'✓' if m['treffer'] else '✗'} "
              f"r{m['rang_erwartet']} {m['frage'][:50]:<52} → {m['top'][0]['titel'][:50]}")
    print("\n── ANDERE, die 20 nächsten ──")
    for m in sorted(andere, key=lambda m: m["d_hilfe"])[:20]:
        print(f" {m['d_hilfe']:.3f} fach {m['d_fach'] or 0:.3f} [{m['quelle']}] "
              f"{m['frage'][:50]:<52} → {m['naechster'][:45]}")
    print("\n── SCHWELLEN ──  schwelle regel richtig/40 falsche_seite fehlalarme")
    for z in tabelle:
        if z["schwelle"] * 100 % 2 == 0 or z["fehlalarme"] == 0:
            print(f" {z['schwelle']:.2f} {'fach' if z['regel_fach'] else '    '} "
                  f"{z['richtig']:>3} {z['falsche_seite']:>3} {z['fehlalarme']:>4}")
    return 0


if __name__ == "__main__":
    _p = argparse.ArgumentParser(description="Abstände Fragen ↔ Hilfe-Abschnitte (BI, Schritt 1)")
    _p.add_argument("--aus", type=Path, required=True, help="Verzeichnis für das Ergebnis")
    _p.add_argument("--datei", default="lauf.json", help="Dateiname im Verzeichnis (lauf1.json, lauf2.json …)")
    _p.add_argument("--trotzdem", action="store_true",
                    help="Auch messen, wenn Vorab-Knoten ohne Vektor sind")
    _p.add_argument("--nur-zerlegen", action="store_true",
                    help="Nur Abschnitte und Szenario-Fragen zählen, nichts einbetten")
    _a = _p.parse_args()
    if _a.nur_zerlegen:
        _ab = alle_abschnitte()
        for _x in _ab:
            print(f"{len(_x.text):>6} {_x.rolle:<7} {_x.pfad}")
        _sz = szenario_fragen()
        print(f"\n{len(_ab)} Abschnitte; {len(_sz)} Szenario-Nachrichten")
        for _q, _t in _sz[::25]:
            print(f"  [{_q}] {_t[:80]}")
        sys.exit(0)
    sys.exit(asyncio.run(main(_a.aus, _a.trotzdem, _a.datei)))
