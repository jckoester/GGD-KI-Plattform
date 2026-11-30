"""Zustand des Jugendschutz-Filters (Guardrail) — eine Regel für Endpunkt, Betrieb und Prüfung.

Der Filter läuft im LiteLLM-Proxy, nicht hier. Er legt seinen Zählerstand als JSON ab
(`health_file` in der LiteLLM-Config, `GUARDRAIL_HEALTH_FILE`); diese Funktion bewertet die
Datei. Bis 0.75 stand die Regel in `app/api/admin/guardrail.py`; seit 0.76 nutzen sie auch
der System-Status, die tägliche Mail und `check_production.py`.

Zustände:
- `ok` — Bericht frisch, `healthy: true`;
- `gestoert` — Bericht frisch, aber `healthy: false` (der Klassifikator war zu oft ohne Urteil);
- `veraltet` — Bericht älter als `max_alter_h` oder ohne verwertbaren Zeitstempel. Der
  gefährlichste Fall: Ein gestoppter Proxy hinterlässt eine Datei mit `healthy: true`;
- `kein_bericht` — keine oder unlesbare Datei. Auf Dev und ohne `health_file` der Normalfall,
  deshalb **kein** Problem im Betrieb — aber auch nicht „gesund“.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

logger = logging.getLogger(__name__)

GuardrailStand = Literal["ok", "gestoert", "veraltet", "kein_bericht"]


@dataclass(frozen=True)
class GuardrailZustand:
    zustand: GuardrailStand
    hinweis: str | None = None
    classifier_model: str | None = None
    fallback_model: str | None = None
    checked_at: str | None = None
    total: int = 0
    failure_rate: float = 0.0
    counters: dict[str, int] = field(default_factory=dict)

    @property
    def problem(self) -> bool:
        return self.zustand in ("gestoert", "veraltet")


def alter_in_stunden(zeitstempel: str | None, jetzt: datetime) -> float | None:
    """Alter des Berichts in Stunden. None, wenn der Zeitstempel unbrauchbar ist."""
    if not zeitstempel:
        return None
    try:
        gesetzt = datetime.fromisoformat(zeitstempel)
    except (TypeError, ValueError):
        return None
    if gesetzt.tzinfo is None:
        gesetzt = gesetzt.replace(tzinfo=timezone.utc)
    return (jetzt - gesetzt).total_seconds() / 3600


def bewerte(pfad: Path, jetzt: datetime, max_alter_h: float) -> GuardrailZustand:
    if not pfad.is_file():
        return GuardrailZustand(
            "kein_bericht",
            hinweis=(f"Kein Zustandsbericht unter '{pfad}'. Entweder ist `health_file` in der "
                     "LiteLLM-Config nicht gesetzt, oder der Proxy hat seit dem Start noch "
                     "keine Antwort geprüft."),
        )
    try:
        daten = json.loads(pfad.read_text(encoding="utf-8"))
        if not isinstance(daten, dict):
            raise ValueError("kein Objekt")
    except (OSError, ValueError) as exc:
        logger.warning("Guardrail-Zustandsbericht unlesbar (%s): %s", pfad, exc)
        return GuardrailZustand("kein_bericht", hinweis=f"Zustandsbericht unter '{pfad}' ist unlesbar.")

    zustand: GuardrailStand = "ok" if bool(daten.get("healthy", True)) else "gestoert"
    hinweis = None
    alter = alter_in_stunden(daten.get("checked_at"), jetzt)
    if alter is None:
        zustand, hinweis = "veraltet", "Bericht ohne verwertbaren Zeitstempel — Alter nicht beurteilbar."
    elif alter > max_alter_h:
        zustand = "veraltet"
        hinweis = (f"Bericht ist {alter:.1f} Stunden alt (Grenze: {max_alter_h}). Läuft der "
                   "LiteLLM-Proxy noch, und schreiben Proxy und Backend auf dieselbe Datei?")
    return GuardrailZustand(
        zustand,
        hinweis=hinweis,
        classifier_model=daten.get("classifier_model"),
        fallback_model=daten.get("fallback_model"),
        checked_at=daten.get("checked_at"),
        total=int(daten.get("total", 0)),
        failure_rate=float(daten.get("failure_rate", 0.0)),
        counters={k: int(v) for k, v in (daten.get("counters") or {}).items()},
    )


def aktuell(jetzt: datetime | None = None) -> GuardrailZustand:
    from app.config import settings
    from app.core.paths import aufloesen

    return bewerte(aufloesen(settings.guardrail_health_file), jetzt or datetime.now(timezone.utc),
                   settings.guardrail_health_max_age_h)
