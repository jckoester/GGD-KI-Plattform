"""BT Schritt 1 — der Abgleich erkennt ein vorläufiges Halbjahr aus der Datenbank.

Die Regel selbst prüft `tests/unit/test_calendar_sync.py` ohne Datenbank. Hier geht es um die
Verdrahtung in `_stundenplan_abgleich`: Die vorläufigen Halbjahre kommen aus `lesson_slots`,
und zwar aus dem **ganzen** Halbjahr — nicht nur aus dem Abrufzeitraum.
"""
from datetime import timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import text

from app.calendar.base import Lesson, LessonState
from app.calendar.groups import GroupMatchResult
from app.calendar.patterns import GroupKey
from app.planning.calendar import load_school_year

GRUPPE = 720
ZWEITE = 721
FACH = 720
LEHRKRAFT = "bt-abgleich-lehrkraft"


class _Adapter:
    def __init__(self, stunden):
        self._stunden = stunden

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def timegrid(self, _woche):
        return []

    async def fetch_week(self, _kuerzel, woche):
        return SimpleNamespace(lessons=[s for s in self._stunden if woche <= s.date < woche + timedelta(days=7)])


def _stunde(tag, periode):
    return Lesson(
        date=tag, start_period=periode, periods=1, state=LessonState.REGULAR,
        external_uid="bt-1", subject="M", class_names=("9z",), student_group="9z-M",
    )


async def _anlegen(db, *, vorlaeufig_tag, vorlaeufig_im_fenster: bool):
    await db.execute(text(
        "INSERT INTO subjects (id, slug, name, sort_order) VALUES (:id, 'bt-abgleich', 'BT-Abgleich', 0) "
        "ON CONFLICT (id) DO NOTHING"), {"id": FACH})
    await db.execute(text(
        "INSERT INTO groups (id, name, slug, type, subject_id) "
        "VALUES (:id, '9z BT', 'bt-abgleich-9z', 'teaching_group', :fach) ON CONFLICT (id) DO NOTHING"),
        {"id": GRUPPE, "fach": FACH})
    await db.execute(text(
        "INSERT INTO user_preferences (pseudonym, preferences) VALUES (:p, :prefs) "
        "ON CONFLICT (pseudonym) DO UPDATE SET preferences = EXCLUDED.preferences"),
        {"p": LEHRKRAFT, "prefs": '{"webuntis_kuerzel": "BTA"}'})
    # Ein Termin im Fenster, damit die Gruppe „Planung hat“ — vorläufig oder bestätigt …
    await db.execute(text(
        "INSERT INTO lesson_slots (group_id, date, start_period, periods, halbjahr, kategorie, vorlaeufig) "
        "VALUES (:g, :d, 3, 1, 2, 'unterricht', :v)"),
        {"g": GRUPPE, "d": vorlaeufig_tag, "v": vorlaeufig_im_fenster})
    if not vorlaeufig_im_fenster:
        # … und der vorläufige liegt weit außerhalb des Abrufzeitraums.
        await db.execute(text(
            "INSERT INTO lesson_slots (group_id, date, start_period, periods, halbjahr, kategorie, vorlaeufig) "
            "VALUES (:g, :d, 3, 1, 2, 'unterricht', true)"),
            {"g": GRUPPE, "d": load_school_year().ende - timedelta(days=10)})


def _verdrahten(monkeypatch, stunden):
    import app.calendar.groups as groups
    import app.calendar.router as router

    schluessel = GroupKey(student_group="9z-M", subject="M", class_names=("9z",))
    monkeypatch.setattr(router, "get_adapter", lambda: _Adapter(stunden))
    monkeypatch.setattr(router, "derive_patterns", lambda *a, **k: SimpleNamespace(proposals=[]))

    async def zuordnen(*_a, **_k):
        return GroupMatchResult(zuordnung={schluessel: GRUPPE})

    monkeypatch.setattr(groups, "match_groups", zuordnen)


