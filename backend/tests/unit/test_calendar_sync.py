"""UP-8 Schritt 8 — Entfall und Vertretung in die Jahresplanung übernehmen.

Zwei Abnahmen aus dem Plan stehen hier im Mittelpunkt:
`test_pinned_slot_bleibt_unveraendert_und_wird_gemeldet` und
`test_ganztaegiger_ausfall_ergibt_eine_meldung`.
"""
from datetime import date, timedelta

import pytest

from app.calendar.base import Lesson, LessonState
from app.calendar.sync import (
    NOTIZ_MARKER,
    SlotRef,
    SyncPlan,
    apply_sync,
    plan_sync,
)

MONTAG = date(2026, 6, 8)


def slot(period, *, gruppe=1, tag=MONTAG, kategorie="unterricht", pinned=False,
         source="pattern", note=None, sid=None, ausfall_herkunft=None):
    return SlotRef(
        id=sid or f"{gruppe}-{tag}-{period}",
        group_id=gruppe,
        datum=tag,
        start_period=period,
        kategorie=kategorie,
        pinned=pinned,
        source=source,
        note=note,
        ausfall_herkunft=ausfall_herkunft,
    )


def stunde(period, state, *, tag=MONTAG, periods=1, covered_by=None,
           covering_for=None, uid="4711"):
    return Lesson(
        date=tag,
        start_period=period,
        periods=periods,
        state=state,
        external_uid=uid,
        covered_by=covered_by,
        covering_for=covering_for,
    )


# ── Kategorien ───────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "state,erwartet,anpassung",
    [
        (LessonState.REGULAR, "unterricht", False),
        (LessonState.EXAM, "pruefung", False),
        (LessonState.CANCELLED, "ausfall", True),
        (LessonState.SHIFTED, "unterricht", False),
    ],
)
def test_kategorie_und_anpassungsbedarf(state, erwartet, anpassung):
    plan = plan_sync([(1, stunde(3, state))], [slot(3)])
    assert len(plan.changes) == 1
    assert plan.changes[0].nach_kategorie == erwartet
    assert plan.changes[0].anpassung_noetig is anpassung


def test_vertretung_fordert_umplanung_an():
    """Der Kern der Begriffsklärung (§2.1): Aufsicht ist kein Unterricht.

    Slot ja, Inhalt nein — ohne `anpassung_noetig` gälte die Stunde als gehalten, obwohl
    das Stundenziel aussteht.
    """
    plan = plan_sync(
        [(1, stunde(3, LessonState.SUBSTITUTION, covered_by="XYZ"))], [slot(3)]
    )
    änderung = plan.changes[0]
    assert änderung.nach_kategorie == "vertretung"
    assert änderung.anpassung_noetig is True
    assert "XYZ" in änderung.notiz


def test_uebernommene_aufsicht_beruehrt_den_eigenen_plan_nicht():
    """Fremder Unterricht — er erzeugt weder Slot noch Änderung."""
    plan = plan_sync(
        [(1, stunde(3, LessonState.SUBSTITUTION, covering_for="XYZ"))], [slot(3)]
    )
    assert plan.changes == [] and plan.conflicts == []


def test_doppelstunde_deckt_beide_positionen_ab():
    plan = plan_sync(
        [(1, stunde(3, LessonState.CANCELLED, periods=2))], [slot(3), slot(4)]
    )
    assert sorted(c.start_period for c in plan.changes) == [3, 4]


# ── Grenzen des Schreibens (Abnahme) ─────────────────────────────────────────


def test_pinned_slot_bleibt_unveraendert_und_wird_gemeldet():
    """Abnahme aus dem Plan.

    Ein festgehaltener Slot ist eine Entscheidung der Lehrkraft. Der Sync meldet den
    Widerspruch, statt ihn aufzulösen — das Leitprinzip der ganzen Phase.
    """
    plan = plan_sync([(1, stunde(3, LessonState.CANCELLED))], [slot(3, pinned=True)])
    assert plan.changes == []
    assert len(plan.conflicts) == 1
    assert plan.conflicts[0].grund == "pinned"
    assert "geändert wurde nichts" in plan.conflicts[0].beschreibung


def test_hinweis_nennt_gruppe_und_zustand_auf_deutsch():
    """Seit der Vorschau (0.80) lesen Lehrkräfte die Hinweise: Ohne Gruppe ist „3. Stunde“
    bei mehreren Gruppen nicht zuzuordnen, und „meldet cancelled“ versteht niemand."""
    plan = plan_sync([(7, stunde(3, LessonState.CANCELLED))], [slot(3, gruppe=7, pinned=True)])
    hinweis = plan.conflicts[0]
    assert hinweis.group_id == 7
    assert "meldet Entfall" in hinweis.beschreibung
    assert "cancelled" not in hinweis.beschreibung


