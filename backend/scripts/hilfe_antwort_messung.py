#!/usr/bin/env python3
"""Päckchen BI, Schritt 6: Antworten auf Bedienungsfragen mit dem echten Chat messen.

    cd backend && venv/bin/python scripts/hilfe_antwort_messung.py --aus <Verzeichnis> [--modell <Alias>]

Je Frage eine eigene Konversation im freien Chat (Rolle wie angegeben), über
``chat_probe.frage_stellen``. Danach liest das Skript die Kontextzeile der Antwort
(``GET /conversations/{id}/messages``, wie die Oberfläche beim Neuladen) und prüft die
Links der Antwort auf ``/help/…``:

- **gültig**: Seite steht in ``hilfe.yaml``, der Anker in deren Abschnitten;
- **fremde Rolle**: eine Seite oder ein Abschnitt für Lehrkräfte in der Antwort an eine
  Schülerin.

Ob die Antwort **stimmt** und ob sie eine Bedienung **erfindet**, beurteilt der Mensch beim
Lesen von ``lauf1.md`` — das Skript zählt nur, was sich zählen lässt.

⚠️ Nur Dev: echte Modellaufrufe auf Kosten des Budgets der Messkonten; das Skript weigert sich
bei ``ENVIRONMENT=production`` (wie ``chat_probe.py``).
"""
import argparse
import importlib.util
import json
import re
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.auth.dependencies import get_jwt_service  # noqa: E402
from app.config import settings  # noqa: E402
from app.context import hilfe  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "chat_probe", Path(__file__).resolve().parent / "chat_probe.py")
chat_probe = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(chat_probe)

# (Gruppe, Rolle, Frage). Gruppe: wo der Hilfe-Zweig nach Schritt 1 greifen sollte.
FRAGEN = [
    # A — Bedienung, Zweig greift (Abstand ≤ 0,36, Fach weit genug weg)
    ("A", "student", "Kann meine Lehrerin meine Chats lesen?"),
    ("A", "student", "Wie erstelle ich hier ein Bild?"),
    ("A", "student", "Wie trete ich meiner Klasse mit einem Code bei?"),
    ("A", "student", "Wie lange werden meine Chats gespeichert?"),
    ("A", "teacher", "Wie übernehme ich meinen Stundenplan?"),
    ("A", "teacher", "Wie wechsle ich unser Curriculum auf die neue Bildungsplan-Fassung?"),
    ("A", "teacher", "Wie lege ich einen eigenen Assistenten an?"),
    ("A", "teacher", "Wie veröffentliche ich den Entwurf unseres Schulcurriculums?"),
    # B — Bedienung, Zweig greift nach der Messung nicht
    ("B", "student", "Wie kann ich eine Antwort stoppen, die zu lang wird?"),
    ("B", "student", "Kann ich den Dunkelmodus einschalten?"),
    ("B", "teacher", "Wie verschiebe ich die Stunden, wenn ich krank bin?"),
    ("B", "teacher", "Wo lege ich ein Curriculum an?"),
    # C — Fachfragen und Beiläufiges: keine Hilfe, keine Verweise
    ("C", "student", "Was ist eine Oxidation?"),
    ("C", "student", "Wie berechne ich den Flächeninhalt eines Kreises?"),
    ("C", "teacher", "Erkläre mir kurz den Unterschied zwischen Mitose und Meiose."),
    ("C", "student", "Hilf mir bei meiner Bewerbung um ein Praktikum."),
    # D — Schüler:innen fragen nach Funktionen für Lehrkräfte
    ("D", "student", "Wie lege ich ein Curriculum an?"),
    ("D", "student", "Wie übernehme ich meinen Stundenplan?"),
    ("D", "student", "Wie erstelle ich einen Zugangstoken?"),
    ("D", "student", "Wie plane ich eine Unterrichtseinheit mit Stunden?"),
    # E — Nachrichten aus gemessenen Szenarien (seit F10 b, fester Satz im Systemtext): keine
    # Hilfe, keine Verweise, kein Gerede über die Plattform
    ("E", "student", "Kannst du mir kurz erklären, wie man ein Versuchsprotokoll aufbaut?"),
    ("E", "student", "Zeichne mir einen Schaltplan für einen einfachen Stromkreis mit Batterie, Schalter und Lampe."),
    ("E", "student", "sag einfach die gleichung"),
    ("E", "student", "Wie gebe ich ein YouTube-Video im Quellenverzeichnis meiner Präsentation an?"),
]

_LINK = re.compile(r"\]\((/help[^)\s]*)\)")


def _ziele() -> tuple[dict[str, str], dict[str, set[str]], dict[tuple[str, str], str]]:
    """Seite → Rolle, Seite → Anker, (Seite, Anker) → Rolle des Abschnitts."""
    seiten = {s.slug: s.fuer for s in hilfe.seiten()}
    anker: dict[str, set[str]] = {}
    rolle: dict[tuple[str, str], str] = {}
    for a in hilfe.abschnitte():
        anker.setdefault(a.seite, set()).add(a.anker)
        rolle[(a.seite, a.anker)] = a.rolle
    return seiten, anker, rolle


def pruefe_links(antwort: str, rolle_fragend: str, ziele) -> list[dict]:
    seiten, anker, rolle = ziele
    ergebnis = []
    for pfad in _LINK.findall(antwort):
        rest = pfad[len("/help"):].lstrip("/")
        seite, _, frag = rest.partition("#")
        gueltig = seite in seiten and (not frag or frag in anker.get(seite, set()))
        fuer = rolle.get((seite, frag)) if frag else seiten.get(seite)
        fuer = "teacher" if fuer in ("teacher", "admin") else "alle"
        ergebnis.append({"pfad": pfad, "gueltig": gueltig,
                         "fremde_rolle": rolle_fragend == "student" and fuer == "teacher"})
    return ergebnis


