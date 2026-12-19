"""Löschprotokoll außerhalb der Datenbank (0.73, Päckchen BQ, F4–F5).

**Wozu.** Wird eine Sicherung der Datenbank zurückgespielt, kehrt zurück, was seit dem Auszug
gelöscht wurde. Löschungen nach Frist holen die Aufräumläufe von selbst nach — Löschungen auf
Wunsch einer Person nicht. Dieses Protokoll hält sie fest, damit
`scripts/loeschungen_nachholen.py` sie nach dem Zurückspielen erneut vollzieht.

**Wo.** Eine Datei je Tag, `<LOESCHPROTOKOLL_DIR>/JJJJ-MM-TT.jsonl`, unter `./data` und
nicht in der Datenbank: Es muss das Zurückspielen der Datenbank überstehen. Wird die ganze
VM zurückgespielt, ist es so alt wie sie — ein in der DSFA benanntes Restrisiko.

**Was.** Je Zeile Zeitpunkt, Art und die Angaben, die das Nachholen braucht (`Art.felder`): das
Pseudonym bei Löschungen der ganzen Person, sonst die Kennung einer Zeile; bei beendeten Sitzungen
zusätzlich Pseudonym und Ablauf. **Kein Inhalt**, kein Titel.

**Auch Sitzungen.** Eine beendete Sitzung ist keine Löschung auf Wunsch, aber ihr Ende ginge mit
dem Zurückspielen ebenso verloren — die Sitzung gälte wieder, bis sie abläuft (Jan, 29.11.2026).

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
    tabelle: str                 # Pseudonym-Tabelle aus SPALTEN, die diese Löschung betrifft
    felder: tuple[str, ...]      # Pflichtangaben der Zeile
    beschreibung: str


#: Was protokolliert wird (F4 a, Sitzungen seit Jan 29.11.2026).
ARTEN: dict[str, Art] = {
    "inhalte": Art("pseudonym_audit", ("pseudonym",), "„Alle meine Inhalte löschen“"),
    "widerspruch": Art("pseudonym_audit", ("pseudonym",), "Kontolöschung nach Widerspruch"),
    "chat": Art("conversations", ("kennung",), "einzeln gelöschter Chat"),
    "produkt": Art("artifacts", ("kennung",), "einzeln gelöschtes Produkt der Werkstatt"),
    "rueckmeldung": Art("feedback", ("kennung",), "zurückgezogenes Feedback"),
    "zugang": Art("personal_access_tokens", ("kennung",), "widerrufener Zugang für KI-Programme"),
    "sitzung": Art("jwt_revocations", ("kennung", "pseudonym", "bis"),
                   "beendete Sitzung (Abmelden, Ende der Vorschau)"),
    "sitzungen": Art("pseudonym_audit", ("pseudonym", "ab"),
                     "alle Sitzungen beendet (durch Admin, nach entzogener Rolle)"),
}

#: Eigene Daten, deren einzelne Löschung bewusst **nicht** ins Protokoll geht (F4 a).
AUSGENOMMEN: dict[str, str] = {
    "pseudonym_audit": "Konto: nur über „inhalte“ und „widerspruch“; nach Frist holt es der Cron nach",
    "generated_images": "gehen mit ihrem Chat; einzeln löschen lassen sie sich nicht",
    "user_preferences": "Einstellungen werden geändert, nicht gelöscht — außer über „inhalte“",
    "calendar_sync_status": "technischer Stand des Abgleichs, entsteht beim nächsten Lauf neu",
    "calendar_group_mapping": "bestätigte Zuordnung zu einer eigenen Gruppe; aufheben lässt sie sich im Planer, sonst geht sie mit dem Konto",
    "budget_accrual": "Budget, keine Inhalte; wird nie auf Wunsch gelöscht",
    "budget_grants": "Budget, keine Inhalte; wird nie auf Wunsch gelöscht",
    "context_nodes": "Arbeitsmaterial der Lehrkräfte (F4: nicht c); sonst über „inhalte“",
    "node_engagement": "Lernzustand, wird nicht einzeln gelöscht; sonst über „inhalte“",
    "group_memberships": "kommen aus dem Schulkonto und werden bei der Anmeldung abgeglichen",
    "teacher_group_exclusions": "Einstellung der Ansicht, kein Inhalt",
    "sso_group_offers": "Angebote aus dem Schulkonto, entstehen bei der Anmeldung neu",
    "oauth_codes": "leben Minuten, der Cron räumt sie ab",
    "audit_log": "Protokoll mit eigener Frist, wird nicht auf Wunsch gelöscht",
    "assistants": "Arbeitsmaterial der Lehrkräfte (F4: nicht c); sonst über „inhalte“",
}


def verzeichnis() -> Path:
    from app.config import settings

    return aufloesen(settings.loeschprotokoll_dir)


def _text(wert) -> str:
    return wert.isoformat() if isinstance(wert, datetime) else str(wert)


def vermerke(
    art: str, *, pseudonym: str | None = None, kennung: UUID | str | None = None,
    bis: datetime | None = None, ab: datetime | None = None, jetzt: datetime | None = None,
) -> None:
    """Hängt eine Zeile an die Datei des Tages. Wirft nie (siehe Modul-Docstring)."""
    try:
        a = ARTEN[art]
        angaben = {"pseudonym": pseudonym, "kennung": kennung, "bis": bis, "ab": ab}
        fehlt = [f for f in a.felder if not angaben[f]]
        if fehlt:
            raise ValueError(f"{art}: {', '.join(fehlt)} fehlt")
        zeit = jetzt or datetime.now(timezone.utc)
        zeile = json.dumps({"zeit": zeit.isoformat(), "art": art,
                            **{f: _text(angaben[f]) for f in a.felder}}) + "\n"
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