def test_konflikt_nennt_termin_und_meldung_fuer_die_uebersicht():
    """Seit 0.93 (F, Schritt 8): Die Übersicht bietet bei einer festgehaltenen Stunde
    „Termin entsperren“ an — dazu braucht sie die Kennung des Termins und, für ihren
    eigenen Satz, was der Stundenplan meldet."""
    plan = plan_sync(
        [(1, stunde(3, LessonState.CANCELLED))], [slot(3, pinned=True, sid="s-3")]
    )
    assert plan.conflicts[0].slot_id == "s-3"
    assert plan.conflicts[0].stundenplan == "Entfall"

    ohne = plan_sync([(1, stunde(7, LessonState.CANCELLED))], [])
    assert ohne.conflicts[0].slot_id is None
    assert ohne.conflicts[0].stundenplan == "Entfall"


def test_manuell_gesetzter_slot_bleibt_unveraendert():
    plan = plan_sync(
        [(1, stunde(3, LessonState.CANCELLED))], [slot(3, source="manual")]
    )
    assert plan.changes == []
    assert plan.conflicts[0].grund == "manual"


def test_eigene_notiz_wird_ergaenzt_statt_ueberschrieben():
    """⚠️ **Dieser Test hielt bis zum 24.09.2026 das Gegenteil fest.**

    Er hieß `test_eigene_notiz_wird_nicht_ueberschrieben` und verlangte, dass der Abgleich
    bei fremder Notiz **gar nichts** schreibt (`notiz is None`, Konflikt `fremde_notiz`).
    Seine Begründung — „Datenverlust, den niemand bemerkt, weil die neue Notiz plausibel
    aussieht" — bleibt richtig. Die Antwort darauf war zu grob: Überspringen schützte den
    eigenen Text und **verlor den Vertretungshinweis**.

    Jan, 24.09.2026: „… die Notiz nicht überschreibt sondern nur ergänzt."
    """
    plan = plan_sync(
        [(1, stunde(3, LessonState.SUBSTITUTION, covered_by="XYZ"))],
        [slot(3, note="Arbeit zurückgeben!")],
    )
    assert plan.changes[0].notiz == (
        f"Arbeit zurückgeben!\n{NOTIZ_MARKER} Vertreten durch XYZ"
    )
    assert [k.grund for k in plan.conflicts] == []


def test_eigener_ausfall_ueberlebt_den_abgleich():
    """⚠️ **Ein selbst eingetragener Ausfall gehört der Lehrkraft.**

    Sie trägt eine Fortbildung ein; der Stundenplan weiß nichts davon und meldete die
    Stunde bisher wieder als Unterricht — lautlos. Dieselbe Regel wie bei
    `group_memberships.herkunft`: Ein automatischer Lauf überschreibt nur, was er selbst
    gesetzt haben könnte.
    """
    plan = plan_sync(
        [(1, stunde(3, LessonState.REGULAR))],
        [slot(3, kategorie="ausfall", ausfall_herkunft="eigen")],
    )
    assert plan.changes == [] or plan.changes[0].nach_kategorie == "ausfall"
    assert plan.conflicts[0].grund == "eigener_ausfall"


def test_eigener_ausfall_bekommt_die_vertretung_trotzdem():
    """Der Ablauf aus F5: Der Stundenplan meldet denselben Ausfall **später**, mit
    Vertretungsangabe. Die Kategorie bleibt, die Angabe kommt dazu.

    ⚠️ Ohne diese Ausnahme schützte die Herkunft den ganzen Slot — und die
    Vertretungsangabe käme nie an.
    """
    plan = plan_sync(
        [(1, stunde(3, LessonState.SUBSTITUTION, covered_by="XYZ"))],
        [slot(3, kategorie="ausfall", ausfall_herkunft="eigen", note="Fortbildung")],
    )
    assert plan.changes[0].notiz == f"Fortbildung\n{NOTIZ_MARKER} Vertreten durch XYZ"


def test_der_abgleich_raeumt_seine_eigene_zeile_wieder_weg():
    """Wird die Vertretung zurückgezogen, verschwindet die Importzeile — der eigene
    Text bleibt. Ohne das bliebe ein Hinweis stehen, der nicht mehr gilt."""
    from app.calendar.sync import mit_importzeile

    assert mit_importzeile(f"Fortbildung\n{NOTIZ_MARKER} Vertreten durch ABC", None) == (
        "Fortbildung"
    )
    assert mit_importzeile(f"{NOTIZ_MARKER} Vertreten durch ABC", None) is None


def test_mehrere_importzeilen_werden_alle_ersetzt():
    """Vor dieser Regel konnte eine zweite entstehen; eine Fassung, die nur die erste
    kennt, ließe die übrigen für immer stehen."""
    from app.calendar.sync import mit_importzeile

    alt = f"Eigenes\n{NOTIZ_MARKER} A\n{NOTIZ_MARKER} B"
    assert mit_importzeile(alt, f"{NOTIZ_MARKER} C") == f"Eigenes\n{NOTIZ_MARKER} C"