@pytest.mark.asyncio
@pytest.mark.parametrize("im_fenster", [True, False])
async def test_vorlaeufiges_halbjahr_wird_erkannt(db_session, monkeypatch, im_fenster):
    from app.calendar.router import _abgleich_wochen, _stundenplan_abgleich

    cfg = load_school_year()
    bis = cfg.halbjahreswechsel + timedelta(days=7)
    tag = _abgleich_wochen(bis, 4)[-1]
    await _anlegen(db_session, vorlaeufig_tag=tag, vorlaeufig_im_fenster=im_fenster)
    _verdrahten(monkeypatch, [_stunde(tag, 7)])

    plan, _kontext, hinweis = await _stundenplan_abgleich(db_session, LEHRKRAFT, 4, bis)

    assert hinweis is None
    assert plan.anzulegende == []
    assert [(g.group_id, g.halbjahr, g.stunden) for g in plan.neu_erzeugen] == [(GRUPPE, 2, 1)]


@pytest.mark.asyncio
async def test_bestaetigtes_halbjahr_legt_weiter_an(db_session, monkeypatch):
    """Gegenprobe: ohne vorläufige Slots bleibt es beim Anlegen."""
    from app.calendar.router import _abgleich_wochen, _stundenplan_abgleich

    cfg = load_school_year()
    bis = cfg.halbjahreswechsel + timedelta(days=7)
    tag = _abgleich_wochen(bis, 4)[-1]
    await _anlegen(db_session, vorlaeufig_tag=tag, vorlaeufig_im_fenster=True)
    await db_session.execute(text("UPDATE lesson_slots SET vorlaeufig = false WHERE group_id = :g"), {"g": GRUPPE})
    _verdrahten(monkeypatch, [_stunde(tag, 7)])

    plan, _kontext, _hinweis = await _stundenplan_abgleich(db_session, LEHRKRAFT, 4, bis)

    assert len(plan.anzulegende) == 1
    assert plan.neu_erzeugen == []


@pytest.mark.asyncio
async def test_status_haelt_die_liste_und_ein_fehlschlag_loescht_sie_nicht(async_engine):
    """Die Hinweise in Planer und Startseite lesen aus `calendar_sync_status.neu_erzeugen`.

    `_status_schreiben` committet selbst — deshalb eine eigene Sitzung statt `db_session`.
    """
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from app.crons.calendar_sync_service import _status_schreiben, letzter_status

    fabrik = async_sessionmaker(async_engine, class_=AsyncSession, expire_on_commit=False)
    eintrag = [{"group_id": GRUPPE, "halbjahr": 2, "stunden": 3, "ab": "2027-02-01"}]
    try:
        async with fabrik() as db:
            await _status_schreiben(db, LEHRKRAFT, "ok", neu_erzeugen=eintrag, beenden_vorschlag=[ZWEITE])
            assert (await letzter_status(db, LEHRKRAFT))["neu_erzeugen"] == eintrag

            await _status_schreiben(db, LEHRKRAFT, "nicht_erreichbar", fehler="weg")
            stand = await letzter_status(db, LEHRKRAFT)
            assert stand["neu_erzeugen"] == eintrag
            assert stand["beenden_vorschlag"] == [ZWEITE]

            await _status_schreiben(db, LEHRKRAFT, "ok", neu_erzeugen=[])
            assert (await letzter_status(db, LEHRKRAFT))["neu_erzeugen"] == []
    finally:
        async with fabrik() as db:
            await db.execute(text("DELETE FROM calendar_sync_status WHERE pseudonym = :p"), {"p": LEHRKRAFT})
            await db.commit()


# ── Vorschlag zum Beenden (Schritt 5) ────────────────────────────────────────


async def _zweite_gruppe(db, *, endet_am=None):
    await db.execute(text(
        "INSERT INTO groups (id, name, slug, type, subject_id, endet_am) "
        "VALUES (:id, '9z BT zwei', 'bt-abgleich-9z-zwei', 'teaching_group', :fach, :ende) ON CONFLICT (id) DO NOTHING"),
        {"id": ZWEITE, "fach": FACH, "ende": endet_am})


def _verdrahten_zwei(monkeypatch, stunden):
    """Zwei Lerngruppen: `9z-M` → GRUPPE, `9z-X` → ZWEITE."""
    import app.calendar.groups as groups
    import app.calendar.router as router

    monkeypatch.setattr(router, "get_adapter", lambda: _Adapter(stunden))
    monkeypatch.setattr(router, "derive_patterns", lambda *a, **k: SimpleNamespace(proposals=[]))

    async def zuordnen(*_a, **_k):
        return GroupMatchResult(zuordnung={
            GroupKey(student_group="9z-M", subject="M", class_names=("9z",)): GRUPPE,
            GroupKey(student_group="9z-X", subject="M", class_names=("9z",)): ZWEITE,
        })

    monkeypatch.setattr(groups, "match_groups", zuordnen)


