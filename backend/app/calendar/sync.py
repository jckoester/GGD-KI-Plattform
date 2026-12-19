"""Entfall und Vertretung in die Jahresplanung übernehmen (UP-8, Schritt 8).

Der Abgleich ist **zweistufig**: `plan_sync` rechnet aus, was zu tun wäre — ohne
Datenbank, ohne Seiteneffekt; `apply_sync` führt es aus. Das erlaubt eine Vorschau vor dem
Schreiben und macht die Regeln prüfbar, ohne eine Datenbank aufzusetzen.

**Der Sync ändert Kategorien, keine Inhalte.** Thema, verknüpfte Unterrichtseinheit und
Stunde bleiben unangetastet — was aus einer ausgefallenen Stunde wird, entscheidet die
Lehrkraft im Verschiebe-Dialog aus UP-6. Drei Grenzen sichern das ab:

1. **`pinned` und `source='manual'` werden nie geändert**, nur gemeldet.
2. **Die Notiz wird nur ersetzt, wenn sie vom Import stammt** — erkennbar am Marker.
   Selbstgeschriebene Notizen bleiben, auch wenn sie im Weg stehen.
3. **Ohne passenden Slot wird einer angelegt** — seit dem 22.09.2026, vorher nicht.

   Die alte Regel lautete: „Eine Stunde, für die die Planung keinen Slot kennt, ist eine
   Abweichung — sie wird gemeldet, nicht stillschweigend behoben." Sie hielt der Praxis
   nicht stand. Beobachtet an einer echten Verlegung: Die Hälfte einer Doppelstunde
   wanderte auf einen Termin, an dem die Gruppe sonst keinen Unterricht hat. Der Entfall
   am Ursprung **wurde** geschrieben, der Termin am Ziel nicht — die Planung verlor eine
   Stunde und bekam keine zurück. Als Hinweis gemeint, wirkte es wie stiller Verlust.

   Angelegt wird ein leerer Termin mit `source='import'`; er überlebt damit den
   Neuaufbau eines Halbjahres. **Inhalt verschiebt der Abgleich weiterhin nicht** — er
   stellt nur den Termin bereit, auf den der Verschiebe-Dialog zeigen kann. Alles
   andere wäre ein Automatismus an der Planung, und die gehört der Lehrkraft (Regel 1).

4. **Nicht in einem vorläufigen Halbjahr** (BT, 01.12.2026). Trägt die Gruppe im Halbjahr der
   Stunde vorläufige Slots, wird nichts angelegt, sondern einmal je Gruppe gemeldet: Das
   Halbjahr ist neu zu erzeugen. Sonst stünden zum Halbjahreswechsel leere Termine des neuen
   Stundenplans neben den vorläufigen aus dem alten Raster — und weil Import-Slots den
   Neuaufbau überleben, belegten sie dort Termine und schoben die umgehängte Planung um
   Wochen nach hinten. Kategorien ändert der Abgleich dort weiter: Entfall an einer Stelle,
   die gleich bleibt, ist richtig.

⚠️ **Ein Slot kann mehrere Stunden überspannen.** Der Generator legt eine Doppelstunde
als **eine** Zeile mit `periods=2` an, der Abgleich prüft aber Stunde für Stunde. Ein
Termin gilt deshalb als abgedeckt, wenn ein Slot ihn **überspannt** — nicht nur, wenn
einer dort beginnt. Ohne diese Regel meldete der Abgleich für die zweite Hälfte jeder
Doppelstunde „kein Slot" (bis 22.09.2026 tat er das), und seit Punkt 3 entstünde dort
ein Phantom-Termin.
"""
from __future__ import annotations

import logging
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date

from app.calendar.base import SLOT_CATEGORY, Lesson, LessonState

logger = logging.getLogger(__name__)

# Präfix der vom Import geschriebenen Notizen. Nur was damit beginnt, wird überschrieben —
# so bleibt eine selbstgeschriebene Notiz erhalten und der Import trotzdem idempotent.
NOTIZ_MARKER = "[Stundenplan]"

# Wie ein Zustand in Hinweisen heißt — seit der Vorschau (F, 0.80) lesen Lehrkräfte sie. Bis
# dahin stand dort der Wert der Aufzählung („meldet cancelled“).
_ZUSTAND = {
    LessonState.REGULAR: "Unterricht",
    LessonState.EXAM: "Prüfung",
    LessonState.CANCELLED: "Entfall",
    LessonState.SUBSTITUTION: "Vertretung",
    LessonState.SHIFTED: "Verlegung",
}

# Ab wie vielen ausgefallenen Stunden an einem Tag zusammengefasst gemeldet wird. Zwei
# Ausfälle sind zwei Ereignisse; ab drei ist es erkennbar ein Tag, an dem etwas anderes
# stattfand (Wandertag, Projekttag) — und sechs Einzelmeldungen wären dann nur Lärm.
_TAGESMELDUNG_AB = 3


