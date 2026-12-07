"""Die Hilfe spricht die Sprache der Oberfläche, nicht die des Codes (Hilfe-Durchsicht 07.12.2026, B5).

Zwei Arten Rückfall fängt der Wächter in `docs/user`:

- **Versionsnummern** („seit 0.46“, „bis 0.18“). Sie sagen Lehrkräften und Schüler:innen nichts;
  was eine Fassung geändert hat, steht im CHANGELOG und in den Neuigkeiten.
- **Codenamen und interne Wörter**, für die die Oberfläche ein anderes Wort hat:
  „Wissensspeicher“ heißt Bibliothek (nur die Texte für das Modell sagen weiter so),
  „Slot“ heißt Termin oder Stunde, `pinned` heißt Fixpunkt, „Sidebar“ heißt Seitenleiste,
  „Mein Tag“ heißt „Heute“; Konfigurationsschlüssel und „LiteLLM“ gehören in `docs/admin`.
"""
from __future__ import annotations

import re
from pathlib import Path

HILFE = Path(__file__).resolve().parents[3] / "docs" / "user"

VERSION = re.compile(
    r"\b(?:seit|bis|ab|vor|in|nach)\s+(?:(?:der\s+)?(?:Version|Fassung)\s+)?0\.\d+(?:\.\d+)?\b", re.IGNORECASE,
)
CODEWORT = re.compile(
    r"Wissensspeicher|\bSlots?\b|Einzelslot|\bpinned\b|\bSidebar\b|Mein Tag|LiteLLM|vorsprung_wochen",
)

# Datei → Teilstrings von Zeilen, die bleiben dürfen (mit Grund).
AUSNAHMEN: dict[str, tuple[str, ...]] = {
    # Beispiel für den Status einer Meldung, wie ihn die Oberfläche zeigt.
    "feedback.md": ("Erledigt in 0.11.0",),
}


def _funde(muster: re.Pattern[str]) -> list[str]:
    funde = []
    for pfad in sorted(HILFE.glob("*.md")):
        erlaubt = AUSNAHMEN.get(pfad.name, ())
        for nr, zeile in enumerate(pfad.read_text(encoding="utf-8").splitlines(), 1):
            if muster.search(zeile) and not any(a in zeile for a in erlaubt):
                funde.append(f"{pfad.name}:{nr}: {zeile.strip()}")
    return funde


def test_keine_versionsnummern():
    assert _funde(VERSION) == []


def test_keine_codewoerter():
    assert _funde(CODEWORT) == []


def test_muster_greifen():
    """Gegenprobe: Der Wächter erkennt, was er finden soll."""
    assert VERSION.search("Das gibt es seit 0.46.")
    assert VERSION.search("bis 0.74.2 nicht")
    assert VERSION.search("schlägt seit Version 0.18 die Leiste vor")
    assert not VERSION.search("Version 2.0 des Bildungsplans")
    assert CODEWORT.search("im Wissensspeicher")
    assert CODEWORT.search("die Slots eines Halbjahres")
    assert not CODEWORT.search("Zeitslot")  # zusammengesetzt, kein eigenes Wort
