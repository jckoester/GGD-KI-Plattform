"""Mail bei Problemen im Betrieb (0.76, Plan Schritt 6, F1 a / F2 a).

Zwei Auslöser:
- **sofort**, wenn ein Lauf scheitert — der Wrapper `scripts/cron_lauf.py` ruft
  :func:`melde_gescheitert`;
- **täglich** um 06:30 der Prüflauf `scripts/betrieb_pruefen.py` (:func:`pruefe_und_melde`)
  für das, was kein Lauf selbst melden kann: überfällige Läufe, knappen Speicherplatz und einen
  veralteten oder gestörten Jugendschutz-Filter;
- seit 0.86 der Montagslauf, wenn die Budget-Invariante verletzt ist (:func:`melde_budget`);
  der tägliche Prüflauf erinnert daran, solange der letzte Stand verletzt ist.
- seit 10.12.2026 verlorene Buchungen der Systemkosten (`app/betrieb/buchungen.py`): nur im
  täglichen Prüflauf, solange der letzte Verlust keine sieben Tage her ist.

**Gedämpft je Befund** auf 24 Stunden (`DAEMPFUNG`). Der Stand liegt in
`<CRON_STATUS_DIR>/_gemeldet.json`, nicht in der Datenbank: Die Meldung soll auch dann
hinausgehen, wenn die Datenbank der Grund ist. Vermerkt wird nur, was tatsächlich versendet
wurde — ohne SMTP oder Empfänger bleibt es beim Log, und nach dem Einrichten kommt die Mail.

**Was in der Mail steht:** Lauf, Zeitpunkt, Exit-Code und die letzten Zeilen der Ausgabe. Die
Skripte schreiben Zählungen, keine Inhalte; ein Traceback kann ein Pseudonym nennen, nie einen
Klarnamen. Empfänger: `OPS_NOTIFY_TO`, getrennt von den übrigen Listen.

**Grenze:** Steht der ganze Dienst `cron` still, läuft auch der Prüflauf nicht. Das zeigen
dann nur Betrieb → System-Status und `check_production.py`.
"""
from __future__ import annotations

import json
import logging
import os
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.betrieb.guardrail import GuardrailZustand
from app.betrieb.zustand import Betriebszustand, LaufZustand
from app.betrieb import buchungen as _buchungen
from app.betrieb.buchungen import Verlust
from app.budget.invariante import Pruefung, mailabsatz

logger = logging.getLogger(__name__)

DAEMPFUNG = timedelta(hours=24)
GEMELDET = "_gemeldet.json"
BETREFF = "KI-Client: Betrieb"


def _status_url() -> str:
    from app.config import settings

    return f"{settings.frontend_origin.rstrip('/')}/operations/status"


# ── Dämpfung ─────────────────────────────────────────────────────────────────