@dataclass(frozen=True)
class SlotChange:
    """Eine Änderung an genau einem Slot."""

    slot_id: object
    group_id: int
    datum: date
    start_period: int
    von_kategorie: str
    nach_kategorie: str
    anpassung_noetig: bool
    notiz: str | None
    external_uid: str | None
    # Verlegung (Päckchen F, Schritt 2): Ist dieser Slot der Ursprung einer Verlegung, steht
    # hier die Position des Ziels `(group_id, datum, start_period)`. `verknuepft` sagt, ob
    # die Verbindung in der Datenbank schon stimmt. `loese_verlegung` hebt eine Verlegung
    # auf, die der Stundenplan zurückgenommen hat.
    verlegt_nach: tuple | None = None
    verknuepft: bool = False
    loese_verlegung: bool = False
    # Ob an der Stunde etwas geplant ist — nur für die Übersicht nach dem Abgleich.
    # `anpassung_noetig` sagt das nicht: Es steht bei jedem Ausfall und jeder Vertretung.
    hat_inhalt: bool = False

    @property
    def wirkt(self) -> bool:
        """Ob sich überhaupt etwas ändert — sonst ist der Schreibvorgang überflüssig."""
        return (
            self.von_kategorie != self.nach_kategorie
            or self.notiz is not None
            or self.loese_verlegung
            or (self.verlegt_nach is not None and not self.verknuepft)
        )


@dataclass(frozen=True)
class SyncConflict:
    """Etwas, das der Sync **nicht** angefasst hat, und warum."""

    datum: date
    start_period: int | None
    grund: str            # 'pinned' | 'manual' | 'kein_slot' | 'eigener_ausfall'
    beschreibung: str
    # Für die Vorschau (F, 0.80): Ohne Gruppe ist „Di 08.12., 3. Std.“ bei mehreren Gruppen
    # nicht zuzuordnen. Mit Vorgabe, damit vorhandene Aufrufe weiter passen.
    group_id: int | None = None
    # Für die Übersicht nach dem Abgleich (F, Schritt 8): welcher Termin, damit „Termin
    # entsperren“ ihn trifft, und was der Stundenplan dort meldet — in Worten.
    slot_id: object | None = None
    stundenplan: str | None = None


@dataclass(frozen=True)
class ShiftSuggestion:
    """Eine Verlegung, als Vorschlag für den Verschiebe-Dialog aus UP-6 (Schritt 9).

    **Ein Paar ergibt genau einen Vorschlag.** Eine Verlegung steht zweimal in den Daten:
    am Ursprung als `CANCEL` (`isSource = true`), am Ziel als `SHIFT` (`isSource = false`),
    beide mit derselben `lessonId`. Anker ist die **Ursprungsseite** — die Zielseite ist
    bereits das Ergebnis; sie erneut zum Verlegen anzubieten hieße, eine erledigte
    Entscheidung noch einmal zu stellen.
    """

    group_id: int
    slot_id: object | None        # Ursprungs-Slot, falls die Planung ihn kennt
    von_datum: date
    von_stunde: int
    nach_datum: date
    nach_stunde: int | None
    periods: int = 1
    external_uid: str | None = None

    @property
    def rueckwaerts(self) -> bool:
        """Ob die Stunde vorgezogen wurde — kommt vor (beobachtet: 09.07. → 06.07.)."""
        return self.nach_datum < self.von_datum


@dataclass(frozen=True)
class NeuerSlot:
    """Ein Termin, den der Stundenplan kennt und die Planung nicht.

    Entsteht vor allem bei Verlegungen auf einen Tag außerhalb des Wochenmusters. Er wird
    **leer** angelegt — den Inhalt bringt, wenn überhaupt, die Lehrkraft über den
    Verschiebe-Dialog mit.
    """

    group_id: int
    datum: date
    start_period: int
    kategorie: str
    notiz: str | None
    external_uid: str | None
    # Ist der neue Termin der Ursprung einer Verlegung, die Position des Ziels (siehe
    # `SlotChange.verlegt_nach`).
    verlegt_nach: tuple | None = None


@dataclass(frozen=True)
class NeuErzeugen:
    """Eine Gruppe, deren vorläufiges Halbjahr der Stundenplan nicht mehr trägt (BT).

    Statt Termine anzulegen, meldet der Abgleich die Gruppe einmal — `stunden` zählt die
    Stunden des Stundenplans ohne Termin, `ab` die erste davon.
    """

    group_id: int
    halbjahr: int | None
    stunden: int
    ab: date


@dataclass
class SyncPlan:
    changes: list[SlotChange] = field(default_factory=list)
    conflicts: list[SyncConflict] = field(default_factory=list)
    verlegungen: list[ShiftSuggestion] = field(default_factory=list)
    anzulegende: list[NeuerSlot] = field(default_factory=list)
    neu_erzeugen: list[NeuErzeugen] = field(default_factory=list)
    # Eigene Gruppen, die der Stundenplan nach dem Halbjahreswechsel nicht mehr nennt (BT).
    # Füllt der Router (`_beenden_vorschlaege`) — dafür braucht es die Datenbank.
    beenden_vorschlag: list[int] = field(default_factory=list)
    meldungen: list[str] = field(default_factory=list)

    @property
    def wirksame_changes(self) -> list[SlotChange]:
        return [c for c in self.changes if c.wirkt]