def test_eigene_importnotiz_wird_ersetzt():
    """Sonst wäre der Sync nicht idempotent — die Notiz wüchse bei jedem Lauf."""
    alt = f"{NOTIZ_MARKER} Vertreten durch ABC"
    plan = plan_sync(
        [(1, stunde(3, LessonState.SUBSTITUTION, covered_by="XYZ"))],
        [slot(3, note=alt)],
    )
    assert plan.changes[0].notiz == f"{NOTIZ_MARKER} Vertreten durch XYZ"


def test_ohne_slot_wird_einer_angelegt():
    """Seit dem 22.09.2026: Der Stundenplan kennt hier Unterricht, die Planung nicht.

    Die alte Regel lautete „wird gemeldet, nicht angelegt". Sie hielt der Praxis nicht
    stand: Bei einer Verlegung wurde der Entfall am Ursprung geschrieben, der Termin am
    Ziel nicht — die Planung verlor eine Stunde und bekam keine zurück.
    """
    plan = plan_sync([(1, stunde(7, LessonState.CANCELLED))], [slot(3)])
    assert plan.changes == []
    assert len(plan.anzulegende) == 1
    neuer = plan.anzulegende[0]
    assert (neuer.group_id, neuer.start_period) == (1, 7)
    assert plan.conflicts == []


def test_ohne_jede_planung_wird_nichts_angelegt():
    """Die Gegenprobe: Hat die Gruppe gar keinen Slot, fehlt das Wochenmuster.

    Dann aus dem Stundenplan ein halbes Jahr anzulegen ginge am eigentlichen Schritt
    vorbei — es bleibt bei der Meldung, aus der die Oberfläche zur Einrichtung führt.
    """
    plan = plan_sync([(1, stunde(7, LessonState.CANCELLED))], [])
    assert plan.anzulegende == []
    assert plan.conflicts[0].grund == "kein_slot"


# ── Vorläufiges Halbjahr (BT, 01.12.2026) ───────────────────────────────────

WECHSEL = MONTAG - timedelta(days=7)   # MONTAG liegt damit im 2. Halbjahr


def test_vorlaeufiges_halbjahr_bekommt_keine_neuen_termine():
    """Zum Halbjahreswechsel: der neue Stundenplan neben dem vorläufigen Raster.

    Bis BT legte der Abgleich hier einen leeren Import-Slot an. Der überlebte den Neuaufbau,
    belegte dort einen Termin, und die umgehängte Planung rutschte um Wochen nach hinten.
    """
    plan = plan_sync(
        [(1, stunde(7, LessonState.REGULAR)), (1, stunde(8, LessonState.REGULAR))],
        [slot(3)],
        vorlaeufig={(1, 2)},
        halbjahreswechsel=WECHSEL,
    )
    assert plan.anzulegende == []
    assert [(g.group_id, g.halbjahr, g.stunden, g.ab) for g in plan.neu_erzeugen] == [
        (1, 2, 2, MONTAG)
    ]
    assert len([m for m in plan.meldungen if "neu" in m and "Halbjahr" in m]) == 1


def test_vorlaeufiges_halbjahr_nimmt_den_entfall_trotzdem():
    """Kategorien ändert der Abgleich weiter — Entfall an gleicher Stelle ist richtig."""
    plan = plan_sync(
        [(1, stunde(3, LessonState.CANCELLED))],
        [slot(3)],
        vorlaeufig={(1, 2)},
        halbjahreswechsel=WECHSEL,
    )
    assert [c.nach_kategorie for c in plan.wirksame_changes] == ["ausfall"]
    assert plan.neu_erzeugen == []


def test_bestaetigtes_halbjahr_bekommt_weiter_neue_termine():
    """Vorläufig ist nur das 2. Halbjahr; eine Verlegung im 1. legt ihr Ziel weiter an."""
    plan = plan_sync(
        [(1, stunde(7, LessonState.SHIFTED, tag=WECHSEL - timedelta(days=7)))],
        [slot(3, tag=WECHSEL - timedelta(days=7))],
        vorlaeufig={(1, 2)},
        halbjahreswechsel=WECHSEL,
    )
    assert len(plan.anzulegende) == 1
    assert plan.neu_erzeugen == []


def test_andere_gruppe_ist_nicht_betroffen():
    plan = plan_sync(
        [(2, stunde(7, LessonState.REGULAR))],
        [slot(3, gruppe=2)],
        vorlaeufig={(1, 2)},
        halbjahreswechsel=WECHSEL,
    )
    assert len(plan.anzulegende) == 1
    assert plan.neu_erzeugen == []


def test_ohne_halbjahreswechsel_zaehlt_jede_vorlaeufige_gruppe():
    plan = plan_sync(
        [(1, stunde(7, LessonState.REGULAR))], [slot(3)], vorlaeufig={(1, 2)},
    )
    assert plan.anzulegende == []
    assert plan.neu_erzeugen[0].halbjahr is None


