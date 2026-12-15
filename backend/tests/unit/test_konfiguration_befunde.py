"""Konfigurationsbefunde als Daten für die Status-Seite (BY, Stufe A).

Die Wächter melden seit jeher ins Log. Hier geht es um dieselben Befunde als Daten: Die
Prüfung ist dieselbe, nur das Ergebnis wird zurückgegeben statt geloggt.
"""

import os
from pathlib import Path

import pytest
import yaml

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://test:test@localhost/test")
os.environ.setdefault("SCHOOL_SECRET", "test-secret")
os.environ.setdefault("JWT_SECRET", "test-jwt")

from app.betrieb import konfiguration as sammelpunkt
from app.core import schreibbar
from app.core.befund import Befund
from app.core.schreibbar import Schreibziel
from app.crisis import config as krisen
from app.pedagogy import hausversuche
from app.ui.levels import UiLevels, befunde_der_stufen


@pytest.fixture(autouse=True)
def _nur_die_waechter_dieser_datei(monkeypatch):
    # Die Befunde der Betreiber-Konfiguration (Schritt 6) lesen die echten Dateien; diese Tests
    # prüfen nur die Wächter der Stufe A.
    monkeypatch.setattr(sammelpunkt, "betreiber_befunde", lambda: [])

ROOT = Path(__file__).resolve().parents[3]
BEISPIEL_STUFEN = ROOT / "config" / "ui_levels.example.yaml"


# --- Krisenkategorien -------------------------------------------------------------

def _triggers(pfad: Path, namen: list[str]) -> None:
    pfad.write_text(
        "triggers:\n" + "".join(f"  - category: {n}\n" for n in namen), encoding="utf-8"
    )


def test_krise_meldet_kategorie_die_nur_in_der_vorlage_steht(tmp_path, monkeypatch):
    eigen = tmp_path / "crisis_triggers.yaml"
    vorlage = tmp_path / "crisis_triggers.example.yaml"
    _triggers(eigen, ["a"])
    _triggers(vorlage, ["a", "b"])
    monkeypatch.setattr(krisen.settings, "crisis_triggers_path", str(eigen))

    befunde = krisen.vorlagen_befunde()

    assert befunde == [Befund("crisis_triggers.yaml", "fehlt", "b",
                              "Die Krisenerkennung löst dafür nicht aus.", zaehlt=True)]


def test_krise_ohne_vorlage_gibt_keinen_befund(tmp_path, monkeypatch):
    eigen = tmp_path / "crisis_triggers.yaml"
    _triggers(eigen, ["a"])
    monkeypatch.setattr(krisen.settings, "crisis_triggers_path", str(eigen))
    assert krisen.vorlagen_befunde() == []


# --- Hausversuche -----------------------------------------------------------------

def test_hausversuch_meldet_thema_das_nur_in_der_vorlage_steht(tmp_path, monkeypatch):
    eigen = tmp_path / "home_experiment_triggers.yaml"
    vorlage = tmp_path / "home_experiment_triggers.example.yaml"
    eigen.write_text("themen:\n  - thema: feuer\n", encoding="utf-8")
    vorlage.write_text("themen:\n  - thema: feuer\n  - thema: strom\n", encoding="utf-8")
    monkeypatch.setattr(hausversuche.settings, "home_experiment_triggers_path", str(eigen))

    befunde = hausversuche.vorlagen_befunde()

    assert [b.name for b in befunde] == ["strom"]
    assert befunde[0].art == "fehlt"


# --- Darstellungsstufen -----------------------------------------------------------

def _stufen_mit(tmp_path: Path, aendern) -> tuple[UiLevels, Path]:
    """Beispieldatei unverändert, eigene Datei nach `aendern` — beides nebeneinander."""
    daten = yaml.safe_load(BEISPIEL_STUFEN.read_text(encoding="utf-8"))
    beispiel = tmp_path / "ui_levels.example.yaml"
    beispiel.write_text(yaml.safe_dump(daten), encoding="utf-8")
    aendern(daten)
    eigen = tmp_path / "ui_levels.yaml"
    eigen.write_text(yaml.safe_dump(daten), encoding="utf-8")
    return UiLevels.model_validate(daten), eigen


def test_stufen_fehlender_eintrag_wird_als_befund_gemeldet(tmp_path):
    entfernt: list[str] = []

    def weg(daten):
        eintraege = daten["rollen"]["student"]["stufen"][0]["eintraege"]
        entfernt.append(eintraege.pop(0))

    cfg, eigen = _stufen_mit(tmp_path, weg)

    befunde = befunde_der_stufen(cfg, eigen)

    fehlt = [b for b in befunde if b.art == "fehlt"]
    assert len(fehlt) == 1
    assert fehlt[0].datei == "ui_levels.yaml"
    assert entfernt[0] in fehlt[0].name
    assert fehlt[0].folge == "Diese Einträge erscheinen in der Navigation nicht."


