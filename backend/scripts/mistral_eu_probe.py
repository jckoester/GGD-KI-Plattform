#!/usr/bin/env python3
"""Päckchen BO, Schritt 1: Mistral über den EU-Endpunkt — Probe und Wartezeit.

    cd backend && venv/bin/python scripts/mistral_eu_probe.py --aus <Verzeichnis> [--runden 10]
        [--modell mistral-5-0-flash] [--denken none|low|medium|high] [--endpunkt eu|global|beide]
    cd backend && venv/bin/python scripts/mistral_eu_probe.py --modelle-liste --aus <Verzeichnis>

Ruft Mistral **direkt** auf, ohne Proxy und ohne die Proxy-Config zu ändern. Den Schlüssel liest
es aus `MISTRAL_API_KEY` (Umgebung oder `.env` der Wurzel), ausgegeben wird er nie.

1. Probe über `https://api.eu.mistral.ai/v1`: ein Chat mit Funktionsaufruf, ein Embedding.
2. Wartezeit bis zum ersten Inhalt (Streaming), EU gegen global, abwechselnd je `--runden`.
3. `usage` der Antworten: Weist Mistral Cache- und Denk-Tokens getrennt aus?

Seit BZ (Mistral 5, Plan `Mistral-5-Messung-Plan.md`): `--modell` statt des fest eingetragenen
Small 4, `--denken` setzt `reasoning_effort` (leer = weglassen), `--endpunkt` gilt für alle drei
Proben. Ein denkendes Modell streamt `content` als Liste mit Teilen `thinking` und `text` — die
Probe misst getrennt die erste Denkausgabe (`t_denken`) und das erste sichtbare Wort (`t_erste`).
`--modelle-liste` schreibt nur, welche Modelle die Endpunkte anbieten.

⚠️ Echte Aufrufe auf Kosten des Kontos (wenige Cent). Nur Dev.
"""
import argparse
import json
import os
import statistics
import time
from pathlib import Path

import httpx

WURZEL = Path(__file__).resolve().parents[2]
EU = "https://api.eu.mistral.ai/v1"
GLOBAL = "https://api.mistral.ai/v1"
CHAT_MODELL = "mistral-small-2603"   # Vorgabe aus BO; mit --modell ersetzbar
EMBED_MODELL = "mistral-embed"

WERKZEUG = [{
    "type": "function",
    "function": {
        "name": "stundenplan_lesen",
        "description": "Liest den Stundenplan einer Klasse für einen Wochentag.",
        "parameters": {"type": "object", "properties": {
            "klasse": {"type": "string"}, "wochentag": {"type": "string"}},
            "required": ["klasse", "wochentag"]},
    },
}]
FRAGEN = [
    "Erkläre in zwei Sätzen, was eine Oxidation ist.",
    "Nenne drei Merkmale eines Gedichts der Romantik, kurz.",
    "Was ist der Satz des Pythagoras? Zwei Sätze.",
    "Wie entsteht ein Regenbogen? Kurz.",
    "Was bedeutet Photosynthese? Zwei Sätze.",
]


def _schluessel() -> str:
    wert = os.environ.get("MISTRAL_API_KEY")
    if not wert:
        for zeile in (WURZEL / ".env").read_text(encoding="utf-8").splitlines():
            if zeile.startswith("MISTRAL_API_KEY="):
                wert = zeile.split("=", 1)[1].strip().strip('"').strip("'")
    if not wert:
        raise SystemExit("MISTRAL_API_KEY fehlt")
    return wert


def teile(inhalt) -> tuple[str, str]:
    """`delta.content` → (Denktext, sichtbarer Text).

    Mistral liefert bei denkenden Modellen eine Liste: `{"type": "thinking", "thinking": [{"type":
    "text", "text": …}]}` und `{"type": "text", "text": …}`. Ohne Denken ist es ein String.
    """
    if not inhalt:
        return "", ""
    if isinstance(inhalt, str):
        return "", inhalt
    denken, text = [], []
    for teil in inhalt:
        if not isinstance(teil, dict):
            continue
        if teil.get("type") == "thinking":
            for innen in teil.get("thinking") or []:
                if isinstance(innen, dict):
                    denken.append(innen.get("text") or "")
                elif isinstance(innen, str):
                    denken.append(innen)
        elif teil.get("type") == "text":
            text.append(teil.get("text") or "")
    return "".join(denken), "".join(text)