def test_doppelstunde_deckt_beide_stunden_ab():
    """Ein Slot kann zwei Stunden überspannen — sonst entstünde ein Phantom-Termin.

    Der Generator legt eine Doppelstunde als **eine** Zeile mit `periods=2` an, der
    Abgleich prüft Stunde für Stunde. Bis zum 22.09.2026 meldete er für die zweite
    Hälfte „kein Slot"; seit Stunden angelegt werden, wäre daraus ein zweiter Termin
    auf derselben Doppelstunde geworden.
    """
    doppel = SlotRef(
        id="s1", group_id=1, datum=MONTAG, start_period=3, kategorie="unterricht",
        pinned=False, source="pattern", note=None, periods=2,
    )
    plan = plan_sync([(1, stunde(3, LessonState.CANCELLED, periods=2))], [doppel])

    assert plan.anzulegende == []
    assert plan.conflicts == []
    assert len(plan.changes) == 1


def test_slot_ausserhalb_des_abrufzeitraums_bleibt_unberuehrt():
    """Was nicht geprüft wurde, darf auch nicht geändert werden."""
    spaet = MONTAG + timedelta(days=30)
    plan = plan_sync(
        [(1, stunde(3, LessonState.CANCELLED, tag=spaet))],
        [slot(3, tag=spaet)],
        zeitraum=(MONTAG, MONTAG + timedelta(days=4)),
    )
    assert plan.changes == [] and plan.conflicts == []


# ── Zusammenfassung der Meldungen (Abnahme) ──────────────────────────────────


def test_ganztaegiger_ausfall_ergibt_eine_meldung():
    """Abnahme aus dem Plan.

    Ein Wandertag erzeugt sechs Ausfälle. Sechs Meldungen dazu sind kein Bericht, sondern
    eine Wand — die eine Aussage, die zählt, ist „an diesem Tag fand kein Unterricht
    statt".
    """
    stunden = [(1, stunde(p, LessonState.CANCELLED)) for p in range(1, 7)]
    slots = [slot(p) for p in range(1, 7)]
    plan = plan_sync(stunden, slots)
    assert len(plan.changes) == 6           # geschrieben wird jeder Slot einzeln
    assert len(plan.meldungen) == 1         # gemeldet wird einmal
    assert "6 Stunden fallen aus" in plan.meldungen[0]


def test_einzelne_ausfaelle_werden_einzeln_gemeldet():
    """Zwei Ausfälle sind zwei Ereignisse, kein unterrichtsfreier Tag."""
    stunden = [(1, stunde(p, LessonState.CANCELLED)) for p in (1, 3)]
    plan = plan_sync(stunden, [slot(1), slot(3)])
    assert len(plan.meldungen) == 2


def test_ausfaelle_verschiedener_tage_werden_nicht_vermischt():
    dienstag = MONTAG + timedelta(days=1)
    stunden = [
        *[(1, stunde(p, LessonState.CANCELLED)) for p in range(1, 5)],
        (1, stunde(1, LessonState.CANCELLED, tag=dienstag)),
    ]
    slots = [*[slot(p) for p in range(1, 5)], slot(1, tag=dienstag)]
    plan = plan_sync(stunden, slots)
    assert len(plan.meldungen) == 2
    assert any("4 Stunden fallen aus" in m for m in plan.meldungen)


# ── Idempotenz ───────────────────────────────────────────────────────────────


def test_unveraenderte_slots_erzeugen_keinen_schreibvorgang():
    """Ein Sync ohne Neuigkeiten soll keine Änderungshistorie erfinden."""
    plan = plan_sync(
        [(1, stunde(3, LessonState.CANCELLED))], [slot(3, kategorie="ausfall")]
    )
    assert plan.changes and not plan.wirksame_changes


@pytest.mark.asyncio
async def test_apply_schreibt_nur_wirksame_aenderungen():
    class FakeDB:
        def __init__(self):
            self.statements = []
            self.committed = False

        async def execute(self, stmt, params=None):
            self.statements.append(params)

        async def commit(self):
            self.committed = True

    db = FakeDB()
    plan = plan_sync(
        [(1, stunde(3, LessonState.CANCELLED))], [slot(3, kategorie="ausfall")]
    )
    assert await apply_sync(db, plan) == 0
    assert db.statements == [] and not db.committed


@pytest.mark.asyncio
async def test_apply_setzt_kategorie_und_anpassung():
    class FakeDB:
        def __init__(self):
            self.params = []

        async def execute(self, stmt, params=None):
            self.params.append((str(stmt), params))

        async def commit(self):
            pass

    db = FakeDB()
    plan = plan_sync([(1, stunde(3, LessonState.CANCELLED))], [slot(3)])
    assert await apply_sync(db, plan) == 1
    sql, params = db.params[0]
    assert params["kategorie"] == "ausfall"
    assert params["anpassung"] is True
    assert "source = 'import'" in sql


@pytest.mark.asyncio
async def test_leerer_plan_bleibt_folgenlos():
    assert await apply_sync(object(), SyncPlan()) == 0


