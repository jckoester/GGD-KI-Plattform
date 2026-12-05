"""Wächter des Haushalts: die Invariante, geprüft im Montagslauf (Päckchen AI, Teil B, Schritt 5; E36).

Je Topf muss gelten (Budget-Schultopf-Plan, „Invariante“, aufs Haushaltsjahr übertragen):

    Verbrauch + offene Guthaben + künftige Sockel + Topfstand  ≤  Posten

- **Verbrauch** im Haushaltsjahr (seit 1. Dezember), bei den Schüler:innen mit Systemverbrauch;
- **offene Guthaben**: Σ (Grenze − Verbrauch) am Proxy — zugeteilt, noch nicht verbraucht.
  Der Montagslauf liest beides ohnehin für jede Person;
- **künftige Sockel**: Wochenbeträge der angemeldeten Konten für die restlichen Unterrichtswochen
  bis Ende November, bei den Schüler:innen mit Systemzuschlag (wie die Bremse, `haushalt.py`);
- **Topfstand**: was im Schultopf für Nachschläge bereitliegt;
- **Posten**: Schüler:innen = Schülerposten + Systemposten, Lehrkräfte = Lehrkräfteposten.

Ist sie verletzt, hat die Schule mehr zugesagt, als der Ansatz hergibt — durch Zuschläge von Hand,
eine zu große Reserve, höhere Wochenbeträge oder mehr Konten. Der Wächter **meldet** das (Betrieb,
Mail an `OPS_NOTIFY_TO`, `/budget`) und ändert nichts. Ohne Ansatz prüft er nicht.

Das Ergebnis liegt als JSON im Statusverzeichnis der Läufe (`_budget_invariante.json`), nicht in
der Datenbank — wie die Lauf-Status, damit Betrieb und Mail es auch ohne Datenbank lesen.
"""
from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional

DATEI = "_budget_invariante.json"

#: Rundung: Ein Cent Unterschied ist keine Verletzung.
TOLERANZ_EUR = 0.01


@dataclass(frozen=True)
class TopfPruefung:
    topf: str
    posten_eur: float
    verbraucht_eur: float
    offen_eur: float
    ausstehend_eur: float
    topf_eur: float

    @property
    def zusagen_eur(self) -> float:
        return round(self.verbraucht_eur + self.offen_eur + self.ausstehend_eur + self.topf_eur, 2)

    @property
    def ueberschuss_eur(self) -> float:
        """Um so viel übersteigen die Zusagen den Posten (negativ: Luft)."""
        return round(self.zusagen_eur - self.posten_eur, 2)

    @property
    def verletzt(self) -> bool:
        return self.ueberschuss_eur > TOLERANZ_EUR


@dataclass(frozen=True)
class Pruefung:
    geprueft_am: datetime
    haushaltsjahr: int
    #: False, wenn kein Ansatz eingetragen ist — dann wird nicht geprüft.
    eingetragen: bool
    toepfe: list[TopfPruefung] = field(default_factory=list)
    #: Fehler im Montagslauf (etwa ein Konto, dessen Stand sich nicht lesen ließ) — dann können
    #: offene Guthaben in der Summe fehlen.
    unvollstaendig: int = 0

    @property
    def verletzt(self) -> bool:
        return any(t.verletzt for t in self.toepfe)

    @property
    def problem(self) -> bool:
        return self.eingetragen and self.verletzt

    def als_dict(self) -> dict:
        return {
            "geprueft_am": self.geprueft_am.isoformat(),
            "haushaltsjahr": self.haushaltsjahr,
            "eingetragen": self.eingetragen,
            "unvollstaendig": self.unvollstaendig,
            "verletzt": self.verletzt,
            "toepfe": [
                asdict(t) | {"zusagen_eur": t.zusagen_eur, "ueberschuss_eur": t.ueberschuss_eur,
                             "verletzt": t.verletzt}
                for t in self.toepfe
            ],
        }


def rechnen(
    *, lagen: dict, offen_eur: dict[str, float], topf_eur: dict[str, float],
    geprueft_am: datetime, haushaltsjahr: int, unvollstaendig: int = 0,
) -> Pruefung:
    """Aus den Bremslagen (`haushalt.bremslagen`), den offenen Guthaben und den Topfständen."""
    if not all(b.eingetragen for b in lagen.values()):
        return Pruefung(geprueft_am, haushaltsjahr, False, unvollstaendig=unvollstaendig)
    toepfe = [
        TopfPruefung(
            topf=t, posten_eur=round(b.posten_eur, 2), verbraucht_eur=b.verbraucht_eur,
            offen_eur=round(offen_eur.get(t, 0.0), 2), ausstehend_eur=b.ausstehend_eur,
            topf_eur=round(topf_eur.get(t, 0.0), 2),
        )
        for t, b in lagen.items()
    ]
    return Pruefung(geprueft_am, haushaltsjahr, True, toepfe, unvollstaendig)


def schreibe(verzeichnis: Path, pruefung: Pruefung) -> Path:
    """Atomar, lesbar für andere Dienste (wie `laeufe.schreibe_status`)."""
    verzeichnis.mkdir(parents=True, exist_ok=True)
    ziel = verzeichnis / DATEI
    fd, tmp = tempfile.mkstemp(dir=verzeichnis, prefix=".budget_invariante.", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(pruefung.als_dict(), f, ensure_ascii=False, indent=1)
    os.chmod(tmp, 0o644)
    os.replace(tmp, ziel)
    return ziel


def lies(verzeichnis: Path) -> Optional[Pruefung]:
    """Der letzte Stand, oder None (noch nie geprüft, unlesbar)."""
    try:
        d = json.loads((verzeichnis / DATEI).read_text(encoding="utf-8"))
        return Pruefung(
            geprueft_am=datetime.fromisoformat(d["geprueft_am"]),
            haushaltsjahr=int(d["haushaltsjahr"]),
            eingetragen=bool(d["eingetragen"]),
            unvollstaendig=int(d.get("unvollstaendig", 0)),
            toepfe=[
                TopfPruefung(**{k: t[k] for k in (
                    "topf", "posten_eur", "verbraucht_eur", "offen_eur", "ausstehend_eur", "topf_eur",
                )})
                for t in d.get("toepfe") or []
            ],
        )
    except (OSError, ValueError, KeyError, TypeError):
        return None


def aktuell() -> Optional[Pruefung]:
    from app.betrieb.laeufe import status_verzeichnis

    return lies(status_verzeichnis())


TOPF_NAME = {"schueler": "Schüler:innen (mit System)", "lehrkraefte": "Lehrkräfte"}


def mailabsatz(p: Pruefung) -> list[str]:
    """Absatz für die Betriebsmail — nur Summen, keine Personen."""
    zeilen = [f"Budget: Die Zusagen übersteigen den Haushaltsansatz {p.haushaltsjahr} "
              f"(Prüfung vom {p.geprueft_am.astimezone().strftime('%d.%m.%Y %H:%M')})."]
    for t in p.toepfe:
        if t.verletzt:
            zeilen.append(
                f"  {TOPF_NAME.get(t.topf, t.topf)}: {_eur(t.zusagen_eur)} zugesagt, Posten "
                f"{_eur(t.posten_eur)} — {_eur(t.ueberschuss_eur)} darüber."
            )
    zeilen.append("  Ursachen können Zuschläge, Reserve, Wochenbeträge oder mehr Konten sein; "
                  "Einzelheiten unter /budget.")
    return zeilen + [""]


def _eur(x: float) -> str:
    return f"{x:,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".")
