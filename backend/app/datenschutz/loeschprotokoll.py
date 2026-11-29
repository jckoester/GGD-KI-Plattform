"""Löschprotokoll außerhalb der Datenbank (0.73, Päckchen BQ, F4–F5).

**Wozu.** Wird eine Sicherung der Datenbank zurückgespielt, kehrt zurück, was seit dem Auszug
gelöscht wurde. Löschungen nach Frist holen die Aufräumläufe von selbst nach — Löschungen auf
Wunsch einer Person nicht. Dieses Protokoll hält sie fest, damit
`scripts/loeschungen_nachholen.py` sie nach dem Zurückspielen erneut vollzieht.

**Wo.** Eine Datei je Tag, `<LOESCHPROTOKOLL_DIR>/JJJJ-MM-TT.jsonl`, unter `./data` und
nicht in der Datenbank: Es muss das Zurückspielen der Datenbank überstehen. Wird die ganze
VM zurückgespielt, ist es so alt wie sie — ein in der DSFA benanntes Restrisiko.

**Was.** Je Zeile Zeitpunkt, Art und *entweder* das Pseudonym (Löschungen der ganzen Person)
*oder* die Kennung einer Zeile. **Kein Inhalt**, kein Titel.

**Wie lange.** `BACKUP_KEEP_DAYS` + 1 Tag (`raeume_auf`). Danach gibt es keinen Auszug auf der
Platte mehr, aus dem die Löschung zurückkehren könnte.

**Reihenfolge.** Erst die Zeile, dann die Löschung. Scheitert das Schreiben, scheitert die
Löschung **nicht** — das Protokoll ist eine Absicherung, keine Bedingung; der Fehler steht im
Log. Andersherum (Zeile da, Löschung gescheitert) holt das Nachholen eine Löschung nach, die die
Person ohnehin wollte.

**Welche Löschwege.** `ARTEN` nennt sie, `AUSGENOMMEN` nennt die übrigen eigenen Daten mit
Grund. Der Wächter `tests/unit/test_loeschprotokoll.py` verlangt für jede eigene
Pseudonym-Spalte aus `pseudonymspalten.SPALTEN` eine der beiden Entscheidungen und prüft, dass
die genannten Stellen das Protokoll aufrufen.
"""
from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID

from app.core.paths import aufloesen

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Art:
    tabelle: str          # Pseudonym-Tabelle aus SPALTEN, die diese Löschung betrifft
    nach: str             # "pseudonym" (die ganze Person) oder "kennung" (eine Zeile)
    beschreibung: str


#: Was protokolliert wird (F4 a).
ARTEN: dict[str, Art] = {
    "inhalte": Art("pseudonym_audit", "pseudonym", "„Alle meine Inhalte löschen“"),
    "widerspruch": Art("pseudonym_audit", "pseudonym", "Kontolöschung nach Widerspruch"),
    "chat": Art("conversations", "kennung", "einzeln gelöschter Chat"),
    "produkt": Art("artifacts", "kennung", "einzeln gelöschtes Produkt der Werkstatt"),
    "rueckmeldung": Art("feedback", "kennung", "zurückgezogene Rückmeldung"),
    "zugang": Art("personal_access_tokens", "kennung", "widerrufener Zugang für KI-Programme"),
}