@dataclass(frozen=True)
class SlotRef:
    """Der Ausschnitt eines `lesson_slots`-Eintrags, den der Abgleich braucht."""

    id: object
    group_id: int
    datum: date
    start_period: int
    kategorie: str
    pinned: bool
    source: str
    note: str | None
    # Wer den Ausfall gesetzt hat (Alembic 0075). Ist es nicht der Stundenplan, darf der
    # Abgleich die **Kategorie** nicht überschreiben — die Notiz schon.
    ausfall_herkunft: str | None = None
    # Ziel einer Verlegung, falls dieser Slot der Ursprung ist (Alembic 0126).
    verlegt_auf_slot_id: object | None = None
    # Ob die Lehrkraft an dem Termin schon etwas hinterlegt hat (Unterrichtseinheit,
    # Stunde oder Thema). Bei einer Rücknahme entscheidet das, ob ein Hinweis nötig ist.
    hat_inhalt: bool = False
    # Wie viele Stunden dieser Slot belegt. Eine Doppelstunde ist **eine** Zeile mit
    # `periods=2` — ohne diese Angabe hielte der Abgleich die zweite Hälfte für
    # ungedeckt.
    periods: int = 1


def _notiz_fuer(lesson: Lesson) -> str | None:
    """Die Notiz, die der Import setzen würde — oder None, wenn keine nötig ist."""
    if lesson.covered_by:
        return f"{NOTIZ_MARKER} Vertreten durch {lesson.covered_by}"
    return None


def eigener_teil(notiz: str | None) -> str:
    """Was von der Notiz der Lehrkraft gehört — alles außer den Importzeilen.

    ⚠️ **Das Feld hat zwei Eigentümer** (entschieden 24.09.2026). Bis dahin galt
    „alles oder nichts": War eine fremde Notiz da, schrieb der Abgleich gar nichts und
    meldete `fremde_notiz`. Die Begründung war richtig — eine selbstgeschriebene Notiz zu
    überschreiben wäre Datenverlust, den niemand bemerkt —, die Antwort darauf zu grob:
    Sie schützte den eigenen Text und verlor den Vertretungshinweis.

    Jan, 24.09.2026: „Es muss sichergestellt sein, dass ein Stundenplansync … die Notiz
    nicht überschreibt sondern nur ergänzt."

    **Mehrere Importzeilen werden alle entfernt.** Nicht aus Vorsicht: Vor dieser Regel
    konnte eine zweite entstehen, und eine Fassung, die nur die erste kennt, ließe die
    übrigen für immer stehen.
    """
    zeilen = (notiz or "").splitlines()
    behalten = [z for z in zeilen if not z.lstrip().startswith(NOTIZ_MARKER)]
    return "\n".join(behalten).strip()


def mit_importzeile(vorhanden: str | None, importzeile: str | None) -> str | None:
    """Die Notiz, wie der Abgleich sie hinterlässt: eigener Text + höchstens eine Zeile.

    `importzeile is None` heißt: Der Stundenplan hat nichts (mehr) zu sagen — seine Zeile
    verschwindet, der eigene Text bleibt.

    Idempotent: Ein zweiter Lauf mit derselben Zeile ergibt dasselbe Ergebnis. Ohne diese
    Eigenschaft wüchse die Notiz bei jedem Abgleich.

    Beispiele stehen als Tests in `tests/unit/test_calendar_sync.py` — als Doctest
    ließe sich der Zeilenumbruch im Ergebnis nicht lesbar darstellen.
    """
    eigen = eigener_teil(vorhanden)
    if importzeile is None:
        return eigen or None
    return f"{eigen}\n{importzeile}" if eigen else importzeile


def importzeile(notiz: str | None) -> str | None:
    """Die Zeile, die dem Abgleich gehört — oder ``None``."""
    for z in (notiz or "").splitlines():
        if z.lstrip().startswith(NOTIZ_MARKER):
            return z.strip()
    return None


def mit_eigenem_text(vorhanden: str | None, text: str | None) -> str | None:
    """Die Gegenrichtung zu :func:`mit_importzeile`: eigenen Text setzen, Importzeile behalten.

    ⚠️ **Dasselbe Feld, zwei Eigentümer.** Wer hier eine Notiz der Lehrkraft schreibt,
    darf die `[Stundenplan]`-Zeile nicht mitnehmen — sie ist die Auskunft der Schule und
    kommt beim nächsten Abgleich ohnehin wieder. Die beiden Funktionen sind bewusst
    Nachbarn: Wer die eine ändert, sieht die andere.
    """
    zeile = importzeile(vorhanden)
    eigen = (text or "").strip()
    if not zeile:
        return eigen or None
    return f"{eigen}\n{zeile}" if eigen else zeile


