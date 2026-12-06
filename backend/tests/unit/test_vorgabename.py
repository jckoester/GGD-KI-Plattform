"""Vorgabename der Instanz = Name der Software (Päckchen BL, Schritt 5).

Setzt eine Schule `PUBLIC_SCHOOL_NAME` nicht, heißt ihre Instanz wie die Software. Der Name steht
an mehreren Stellen, die nicht voneinander lesen können (Frontend, Backend, Docker-Build, Compose,
Beispielkonfiguration, Produktseite). Dieser Wächter hält sie gleich — ändert sich der Name der
Software (Plan BL, F9), schlägt er an, bis alle Stellen nachgezogen sind.

Bis 0.86 lautete die Vorgabe „ki@schule“. Der zweite Wächter findet Reste davon.
"""

import re
import subprocess
from pathlib import Path

import pytest

from app.context import hilfe

WURZEL = Path(__file__).resolve().parents[3]
ALT = "ki@schule"


def _lesen(pfad: str) -> str:
    datei = WURZEL / pfad
    if not datei.exists():
        pytest.skip(f"{pfad} fehlt (kein vollständiger Arbeitsbaum)")
    return datei.read_text(encoding="utf-8")


def _wert(pfad: str, muster: str) -> str:
    treffer = re.search(muster, _lesen(pfad), re.MULTILINE)
    assert treffer, f"{pfad}: Vorgabe nicht gefunden ({muster})"
    return treffer.group(1).strip().strip("'\"")


STELLEN = {
    "frontend/src/lib/branding.js": r"^export const VORGABE_NAME = (.+?)\s*$",
    "frontend/Dockerfile": r"^ARG PUBLIC_SCHOOL_NAME=(.+?)\s*$",
    "docker-compose.yml": r"PUBLIC_SCHOOL_NAME: \$\{PUBLIC_SCHOOL_NAME:-(.+?)\}",
    ".env.example": r"^PUBLIC_SCHOOL_NAME=(\S+)",
    "site/mkdocs.yml": r"^site_name:\s*(.+?)\s*$",
}


@pytest.mark.parametrize("pfad", list(STELLEN))
def test_vorgabe_ist_ueberall_der_name_der_software(pfad):
    assert _wert(pfad, STELLEN[pfad]) == hilfe.VORGABE_NAME


def test_backend_nimmt_die_vorgabe(monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "public_school_name", "")
    assert hilfe.plattformname() == hilfe.VORGABE_NAME
    monkeypatch.setattr(settings, "public_school_name", "ki@beispielschule")
    assert hilfe.plattformname() == "ki@beispielschule"


def _ist_test(pfad: str) -> bool:
    return "/tests/" in f"/{pfad}" or pfad.endswith((".test.js", ".spec.js"))


def test_alte_vorgabe_nirgends_mehr():
    """„ki@schule“ nur noch in Tests und als Beispiel-Mailadresse (`ki@schule.de`)."""
    try:
        dateien = subprocess.run(
            ["git", "ls-files"], cwd=WURZEL, capture_output=True, text=True, check=True
        ).stdout.splitlines()
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("kein Git-Arbeitsbaum")
    funde = []
    for pfad in dateien:
        if _ist_test(pfad) or pfad == "CHANGELOG.md":
            continue
        try:
            text = (WURZEL / pfad).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        for nr, zeile in enumerate(text.splitlines(), 1):
            if re.search(re.escape(ALT) + r"(?!\.)", zeile):
                funde.append(f"{pfad}:{nr}")
    assert not funde, f"„{ALT}“ noch in {funde} — Vorgabe ist {hilfe.VORGABE_NAME}"
