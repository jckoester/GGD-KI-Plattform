"""Der Stundenplan der Foto-Welt (BL Teil B, Schritt 20): ein Adapter ohne WebUntis.

Er muss erfüllen, was die App von einer Quelle braucht, und genau die Fälle liefern, die die
Hilfe zeigt — 14-täglich, Ausfall, Vertretung, Verlegung.
"""
import asyncio
import importlib.util
from datetime import date
from pathlib import Path

from app.calendar.base import LessonState

_PFAD = Path(__file__).resolve().parents[2] / "scripts" / "foto_stundenplan.py"


def _modul():
    spec = importlib.util.spec_from_file_location("foto_stundenplan", _PFAD)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_gewoehnliche_woche_hat_den_plan_der_foto_welt():
    m = _modul()
    stunden = m.stunden_der_woche(date(2027, 3, 9))        # KW 10, gerade
    paare = {(s.date.weekday(), s.start_period, s.subject, s.class_names) for s in stunden}
    assert (1, 3, "CH", ("8b",)) in paare                 # wie RASTER_8B in foto_welt.py
    assert (3, 5, "CH", ("8c",)) in paare
    assert all(s.state is LessonState.REGULAR for s in stunden)
    assert len({s.external_uid for s in stunden}) == len(stunden)


def test_freitagsstunde_der_6a_nur_in_geraden_wochen():
    m = _modul()
    def freitags(tag):
        return [s for s in m.stunden_der_woche(tag) if s.date.weekday() == 4]
    assert freitags(date(2027, 3, 9))                      # KW 10
    assert not freitags(date(2027, 3, 16))                 # KW 11


def test_woche_von_heute_hat_ausfall_vertretung_verlegung():
    m = _modul()
    stunden = m.stunden_der_woche(m.AENDERUNGSWOCHE)
    nach = {(s.date.weekday(), s.class_names): s for s in stunden if s.state is not LessonState.SHIFTED}
    assert nach[(3, ("8c",))].state is LessonState.CANCELLED
    assert nach[(0, ("6a",))].covered_by == "KRA"
    ursprung = nach[(2, ("6a",))]
    assert ursprung.reschedule and ursprung.reschedule.is_source
    ziel = [s for s in stunden if s.state is LessonState.SHIFTED]
    assert len(ziel) == 1 and ziel[0].reschedule.is_source is False
    assert nach[(1, ("8b",))].state is LessonState.REGULAR   # die 8b bleibt, wie sie ist


def test_adapter_kennt_nur_das_eigene_kuerzel():
    m = _modul()
    a = m.FotoStundenplan(server="foto", user="", password="", school="")

    async def lauf():
        async with a:
            return await a.kuerzel(), await a.fetch_week("BER", date(2027, 3, 9)), await a.fetch_week("XYZ", date(2027, 3, 9))
    kuerzel, eigene, fremde = asyncio.run(lauf())
    assert "BER" in kuerzel and eigene.lessons and not fremde.lessons


def test_einhaengen_ersetzt_nur_den_adapter_von_webuntis(monkeypatch):
    import app.calendar.service as service

    m = _modul()
    monkeypatch.setattr(service, "WebUntisAdapter", service.WebUntisAdapter)  # nach dem Test zurück
    monkeypatch.setattr(service.settings, "webuntis_server", "foto")
    m.einhaengen()
    assert isinstance(service.get_adapter(), m.FotoStundenplan)