def plan_sync(
    lessons: list[tuple[int, Lesson]],
    slots: list[SlotRef],
    *,
    zeitraum: tuple[date, date] | None = None,
    vorlaeufig: set[tuple[int, int]] | frozenset = frozenset(),
    halbjahreswechsel: date | None = None,
) -> SyncPlan:
    """Was der Abgleich ändern würde. Keine Datenbank, kein Seiteneffekt.

    `lessons` sind Paare aus `groups.id` und Stunde — die Zuordnung trifft Schritt 7.
    `zeitraum` begrenzt auf die tatsächlich abgerufenen Tage: Ein Slot außerhalb wurde
    nicht geprüft und darf deshalb auch nicht geändert werden.

    `vorlaeufig` nennt die Paare `(group_id, halbjahr)` mit vorläufigen Slots — im **ganzen**
    Halbjahr, nicht nur im Abrufzeitraum (Regel 4 im Modulkopf). Das Halbjahr einer Stunde
    folgt aus `halbjahreswechsel`; fehlt er, zählt jede vorläufige Gruppe.
    """
    plan = SyncPlan()

    def ist_vorlaeufig(group_id: int, datum: date) -> tuple[bool, int | None]:
        if halbjahreswechsel is None:
            return any(g == group_id for g, _ in vorlaeufig), None
        hj = 1 if datum < halbjahreswechsel else 2
        return (group_id, hj) in vorlaeufig, hj

    # (group_id, halbjahr) → [Anzahl, erstes Datum]
    neu_erzeugen: dict[tuple[int, int | None], list] = {}
    # Jede belegte Stunde zeigt auf ihren Slot — eine Doppelstunde also zweimal auf
    # dieselbe Zeile. Ohne das hielte der Abgleich ihre zweite Hälfte für ungedeckt.
    nach_position = {
        (s.group_id, s.datum, s.start_period + versatz): s
        for s in slots
        for versatz in range(max(1, s.periods))
    }
    # Welche Gruppen für diesen Zeitraum überhaupt eine Planung haben.
    mit_planung = {s.group_id for s in slots}
    # Ein Slot wird **einmal** geändert, auch wenn mehrere Stunden auf ihn zeigen. Bei
    # einer Doppelstunde tun sie das (beide Hälften, eine Zeile mit `periods=2`) — ohne
    # diese Sperre stünde dieselbe Änderung zweimal im Plan und dieselbe Meldung zweimal
    # auf dem Bildschirm.
    behandelte_slots: set = set()
    gesehen: set[tuple[int, date, int]] = set()

    for group_id, lesson in lessons:
        if not lesson.creates_slot or lesson.start_period is None:
            continue
        if zeitraum and not (zeitraum[0] <= lesson.date <= zeitraum[1]):
            continue

        ziel = SLOT_CATEGORY.get(lesson.state)
        if ziel is None:
            continue

        # Verlegung, Ursprungsseite (Päckchen F, Schritt 2). Der Ursprung ist nicht
        # ausgefallen, die Stunde findet am Zieltermin statt: eigene Kategorie `verlegt`,
        # verknüpft mit dem Ziel und ohne Umplanungsbedarf.
        info = lesson.reschedule
        ist_ursprung = (
            info is not None and info.is_source and info.start_period is not None
        )
        if ist_ursprung and lesson.state == LessonState.CANCELLED:
            ziel = "verlegt"

        for versatz in range(max(1, lesson.periods)):
            position = (group_id, lesson.date, lesson.start_period + versatz)
            if position in gesehen:
                continue
            gesehen.add(position)
            slot = nach_position.get(position)
            # Pro Stunde neu aus dem Stundenplan: Eine Überschreibung durch die eigene
            # Ausfall-Regel (unten) gilt nur für diesen Slot, nicht für die nächste Stunde.
            ziel_hier = ziel
            verlegt_nach = (
                (group_id, info.date, info.start_period + versatz)
                if ziel_hier == "verlegt" and ist_ursprung
                else None
            )

            if slot is None:
                # Kein Slot an dieser Stelle: Der Stundenplan kennt hier Unterricht, die
                # Planung nicht. Seit dem 22.09.2026 wird er **angelegt** statt nur
                # gemeldet — sonst verlöre eine Verlegung die Stunde (siehe Modulkopf,
                # Regel 3). Leer: Den Inhalt bringt die Lehrkraft über den
                # Verschiebe-Dialog mit, wenn sie es will.
                if group_id not in mit_planung:
                    # ⚠️ **Die Gruppe hat gar keine Planung.** Dann ist nicht ein Termin
                    # zu ergänzen, sondern das Wochenmuster einzurichten — aus dem
                    # Stundenplan hier ein ganzes Halbjahr anzulegen ginge am
                    # eigentlichen Schritt vorbei und erzeugte Termine, die niemand
                    # bestellt hat. Es bleibt bei der Meldung; die Oberfläche führt
                    # daraus zur Einrichtung (`fehlendesRaster`).
                    plan.conflicts.append(
                        SyncConflict(
                            group_id=group_id,
                            datum=lesson.date,
                            start_period=lesson.start_period + versatz,
                            grund="kein_slot",
                        stundenplan=_ZUSTAND.get(lesson.state, lesson.state.value),
                            beschreibung=(
                                "Für diese Gruppe ist noch keine Planung angelegt — "
                                "zuerst das Wochenmuster einrichten."
                            ),
                        )
                    )
                    continue

                vorl, hj = ist_vorlaeufig(group_id, lesson.date)
                if vorl:
                    # Regel 4: kein Termin neben den vorläufigen — nur zählen und melden.
                    eintrag = neu_erzeugen.setdefault((group_id, hj), [0, lesson.date])
                    eintrag[0] += 1
                    eintrag[1] = min(eintrag[1], lesson.date)
                    continue

                plan.anzulegende.append(
                    NeuerSlot(
                        group_id=group_id,
                        datum=lesson.date,
                        start_period=lesson.start_period + versatz,
                        kategorie=ziel_hier,
                        notiz=_notiz_fuer(lesson),
                        external_uid=lesson.external_uid,
                        verlegt_nach=verlegt_nach,
                    )
                )
                continue

            if slot.pinned or slot.source == "manual":
                grund = "pinned" if slot.pinned else "manual"
                warum = "festgehalten" if slot.pinned else "von Hand gesetzt"
                plan.conflicts.append(
                    SyncConflict(
                        group_id=group_id,
                        datum=slot.datum,
                        start_period=slot.start_period,
                        grund=grund,
                        slot_id=slot.id,
                        stundenplan=_ZUSTAND.get(lesson.state, lesson.state.value),
                        beschreibung=(
                            f"Termin ist {warum} — der Stundenplan meldet "
                            f"{_ZUSTAND.get(lesson.state, lesson.state.value)}, "
                            "geändert wurde nichts."
                        ),
                    )
                )
                continue

            if slot.id in behandelte_slots:
                continue
            behandelte_slots.add(slot.id)

            # ⚠️ **Ein selbst eingetragener Ausfall gehört der Lehrkraft.**
            #
            # Dieselbe Regel wie bei `group_memberships.herkunft` (Paket 1): Ein
            # automatischer Lauf überschreibt nur, was er selbst gesetzt haben könnte.
            # Ohne sie wäre eine eingetragene Fortbildung beim nächsten Abgleich wieder
            # gewöhnlicher Unterricht — lautlos.
            #
            # **Nur die Kategorie ist geschützt, nicht der Slot.** Genau der von Jan
            # beschriebene Ablauf hängt daran (24.09.2026): Die Lehrkraft trägt ihren
            # Ausfall ein, Tage später meldet der Stundenplan denselben Ausfall mit
            # Vertretungsangabe. Die soll **ankommen**, als eigene Zeile neben der
            # Notiz der Lehrkraft.
            eigener_ausfall = (
                slot.kategorie == "ausfall"
                and slot.ausfall_herkunft in ("eigen", "assistent")
            )
            if eigener_ausfall and ziel_hier != slot.kategorie:
                plan.conflicts.append(
                    SyncConflict(
                        group_id=group_id,
                        datum=slot.datum,
                        start_period=slot.start_period,
                        grund="eigener_ausfall",
                        slot_id=slot.id,
                        stundenplan=_ZUSTAND.get(lesson.state, lesson.state.value),
                        beschreibung=(
                            "Selbst eingetragener Ausfall — der Stundenplan meldet "
                            f"{_ZUSTAND.get(lesson.state, lesson.state.value)}, "
                            "die Kategorie blieb unverändert."
                        ),
                    )
                )
                ziel_hier = slot.kategorie
                verlegt_nach = None

            # Rücknahme: Der Stundenplan hat einen Ausfall oder eine Verlegung wieder
            # zurückgenommen. Die Kategorie folgt ihm. Hat die Lehrkraft am Termin schon
            # etwas hinterlegt, bleibt das Ergebnis zu prüfen — das sagt der Hinweis.
            zurueckgenommen = slot.kategorie in ("ausfall", "verlegt") and ziel_hier not in (
                "ausfall",
                "verlegt",
            )
            if zurueckgenommen and slot.hat_inhalt:
                plan.conflicts.append(
                    SyncConflict(
                        group_id=group_id,
                        datum=slot.datum,
                        start_period=slot.start_period,
                        grund="zurueckgenommen_mit_inhalt",
                        slot_id=slot.id,
                        stundenplan=_ZUSTAND.get(lesson.state, lesson.state.value),
                        beschreibung=(
                            "Der Stundenplan hat die frühere Meldung zurückgenommen — "
                            f"jetzt {_ZUSTAND.get(lesson.state, lesson.state.value)}. "
                            "Der Termin hat Inhalt; bitte prüfen, ob er noch stimmt."
                        ),
                    )
                )

            # Verknüpfung der Verlegung: stimmt sie schon, ist nichts zu schreiben.
            verknuepft = False
            if verlegt_nach is not None:
                ziel_slot = nach_position.get(verlegt_nach)
                if ziel_slot is not None:
                    verknuepft = slot.verlegt_auf_slot_id == ziel_slot.id
                else:
                    verknuepft = slot.verlegt_auf_slot_id is not None

            notiz = _notiz_fuer(lesson)
            # Der eigene Text bleibt, die Importzeile wird ersetzt (siehe
            # `mit_importzeile`). Bis zum 24.09.2026 übersprang der Abgleich hier und
            # meldete `fremde_notiz` — das schützte den eigenen Text und verlor den
            # Vertretungshinweis.
            neue_notiz = mit_importzeile(slot.note, notiz)
            notiz = neue_notiz if neue_notiz != slot.note else None

            plan.changes.append(
                SlotChange(
                    slot_id=slot.id,
                    group_id=group_id,
                    datum=slot.datum,
                    start_period=slot.start_period,
                    von_kategorie=slot.kategorie,
                    nach_kategorie=ziel_hier,
                    # Der Kern der Begriffsklärung (§2.1): Ausfall UND Vertretung lassen
                    # das Stundenziel offen — beides fordert Umplanung an. Eine Verlegung
                    # am Ursprung nicht: Die Stunde wird am Ziel gehalten.
                    # Rücknahme mit Inhalt (Szenario 4) bleibt offen, bis die Lehrkraft den
                    # Termin geprüft hat: Die Hinweisliste im Planer liest genau dieses Feld.
                    anpassung_noetig=(
                        (not lesson.delivers_planned_content and ziel_hier != "verlegt")
                        or (zurueckgenommen and slot.hat_inhalt)
                    ),
                    notiz=notiz,
                    external_uid=lesson.external_uid,
                    verlegt_nach=verlegt_nach,
                    verknuepft=verknuepft,
                    loese_verlegung=slot.kategorie == "verlegt" and ziel_hier != "verlegt",
                    hat_inhalt=slot.hat_inhalt,
                )
            )

    plan.verlegungen = _verlegungen(lessons, nach_position, zeitraum)
    plan.neu_erzeugen = [
        NeuErzeugen(group_id=g, halbjahr=hj, stunden=n, ab=ab)
        for (g, hj), (n, ab) in sorted(neu_erzeugen.items(), key=lambda e: (e[0][0], e[1][1]))
    ]
    plan.meldungen = (
        _meldungen(plan.wirksame_changes)
        + _verlegungsmeldungen(plan.verlegungen)
        + _anlagemeldungen(plan.anzulegende)
        + _neuerzeugen_meldungen(plan.neu_erzeugen)
    )
    return plan


