"""Schreibbare Verzeichnisse (0.15.1) — Prüfung, Startmeldung, Compose.

Seit Stufe B (Schritt 7) betrifft die Prüfung nur noch die Ablagen unter `data/`. Budget-Stufen
und Schuljahre liegen in der Datenbank; `config/` wird vom Backend nicht mehr beschrieben und
ist in der Compose `:ro` eingehängt.

Schreibschutz entsteht hier über die Rechtebits (`chmod 0o555`). Root ignoriert sie —
unter root laufen diese Tests deshalb nicht.
"""
import logging
import os
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import pytest
import yaml

from app.core import schreibbar
from app.core.schreibbar import Schreibziel, grund, pruefe_beim_start

REPO = Path(__file__).resolve().parents[3]

unter_root = pytest.mark.skipif(
    hasattr(os, "geteuid") and os.geteuid() == 0,
    reason="root schreibt trotz fehlender Rechtebits",
)


@contextmanager
def schreibgeschuetzt(ordner: Path):
    ordner.chmod(0o555)
    try:
        yield ordner
    finally:
        ordner.chmod(0o755)


# ── Die Prüfung selbst ───────────────────────────────────────────────────────


def test_schreibbares_verzeichnis(tmp_path):
    assert grund(tmp_path) is None
    assert list(tmp_path.iterdir()) == [], "die Probedatei muss wieder weg sein"


@unter_root
def test_schreibgeschuetztes_verzeichnis(tmp_path):
    with schreibgeschuetzt(tmp_path):
        assert grund(tmp_path)


def test_fehlendes_verzeichnis_unter_schreibbarem(tmp_path):
    """Die Ablagen unter `data/` legen ihr Verzeichnis selbst an — fehlen darf es."""
    assert grund(tmp_path / "noch" / "nicht" / "da") is None


@unter_root
def test_fehlendes_verzeichnis_unter_schreibgeschuetztem(tmp_path):
    with schreibgeschuetzt(tmp_path):
        assert grund(tmp_path / "neu")


def test_datei_statt_verzeichnis(tmp_path):
    datei = tmp_path / "datei"
    datei.write_text("x")
    assert "kein Verzeichnis" in grund(datei)


# ── Startmeldung und Befunde ─────────────────────────────────────────────────


@unter_root
def test_start_meldet_mehrere_ziele_im_selben_ordner_in_einer_zeile(tmp_path, caplog):
    daten = tmp_path / "data"
    daten.mkdir()
    ziele = [Schreibziel(daten, "Werkstatt"), Schreibziel(daten, "Export-Vorlagen")]
    with patch.object(schreibbar, "daten_ziele", return_value=ziele), \
         schreibgeschuetzt(daten), caplog.at_level(logging.WARNING, logger="app.core.schreibbar"):
        betroffen = pruefe_beim_start()

    assert [z.wozu for z in betroffen] == ["Werkstatt", "Export-Vorlagen"]
    zeilen = [r.getMessage() for r in caplog.records]
    assert len(zeilen) == 1
    assert "Werkstatt, Export-Vorlagen" in zeilen[0] and str(daten) in zeilen[0]


def test_start_schweigt_wenn_alles_schreibbar(tmp_path, caplog):
    with patch.object(schreibbar, "daten_ziele", return_value=[Schreibziel(tmp_path / "neu", "b")]), \
         caplog.at_level(logging.WARNING, logger="app.core.schreibbar"):
        assert pruefe_beim_start() == []
    assert caplog.records == []


def test_start_kennt_die_echten_ziele():
    """Gegen ein Auseinanderlaufen: Wer eine neue Schreibstelle unter `data/` baut, trägt
    sie hier ein — sonst meldet der Start sie nicht."""
    wozu = " ".join(z.wozu for z in schreibbar.daten_ziele())
    for teil in ("Bilder", "Werkstatt", "Export-Vorlagen", "Löschprotokoll"):
        assert teil in wozu


def test_config_wird_nicht_mehr_geprueft():
    """Budget und Schuljahr liegen in der Datenbank — `config/` steht nicht mehr in der Prüfung."""
    assert not hasattr(schreibbar, "config_ziele")
    assert not hasattr(schreibbar, "schreibschutz")


# ── Compose ──────────────────────────────────────────────────────────────────


def _modus(dienst: dict, ziel: str) -> str:
    for eintrag in dienst.get("volumes", []):
        teile = eintrag.split(":")
        if len(teile) >= 2 and teile[1] == ziel:
            return teile[2] if len(teile) > 2 else "rw"
    raise AssertionError(f"{ziel} ist nicht eingehängt")


def test_modus_erkennt_ro():
    """Gegenprobe zur Hilfsfunktion — sonst bliebe der Compose-Test auch bei `:ro` grün."""
    assert _modus({"volumes": ["./config:/app/config:ro"]}, "/app/config") == "ro"
    assert _modus({"volumes": ["./config:/app/config"]}, "/app/config") == "rw"


def test_backend_und_cron_haengen_config_schreibgeschuetzt_ein():
    """Seit Stufe B schreibt niemand mehr nach `config/` — die Einhängung ist wieder `:ro`."""
    compose = yaml.safe_load((REPO / "docker-compose.yml").read_text(encoding="utf-8"))
    dienste = compose["services"]
    assert _modus(dienste["backend"], "/app/config") == "ro"
    assert _modus(dienste["cron"], "/app/config") == "ro"