def anfrage(modell: str, denken: str | None, **felder) -> dict:
    """Rumpf einer Chat-Anfrage; `reasoning_effort` nur, wenn `--denken` gesetzt ist."""
    rumpf = {"model": modell, **felder}
    if denken:
        rumpf["reasoning_effort"] = denken
    return rumpf


def probe_chat(c: httpx.Client, basis: str, modell: str, denken: str | None) -> dict:
    t0 = time.monotonic()
    r = c.post(f"{basis}/chat/completions", json=anfrage(
        modell, denken, tools=WERKZEUG, tool_choice="auto",
        messages=[{"role": "user", "content": "Was hat die 9c am Dienstag? Schau im Stundenplan nach."}]))
    d = r.json()
    aufrufe = ((d.get("choices") or [{}])[0].get("message") or {}).get("tool_calls") or []
    return {"status": r.status_code, "funktionsaufruf": [a["function"]["name"] for a in aufrufe],
            "argumente": [a["function"]["arguments"] for a in aufrufe], "usage": d.get("usage"),
            "modell": d.get("model"), "dauer": round(time.monotonic() - t0, 3),
            "fehler": None if r.status_code == 200 else r.text[:300]}


def probe_embedding(c: httpx.Client, basis: str) -> dict:
    r = c.post(f"{basis}/embeddings", json={"model": EMBED_MODELL, "input": ["Oxidation und Reduktion"]})
    d = r.json()
    vektor = ((d.get("data") or [{}])[0]).get("embedding") or []
    return {"status": r.status_code, "dimensionen": len(vektor), "usage": d.get("usage"),
            "fehler": None if r.status_code == 200 else r.text[:300]}


def modelle(c: httpx.Client, basis: str) -> dict:
    """`GET /models`: nur Kennungen, Aliase und Fähigkeiten — nichts vom Schlüssel."""
    r = c.get(f"{basis}/models")
    if r.status_code != 200:
        return {"status": r.status_code, "fehler": r.text[:300]}
    eintraege = []
    for m in r.json().get("data") or []:
        eintraege.append({"id": m.get("id"), "aliases": m.get("aliases"),
                          "deprecation": m.get("deprecation"),
                          "capabilities": m.get("capabilities")})
    return {"status": 200, "modelle": sorted(eintraege, key=lambda e: e["id"] or "")}


def erstes_wort(c: httpx.Client, basis: str, frage: str, modell: str, denken: str | None) -> dict:
    t0 = time.monotonic()
    t_kopf = t_erste = t_denken = None
    usage = modell_antwort = None
    zeichen_denken = zeichen_text = 0
    with c.stream("POST", f"{basis}/chat/completions", json=anfrage(
            modell, denken, stream=True, messages=[{"role": "user", "content": frage}])) as r:
        t_kopf = time.monotonic() - t0
        if r.status_code != 200:
            r.read()
            return {"status": r.status_code, "fehler": r.text[:200]}
        for zeile in r.iter_lines():
            if not zeile.startswith("data: ") or zeile == "data: [DONE]":
                continue
            d = json.loads(zeile[6:])
            usage = d.get("usage") or usage
            modell_antwort = d.get("model") or modell_antwort
            denktext, text = teile(((d.get("choices") or [{}])[0].get("delta") or {}).get("content"))
            jetzt = time.monotonic() - t0
            if denktext:
                zeichen_denken += len(denktext)
                t_denken = t_denken if t_denken is not None else jetzt
            if text:
                zeichen_text += len(text)
                t_erste = t_erste if t_erste is not None else jetzt
    return {"status": 200, "t_kopf": round(t_kopf, 3), "t_denken": t_denken and round(t_denken, 3),
            "t_erste": t_erste and round(t_erste, 3), "t_ende": round(time.monotonic() - t0, 3),
            "zeichen_denken": zeichen_denken, "zeichen_text": zeichen_text,
            "modell": modell_antwort, "usage": usage}