def test_stufen_unbekannter_eintrag_wird_als_ignoriert_gemeldet(tmp_path):
    def fremd(daten):
        daten["rollen"]["student"]["stufen"][0]["eintraege"].append("gibt-es-nicht")

    cfg, eigen = _stufen_mit(tmp_path, fremd)

    befunde = befunde_der_stufen(cfg, eigen)

    ignoriert = [b for b in befunde if b.art == "ignoriert"]
    assert len(ignoriert) == 1
    assert "gibt-es-nicht" in ignoriert[0].name


def test_stufen_ohne_abweichung_kein_befund(tmp_path):
    cfg, eigen = _stufen_mit(tmp_path, lambda daten: None)
    assert befunde_der_stufen(cfg, eigen) == []


# --- Schreibrechte ----------------------------------------------------------------

def test_schreibrechte_melden_nur_nicht_schreibbare_ziele(tmp_path, monkeypatch):
    gesperrt = tmp_path / "config"
    gesperrt.mkdir()
    monkeypatch.setattr(schreibbar, "config_ziele",
                        lambda: [Schreibziel(gesperrt, "Budget-Stufen (/budget)")])
    monkeypatch.setattr(schreibbar, "daten_ziele", lambda: [])
    monkeypatch.setattr(schreibbar, "grund", lambda ordner: "Schreibschutz")

    befunde = schreibbar.schreib_befunde()

    assert befunde == [Befund(str(gesperrt), "nicht schreibbar", "Budget-Stufen (/budget)",
                              "Änderungen lassen sich hier nicht speichern (Schreibschutz).")]


def test_schreibrechte_ohne_befund_wenn_alles_schreibbar(tmp_path, monkeypatch):
    monkeypatch.setattr(schreibbar, "config_ziele",
                        lambda: [Schreibziel(tmp_path, "Budget-Stufen (/budget)")])
    monkeypatch.setattr(schreibbar, "daten_ziele", lambda: [])
    assert schreibbar.schreib_befunde() == []


# --- Sammelpunkt ------------------------------------------------------------------

def test_sammelpunkt_sammelt_alle_quellen(monkeypatch):
    monkeypatch.setattr(krisen, "vorlagen_befunde", lambda: [Befund("k", "fehlt", "x", "f")])
    monkeypatch.setattr(hausversuche, "vorlagen_befunde", lambda: [])
    import app.ui.levels as levels
    monkeypatch.setattr(levels, "ui_levels_befunde", lambda: [Befund("u", "ignoriert", "y", "f")])
    monkeypatch.setattr(schreibbar, "schreib_befunde", lambda: [])

    befunde = sammelpunkt.befunde()

    assert [b.datei for b in befunde] == ["k", "u"]


def test_sammelpunkt_bleibt_benutzbar_wenn_ein_wächter_abstürzt(monkeypatch):
    def kaputt():
        raise RuntimeError("Datei defekt")

    monkeypatch.setattr(krisen, "vorlagen_befunde", kaputt)
    monkeypatch.setattr(hausversuche, "vorlagen_befunde", lambda: [])
    import app.ui.levels as levels
    monkeypatch.setattr(levels, "ui_levels_befunde", lambda: [])
    monkeypatch.setattr(schreibbar, "schreib_befunde", lambda: [])

    befunde = sammelpunkt.befunde()

    assert len(befunde) == 1
    assert befunde[0].art == "nicht prüfbar"
    assert "Datei defekt" in befunde[0].folge


# --- Zählregel (F6) ---------------------------------------------------------------

def test_gezaehlt_werden_nur_fehlende_sicherheitsausloeser_und_abgestuerzte_sicherheitswaechter():
    befunde = [
        Befund("crisis_triggers.yaml", "fehlt", "b", "f", zaehlt=True),
        Befund("ui_levels.yaml", "fehlt", "student: x", "f"),
        Befund(str(Path("/x")), "nicht schreibbar", "Budget", "f"),
        Befund("crisis_triggers", "nicht prüfbar", "", "f", zaehlt=True),
    ]
    gezaehlt = sammelpunkt.zaehlende(befunde)
    assert [b.name for b in gezaehlt] == ["b", ""]


def test_sicherheitswaechter_der_abstuerzt_zaehlt_mit(monkeypatch):
    def kaputt():
        raise RuntimeError("defekt")

    monkeypatch.setattr(hausversuche, "vorlagen_befunde", kaputt)
    monkeypatch.setattr(krisen, "vorlagen_befunde", lambda: [])
    import app.ui.levels as levels
    monkeypatch.setattr(levels, "ui_levels_befunde", lambda: [])
    monkeypatch.setattr(schreibbar, "schreib_befunde", lambda: [])

    gezaehlt = sammelpunkt.zaehlende(sammelpunkt.befunde())

    assert len(gezaehlt) == 1
    assert gezaehlt[0].datei == "home_experiment_triggers"