def _verlegungen(
    lessons: list[tuple[int, Lesson]],
    nach_position: dict,
    zeitraum: tuple[date, date] | None,
) -> list[ShiftSuggestion]:
    """Verlegungen als Vorschläge — einer je Paar, Blöcke zusammengefasst.

    Zwei Filter machen die Liste brauchbar:

    * **Nur die Ursprungsseite** (`is_source`). Die Zielseite trägt dieselbe Information
      spiegelverkehrt; beide zu melden ergäbe doppelte Vorschläge, von denen einer in die
      falsche Richtung zeigt.
    * **Aufeinanderfolgende Stunden derselben Verlegung werden gebündelt.** Beobachtet:
      Eine Doppelstunde wurde als zwei `CANCEL`-Einträge (15:40 und 16:25) mit je eigenem
      `rescheduleInfo` verlegt. Zwei Vorschläge dafür wären zwei Entscheidungen für
      denselben Sachverhalt.
    """
    roh: list[ShiftSuggestion] = []
    for group_id, lesson in lessons:
        info = lesson.reschedule
        if info is None or not info.is_source or lesson.start_period is None:
            continue
        if zeitraum and not (zeitraum[0] <= lesson.date <= zeitraum[1]):
            continue
        slot = nach_position.get((group_id, lesson.date, lesson.start_period))
        roh.append(
            ShiftSuggestion(
                group_id=group_id,
                slot_id=slot.id if slot else None,
                von_datum=lesson.date,
                von_stunde=lesson.start_period,
                nach_datum=info.date,
                nach_stunde=info.start_period,
                periods=max(1, lesson.periods),
                external_uid=lesson.external_uid,
            )
        )

    # Bündeln: gleiche Verlegung (Gruppe, Reihe, Tagespaar), anschließende Stunden.
    roh.sort(key=lambda v: (v.group_id, v.external_uid or "", v.von_datum, v.von_stunde))
    gebuendelt: list[ShiftSuggestion] = []
    for vorschlag in roh:
        if gebuendelt:
            letzter = gebuendelt[-1]
            passt = (
                letzter.group_id == vorschlag.group_id
                and letzter.external_uid == vorschlag.external_uid
                and letzter.von_datum == vorschlag.von_datum
                and letzter.nach_datum == vorschlag.nach_datum
                and letzter.von_stunde + letzter.periods == vorschlag.von_stunde
            )
            if passt:
                gebuendelt[-1] = ShiftSuggestion(
                    group_id=letzter.group_id,
                    slot_id=letzter.slot_id,
                    von_datum=letzter.von_datum,
                    von_stunde=letzter.von_stunde,
                    nach_datum=letzter.nach_datum,
                    nach_stunde=letzter.nach_stunde,
                    periods=letzter.periods + vorschlag.periods,
                    external_uid=letzter.external_uid,
                )
                continue
        gebuendelt.append(vorschlag)
    gebuendelt.sort(key=lambda v: (v.von_datum, v.von_stunde))
    return gebuendelt