def _stunde_x(tag, periode):
    return Lesson(date=tag, start_period=periode, periods=1, state=LessonState.REGULAR,
                  external_uid="bt-x", subject="M", class_names=("9z",), student_group="9z-X")


@pytest.mark.asyncio
@pytest.mark.parametrize("ende,erwartet", [(None, [ZWEITE]), ("gesetzt", [])])
async def test_gruppe_ohne_stunden_im_neuen_halbjahr_wird_vorgeschlagen(db_session, monkeypatch, ende, erwartet):
    from app.calendar.router import _abgleich_wochen, _stundenplan_abgleich

    cfg = load_school_year()
    bis = cfg.halbjahreswechsel + timedelta(days=7)
    wochen = _abgleich_wochen(bis, 4)
    alt = next(w for w in wochen if w < cfg.halbjahreswechsel)
    neu = wochen[-1]
    await _anlegen(db_session, vorlaeufig_tag=neu, vorlaeufig_im_fenster=False)
    await _zweite_gruppe(db_session, endet_am=cfg.halbjahreswechsel - timedelta(days=1) if ende else None)
    # GRUPPE läuft weiter, ZWEITE hat nur noch Stunden im 1. Halbjahr.
    _verdrahten_zwei(monkeypatch, [_stunde(neu, 3), _stunde_x(alt, 4)])

    plan, _k, _h = await _stundenplan_abgleich(db_session, LEHRKRAFT, 4, bis)

    assert plan.beenden_vorschlag == erwartet
    assert bool([m for m in plan.meldungen if "beende sie" in m]) == bool(erwartet)


@pytest.mark.asyncio
async def test_ohne_neuen_stundenplan_kein_vorschlag(db_session, monkeypatch):
    """Steht das 2. Halbjahr noch nicht im Stundenplan, fehlten alle Gruppen — kein Vorschlag."""
    from app.calendar.router import _abgleich_wochen, _stundenplan_abgleich

    cfg = load_school_year()
    bis = cfg.halbjahreswechsel + timedelta(days=7)
    alt = next(w for w in _abgleich_wochen(bis, 4) if w < cfg.halbjahreswechsel)
    await _anlegen(db_session, vorlaeufig_tag=alt, vorlaeufig_im_fenster=False)
    await _zweite_gruppe(db_session)
    _verdrahten_zwei(monkeypatch, [_stunde(alt, 3), _stunde_x(alt, 4)])

    plan, _k, _h = await _stundenplan_abgleich(db_session, LEHRKRAFT, 4, bis)

    assert plan.beenden_vorschlag == []


@pytest.mark.asyncio
async def test_erledigte_hinweise_verschwinden_sofort(async_engine):
    """Neu erzeugt oder beendet: Der Hinweis soll nicht bis zum nächsten Abgleich stehen bleiben."""
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from app.crons.calendar_sync_service import _status_schreiben, hinweise_erledigt, letzter_status

    fabrik = async_sessionmaker(async_engine, class_=AsyncSession, expire_on_commit=False)
    eintraege = [
        {"group_id": GRUPPE, "halbjahr": 2, "stunden": 3, "ab": "2027-02-01"},
        {"group_id": ZWEITE, "halbjahr": 2, "stunden": 1, "ab": "2027-02-01"},
    ]
    try:
        async with fabrik() as db:
            await _status_schreiben(db, LEHRKRAFT, "ok", neu_erzeugen=eintraege, beenden_vorschlag=[GRUPPE, ZWEITE])
            await hinweise_erledigt(db, GRUPPE, halbjahr=1)   # anderes Halbjahr: bleibt
            await hinweise_erledigt(db, GRUPPE, halbjahr=2)
            await db.commit()
            stand = await letzter_status(db, LEHRKRAFT)
            assert stand["neu_erzeugen"] == eintraege[1:]
            assert stand["beenden_vorschlag"] == [GRUPPE, ZWEITE]

            await hinweise_erledigt(db, ZWEITE, beenden=True)
            await db.commit()
            stand = await letzter_status(db, LEHRKRAFT)
            assert stand["neu_erzeugen"] == []
            assert stand["beenden_vorschlag"] == [GRUPPE]
    finally:
        async with fabrik() as db:
            await db.execute(text("DELETE FROM calendar_sync_status WHERE pseudonym = :p"), {"p": LEHRKRAFT})
            await db.commit()
