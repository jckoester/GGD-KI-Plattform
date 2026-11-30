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

# ── Texte für Menschen (Schritt 3, F3/F4) ─────────────────────────────────────
# Ohne Subjekt, nie in der 1. Person (Jan, 28.11.2026: „Denkt nach …“ ja, „Ich denke …“ nein),
# nie der Funktionsname. Die Oberfläche hängt „…“ an. Derselbe Text gilt, während die
# Argumente entstehen und während das Werkzeug läuft. Wächter: `test_chat_phase.py`.
DENKT_TEXT = "Denkt nach"
WERKZEUG_TEXTE: dict[str, str] = {
    # Bibliothek
    "search_context_nodes": "Sucht in der Bibliothek",
    "list_context_nodes": "Sucht in der Bibliothek",
    # Bilder
    "generate_image": "Erstellt ein Bild",
    # Curriculum
    "finde_curriculum": "Sucht Curricula",
    "waehle_curriculum": "Verknüpft das Curriculum mit dem Chat",
    "lege_curriculum_an": "Legt ein Curriculum an",
    "get_curriculum_draft": "Liest das Curriculum",
    "get_hour_frame": "Rechnet die Stunden nach",
    "get_curriculum_coverage": "Prüft die Abdeckung des Bildungsplans",
    "get_bp_competences": "Liest im Bildungsplan",
    "get_cross_subject_references": "Sucht Querverweise im Bildungsplan",
    "get_subject_chapters": "Liest die Kapitel eines anderen Fachs",
    "preview_curriculum_operations": "Prüft die Änderungen",
    "apply_curriculum_operations": "Schreibt die Änderungen ins Curriculum",
    "set_curriculum_frame": "Hält die Rahmenangaben fest",
    "undo_last_curriculum_change": "Nimmt die letzte Änderung zurück",
    # Jahresplanung
    "get_curriculum_chapters": "Liest die Kapitel des Curriculums",
    "get_lesson_slots": "Liest die Unterrichtsstunden",
    "get_plan_balance": "Rechnet die Stunden des Jahresplans nach",
    "get_reflow_context": "Prüft, wie sich die Stunden verschieben lassen",
    "get_unit_detail": "Liest die Unterrichtseinheit",
    "get_verlaufsplan": "Liest den Jahresverlaufsplan",
    "create_teaching_unit": "Legt eine Unterrichtseinheit an",
    "assign_slots_to_unit": "Verteilt Stunden auf die Einheit",
    "create_lessons": "Legt Stunden an",
    "stunde_einplanen": "Plant eine Stunde ein",
    "set_slot_topics": "Trägt Themen in den Jahresplan ein",
    "set_slot_category": "Ändert eine Stunde im Jahresplan",
    "apply_plan_operations": "Ändert den Jahresplan",
    "undo_last_change": "Nimmt die letzte Änderung zurück",
    "verlaufsplan_einheiten_anlegen": "Legt die Einheiten aus dem Jahresverlaufsplan an",
    "verlaufsplan_anlegen_zuruecknehmen": "Nimmt die angelegten Einheiten zurück",
    # Stundenplanung
    "finde_stunde": "Sucht Termine in deinen Gruppen",
    "waehle_stunde": "Verknüpft die Stunde mit dem Chat",
    "get_lesson_detail": "Liest den Stundenentwurf",
    "update_lesson_phases": "Schreibt die Phasen der Stunde",
    # Schüler:innen
    "get_exam_scope": "Liest den Stoff der nächsten Klassenarbeit",
}
# Rückfall für ein neues Werkzeug ohne Eintrag, je Fähigkeit — und ganz zuletzt
FAEHIGKEIT_TEXTE: dict[str, str] = {
    "context_search": "Sucht in der Bibliothek",
    "image_generation": "Erstellt ein Bild",
    "curriculum_planning": "Arbeitet am Curriculum",
    "planning": "Arbeitet am Jahresplan",
    "lesson_planning": "Arbeitet an der Stunde",
    "student_planning": "Sieht in der Planung nach",
}
RUECKFALL_TEXT = "Arbeitet an der Antwort"


def werkzeug_text(name: Optional[str], faehigkeiten=()) -> str:
    if name and name in WERKZEUG_TEXTE:
        return WERKZEUG_TEXTE[name]
    for f in sorted(faehigkeiten or ()):
        if f in FAEHIGKEIT_TEXTE:
            return FAEHIGKEIT_TEXTE[f]
    return RUECKFALL_TEXT


class Phasen:
    def __init__(self) -> None:
        self._letzte: Optional[tuple] = None

    def ereignis(self, phase: str, runde: int, werkzeug: Optional[str] = None,
                 faehigkeiten=()) -> Optional[str]:
        """Das SSE-Ereignis, oder `None`, wenn genau diese Phase schon gemeldet ist. `text` ist
        der Satz für die Anzeige; `werkzeug` (Funktionsname) nur für Tests und Messung."""
        schluessel = (phase, runde, werkzeug)
        if schluessel == self._letzte:
            return None
        self._letzte = schluessel
        text = DENKT_TEXT if phase == DENKT else werkzeug_text(werkzeug, faehigkeiten)
        nutzlast = {"phase": phase, "runde": runde, "text": text}
        if werkzeug:
            nutzlast["werkzeug"] = werkzeug
        return f"event: phase\ndata: {json.dumps(nutzlast)}\n\n"
