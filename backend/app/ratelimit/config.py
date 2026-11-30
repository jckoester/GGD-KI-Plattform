"""Ratelimit-Konfiguration aus `config/rate_limits.yaml` (Sicherheits-Audit #2).

Pro Bucket ein Limit (`limit` Anfragen / `window` Sekunden, je Nutzer:in), optional pro Rolle
überschrieben (höchstes Rollen-Limit gewinnt — Lehrkräfte großzügiger als Schüler:innen).
Fehlt die Datei, greifen konservative Built-in-Defaults (kein Hard-Fail). Selten geändert.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

import yaml

from app.config import settings
from app.core.paths import aufloesen

logger = logging.getLogger(__name__)

# Built-in-Defaults (limit, window_sekunden) — falls die YAML fehlt oder ein Bucket fehlt.
_DEFAULTS: dict[str, tuple[int, float]] = {
    "pii_scan": (30, 60.0),
    "upload": (20, 60.0),
    "chat": (60, 60.0),
    # Zugangstoken (`app.auth.tokens`), gezählt **je Token**. Großzügig, weil der erste
    # vollständige Spiegel eines Schuljahres einige hundert Anfragen braucht; eng genug,
    # dass eine Schleife ohne Abbruch auffällt statt durchzulaufen.
    "token": (300, 60.0),
    # MCP-Server für KI-Abos (0.54, AW F5), gezählt je Token und je Nachricht (POST). Ein
    # Auftrag im KI-Programm löst mehrere Werkzeugaufrufe aus; 60 je Minute lassen das zu und
    # bremsen eine Schleife.
    "mcp": (60, 60.0),
    "mcp_schreiben": (60, 3600.0),   # schreibende MCP-Aufrufe zur Planung, je Verbindung (0.75, BC)
    # OAuth-Endpunkte für KI-Abos (0.55, AX): `/register`, `/token`, `/revoke` je Client-IP.
    # Registrieren kann jede:r; ein Refresh je Verbindung und Stunde bleibt weit darunter, auch
    # wenn viele Lehrkräfte über dieselben Server des Anbieters kommen.
    "oauth": (30, 60.0),
    # Rückmeldungen (ADR-020): ein **Stundenfenster**, nicht wie die übrigen ein
    # Minutenfenster. Fünf Meldungen in einer Stunde deckt jeden ehrlichen Fall ab;
    # der eigentliche Riegel gegen Unsinn ist das Tageslimit aus der Datenbank.
    "feedback": (5, 3600.0),
    # Beitrittscode einlösen (AP4). Eine ganze Klasse tritt gleichzeitig bei —
    # das Limit zählt je Person, nicht je Gruppe, und muss deshalb nur ein
    # einzelnes Durchprobieren bremsen, nicht den Normalfall.
    "group_join": (10, 300.0),
    # Antwortbewertung (0.31): Daumen umschalten ist schnell gemacht; das Limit bremst nur
    # Skripte, nicht jemanden, der sich zweimal umentscheidet.
    "bewertung": (60, 60.0),
    # Fachbegriff-Import (Paket 10/AP3): Ein Lauf liest ein ganzes Bündel, schreibt
    # Knoten **und** Kanten und ist damit die teuerste Anfrage, die eine Lehrkraft
    # auslösen kann. Zwanzig in fünf Minuten decken das Arbeiten ab (jeder Import ist
    # ein Probelauf plus ein echter Lauf, und man korrigiert ein paar Mal), bremsen
    # aber eine Schleife.
    "fachbegriffe_import": (20, 300.0),
    # Curriculum aus YAML (0.56, BA): Prüfen und Anlegen sind je ein ganzer Import (das Prüfen
    # rollt nur zurück). Wie beim Fachbegriff-Import: genug zum Korrigieren, nicht für eine Schleife.
    "curriculum_import": (20, 300.0),
    # Curriculum-Vorlagen gesammelt (0.62, BH): ein Lauf sind bis zu 60 Importe, Prüfen und
    # Anlegen je ein Aufruf — zehn Aufrufe in zehn Minuten sind fünf Läufe.
    "curriculum_stapel": (10, 600.0),
}
_FALLBACK = (60, 60.0)

_cache: Optional[dict] = None


def _load() -> dict:
    global _cache
    if _cache is not None:
        return _cache
    path = aufloesen(settings.rate_limits_path)
    if path.exists():
        with open(path, "r", encoding="utf-8") as f:
            _cache = yaml.safe_load(f) or {}
        logger.info("rate_limits geladen von %s", path)
    else:
        logger.info("rate_limits.yaml nicht gefunden (%s) — Built-in-Defaults", path)
        _cache = {}
    return _cache


def invalidate_cache() -> None:
    global _cache
    _cache = None


def resolve(bucket: str, roles: list[str]) -> tuple[int, float]:
    """Gibt (limit, window_sekunden) für Bucket + Rollen zurück."""
    cfg = _load()
    roles = roles or []

    role_cfg = cfg.get("roles") or {}
    best: Optional[tuple[int, float]] = None
    for role in roles:
        entry = (role_cfg.get(role) or {}).get(bucket)
        if entry:
            cand = (int(entry["limit"]), float(entry["window"]))
            if best is None or cand[0] > best[0]:  # großzügigstes Rollen-Limit gewinnt
                best = cand
    if best is not None:
        return best

    b = (cfg.get("buckets") or {}).get(bucket)
    if b:
        return int(b["limit"]), float(b["window"])

    return _DEFAULTS.get(bucket, _FALLBACK)