# ── Verlegungen (Schritt 9) ──────────────────────────────────────────────────

import json  # noqa: E402
from pathlib import Path  # noqa: E402

from app.calendar.base import Reschedule  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"


def verlegt(period, *, tag, ziel_tag, ziel_stunde, is_source, uid, periods=1):
    """Eine Seite eines Verlegungspaares."""
    return Lesson(
        date=tag,
        start_period=period,
        periods=periods,
        state=LessonState.CANCELLED if is_source else LessonState.SHIFTED,
        external_uid=uid,
        reschedule=Reschedule(date=ziel_tag, start_period=ziel_stunde, is_source=is_source),
    )


def test_paar_ergibt_genau_einen_vorschlag():
    """Abnahme aus dem Plan.

    Eine Verlegung steht zweimal in den Daten. Beide Seiten zu melden ergäbe zwei
    Vorschläge, von denen einer in die falsche Richtung zeigt.
    """
    dienstag = MONTAG + timedelta(days=1)
    ursprung = verlegt(3, tag=MONTAG, ziel_tag=dienstag, ziel_stunde=5,
                       is_source=True, uid="500")
    ziel = verlegt(5, tag=dienstag, ziel_tag=MONTAG, ziel_stunde=3,
                   is_source=False, uid="500")
    plan = plan_sync(
        [(1, ursprung), (1, ziel)],
        [slot(3), slot(5, tag=dienstag)],
    )
    assert len(plan.verlegungen) == 1
    v = plan.verlegungen[0]
    assert (v.von_datum, v.von_stunde) == (MONTAG, 3)
    assert (v.nach_datum, v.nach_stunde) == (dienstag, 5)


def test_zielseite_bleibt_unterricht():
    """Als Ausfall verbucht verschwände die Stunde aus der Planung, obwohl sie stattfindet."""
    dienstag = MONTAG + timedelta(days=1)
    ziel = verlegt(5, tag=dienstag, ziel_tag=MONTAG, ziel_stunde=3,
                   is_source=False, uid="500")
    plan = plan_sync([(1, ziel)], [slot(5, tag=dienstag)])
    assert plan.changes[0].nach_kategorie == "unterricht"
    assert plan.verlegungen == []          # die Zielseite schlägt nichts vor


def test_vorgezogene_stunde_wird_als_solche_benannt():
    """Beobachtet: 09.07. → 06.07. — verlegt wird auch rückwärts."""
    frueher = MONTAG - timedelta(days=3)
    v = verlegt(10, tag=MONTAG, ziel_tag=frueher, ziel_stunde=10,
                is_source=True, uid="600")
    plan = plan_sync([(1, v)], [slot(10)], zeitraum=(frueher, MONTAG))
    assert plan.verlegungen[0].rueckwaerts
    assert any("vorgezogen" in m for m in plan.meldungen)


def test_doppelstunde_ergibt_einen_vorschlag():
    """Beobachtet: Eine Doppelstunde wurde als zwei CANCEL-Einträge verlegt.

    Zwei Vorschläge dafür wären zwei Entscheidungen für denselben Sachverhalt.
    """
    ziel_tag = MONTAG - timedelta(days=3)
    stunden = [
        (1, verlegt(10, tag=MONTAG, ziel_tag=ziel_tag, ziel_stunde=10,
                    is_source=True, uid="700")),
        (1, verlegt(11, tag=MONTAG, ziel_tag=ziel_tag, ziel_stunde=11,
                    is_source=True, uid="700")),
    ]
    plan = plan_sync(stunden, [slot(10), slot(11)], zeitraum=(ziel_tag, MONTAG))
    assert len(plan.verlegungen) == 1
    assert plan.verlegungen[0].periods == 2
    assert "Doppelstunde" in " ".join(plan.meldungen)


def test_verschiedene_reihen_werden_nicht_gebuendelt():
    """Gleiche Tage, aber andere `lessonId` — zwei Sachverhalte."""
    ziel_tag = MONTAG - timedelta(days=3)
    stunden = [
        (1, verlegt(10, tag=MONTAG, ziel_tag=ziel_tag, ziel_stunde=10,
                    is_source=True, uid="700")),
        (1, verlegt(11, tag=MONTAG, ziel_tag=ziel_tag, ziel_stunde=11,
                    is_source=True, uid="800")),
    ]
    plan = plan_sync(stunden, [slot(10), slot(11)], zeitraum=(ziel_tag, MONTAG))
    assert len(plan.verlegungen) == 2


def test_vorschlag_nennt_den_ursprungsslot():
    """Damit die Oberfläche den Verschiebe-Dialog aus UP-6 damit öffnen kann."""
    dienstag = MONTAG + timedelta(days=1)
    v = verlegt(3, tag=MONTAG, ziel_tag=dienstag, ziel_stunde=5, is_source=True, uid="900")
    plan = plan_sync([(1, v)], [slot(3, sid="SLOT-3")])
    assert plan.verlegungen[0].slot_id == "SLOT-3"


