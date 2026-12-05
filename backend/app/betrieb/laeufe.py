"""Die automatischen Läufe — eine Liste für Wrapper, Übersicht, Prüfung und Mail.

Die Uhrzeiten stehen in der Compose (Dienst `cron`), hier nur der **Takt**: Aus ihm folgt, ab
wann ein Lauf als überfällig gilt. Dass beide Listen dieselben Läufe im selben Takt nennen,
prüft `tests/unit/test_betrieb_laeufe.py`.

Ein neuer Lauf: Skript in `backend/scripts/`, Eintrag hier, Zeile in der Compose
(`python /app/scripts/cron_lauf.py <name>`).
"""
from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal

Takt = Literal["taeglich", "werktags", "woechentlich", "monatlich"]


@dataclass(frozen=True)
class Lauf:
    #: Name des Laufs = Name des Skripts in `backend/scripts/` ohne `.py`.
    name: str
    takt: Takt
    #: Ein Satz für die Übersicht der Admins.
    was: str
    #: Startet der Dienst `cron` den Lauf über `scripts/cron_lauf.py`? Nein bei der
    #: Datensicherung: Die läuft im eigenen Dienst `backup` und schreibt ihre Statusdatei
    #: selbst (`infra/backup/backup.sh`).
    ueber_cron: bool = True


LAEUFE: tuple[Lauf, ...] = (
    Lauf("cleanup_inactive_accounts", "taeglich", "Löscht Konten nach 90 Tagen ohne Anmeldung."),
    Lauf("cleanup_stale_conversations", "taeglich", "Löscht Chats nach 93 Tagen ohne neue Nachricht."),
    Lauf("cleanup_feedback", "taeglich", "Löscht abgeschlossene Rückmeldungen nach 180 Tagen."),
    Lauf("cleanup_audit_log", "taeglich",
         "Löscht Einträge des Audit-Logs und alte Tage des Löschprotokolls nach ihrer Frist."),
    Lauf("refresh_ecb_rate", "monatlich", "Holt den Wechselkurs EUR/USD von der EZB."),
    Lauf("monthly_team_reconcile", "monatlich", "Gleicht die Budget-Teams im KI-Proxy mit den Rollen ab."),
    Lauf("weekly_budget_accrual", "woechentlich",
         "Stockt die Budgets für die neue Woche auf und prüft, ob die Zusagen in den Haushaltsansatz passen."),
    Lauf("embedding_backfill", "taeglich", "Berechnet fehlende Vektoren für die Suche in der Bibliothek."),
    Lauf("auto_confirm_reviews", "taeglich", "Bestätigt vergangene Stunden, wenn eine spätere gehalten wurde."),
    Lauf("crisis_reminders", "taeglich", "Erinnert an unerledigte Krisenfälle."),
    Lauf("cleanup_rendered_svg", "taeglich", "Räumt den Zwischenspeicher gerenderter Diagramme."),
    Lauf("cleanup_oauth", "taeglich", "Räumt abgelaufene Anmeldungen der KI-Programme auf."),
    Lauf("cleanup_generated_images", "taeglich", "Löscht verwaiste und zu alte generierte Bilder."),
    Lauf("cleanup_artifacts", "taeglich", "Löscht abgelaufene Produkte der Werkstatt."),
    Lauf("node_lifecycle", "taeglich", "Archiviert abgelaufene Bausteine und löscht lange archivierte."),
    Lauf("sync_timetable", "werktags", "Gleicht Entfall und Vertretung aus dem Stundenplan ab."),
    Lauf("betrieb_pruefen", "taeglich",
         "Meldet überfällige Läufe und knappen Speicherplatz per Mail (OPS_NOTIFY_TO)."),
    Lauf("datensicherung", "taeglich", "Sichert die Datenbanken nach ./backups (Dienst backup).",
         ueber_cron=False),
)

NACH_NAME: dict[str, Lauf] = {l.name: l for l in LAEUFE}
#: Was `scripts/cron_lauf.py` starten darf.
CRON_LAEUFE: dict[str, Lauf] = {l.name: l for l in LAEUFE if l.ueber_cron}


def status_verzeichnis() -> Path:
    from app.config import settings
    from app.core.paths import aufloesen

    return Path(aufloesen(settings.cron_status_dir))


def schreibe_status(verzeichnis: Path, name: str, *, beginn: datetime, ende: datetime,
                    exit_code: int, ausgabe: list[str]) -> Path:
    """Statusdatei atomar schreiben — ein halb geschriebenes JSON wäre ein falscher Befund."""
    verzeichnis.mkdir(parents=True, exist_ok=True)
    ziel = verzeichnis / f"{name}.json"
    daten = {"lauf": name, "beginn": beginn.isoformat(), "ende": ende.isoformat(),
             "exit_code": exit_code, "ausgabe": ausgabe}
    fd, tmp = tempfile.mkstemp(dir=verzeichnis, prefix=f".{name}.", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(daten, f, ensure_ascii=False, indent=1)
    # mkstemp legt 0600 an; lesen soll auch ein anderer Dienst oder Benutzer (Backend, Host).
    os.chmod(tmp, 0o644)
    os.replace(tmp, ziel)
    return ziel