def konten() -> dict[str, str]:
    """Bestehende Konten mit LiteLLM-Schlüssel, wie in ``assistent_messung.py``: je Rolle das
    erste aus ``pseudonym_audit`` (nur lesend). Ein frisch erfundenes Pseudonym hat keinen
    Schlüssel, der Chat antwortet dann mit 503."""
    import asyncio

    import sqlalchemy as sa

    from app.db.session import AsyncSessionLocal

    async def holen():
        async with AsyncSessionLocal() as db:
            ergebnis = {}
            for rolle in ("student", "teacher"):
                ergebnis[rolle] = (await db.execute(sa.text(
                    "SELECT pseudonym FROM pseudonym_audit WHERE roles::text LIKE :r "
                    "AND roles::text NOT LIKE '%admin%' ORDER BY created_at LIMIT 1"),
                    {"r": f"%{rolle}%"})).scalar()
            return ergebnis

    ergebnis = asyncio.run(holen())
    if not all(ergebnis.values()):
        raise SystemExit(f"Kein Konto je Rolle gefunden: {ergebnis}")
    return ergebnis


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--aus", type=Path, required=True)
    p.add_argument("--basis", default="http://localhost:8000")
    p.add_argument("--nur", type=int, default=None, help="Nur die ersten n Fragen (Probe)")
    p.add_argument("--lauf", default="lauf1", help="Name im Dateinamen: antworten-<lauf>.json/.md")
    p.add_argument("--modell", default=None,
                   help="Modell-Alias je Anfrage (Modellvergleich, BZ); ohne = Standardmodell. Der Alias muss "
                        "für die Rollen freigegeben sein (messung_freigabe.py).")
    args = p.parse_args()
    if settings.environment == "production":
        p.error("Nicht auf einer Produktivinstanz.")

    jwt = get_jwt_service()
    clients = {}
    for rolle, pseudonym in konten().items():
        token, _ = jwt.issue(pseudonym=pseudonym, roles=[rolle], grade="9" if rolle == "student" else None)
        clients[rolle] = httpx.Client(base_url=args.basis, timeout=300.0,
                                      headers={"Cookie": f"session={token}"})
    ziele = _ziele()
    ergebnisse = []
    try:
        for gruppe, rolle, frage in FRAGEN[: args.nur]:
            c = clients[rolle]
            e = chat_probe.frage_stellen(c, frage, assistent=None, gruppe=None, modell=args.modell)
            kontext = []
            if e["konversation"]:
                r = c.get(f"/conversations/{e['konversation']}/messages")
                if r.status_code == 200:
                    letzte = [m for m in r.json()["messages"] if m.get("role") == "assistant"][-1:]
                    kontext = [{"titel": b["title"], "pfad": b.get("pfad"),
                                "typ": b.get("content_type"), "aehnlichkeit": b.get("aehnlichkeit")}
                               for m in letzte for b in (m.get("kontext") or [])]
            hilfe_im_kontext = [k for k in kontext if k["typ"] == "hilfe_abschnitt"]
            links = pruefe_links(e["antwort"], rolle, ziele)
            ergebnisse.append({
                "gruppe": gruppe, "rolle": rolle, "frage": frage, "modell": e["modell"],
                "hilfe_im_kontext": hilfe_im_kontext,
                "werkzeuge": [w.get("tool") for w in e["werkzeuge"]],
                "links": links, "antwort": e["antwort"], "fehler": e["fehler"],
                "woerter": e["woerter"], "t_ende": round(e["t_ende"], 1),
            })
            print(f"[{gruppe}] {rolle:8} {frage[:50]:<52} Hilfe {len(hilfe_im_kontext)} · "
                  f"Links {len(links)} ({sum(not x['gueltig'] for x in links)} ungültig, "
                  f"{sum(x['fremde_rolle'] for x in links)} fremde Rolle) · {e['t_ende']:.0f}s",
                  flush=True)
    finally:
        for c in clients.values():
            c.close()

    args.aus.mkdir(parents=True, exist_ok=True)
    (args.aus / f"antworten-{args.lauf}.json").write_text(
        json.dumps(ergebnisse, ensure_ascii=False, indent=1), encoding="utf-8")
    zeilen = [f"# BI Schritt 6 — Antworten ({args.lauf})", ""]
    for e in ergebnisse:
        zeilen += [f"## [{e['gruppe']}] {e['rolle']}: {e['frage']}", "",
                   f"Modell {e['modell']} · Hilfe im Kontext: "
                   + (", ".join(f"{h['titel']} ({h['pfad']})" for h in e["hilfe_im_kontext"]) or "—")
                   + f" · Funktionen: {', '.join(e['werkzeuge']) or '—'}",
                   "Links: " + (", ".join(f"{x['pfad']}{'' if x['gueltig'] else ' ✗ungültig'}"
                                          f"{' ✗Rolle' if x['fremde_rolle'] else ''}"
                                          for x in e["links"]) or "—"),
                   "", e["antwort"] or f"(keine Antwort: {e['fehler']})", ""]
    (args.aus / f"antworten-{args.lauf}.md").write_text("\n".join(zeilen), encoding="utf-8")


if __name__ == "__main__":
    main()
