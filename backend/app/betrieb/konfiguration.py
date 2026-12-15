"""Sammelpunkt der Konfigurationsbefunde für die Status-Seite (BY, Stufe A).

Ruft jeden Wächter auf und liefert die Befunde als Daten. Der Log-Eintrag der Wächter
bleibt unverändert; dieser Sammelpunkt liest nur. Stürzt ein Wächter ab, wird das als
eigener Befund gemeldet — die Status-Seite bleibt benutzbar.
"""

from __future__ import annotations

import logging
from collections.abc import Callable

from app.core.befund import Befund

logger = logging.getLogger(__name__)


def _sammle(quelle: str, pruefung: Callable[[], list[Befund]], *, zaehlt: bool = False) -> list[Befund]:
    try:
        return pruefung()
    except Exception as fehler:  # noqa: BLE001 — ein kaputter Wächter darf die Seite nicht leeren
        logger.warning("Konfigurationsprüfung %s nicht möglich: %s", quelle, fehler)
        # Ein Sicherheitswächter, der nicht prüfen kann, lässt den Auslöser ungeprüft.
        return [Befund(datei=quelle, art="nicht prüfbar", name="",
                       folge=f"Die Prüfung ist fehlgeschlagen: {fehler}", zaehlt=zaehlt)]


def zaehlende(befunde: list[Befund]) -> list[Befund]:
    """Die Befunde, die als Problem zählen (F6). Der Rest steht nur auf der Seite."""
    return [b for b in befunde if b.zaehlt]


#: Arten, die im Startlauf ins Log kommen (ADR-018: Altlast „Datei liegt noch da“).
ALTLAST_ARTEN = ("Altdatei", "Altlast", "nicht übernommen", "nicht lesbar")


def betreiber_befunde() -> list[Befund]:
    """Befunde zu den Schulentscheidungen (BY, Stufe B, Schritt 6).

    Liest nur: die Zeilen im Prozess und die Dateien neben ihnen. Ohne Datenbank (Prüfskript)
    wird nur der Dateizustand gemeldet, siehe `jahresdateien_laufend`.
    """
    from app.budget.konfiguration import BEREICH as BUDGET
    from app.core import betreiber_konfiguration as bk
    from app.planning import calendar as kal

    out: list[Befund] = []

    # Budget-Stufen: eine Datei, die neben der Zeile liegt, wirkt nicht mehr.
    pfad = BUDGET.datei() if BUDGET.datei is not None else None
    geladen = bk.wert(BUDGET.name) is not None
    if pfad is not None and pfad.is_file():
        out.append(Befund(
            datei=pfad.name, art="Altdatei" if geladen else "nicht übernommen", name=BUDGET.name,
            folge=("Die Datenbank hat die Werte; die Datei wird nicht mehr gelesen. "
                   "Sie kann gelöscht werden." if geladen else
                   "Die Datei ist nicht übernommen. Es gelten die Vorgaben, bis die Datei "
                   "lesbar ist oder die Werte auf der Budget-Seite gespeichert sind."),
        ))
    elif not geladen:
        out.append(Befund(
            datei=BUDGET.name, art="Vorgaben", name=BUDGET.name,
            folge="Es gelten die Vorgaben. Noch hat niemand die Budget-Stufen bestätigt.",
        ))

    # Schuljahre: je Jahresdatei, ob ihr Kalender in der Datenbank steht.
    jahre = bk.alle("schuljahr")
    if not jahre:
        out.append(Befund(
            datei="schuljahr", art="fehlt", name="Schuljahr",
            folge="Das Schuljahr ist nicht eingerichtet. Ferienseite (/settings/holidays) öffnen.",
        ))
    for datei in kal._jahresdateien():
        try:
            schuljahr = kal._lies(datei).schuljahr
        except Exception:  # noqa: BLE001 — eine kaputte Datei ist der Befund selbst
            out.append(Befund(datei=datei.name, art="nicht lesbar", name="Schuljahr",
                              folge="Die Datei lässt sich nicht lesen und wird nicht übernommen."))
            continue
        if schuljahr in jahre:
            out.append(Befund(datei=datei.name, art="Altdatei", name=schuljahr,
                              folge="Die Datenbank hat den Kalender; die Datei wird nicht mehr "
                                    "gelesen. Sie kann gelöscht werden."))
        else:
            out.append(Befund(datei=datei.name, art="nicht übernommen", name=schuljahr,
                              folge="Die Datei ist nicht übernommen. Sie wird beim nächsten "
                                    "Start übernommen, wenn sie lesbar ist."))

    # Sicherungskopien und Reste früherer Fassungen neben den Dateien (ADR-018: Altlast).
    ordner = kal._DEFAULT_PATH.parent
    if ordner.is_dir():
        for rest in sorted(ordner.glob("*.bak*")):
            out.append(Befund(datei=rest.name, art="Altlast", name=ordner.name,
                              folge="Eine Sicherungskopie aus einer früheren Fassung. Nicht mehr gelesen."))
    return out


def befunde() -> list[Befund]:
    from app.core.schreibbar import schreib_befunde
    from app.crisis.config import vorlagen_befunde as krisen
    from app.pedagogy.hausversuche import vorlagen_befunde as hausversuche
    from app.ui.levels import ui_levels_befunde

    out: list[Befund] = []
    out += _sammle("crisis_triggers", krisen, zaehlt=True)
    out += _sammle("home_experiment_triggers", hausversuche, zaehlt=True)
    out += _sammle("ui_levels", ui_levels_befunde)
    out += _sammle("Schreibrechte", schreib_befunde)
    out += _sammle("Betreiber-Konfiguration", betreiber_befunde)
    return out


def altlasten_melden() -> None:
    """Im Startlauf: die Reste ins Log (ADR-018). Die Status-Seite zeigt dasselbe als Befund."""
    for befund in betreiber_befunde():
        if befund.art in ALTLAST_ARTEN:
            logger.warning("Konfiguration: %s (%s) — %s", befund.datei, befund.art, befund.folge)
