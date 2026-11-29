#!/usr/bin/env python3
"""Päckchen BO, Schritt 1: Mistral über den EU-Endpunkt — Probe und Wartezeit.

    cd backend && venv/bin/python scripts/mistral_eu_probe.py --aus <Verzeichnis> [--runden 10]

Ruft Mistral **direkt** auf, ohne Proxy und ohne die Proxy-Config zu ändern. Den Schlüssel liest
es aus `MISTRAL_API_KEY` (Umgebung oder `.env` der Wurzel), ausgegeben wird er nie.

1. Probe über `https://api.eu.mistral.ai/v1`: ein Chat mit Funktionsaufruf, ein Embedding.
2. Wartezeit bis zum ersten Inhalt (Streaming), EU gegen global, abwechselnd je `--runden`.
3. `usage` der Antworten: Weist Mistral Cache-Tokens getrennt aus?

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
CHAT_MODELL = "mistral-small-2603"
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


def probe_chat(c: httpx.Client) -> dict:
    r = c.post(f"{EU}/chat/completions", json={
        "model": CHAT_MODELL, "tools": WERKZEUG, "tool_choice": "auto",
        "messages": [{"role": "user", "content": "Was hat die 9c am Dienstag? Schau im Stundenplan nach."}],
    })
    d = r.json()
    aufrufe = ((d.get("choices") or [{}])[0].get("message") or {}).get("tool_calls") or []
    return {"status": r.status_code, "funktionsaufruf": [a["function"]["name"] for a in aufrufe],
            "argumente": [a["function"]["arguments"] for a in aufrufe], "usage": d.get("usage"),
            "modell": d.get("model"), "fehler": None if r.status_code == 200 else r.text[:300]}


def probe_embedding(c: httpx.Client) -> dict:
    r = c.post(f"{EU}/embeddings", json={"model": EMBED_MODELL, "input": ["Oxidation und Reduktion"]})
    d = r.json()
    vektor = ((d.get("data") or [{}])[0]).get("embedding") or []
    return {"status": r.status_code, "dimensionen": len(vektor), "usage": d.get("usage"),
            "fehler": None if r.status_code == 200 else r.text[:300]}


def erstes_wort(c: httpx.Client, basis: str, frage: str) -> dict:
    t0 = time.monotonic()
    t_kopf = t_erste = None
    usage = None
    with c.stream("POST", f"{basis}/chat/completions", json={
        "model": CHAT_MODELL, "stream": True, "messages": [{"role": "user", "content": frage}],
    }) as r:
        t_kopf = time.monotonic() - t0
        if r.status_code != 200:
            r.read()
            return {"status": r.status_code, "fehler": r.text[:200]}
        for zeile in r.iter_lines():
            if not zeile.startswith("data: ") or zeile == "data: [DONE]":
                continue
            d = json.loads(zeile[6:])
            usage = d.get("usage") or usage
            inhalt = ((d.get("choices") or [{}])[0].get("delta") or {}).get("content")
            if inhalt and t_erste is None:
                t_erste = time.monotonic() - t0
    return {"status": 200, "t_kopf": round(t_kopf, 3), "t_erste": t_erste and round(t_erste, 3),
            "t_ende": round(time.monotonic() - t0, 3), "usage": usage}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--aus", type=Path, required=True)
    p.add_argument("--runden", type=int, default=10)
    a = p.parse_args()

    kopf = {"Authorization": f"Bearer {_schluessel()}", "Content-Type": "application/json"}
    with httpx.Client(headers=kopf, timeout=60) as c:
        ergebnis = {"chat": probe_chat(c), "embedding": probe_embedding(c), "laeufe": []}
        print("Chat:", {k: v for k, v in ergebnis["chat"].items() if k != "usage"})
        print("Embedding:", {k: v for k, v in ergebnis["embedding"].items() if k != "usage"})
        for i in range(a.runden):
            frage = FRAGEN[i % len(FRAGEN)]
            # abwechselnd, Reihenfolge je Runde getauscht, damit keine Seite den warmen Platz hat
            reihe = [("eu", EU), ("global", GLOBAL)] if i % 2 == 0 else [("global", GLOBAL), ("eu", EU)]
            for name, basis in reihe:
                m = erstes_wort(c, basis, frage)
                m.update(endpunkt=name, runde=i)
                ergebnis["laeufe"].append(m)
                print(f"  {i:>2} {name:<6} kopf {m.get('t_kopf')} erste {m.get('t_erste')} ende {m.get('t_ende')}",
                      flush=True)

    def kennzahl(name, feld):
        werte = [m[feld] for m in ergebnis["laeufe"] if m.get("endpunkt") == name and m.get(feld)]
        return {"median": round(statistics.median(werte), 3), "max": round(max(werte), 3), "n": len(werte)} if werte else None

    ergebnis["zusammenfassung"] = {n: {f: kennzahl(n, f) for f in ("t_kopf", "t_erste", "t_ende")}
                                   for n in ("eu", "global")}
    print(json.dumps(ergebnis["zusammenfassung"], indent=1))
    a.aus.mkdir(parents=True, exist_ok=True)
    (a.aus / "lauf1.json").write_text(json.dumps(ergebnis, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