def _verlegungsmeldungen(verlegungen: list[ShiftSuggestion]) -> list[str]:
    meldungen = []
    for v in verlegungen:
        umfang = "Doppelstunde" if v.periods == 2 else f"{v.periods} Stunden"
        was = "Stunde" if v.periods == 1 else umfang
        ziel = f"{v.nach_datum}"
        if v.nach_stunde:
            ziel += f", {v.nach_stunde}. Stunde"
        richtung = "vorgezogen auf" if v.rueckwaerts else "verlegt auf"
        meldungen.append(
            f"{v.von_datum}, {v.von_stunde}. Stunde: {was} {richtung} {ziel}."
        )
    return meldungen


def _anlagemeldungen(neue: list[NeuerSlot]) -> list[str]:
    """Angelegte Termine gehören benannt — sie sind eine Änderung an der Planung."""
    if not neue:
        return []
    n = len(neue)
    tage = sorted({x.datum for x in neue})
    wo = f"am {tage[0]}" if len(tage) == 1 else f"an {len(tage)} Tagen"
    return [
        f"{n} {'Stunde' if n == 1 else 'Stunden'} {wo} neu angelegt — der Stundenplan "
        "kennt dort Unterricht, die Planung hatte noch keinen Termin."
    ]


def _neuerzeugen_meldungen(gruppen: list[NeuErzeugen]) -> list[str]:
    """Eine Meldung je Gruppe — ohne Namen; den kennt erst die Oberfläche (`group_id`)."""
    meldungen = []
    for g in gruppen:
        welches = f"{g.halbjahr}. Halbjahr" if g.halbjahr else "Halbjahr"
        meldungen.append(
            f"Neuer Stundenplan ab {g.ab}: {g.stunden} "
            f"{'Stunde liegt' if g.stunden == 1 else 'Stunden liegen'} nicht auf den vorläufigen "
            f"Terminen. Erzeuge das {welches} neu, dann wird deine Planung umgehängt."
        )
    return meldungen


