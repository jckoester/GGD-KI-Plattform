"""Wächter für den Sicherungsdienst der Compose (0.73, Päckchen BQ).

1. `backup` läuft auf **demselben Image** wie `db`: Nur dann hat `pg_dump` die Version des
   Servers (F1). Ein Update von `db` auf pg17 ohne `backup` ließe die Auszüge scheitern.
2. Die Vorgabe-Uhrzeit liegt **vor dem ersten Aufräumlauf** des Cron-Dienstes (F2): Ein
   Auszug soll nie mitten in einer Löschung entstehen.
3. `./backups` ist nicht im Repository, die Vorgaben stehen in `.env.example`.
"""
import re
import shlex
import subprocess
from pathlib import Path

import yaml

WURZEL = Path(__file__).resolve().parents[3]
COMPOSE = yaml.safe_load((WURZEL / "docker-compose.yml").read_text())
SKRIPT = WURZEL / "infra" / "backup" / "backup.sh"


def _vorgabe(name: str) -> str:
    m = re.search(rf'^{name}="\$\{{{name}:-([^}}]*)\}}"', SKRIPT.read_text(), re.M)
    assert m, f"Vorgabe für {name} nicht gefunden"
    return m.group(1)


def test_backup_auf_dem_image_der_datenbank():
    dienste = COMPOSE["services"]
    assert dienste["backup"]["image"] == dienste["db"]["image"]


def test_backup_haengt_skript_und_ziel_ein():
    dienst = COMPOSE["services"]["backup"]
    assert "./infra/backup/backup.sh:/backup.sh:ro" in dienst["volumes"]
    assert any(v.startswith("./backups:") for v in dienst["volumes"])
    assert dienst["environment"]["BACKUP_DIR"] == "/backups"


def test_vorgabezeit_vor_dem_ersten_aufraeumlauf():
    befehl = shlex.split(COMPOSE["services"]["cron"]["command"])[2]
    jobs = re.findall(r"echo '(\d+) (\d+) \* \* \* root python /app/scripts/cron_lauf\.py (cleanup_\w+)", befehl)
    assert jobs, "keine Aufräumläufe gefunden"
    erster = min(int(h) * 60 + int(m) for m, h, _ in jobs)
    h, m = _vorgabe("BACKUP_TIME").split(":")
    assert int(h) * 60 + int(m) < erster


def test_vorgaben_in_env_example_gleich_dem_skript():
    env = (WURZEL / ".env.example").read_text()
    for name in ("BACKUP_TIME", "BACKUP_KEEP_DAYS"):
        assert f"{name}={_vorgabe(name)}\n" in env


def test_auszuege_nicht_im_repository():
    assert "backups/" in (WURZEL / ".gitignore").read_text().splitlines()


def test_skript_weist_falsche_einstellungen_ab():
    for env in ({"BACKUP_KEEP_DAYS": "0"}, {"BACKUP_TIME": "1:30"}, {"BACKUP_DATABASES": "x;rm"}):
        lauf = subprocess.run(["sh", str(SKRIPT), "--jetzt"], env={"PATH": "/usr/bin:/bin", **env},
                              capture_output=True, text=True)
        assert lauf.returncode == 2, (env, lauf.stdout)


# ── Statusdatei für die Übersicht „Betrieb“ (0.76) ───────────────────────────

def test_backup_schreibt_in_das_statusverzeichnis():
    dienst = COMPOSE["services"]["backup"]
    assert "./data/cron_status:/cron_status" in dienst["volumes"]
    assert dienst["environment"]["CRON_STATUS_DIR"] == "/cron_status"


def _probelauf(tmp_path, pg_dump: str) -> tuple[int, dict]:
    """`backup.sh --jetzt` mit nachgestelltem `pg_dump` im PATH."""
    import json
    import os

    bin_ = tmp_path / "bin"
    bin_.mkdir()
    (bin_ / "pg_dump").write_text("#!/bin/sh\n" + pg_dump)
    (bin_ / "pg_dump").chmod(0o755)
    status = tmp_path / "status"
    env = {**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}", "BACKUP_DIR": str(tmp_path / "b"),
           "CRON_STATUS_DIR": str(status), "BACKUP_DATABASES": "ggd_ki"}
    lauf = subprocess.run(["sh", str(SKRIPT), "--jetzt"], env=env, capture_output=True, text=True)
    datei = status / "datensicherung.json"
    assert (datei.stat().st_mode & 0o777) == 0o644
    return lauf.returncode, json.loads(datei.read_text(encoding="utf-8"))


def test_statusdatei_nach_gelungenem_lauf(tmp_path):
    # pg_dump --file <ziel>: das letzte Argument ist der Zielpfad.
    code, daten = _probelauf(tmp_path, 'for a; do z="$a"; done; echo dump > "$z"\n')
    assert code == 0 and daten["exit_code"] == 0 and daten["lauf"] == "datensicherung"
    assert any("gesichert: ggd_ki-" in z for z in daten["ausgabe"])
    assert daten["beginn"] <= daten["ende"]


def test_statusdatei_nach_fehlschlag_mit_sonderzeichen(tmp_path):
    code, daten = _probelauf(tmp_path, 'printf \'pg_dump: "kaputt" \\\\ x\\tY\\n\' >&2; exit 1\n')
    assert code == 1 and daten["exit_code"] == 1
    assert 'pg_dump: "kaputt" \\ xY' in daten["ausgabe"]
    assert any("misslungen" in z for z in daten["ausgabe"])
