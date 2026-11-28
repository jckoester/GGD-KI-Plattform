"""Zeitmarken eines Chat-Zugs (Päckchen BG, Schritt 1).

Je Zug eine Logzeile `Chat-Zeiten`: Sekunden ab Eingang der Anfrage bis zu den Stellen, an
denen die Wartezeit entsteht — Ende der Vorarbeit (Klassifikator, Krisen-Erkennung,
Vorab-Suche, Systemtext), Kopfzeilen von LiteLLM (vor dem Strom!), Beginn des Stroms, erstes
Denken, erster Funktionsaufruf, erstes Wort, Ende. Grundlage für F1 im Plan
`Denk-Animation-BG-Plan`: ob die Zeit vor dem Strom einen Umbau rechtfertigt.

Keine Inhalte, kein Pseudonym — nur Zeiten, Modell und Kennung des Assistenten.
"""
from __future__ import annotations

import time
from typing import Optional

REIHENFOLGE = ("vorarbeit", "litellm_kopf", "strom", "erstes_denken", "erster_aufruf", "erstes_wort", "ende")


class Zeitmarken:
    def __init__(self, uhr=time.monotonic) -> None:
        self._uhr = uhr
        self._t0 = uhr()
        self.marken: dict[str, float] = {}
        self.runden = 0   # Anfragen ans Modell in diesem Zug (1 + Werkzeugrunden)

    def setze(self, name: str) -> None:
        """Nur das erste Mal zählt (erstes Wort, nicht das letzte)."""
        if name not in self.marken:
            self.marken[name] = round(self._uhr() - self._t0, 2)

    def zeile(self, **merkmale: object) -> str:
        teile = [f"{k}={self.marken[k]:.2f}" for k in REIHENFOLGE if k in self.marken]
        if self.runden:
            teile.append(f"runden={self.runden}")
        teile += [f"{k}={v}" for k, v in merkmale.items() if v is not None]
        return "Chat-Zeiten: " + " ".join(teile)


def denkt(delta: dict) -> bool:
    """Ein Chunk mit Denken: LiteLLM nennt es `reasoning_content`, manche Anbieter `reasoning`."""
    return bool(delta.get("reasoning_content") or delta.get("reasoning"))

