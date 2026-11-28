"""Phasen bis zum ersten Wort (Päckchen BG, Schritt 2, F2).

Das Ereignis `phase` sagt der Oberfläche, was gerade passiert, solange noch kein (neues) Wort
kommt:

- `denkt` — das Modell denkt (erster Denk-Chunk einer Runde) oder, ab der zweiten Runde,
  die Folgeanfrage nach einem Werkzeug ist unterwegs (ein Modell ohne Denken zeigte sonst
  weiter „Werkzeug läuft“, obwohl es längst fertig ist);
- `werkzeug_vorbereitet` — der Name eines Funktionsaufrufs ist da, die Argumente noch nicht
  (beim Curriculum-Assistenten bis 42 s, Messung 16.11.2026);
- `werkzeug_laeuft` — das Werkzeug wird ausgeführt.

Der Inhalt des Denkens geht nicht mit, nur die Tatsache. Dieselbe Phase zweimal hintereinander
wird nicht gesendet (`Phasen.ereignis`). Das erste Wort beendet jede Phase in der Oberfläche,
dafür gibt es kein Ereignis. Vor dem Strom gibt es keine Phase (F1 a): die Oberfläche zeigt
„Antwort wird vorbereitet“, bis der Strom beginnt.
"""
from __future__ import annotations

import json
from typing import Optional

DENKT, WERKZEUG_VORBEREITET, WERKZEUG_LAEUFT = "denkt", "werkzeug_vorbereitet", "werkzeug_laeuft"


class Phasen:
    def __init__(self) -> None:
        self._letzte: Optional[tuple] = None

    def ereignis(self, phase: str, runde: int, werkzeug: Optional[str] = None) -> Optional[str]:
        """Das SSE-Ereignis, oder `None`, wenn genau diese Phase schon gemeldet ist."""
        schluessel = (phase, runde, werkzeug)
        if schluessel == self._letzte:
            return None
        self._letzte = schluessel
        nutzlast = {"phase": phase, "runde": runde}
        if werkzeug:
            nutzlast["werkzeug"] = werkzeug
        return f"event: phase\ndata: {json.dumps(nutzlast)}\n\n"
