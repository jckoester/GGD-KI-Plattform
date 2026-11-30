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