def _meldungen(changes: list[SlotChange]) -> list[str]:
    """Menschenlesbare Zusammenfassung — Tage mit Vollausfall gebündelt.

    Ein Wandertag erzeugt sechs Ausfälle. Sechs Meldungen dazu sind kein Bericht, sondern
    eine Wand; die eine Aussage, die zählt, ist „an diesem Tag fand kein Unterricht statt".
    """
    ausfall_je_tag: dict[date, list[SlotChange]] = defaultdict(list)
    einzeln: list[SlotChange] = []
    for change in changes:
        if change.nach_kategorie == "ausfall":
            ausfall_je_tag[change.datum].append(change)
        else:
            einzeln.append(change)

    meldungen: list[str] = []
    for tag, gruppe in sorted(ausfall_je_tag.items()):
        if len(gruppe) >= _TAGESMELDUNG_AB:
            meldungen.append(
                f"{tag}: {len(gruppe)} Stunden fallen aus — vermutlich ein "
                f"unterrichtsfreier Tag."
            )
        else:
            meldungen.extend(
                f"{c.datum}, {c.start_period}. Stunde: Ausfall." for c in gruppe
            )
    for change in sorted(einzeln, key=lambda c: (c.datum, c.start_period)):
        beschreibung = {
            "vertretung": "wird vertreten (Aufsicht, kein Unterricht)",
            "unterricht": "findet statt",
            "pruefung": "Prüfung",
            "verlegt": "wird an einen anderen Termin verlegt",
        }.get(change.nach_kategorie, change.nach_kategorie)
        meldungen.append(
            f"{change.datum}, {change.start_period}. Stunde: {beschreibung}."
        )
    return meldungen


async def _zielterm_nach_stornierung(db, ziel, ursprung) -> int:
    """Räumt den Zieltermin einer zurückgenommenen Verlegung auf. Gibt 1 zurück, wenn er sich änderte.

    Leer und vom Abgleich angelegt: Er verschwindet. Mit Inhalt: Er merkt sich den Ursprung
    (`zurueckgenommen_von_slot_id`), damit der Hinweis „Verlegung zurückgenommen“ den Stoff
    zurückschieben kann. Die Herkunft bleibt, wie sie ist — an ihr erkennt die Oberfläche, ob
    der Termin eine echte Stunde des Wochenmusters ist.
    """
    from sqlalchemy import text

    zeile = (await db.execute(
        text("SELECT source, ue_node_id, stunde_node_id, thema FROM lesson_slots WHERE id = :id"),
        {"id": ziel},
    )).first()
    if zeile is None:
        return 0
    source, ue, stunde, thema = zeile
    if ue or stunde or (thema or "").strip():
        await db.execute(
            text("UPDATE lesson_slots SET anpassung_noetig = true,"
                 " zurueckgenommen_von_slot_id = :ursprung, updated_at = now() WHERE id = :id"),
            {"id": ziel, "ursprung": ursprung},
        )
        return 1
    if source != "import":
        return 0  # Musterslot: gehört dem Muster, nicht dem Abgleich.
    verweise = (await db.execute(
        text("SELECT count(*) FROM lesson_slots WHERE verlegt_auf_slot_id = :id"), {"id": ziel},
    )).scalar_one()
    if verweise:
        return 0
    await db.execute(text("DELETE FROM lesson_slots WHERE id = :id"), {"id": ziel})
    return 1


