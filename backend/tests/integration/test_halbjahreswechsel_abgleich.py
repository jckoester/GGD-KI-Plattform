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
            await _status_schreiben(db, LEHRKRAFT, "ok", neu_erzeugen=eintrag)
            assert (await letzter_status(db, LEHRKRAFT))["neu_erzeugen"] == eintrag

            await _status_schreiben(db, LEHRKRAFT, "nicht_erreichbar", fehler="weg")
            assert (await letzter_status(db, LEHRKRAFT))["neu_erzeugen"] == eintrag

            await _status_schreiben(db, LEHRKRAFT, "ok", neu_erzeugen=[])
            assert (await letzter_status(db, LEHRKRAFT))["neu_erzeugen"] == []
    finally:
        async with fabrik() as db:
            await db.execute(text("DELETE FROM calendar_sync_status WHERE pseudonym = :p"), {"p": LEHRKRAFT})
            await db.commit()