def test_echtes_verlegungspaar_aus_der_aufzeichnung():
    """Die Abnahme an echten Daten.

    Aus der Woche ab 06.07.2026: lessonId 37973 wurde am 06.07. von der 3. in die
    4. Stunde verlegt — `CANCEL` um 9:50, `SHIFT` um 10:35.
    """
    from app.calendar.webuntis import WebUntisAdapter, _parse_untis_time

    woche = json.loads((FIXTURES / "webuntis_week.json").read_text(encoding="utf-8"))
    raster = json.loads((FIXTURES / "webuntis_timegrid.json").read_text(encoding="utf-8"))
    starts = sorted({_parse_untis_time(u["startTime"])
                     for t in raster for u in t["timeUnits"]})

    adapter = WebUntisAdapter.__new__(WebUntisAdapter)
    ergebnis = adapter._parse_week(woche, starts)
    verlegungen = [l for l in ergebnis.lessons if l.reschedule]
    assert verlegungen, "Fixture enthält keine Verlegung"

    plan = plan_sync(
        [(1, l) for l in ergebnis.lessons],
        [
            SlotRef(id=f"s{l.date}-{l.start_period}", group_id=1, datum=l.date,
                    start_period=l.start_period, kategorie="unterricht",
                    pinned=False, source="pattern", note=None)
            for l in ergebnis.lessons
            if l.start_period is not None
        ],
    )
    # Vier CANCEL mit isSource=true stehen in der Woche; zwei davon sind eine
    # Doppelstunde (15:40 + 16:25) und werden gebündelt.
    assert len(plan.verlegungen) == 3
    doppelstunde = [v for v in plan.verlegungen if v.periods == 2]
    assert len(doppelstunde) == 1
    assert doppelstunde[0].rueckwaerts        # 09.07. → 06.07.


# ── Verlegung: der Termin am Ziel entsteht (AP4, 22.09.2026) ─────────────────


def test_verlegung_legt_das_ziel_an_und_markiert_den_ursprung_als_verlegt():
    """Der Befund aus der Praxis, vollständig behoben.

    Vorher: Der Entfall am Ursprung wurde geschrieben, der Termin am Ziel nicht — die
    Planung verlor eine Stunde. Der `ShiftSuggestion` bleibt daneben bestehen; er ist das
    **Angebot**, den Inhalt mitzunehmen. Verschoben wird er nicht automatisch: Die Planung
    gehört der Lehrkraft.
    """
    ziel_tag = MONTAG + timedelta(days=2)
    lessons = [
        (1, verlegt(3, tag=MONTAG, ziel_tag=ziel_tag, ziel_stunde=6,
                    is_source=True, uid="v1")),
        (1, verlegt(6, tag=ziel_tag, ziel_tag=MONTAG, ziel_stunde=3,
                    is_source=False, uid="v1")),
    ]
    plan = plan_sync(lessons, [slot(3)])

    # Ursprung: `verlegt` am vorhandenen Slot, nicht Ausfall — die Stunde findet statt.
    # Umplanungsbedarf entsteht dadurch nicht.
    (ursprung,) = plan.wirksame_changes
    assert ursprung.nach_kategorie == "verlegt"
    assert ursprung.anpassung_noetig is False
    assert ursprung.verlegt_nach == (1, ziel_tag, 6)
    # Ziel: ein neuer Termin, weil die Planung dort keinen kennt.
    assert len(plan.anzulegende) == 1
    neuer = plan.anzulegende[0]
    assert (neuer.datum, neuer.start_period) == (ziel_tag, 6)
    assert neuer.kategorie == "unterricht", "Die verlegte Stunde findet statt"
    # Das Angebot zum Verschieben bleibt.
    assert len(plan.verlegungen) == 1


def test_der_abgleich_verschiebt_keinen_inhalt():
    """Die Grenze, die bleibt: Der Abgleich stellt einen Termin bereit, mehr nicht.

    Geprüft an der Struktur — `NeuerSlot` trägt keine Inhaltsfelder. Wer hier Thema,
    Einheit oder Stundenentwurf ergänzt, macht aus dem Abgleich einen Automatismus an
    der Planung.
    """
    from dataclasses import fields

    from app.calendar.sync import NeuerSlot

    namen = {f.name for f in fields(NeuerSlot)}
    assert namen == {
        "group_id", "datum", "start_period", "kategorie", "notiz", "external_uid",
        "verlegt_nach",
    }


# ── Die Verdrahtung von der Datenbankzeile zum SlotRef ───────────────────────


