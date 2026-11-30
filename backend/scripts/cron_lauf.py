#!/usr/bin/env python3
"""
Startet einen automatischen Lauf und hält Zeitpunkt und Ergebnis fest (0.76).

Der Dienst `cron` ruft jedes Skript über diesen Wrapper auf. Er startet
`scripts/<name>.py` mit demselben Python, reicht die Ausgabe ins Container-Log durch und
schreibt danach `<CRON_STATUS_DIR>/<name>.json`: Beginn, Ende, Exit-Code und die letzten
Zeilen der Ausgabe. Der Exit-Code des Skripts wird durchgereicht.

Bewusst ohne Datenbank: Der Wrapper soll auch dann eine Spur hinterlassen, wenn das Skript
an der Datenbank scheitert.

Verwendung:
    python scripts/cron_lauf.py cleanup_oauth
    docker compose exec cron python /app/scripts/cron_lauf.py cleanup_oauth
"""
import asyncio
import subprocess
import sys
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.betrieb.laeufe import CRON_LAEUFE, schreibe_status, status_verzeichnis

#: So viele Zeilen der Ausgabe kommen in die Statusdatei (und später in die Mail).
ZEILEN = 20


def fuehre_aus(name: str, skript: Path, verzeichnis: Path) -> int:
    beginn = datetime.now(timezone.utc)
    letzte: deque[str] = deque(maxlen=ZEILEN)
    try:
        proc = subprocess.Popen([sys.executable, str(skript)], stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, errors="replace")
        for zeile in proc.stdout:
            sys.stdout.write(zeile)
            sys.stdout.flush()
            letzte.append(zeile.rstrip("\n"))
        exit_code = proc.wait()
    except OSError as exc:
        letzte.append(f"cron_lauf: Start gescheitert: {exc}")
        exit_code = 127
    ende = datetime.now(timezone.utc)
    try:
        schreibe_status(verzeichnis, name, beginn=beginn, ende=ende,
                        exit_code=exit_code, ausgabe=list(letzte))
    except OSError as exc:
        # Kein Abbruch: Der Lauf selbst ist geschehen. Fehlt die Datei, zeigt die Übersicht
        # den Lauf als überfällig — die Spur geht also nicht verloren, sie kommt später.
        print(f"cron_lauf: Statusdatei für {name} nicht geschrieben: {exc}", file=sys.stderr)
    if exit_code != 0:
        _melde(name, verzeichnis, beginn, ende, exit_code, list(letzte))
    return exit_code


def _melde(name, verzeichnis, beginn, ende, exit_code, ausgabe) -> None:
    """Sofortmeldung per Mail (0.76). Scheitert sie, bleibt es beim Log — der Exit-Code zählt."""
    try:
        from app.betrieb.laeufe import NACH_NAME
        from app.betrieb.meldung import melde_gescheitert
        from app.betrieb.zustand import LaufZustand

        lauf = NACH_NAME.get(name)
        asyncio.run(melde_gescheitert(verzeichnis, LaufZustand(
            name=name, was=lauf.was if lauf else "", takt=lauf.takt if lauf else "taeglich",
            zustand="fehler", beginn=beginn, ende=ende, exit_code=exit_code, ausgabe=ausgabe)))
    except Exception as exc:  # noqa: BLE001 — eine Mail darf den Lauf nicht umwerfen
        print(f"cron_lauf: Mail zu {name} nicht versendet: {exc}", file=sys.stderr)


def main(argv: list[str]) -> int:
    if len(argv) != 1 or argv[0] not in CRON_LAEUFE:
        print(f"cron_lauf: unbekannter Lauf {argv!r}; bekannt: {', '.join(CRON_LAEUFE)}",
              file=sys.stderr)
        return 2
    name = argv[0]
    return fuehre_aus(name, Path(__file__).resolve().parent / f"{name}.py", status_verzeichnis())


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