def _lies_gemeldet(verzeichnis: Path) -> dict[str, str]:
    try:
        daten = json.loads((verzeichnis / GEMELDET).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return daten if isinstance(daten, dict) else {}


def _schreibe_gemeldet(verzeichnis: Path, daten: dict[str, str]) -> None:
    verzeichnis.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=verzeichnis, prefix=".gemeldet.", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(daten, f, ensure_ascii=False, indent=1)
    os.chmod(tmp, 0o644)
    os.replace(tmp, verzeichnis / GEMELDET)


def _faellig(gemeldet: dict[str, str], schluessel: str, jetzt: datetime) -> bool:
    try:
        zuletzt = datetime.fromisoformat(gemeldet[schluessel])
    except (KeyError, TypeError, ValueError):
        return True
    return jetzt - zuletzt >= DAEMPFUNG


def _vermerke(verzeichnis: Path, schluessel: list[str], jetzt: datetime) -> None:
    gemeldet = _lies_gemeldet(verzeichnis)
    # Was ohnehin wieder fällig ist, fällt heraus — sonst wüchse die Datei.
    gemeldet = {k: v for k, v in gemeldet.items() if not _faellig(gemeldet, k, jetzt)}
    gemeldet.update({k: jetzt.isoformat() for k in schluessel})
    try:
        _schreibe_gemeldet(verzeichnis, gemeldet)
    except OSError as exc:
        logger.warning("Vermerk der Betriebsmeldung nicht geschrieben: %s", exc)


# ── Texte ────────────────────────────────────────────────────────────────────

def _zeit(t: datetime | None) -> str:
    return t.astimezone().strftime("%d.%m.%Y %H:%M") if t else "–"


def _absatz_lauf(l: LaufZustand) -> list[str]:
    if l.zustand == "ueberfaellig":
        kopf = (f"Überfällig: {l.name} — zuletzt gelaufen {_zeit(l.beginn)}" if l.beginn
                else f"Überfällig: {l.name} — noch nie gelaufen")
    else:
        kopf = f"Gescheitert: {l.name} — {_zeit(l.beginn)}, Exit-Code {l.exit_code}"
    zeilen = [kopf, f"  ({l.was})"]
    if l.ausgabe and l.zustand == "fehler":
        zeilen += ["  Letzte Zeilen der Ausgabe:"] + [f"  | {z}" for z in l.ausgabe]
    return zeilen + [""]


def _absatz_guardrail(g: GuardrailZustand) -> list[str]:
    if g.zustand == "veraltet":
        kopf = "Jugendschutz-Filter: kein aktueller Bericht — prüft der KI-Proxy noch?"
    else:
        kopf = (f"Jugendschutz-Filter gestört: {g.failure_rate * 100:.1f}".replace(".", ",")
                + " % der geprüften Antworten ohne Urteil.")
    return [kopf] + ([f"  {g.hinweis}"] if g.hinweis else []) + [""]


def text(laeufe: list[LaufZustand], speicher=None, guardrail: GuardrailZustand | None = None,
         budget: Pruefung | None = None, buchungen: Verlust | None = None) -> str:
    """Der Mailtext — rein, damit sich prüfen lässt, was drinsteht."""
    zeilen = ["Im Betrieb der KI-Plattform ist etwas nicht in Ordnung.", ""]
    if budget is not None:
        zeilen += mailabsatz(budget)
    if buchungen is not None:
        zeilen += _buchungen.mailabsatz(buchungen)
    if guardrail is not None:
        zeilen += _absatz_guardrail(guardrail)
    if speicher is not None:
        zeilen += [
            f"Speicherplatz knapp: {speicher.frei / 10**9:.1f}".replace(".", ",")
            + f" GB von {speicher.gesamt / 10**9:.0f} GB frei ({speicher.frei_prozent:.0f} %) "
              f"unter {speicher.pfad}.",
            "  Läuft die Platte voll, startet die Datenbank nicht mehr.",
            "",
        ]
    for l in laeufe:
        zeilen += _absatz_lauf(l)
    zeilen += [
        f"Übersicht: {_status_url()}",
        "",
        "Diese Nachricht kommt zu jedem Befund höchstens einmal am Tag.",
    ]
    return "\n".join(zeilen)


def _betreff(laeufe: list[LaufZustand], speicher, guardrail=None, budget=None, buchungen=None) -> str:
    teile = []
    if budget is not None:
        teile.append("Budget über dem Haushaltsansatz")
    if buchungen is not None:
        teile.append("Systemkosten nicht gebucht")
    if guardrail is not None:
        teile.append("Jugendschutz-Filter " + ("ohne Bericht" if guardrail.zustand == "veraltet" else "gestört"))
    if speicher is not None:
        teile.append("Speicherplatz knapp")
    if len(laeufe) == 1:
        l = laeufe[0]
        teile.append(f"{l.name} {'überfällig' if l.zustand == 'ueberfaellig' else 'gescheitert'}")
    elif laeufe:
        teile.append(f"{len(laeufe)} Läufe gescheitert oder überfällig")
    return f"{BETREFF} — {', '.join(teile)}"


# ── Versand ──────────────────────────────────────────────────────────────────

async def _versende(verzeichnis: Path, laeufe: list[LaufZustand], speicher, jetzt: datetime,
                    sender=None, guardrail: GuardrailZustand | None = None,
                    budget: Pruefung | None = None, buchungen: Verlust | None = None) -> bool:
    from app.config import settings
    from app.mail import sende

    gemeldet = _lies_gemeldet(verzeichnis)
    laeufe = [l for l in laeufe if _faellig(gemeldet, f"{l.name}:{l.zustand}", jetzt)]
    if speicher is not None and not _faellig(gemeldet, "speicher:knapp", jetzt):
        speicher = None
    if guardrail is not None and not _faellig(gemeldet, f"guardrail:{guardrail.zustand}", jetzt):
        guardrail = None
    if budget is not None and not _faellig(gemeldet, "budget:verletzt", jetzt):
        budget = None
    if buchungen is not None and not _faellig(gemeldet, "systemkosten:verloren", jetzt):
        buchungen = None
    if not laeufe and speicher is None and guardrail is None and budget is None and buchungen is None:
        return False
    ergebnis = await (sender or sende)(_betreff(laeufe, speicher, guardrail, budget, buchungen),
                                       text(laeufe, speicher, guardrail, budget, buchungen),
                                       list(settings.ops_notify_to or []))
    if ergebnis.versendet:
        _vermerke(verzeichnis, [f"{l.name}:{l.zustand}" for l in laeufe]
                  + (["speicher:knapp"] if speicher else [])
                  + ([f"guardrail:{guardrail.zustand}"] if guardrail else [])
                  + (["budget:verletzt"] if budget else [])
                  + (["systemkosten:verloren"] if buchungen else []), jetzt)
    return ergebnis.versendet


async def melde_gescheitert(verzeichnis: Path, lauf: LaufZustand, *, jetzt: datetime | None = None,
                            sender=None) -> bool:
    """Sofortmeldung des Wrappers für einen gescheiterten Lauf."""
    return await _versende(verzeichnis, [lauf], None, jetzt or datetime.now(timezone.utc), sender)


async def pruefe_und_melde(verzeichnis: Path, zustand: Betriebszustand, *,
                           jetzt: datetime | None = None, sender=None) -> bool:
    """Tägliche Sammelmeldung: alle Probleme, die in den letzten 24 Stunden noch nicht gemeldet wurden."""
    speicher = zustand.speicher if zustand.speicher and zustand.speicher.knapp else None
    guardrail = zustand.guardrail if zustand.guardrail and zustand.guardrail.problem else None
    budget = zustand.budget if zustand.budget and zustand.budget.problem else None
    buchungen = zustand.buchungen if zustand.buchungen and zustand.buchungen.problem else None
    return await _versende(verzeichnis, zustand.probleme, speicher,
                           jetzt or datetime.now(timezone.utc), sender, guardrail, budget, buchungen)


async def melde_budget(verzeichnis: Path, pruefung: Pruefung, *, jetzt: datetime | None = None,
                       sender=None) -> bool:
    """Sofortmeldung des Montagslaufs, wenn die Budget-Invariante verletzt ist."""
    if not pruefung.problem:
        return False
    return await _versende(verzeichnis, [], None, jetzt or datetime.now(timezone.utc), sender,
                           budget=pruefung)