def test_slot_refs_lesen_die_spanne_mit():
    """`periods` muss aus der Zeile kommen — daran hängen die Phantom-Termine.

    Beim Gegenprüfen blieb diese Verdrahtung zunächst ungedeckt: Ein fest verdrahtetes
    `periods=1` färbte keinen Test rot, obwohl der Abgleich damit für die zweite Hälfte
    jeder Doppelstunde einen Termin angelegt hätte.
    """
    from app.calendar.router import SLOT_SPALTEN, als_slot_refs

    zeile = {
        "id": "s1", "group_id": 7, "date": MONTAG, "start_period": 3,
        "kategorie": "unterricht", "pinned": False, "source": "pattern",
        "note": None, "periods": 2, "ausfall_herkunft": None,
        "verlegt_auf_slot_id": None, "ue_node_id": None, "stunde_node_id": None,
        "thema": None,
    }
    (ref,) = als_slot_refs([zeile])
    assert ref.periods == 2
    assert (ref.group_id, ref.start_period, ref.source) == (7, 3, "pattern")

    # Abfrage und Abbildung dürfen nicht auseinanderlaufen.
    assert set(SLOT_SPALTEN) == set(zeile)


def test_slot_refs_erkennen_inhalt_und_verlegung():
    """Der Hinweis bei einer Rücknahme hängt an `hat_inhalt`; die Verknüpfung an der ID."""
    from app.calendar.router import als_slot_refs

    zeile = {
        "id": "s1", "group_id": 7, "date": MONTAG, "start_period": 3,
        "kategorie": "verlegt", "pinned": False, "source": "import", "note": None,
        "periods": 1, "ausfall_herkunft": None, "verlegt_auf_slot_id": "ziel-1",
        "ue_node_id": None, "stunde_node_id": None, "thema": "  ",
    }
    (ref,) = als_slot_refs([zeile])
    assert ref.verlegt_auf_slot_id == "ziel-1"
    assert ref.hat_inhalt is False, "Ein Leerzeichen-Thema ist kein Inhalt"

    zeile["thema"] = "Bruchrechnung"
    (ref,) = als_slot_refs([zeile])
    assert ref.hat_inhalt is True


def test_slot_refs_vertragen_leere_angaben():
    """`start_period` und `periods` sind in der Datenbank nullable."""
    from app.calendar.router import als_slot_refs

    zeile = {
        "id": "s1", "group_id": 7, "date": MONTAG, "start_period": None,
        "kategorie": "unterricht", "pinned": False, "source": "pattern",
        "note": None, "periods": None, "ausfall_herkunft": None,
        "verlegt_auf_slot_id": None, "ue_node_id": None, "stunde_node_id": None,
        "thema": None,
    }
    (ref,) = als_slot_refs([zeile])
    assert (ref.start_period, ref.periods) == (0, 1)



# ── Verlegung: Ursprung als `verlegt`, Rücknahme (Päckchen F, Schritt 2) ─────


def _ursprung(period, *, tag=MONTAG, ziel_tag, ziel_stunde, periods=1, uid="v-x"):
    return verlegt(period, tag=tag, ziel_tag=ziel_tag, ziel_stunde=ziel_stunde,
                   is_source=True, uid=uid, periods=periods)


def test_verknuepfte_verlegung_ist_nichts_zu_schreiben():
    """Stimmt die Verknüpfung schon, schreibt der nächste Lauf nichts — kein Dauerschreiben."""
    ziel_tag = MONTAG + timedelta(days=2)
    plan = plan_sync(
        [(1, _ursprung(3, ziel_tag=ziel_tag, ziel_stunde=6))],
        [_slot_mit(3, "verlegt", "U", verlegt_auf="Z"), slot(6, tag=ziel_tag, sid="Z")],
    )
    assert plan.wirksame_changes == []


def test_unverknuepfte_verlegung_braucht_eine_verknuepfung():
    ziel_tag = MONTAG + timedelta(days=2)
    plan = plan_sync(
        [(1, _ursprung(3, ziel_tag=ziel_tag, ziel_stunde=6))],
        [_slot_mit(3, "unterricht", "U"), slot(6, tag=ziel_tag, sid="Z")],
    )
    (aenderung,) = plan.wirksame_changes
    assert aenderung.nach_kategorie == "verlegt"
    assert aenderung.verlegt_nach == (1, ziel_tag, 6)
    assert aenderung.verknuepft is False


def test_verlegung_ohne_ziel_slot_wird_trotzdem_verknuepft_angelegt():
    """Ziel liegt außerhalb des Abrufs: die Verknüpfung entsteht erst beim Schreiben."""
    ziel_tag = MONTAG + timedelta(days=9)
    plan = plan_sync(
        [(1, _ursprung(3, ziel_tag=ziel_tag, ziel_stunde=6))],
        [_slot_mit(3, "unterricht", "U"), slot(8, sid="X")],
        zeitraum=(MONTAG, MONTAG + timedelta(days=4)),
    )
    (aenderung,) = plan.wirksame_changes
    assert aenderung.verlegt_nach == (1, ziel_tag, 6)
    assert aenderung.verknuepft is False


