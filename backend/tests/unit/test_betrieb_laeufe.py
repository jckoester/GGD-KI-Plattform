"""Läufe der Compose ↔ Liste in `app/betrieb/laeufe.py`, und der Wrapper `cron_lauf.py` (0.76).

Läuft ein Skript an der Liste vorbei, fehlt es in der Übersicht der Admins; steht eins in der
Liste, das die Compose nicht startet, gälte es ewig als überfällig. Ein falscher Takt hieße
falscher Alarm oder keiner.
"""
import importlib.util
import json
import re
import shlex
from pathlib import Path

import yaml

from app.betrieb.laeufe import CRON_LAEUFE, LAEUFE

REPO = Path(__file__).resolve().parents[3]
SKRIPTE = REPO / "backend" / "scripts"
ZEILE = re.compile(r"'(\S+ \S+ \S+ \S+ \S+) root python /app/scripts/(\S+)(?: (\w+))? >>")


def _compose_laeufe() -> dict[str, str]:
    """Name → Cron-Ausdruck, aus dem Startbefehl des Dienstes `cron`."""
    befehl = yaml.safe_load((REPO / "docker-compose.yml").read_text(encoding="utf-8"))["services"]["cron"]["command"]
    aus = {}
    for ausdruck, skript, name in ZEILE.findall(shlex.split(befehl)[2]):
        assert skript == "cron_lauf.py", f"{skript} läuft nicht über den Wrapper cron_lauf.py"
        aus[name] = ausdruck
    return aus


def _takt(ausdruck: str) -> str:
    _, _, tag, monat, wochentag = ausdruck.split()
    assert monat == "*", ausdruck
    if tag != "*":
        return "monatlich"
    if wochentag == "*":
        return "taeglich"
    if wochentag == "1-5":
        return "werktags"
    assert re.fullmatch(r"[0-7]", wochentag), ausdruck
    return "woechentlich"


def test_compose_und_liste_nennen_dieselben_laeufe():
    assert set(_compose_laeufe()) == set(CRON_LAEUFE)


def test_takt_passt_zum_cron_ausdruck():
    compose = _compose_laeufe()
    falsch = {l.name: (l.takt, _takt(compose[l.name])) for l in CRON_LAEUFE.values() if l.takt != _takt(compose[l.name])}
    assert not falsch, falsch


def test_jedes_skript_existiert_und_hat_einen_satz():
    for lauf in CRON_LAEUFE.values():
        assert (SKRIPTE / f"{lauf.name}.py").is_file(), lauf.name
        assert lauf.was.endswith("."), lauf.name


def _wrapper():
    spec = importlib.util.spec_from_file_location("cron_lauf", SKRIPTE / "cron_lauf.py")
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


def test_wrapper_haelt_ergebnis_fest_und_reicht_exit_code_durch(tmp_path, capsys):
    skript = tmp_path / "probe.py"
    skript.write_text("import sys\nfor i in range(30): print(f'zeile {i}')\nsys.exit(3)\n")
    status = tmp_path / "status"

    code = _wrapper().fuehre_aus("probe", skript, status)

    assert code == 3
    daten = json.loads((status / "probe.json").read_text(encoding="utf-8"))
    assert daten["lauf"] == "probe" and daten["exit_code"] == 3
    assert daten["ausgabe"] == [f"zeile {i}" for i in range(10, 30)]   # die letzten 20
    assert daten["beginn"] <= daten["ende"]
    assert "zeile 0" in capsys.readouterr().out                        # Container-Log bleibt
    assert not list(status.glob(".*.tmp"))


def test_wrapper_ohne_skript_hinterlaesst_fehler(tmp_path):
    code = _wrapper().fuehre_aus("fehlt", tmp_path / "gibtsnicht.py", tmp_path)
    daten = json.loads((tmp_path / "fehlt.json").read_text(encoding="utf-8"))
    assert code != 0 and daten["exit_code"] == code


def test_wrapper_kennt_nur_laeufe_der_liste(capsys):
    assert _wrapper().main(["rm_rf"]) == 2
    assert _wrapper().main(["datensicherung"]) == 2     # läuft im Dienst backup
    assert "unbekannter Lauf" in capsys.readouterr().err


def test_jeder_lauf_hat_einen_satz():
    assert all(l.was.endswith(".") for l in LAEUFE)