#: Eigene Daten, deren einzelne Löschung bewusst **nicht** ins Protokoll geht (F4 a).
AUSGENOMMEN: dict[str, str] = {
    "pseudonym_audit": "Konto: nur über „inhalte“ und „widerspruch“; nach Frist holt es der Cron nach",
    "generated_images": "gehen mit ihrem Chat; einzeln löschen lassen sie sich nicht",
    "user_preferences": "Einstellungen werden geändert, nicht gelöscht — außer über „inhalte“",
    "calendar_sync_status": "technischer Stand des Abgleichs, entsteht beim nächsten Lauf neu",
    "budget_accrual": "Budget, keine Inhalte; wird nie auf Wunsch gelöscht",
    "budget_grants": "Budget, keine Inhalte; wird nie auf Wunsch gelöscht",
    "context_nodes": "Arbeitsmaterial der Lehrkräfte (F4: nicht c); sonst über „inhalte“",
    "node_engagement": "Lernzustand, wird nicht einzeln gelöscht; sonst über „inhalte“",
    "group_memberships": "kommen aus dem Schulkonto und werden beim Login abgeglichen",
    "teacher_group_exclusions": "Einstellung der Ansicht, kein Inhalt",
    "sso_group_offers": "Angebote aus dem Schulkonto, entstehen beim Login neu",
    "oauth_codes": "leben Minuten, der Cron räumt sie ab",
    "jwt_revocations": "Sperrliste, wird nicht auf Wunsch gelöscht",
    "audit_log": "Protokoll mit eigener Frist, wird nicht auf Wunsch gelöscht",
    "assistants": "Arbeitsmaterial der Lehrkräfte (F4: nicht c); sonst über „inhalte“",
}


def verzeichnis() -> Path:
    from app.config import settings

    return aufloesen(settings.loeschprotokoll_dir)


def vermerke(
    art: str, *, pseudonym: str | None = None, kennung: UUID | str | None = None,
    jetzt: datetime | None = None,
) -> None:
    """Hängt eine Zeile an die Datei des Tages. Wirft nie (siehe Modul-Docstring)."""
    try:
        a = ARTEN[art]
        wert = pseudonym if a.nach == "pseudonym" else kennung
        if not wert:
            raise ValueError(f"{art}: {a.nach} fehlt")
        zeit = jetzt or datetime.now(timezone.utc)
        zeile = json.dumps({"zeit": zeit.isoformat(), "art": art, a.nach: str(wert)}) + "\n"
        ziel = verzeichnis()
        ziel.mkdir(mode=0o700, parents=True, exist_ok=True)
        datei = ziel / f"{zeit.date().isoformat()}.jsonl"
        # O_APPEND: Eine kurze Zeile wird in einem Stück angehängt, auch wenn Backend und Cron
        # gleichzeitig schreiben.
        fd = os.open(datei, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        try:
            os.write(fd, zeile.encode())
        finally:
            os.close(fd)
    except Exception:
        logger.exception("Löschprotokoll: Vermerk '%s' nicht geschrieben — Löschung läuft trotzdem", art)


def lies(seit: date, *, bis: date | None = None) -> list[dict]:
    """Alle Vermerke ab ``seit`` (einschließlich), in Reihenfolge. Kaputte Zeilen werden gemeldet
    und übersprungen."""
    eintraege: list[dict] = []
    ordner = verzeichnis()
    if not ordner.is_dir():
        return eintraege
    for datei in sorted(ordner.glob("*.jsonl")):
        try:
            tag = date.fromisoformat(datei.stem)
        except ValueError:
            continue
        if tag < seit or (bis is not None and tag > bis):
            continue
        for nr, zeile in enumerate(datei.read_text(encoding="utf-8").splitlines(), 1):
            if not zeile.strip():
                continue
            try:
                eintraege.append(json.loads(zeile))
            except json.JSONDecodeError:
                logger.warning("Löschprotokoll: %s Zeile %d unlesbar, übersprungen", datei.name, nr)
    return eintraege


def raeume_auf(*, heute: date | None = None, aufbewahrung_tage: int | None = None) -> list[str]:
    """Löscht Tagesdateien, die älter als ``BACKUP_KEEP_DAYS`` + 1 Tag sind. → gelöschte Namen."""
    from app.config import settings

    tage = (aufbewahrung_tage if aufbewahrung_tage is not None else settings.backup_keep_days) + 1
    grenze = (heute or date.today()) - timedelta(days=tage)
    weg: list[str] = []
    ordner = verzeichnis()
    if not ordner.is_dir():
        return weg
    for datei in sorted(ordner.glob("*.jsonl")):
        try:
            tag = date.fromisoformat(datei.stem)
        except ValueError:
            continue
        if tag < grenze:
            datei.unlink(missing_ok=True)
            weg.append(datei.name)
    return weg