def endpunkte(wahl: str) -> list[tuple[str, str]]:
    return {"eu": [("eu", EU)], "global": [("global", GLOBAL)],
            "beide": [("eu", EU), ("global", GLOBAL)]}[wahl]


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--aus", type=Path, required=True)
    p.add_argument("--runden", type=int, default=10)
    p.add_argument("--modell", default=CHAT_MODELL, help=f"Chat-Modell (Vorgabe {CHAT_MODELL})")
    p.add_argument("--denken", default=None, help="Wert für reasoning_effort; weglassen = nicht senden")
    p.add_argument("--endpunkt", choices=("eu", "global", "beide"), default="beide")
    p.add_argument("--modelle-liste", action="store_true", help="nur GET /models an den Endpunkten")
    a = p.parse_args()

    kopf = {"Authorization": f"Bearer {_schluessel()}", "Content-Type": "application/json"}
    wahl = endpunkte(a.endpunkt)
    a.aus.mkdir(parents=True, exist_ok=True)
    stempel = time.strftime("%Y-%m-%d %H:%M")
    with httpx.Client(headers=kopf, timeout=180) as c:
        if a.modelle_liste:
            liste = {"abgerufen": stempel, **{name: modelle(c, basis) for name, basis in wahl}}
            for name, _ in wahl:
                ids = [m["id"] for m in liste[name].get("modelle", [])]
                print(f"{name}: {len(ids)} Modelle;", ", ".join(i for i in ids if "mistral-5" in (i or "")) or "kein mistral-5")
            (a.aus / "modelle.json").write_text(json.dumps(liste, ensure_ascii=False, indent=1), encoding="utf-8")
            return

        ergebnis = {"abgerufen": stempel, "modell": a.modell, "denken": a.denken,
                    "chat": {name: probe_chat(c, basis, a.modell, a.denken) for name, basis in wahl},
                    "embedding": {name: probe_embedding(c, basis) for name, basis in wahl}, "laeufe": []}
        for name, _ in wahl:
            print(f"Chat {name}:", {k: v for k, v in ergebnis["chat"][name].items() if k != "usage"})
            print(f"Embedding {name}:", {k: v for k, v in ergebnis["embedding"][name].items() if k != "usage"})
        for i in range(a.runden):
            frage = FRAGEN[i % len(FRAGEN)]
            # abwechselnd, Reihenfolge je Runde getauscht, damit keine Seite den warmen Platz hat
            reihe = wahl if i % 2 == 0 else list(reversed(wahl))
            for name, basis in reihe:
                m = erstes_wort(c, basis, frage, a.modell, a.denken)
                m.update(endpunkt=name, runde=i)
                ergebnis["laeufe"].append(m)
                print(f"  {i:>2} {name:<6} kopf {m.get('t_kopf')} denken {m.get('t_denken')} "
                      f"erste {m.get('t_erste')} ende {m.get('t_ende')}", flush=True)

    def kennzahl(name, feld):
        werte = [m[feld] for m in ergebnis["laeufe"] if m.get("endpunkt") == name and m.get(feld)]
        return {"median": round(statistics.median(werte), 3), "max": round(max(werte), 3), "n": len(werte)} if werte else None

    ergebnis["zusammenfassung"] = {n: {f: kennzahl(n, f) for f in ("t_kopf", "t_denken", "t_erste", "t_ende")}
                                   for n, _ in wahl}
    print(json.dumps(ergebnis["zusammenfassung"], indent=1))
    name = f"{a.modell}{'-' + a.denken if a.denken else ''}.json"
    (a.aus / name).write_text(json.dumps(ergebnis, ensure_ascii=False, indent=1), encoding="utf-8")

if __name__ == "__main__":
    main()
