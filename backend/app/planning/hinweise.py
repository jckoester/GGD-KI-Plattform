"""Hinweise aus dem Stundenplan-Abgleich, die in der Planung noch offen sind (Schritt 5).

Keine eigene Tabelle und nichts Gespeichertes: Die Hinweise ergeben sich aus dem Zustand
der Termine. Erledigt die Lehrkraft etwas — Inhalte verschoben, Folge geklärt, Termin
geprüft —, verschwindet der Hinweis von selbst. So kann nichts veralten.

Berücksichtigt werden nur Termine, die der Abgleich geschrieben hat (`source='import'`).
Was die Lehrkraft selbst eingetragen hat, zeigt der Planer ohnehin. Ausnahme: der Zieltermin
einer zurückgenommenen Verlegung (`zurueckgenommen_von_slot_id`) — er kann eine Stunde des
Wochenmusters sein.

Die Plattform benachrichtigt niemanden (Plan, Grundsatz 3). Die Liste erscheint nur im
Planer der Gruppe.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Iterable
from uuid import UUID

from app.planning import ausfall as ausfall_modul
from app.planning.jetzt import NICHT_GEHALTEN

AUSFALL_OFFEN = "ausfall_offen"
VERLEGUNG_OFFEN = "verlegung_offen"
VERLEGUNG_OHNE_ZIEL = "verlegung_ohne_ziel"
ZURUECKGENOMMEN = "zurueckgenommen"
VERLEGUNG_ZURUECKGENOMMEN = "verlegung_zurueckgenommen"


@dataclass(frozen=True)
class Stundenplanhinweis:
    art: str
    slot_id: UUID
    datum: date
    start_period: int
    text: str
    ziel_id: UUID | None = None
    ziel_datum: date | None = None
    ziel_start_period: int | None = None
    # Nur bei `verlegung_zurueckgenommen`; `ziel_*` ist dort der Ursprung, wohin der Stoff
    # zurückgehört.
    zurueck_moeglich: bool = False
    bleiben_moeglich: bool = False


def _tag(d: date) -> str:
    return f"{d.day}.{d.month}."


def stundenplan_hinweise(slots: Iterable) -> list[Stundenplanhinweis]:
    """Was der Abgleich gemeldet hat und die Planung noch offen lässt.

    `slots` sind die Termine **einer** Gruppe (ORM-Objekte oder Attrappen mit denselben
    Feldern wie `LessonSlot`).
    """
    slots = list(slots)
    nach_id = {s.id: s for s in slots}
    hinweise: list[Stundenplanhinweis] = []

    for s in sorted(slots, key=lambda s: (s.date, s.start_period or 0)):
        inhalt = ausfall_modul.hat_inhalt(s)
        basis = dict(slot_id=s.id, datum=s.date, start_period=s.start_period or 0)

        if getattr(s, "zurueckgenommen_von_slot_id", None) is not None:
            if inhalt:
                hinweise.append(_zurueckgenommene_verlegung(s, nach_id, basis))
            continue

        if s.source != "import":
            continue

        if s.kategorie == "ausfall" and s.anpassung_noetig and inhalt:
            hinweise.append(Stundenplanhinweis(
                art=AUSFALL_OFFEN,
                text="Der Stundenplan meldet einen Ausfall. Die Stunde hatte Inhalte: "
                     "entfallen lassen, verschieben oder umplanen.",
                **basis,
            ))

        elif s.kategorie == "verlegt":
            ziel = nach_id.get(s.verlegt_auf_slot_id)
            if ziel is None:
                hinweise.append(Stundenplanhinweis(
                    art=VERLEGUNG_OHNE_ZIEL,
                    text="Der Stundenplan meldet eine Verlegung, der Zieltermin liegt aber nicht "
                         "in der Planung.",
                    **basis,
                ))
            elif (inhalt and not s.verlegung_geprueft and not ausfall_modul.hat_inhalt(ziel)
                  and ziel.kategorie not in NICHT_GEHALTEN):
                hinweise.append(Stundenplanhinweis(
                    art=VERLEGUNG_OFFEN,
                    text=f"Verlegt auf {_tag(ziel.date)}, {ziel.start_period}. Stunde. "
                         "Die Inhalte stehen noch hier.",
                    ziel_id=ziel.id,
                    ziel_datum=ziel.date,
                    ziel_start_period=ziel.start_period,
                    **basis,
                ))

        elif s.kategorie == "unterricht" and s.anpassung_noetig and inhalt:
            hinweise.append(Stundenplanhinweis(
                art=ZURUECKGENOMMEN,
                text="Der Stundenplan hat eine frühere Meldung zurückgenommen. Bitte prüfen, "
                     "ob der Inhalt noch stimmt.",
                **basis,
            ))

    return hinweise


def _zurueckgenommene_verlegung(s, nach_id: dict, basis: dict) -> Stundenplanhinweis:
    """Der Stundenplan hat eine Verlegung zurückgenommen; der Stoff liegt noch am Zieltermin.

    Zurückschieben geht nur auf einen Ursprung, der wieder stattfindet und leer ist.
    Stehenlassen nur, wenn der Zieltermin eine echte Stunde des Wochenmusters ist — einen
    Termin, den nur die Verlegung erzeugt hat, kennt der Stundenplan nicht mehr.
    """
    ursprung = nach_id.get(s.zurueckgenommen_von_slot_id)
    bleiben = s.source == "pattern"
    if ursprung is None:
        return Stundenplanhinweis(
            art=VERLEGUNG_ZURUECKGENOMMEN,
            text="Der Stundenplan hat die Verlegung auf diesen Termin zurückgenommen. "
                 "Die Inhalte stehen noch hier.",
            bleiben_moeglich=bleiben,
            **basis,
        )
    zurueck = (ursprung.kategorie not in NICHT_GEHALTEN
               and not ausfall_modul.hat_inhalt(ursprung))
    text = (f"Der Stundenplan hat die Verlegung zurückgenommen. Die Stunde findet wieder am "
            f"{_tag(ursprung.date)}, {ursprung.start_period}. Stunde statt; die Inhalte stehen "
            "noch hier.")
    if not zurueck:
        text += " Dort ist inzwischen anderes geplant."
    return Stundenplanhinweis(
        art=VERLEGUNG_ZURUECKGENOMMEN,
        text=text,
        ziel_id=ursprung.id,
        ziel_datum=ursprung.date,
        ziel_start_period=ursprung.start_period,
        zurueck_moeglich=zurueck,
        bleiben_moeglich=bleiben,
        **basis,
    )