def test_doppelstunde_verknuepft_die_erste_stunde_des_ziels():
    ziel_tag = MONTAG + timedelta(days=2)
    plan = plan_sync(
        [(1, _ursprung(3, ziel_tag=ziel_tag, ziel_stunde=6, periods=2))],
        [_slot_mit(3, "unterricht", "U", periods=2), slot(6, tag=ziel_tag, sid="Z")],
    )
    (aenderung,) = plan.wirksame_changes
    assert aenderung.verlegt_nach == (1, ziel_tag, 6)


def test_rueckname_der_verlegung_loest_die_verknuepfung():
    ziel_tag = MONTAG + timedelta(days=2)
    regulaer = stunde(3, LessonState.REGULAR)
    plan = plan_sync(
        [(1, regulaer)],
        [_slot_mit(3, "verlegt", "U", verlegt_auf="Z"), slot(6, tag=ziel_tag, sid="Z")],
    )
    (aenderung,) = plan.wirksame_changes
    assert aenderung.nach_kategorie == "unterricht"
    assert aenderung.loese_verlegung is True
    assert plan.conflicts == []


def test_rueckname_eines_ausfalls_mit_inhalt_wird_gemeldet():
    """Die Lehrkraft hat am Termin gearbeitet; die Kategorie folgt dem Stundenplan, der
    Hinweis sagt: prüfen."""
    plan = plan_sync(
        [(1, stunde(3, LessonState.REGULAR))],
        [_slot_mit(3, "ausfall", "U", herkunft="stundenplan", inhalt=True)],
    )
    (aenderung,) = plan.wirksame_changes
    assert aenderung.nach_kategorie == "unterricht"
    # Die Planung zeigt den Termin offen, bis die Lehrkraft ihn geprüft hat (Schritt 5).
    assert aenderung.anpassung_noetig is True
    (hinweis,) = plan.conflicts
    assert hinweis.grund == "zurueckgenommen_mit_inhalt"


def test_rueckname_ohne_inhalt_meldet_nichts():
    plan = plan_sync(
        [(1, stunde(3, LessonState.REGULAR))],
        [_slot_mit(3, "ausfall", "U", herkunft="stundenplan", inhalt=False)],
    )
    assert plan.conflicts == []


def test_eigener_ausfall_bleibt_auch_gegen_eine_verlegung():
    """Die Lehrkraft hat selbst ausgetragen; eine Verlegung ändert daran nichts. Der
    Hinweis kommt wie bisher als Konflikt, und es entsteht keine Verknüpfung."""
    ziel_tag = MONTAG + timedelta(days=2)
    plan = plan_sync(
        [(1, _ursprung(3, ziel_tag=ziel_tag, ziel_stunde=6))],
        [_slot_mit(3, "ausfall", "U", herkunft="eigen"), slot(6, tag=ziel_tag, sid="Z")],
    )
    assert all(c.nach_kategorie == "ausfall" and c.verlegt_nach is None for c in plan.changes)
    assert any(c.grund == "eigener_ausfall" for c in plan.conflicts)


def test_verlegung_ohne_slot_legt_ursprung_als_verlegt_an():
    ziel_tag = MONTAG + timedelta(days=2)
    plan = plan_sync(
        [(1, _ursprung(3, ziel_tag=ziel_tag, ziel_stunde=6))],
        [slot(9, sid="X")],
    )
    (neu,) = [n for n in plan.anzulegende if n.start_period == 3]
    assert neu.kategorie == "verlegt"
    assert neu.verlegt_nach == (1, ziel_tag, 6)


def test_verlegte_stunde_ist_in_der_meldung_beschrieben():
    ziel_tag = MONTAG + timedelta(days=2)
    plan = plan_sync(
        [(1, _ursprung(3, ziel_tag=ziel_tag, ziel_stunde=6))],
        [_slot_mit(3, "unterricht", "U"), slot(6, tag=ziel_tag, sid="Z")],
    )
    assert any("verlegt" in m for m in plan.meldungen)


def _slot_mit(period, kategorie, sid, *, verlegt_auf=None, herkunft=None, inhalt=False,
              periods=1):
    """Ein SlotRef mit den Feldern aus Schritt 1 (Alembic 0126)."""
    return SlotRef(
        id=sid, group_id=1, datum=MONTAG, start_period=period, kategorie=kategorie,
        pinned=False, source="import", note=None, periods=periods,
        ausfall_herkunft=herkunft, verlegt_auf_slot_id=verlegt_auf, hat_inhalt=inhalt,
    )


@pytest.mark.parametrize("inhalt", [True, False])
def test_aenderung_traegt_ob_die_stunde_inhalt_hatte(inhalt):
    """Die Übersicht sagt „Die Stunde hatte Inhalt“ nur, wenn sie welchen hatte (0.93).

    `anpassung_noetig` taugt dafür nicht: Es steht bei jedem Ausfall, auch bei leeren Stunden.
    """
    plan = plan_sync(
        [(1, stunde(3, LessonState.CANCELLED))],
        [_slot_mit(3, "unterricht", "A", inhalt=inhalt)],
    )
    assert plan.changes[0].anpassung_noetig is True
    assert plan.changes[0].hat_inhalt is inhalt