async def apply_sync(db, plan: SyncPlan) -> int:
    """Den Plan ausführen. Gibt die Zahl geänderter **und angelegter** Slots zurück.

    Geschrieben wird nur, was sich tatsächlich ändert — ein Sync ohne Neuigkeiten soll die
    `updated_at`-Zeitstempel nicht durchrütteln und keine Änderungshistorie erfinden.

    Angelegte Termine tragen `source='import'`. Das ist keine Formalie: Der Neuaufbau
    eines Halbjahres löscht nur Muster-Slots, ein importierter überlebt ihn also
    (`app/planning/slot_generator.py`). Ohne diese Herkunft wäre er beim nächsten
    „Stunden erzeugen" wieder weg. **Ausnahme seit BT:** Ist er noch leer und liegt auf
    einer Stunde des neuen Musters, ersetzt ihn der Neuaufbau wie einen Muster-Slot
    (`_ersetzbar`) — sonst belegte der Platzhalter einen Termin, auf den die umgehängte
    Planung gehört.
    """
    from sqlalchemy import text

    from app.planning.calendar import load_school_year

    geaendert = 0
    # Ziele zurückgenommener Verlegungen, vor dem Lösen gemerkt (siehe unten).
    aufgeloeste_ziele: list = []
    beruehrt = {c.slot_id for c in plan.wirksame_changes}
    for change in plan.wirksame_changes:
        felder = [
            "kategorie = :kategorie",
            "anpassung_noetig = :anpassung",
            "source = 'import'",
            "external_uid = :uid",
            "updated_at = now()",
        ]
        params = {
            "id": change.slot_id,
            "kategorie": change.nach_kategorie,
            "anpassung": change.anpassung_noetig,
            "uid": change.external_uid,
        }
        if change.notiz is not None:
            felder.append("note = :notiz")
            params["notiz"] = change.notiz
        if change.loese_verlegung:
            ziel = (await db.execute(
                text("SELECT verlegt_auf_slot_id FROM lesson_slots WHERE id = :id"),
                {"id": change.slot_id},
            )).scalar_one_or_none()
            if ziel is not None:
                aufgeloeste_ziele.append((ziel, change.slot_id))
            felder.append("verlegt_auf_slot_id = NULL")
            # Eine neue Verlegung auf demselben Termin beginnt ungeprüft.
            felder.append("verlegung_geprueft = false")
        await db.execute(
            text(f"UPDATE lesson_slots SET {', '.join(felder)} WHERE id = :id"), params
        )
        geaendert += 1
    # Der Stundenplan hat die Verlegung zurückgenommen. Ein Zieltermin, den er nicht mehr
    # braucht, verschwindet, wenn er leer ist und der Abgleich ihn angelegt hat. Trägt er
    # schon Inhalt (die Lehrkraft hat verschoben), meldet die Hinweisliste ihn.
    for ziel, ursprung in aufgeloeste_ziele:
        if ziel not in beruehrt:
            geaendert += await _zielterm_nach_stornierung(db, ziel, ursprung)

    # Ursprünge (vorhandene und gerade angelegte), deren Ziel sich geändert hat.
    verlegungen: list[tuple[object, tuple]] = [
        (c.slot_id, c.verlegt_nach)
        for c in plan.wirksame_changes
        if c.verlegt_nach is not None and not c.verknuepft
    ]
    # Was der Stundenplan kennt und die Planung nicht — leer angelegt, damit der
    # Verschiebe-Dialog ein Ziel hat. Inhalt bringt nur die Lehrkraft dorthin.
    if plan.anzulegende:
        kalender = load_school_year()
        for neu in plan.anzulegende:
            ergebnis = await db.execute(
                text(
                    "INSERT INTO lesson_slots (group_id, date, start_period, periods,"
                    " halbjahr, kategorie, source, external_uid, note)"
                    " VALUES (:gid, :datum, :sp, 1, :hj, :kat, 'import', :uid, :notiz)"
                    " RETURNING id"
                ),
                {
                    "gid": neu.group_id,
                    "datum": neu.datum,
                    "sp": neu.start_period,
                    # Das Halbjahr steht nicht am Termin, es folgt aus dem Datum.
                    "hj": 1 if neu.datum < kalender.halbjahreswechsel else 2,
                    "kat": neu.kategorie,
                    "uid": neu.external_uid,
                    "notiz": neu.notiz,
                },
            )
            geaendert += 1
            if neu.verlegt_nach is not None:
                verlegungen.append((ergebnis.scalar_one(), neu.verlegt_nach))

    # Verknüpfung der Verlegungen erst jetzt: Das Ziel kann in diesem Lauf entstanden sein.
    # Findet sich am Ziel kein Termin, bleibt der Ursprung `verlegt` ohne Verweis — der Lauf
    # meldet es nicht eigens, der Termin erscheint dann in der Hinweisliste der Lehrkraft.
    for ursprung_id, (zg, zdatum, zstunde) in verlegungen:
        ziel_id = (
            await db.execute(
                text(
                    "SELECT id FROM lesson_slots WHERE group_id = :g AND date = :d"
                    " AND start_period = :s ORDER BY id LIMIT 1"
                ),
                {"g": zg, "d": zdatum, "s": zstunde},
            )
        ).scalar_one_or_none()
        if ziel_id is not None:
            await db.execute(
                text("UPDATE lesson_slots SET verlegt_auf_slot_id = :ziel WHERE id = :id"),
                {"ziel": ziel_id, "id": ursprung_id},
            )
            # Ist der Termin wieder Ziel einer Verlegung, gilt eine frühere Rücknahme nicht mehr.
            await db.execute(
                text("UPDATE lesson_slots SET zurueckgenommen_von_slot_id = NULL"
                     " WHERE id = :ziel AND zurueckgenommen_von_slot_id IS NOT NULL"),
                {"ziel": ziel_id},
            )

    if geaendert:
        await db.commit()
    return geaendert
