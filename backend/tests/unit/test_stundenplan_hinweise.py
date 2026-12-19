"""Hinweisliste aus dem Stundenplan-Abgleich (Päckchen F, Schritt 5).

Die Hinweise ergeben sich aus dem Zustand der Termine. Diese Tests prüfen die Regeln,
nicht die Datenbank: Erledigt die Lehrkraft etwas, muss der Hinweis verschwinden, und
von Hand Eingetragenes gehört nicht in die Liste.
"""
from datetime import date, timedelta
from types import SimpleNamespace
from uuid import uuid4

from app.planning.hinweise import (
    AUSFALL_OFFEN,
    VERLEGUNG_OFFEN,
    VERLEGUNG_OHNE_ZIEL,
    VERLEGUNG_ZURUECKGENOMMEN,
    ZURUECKGENOMMEN,
    stundenplan_hinweise,
)

TAG = date(2027, 3, 10)


def termin(sp=1, *, kategorie="unterricht", source="import", anpassung=False, thema=None,
           verlegt_auf=None, tag=TAG, geprueft=False, zurueck_von=None):
    return SimpleNamespace(
        id=uuid4(), group_id=1, date=tag, start_period=sp, kategorie=kategorie,
        source=source, anpassung_noetig=anpassung, thema=thema, ue_node_id=None,
        stunde_node_id=None, verlegt_auf_slot_id=verlegt_auf, verlegung_geprueft=geprueft,
        zurueckgenommen_von_slot_id=zurueck_von,
    )


def test_ausfall_mit_inhalt_ist_offen():
    s = termin(kategorie="ausfall", anpassung=True, thema="Titration")
    (h,) = stundenplan_hinweise([s])
    assert h.art == AUSFALL_OFFEN and h.slot_id == s.id


def test_ausfall_ohne_inhalt_braucht_keinen_hinweis():
    s = termin(kategorie="ausfall", anpassung=False)
    assert stundenplan_hinweise([s]) == []


def test_verlegung_mit_inhalt_am_ursprung_zeigt_den_zieltermin():
    ziel = termin(sp=4, tag=TAG.replace(day=11))
    ursprung = termin(kategorie="verlegt", thema="Bruchrechnung", verlegt_auf=ziel.id)
    (h,) = stundenplan_hinweise([ursprung, ziel])
    assert h.art == VERLEGUNG_OFFEN
    assert h.ziel_id == ziel.id and h.ziel_datum == ziel.date and h.ziel_start_period == 4


def test_verlegung_mit_inhalt_verschwindet_erst_nach_pruefung_durch_die_lehrkraft():
    ziel = termin(sp=4, tag=TAG + timedelta(days=1))
    ursprung = termin(kategorie="verlegt", thema="Bruchrechnung", verlegt_auf=ziel.id)
    assert [h.art for h in stundenplan_hinweise([ursprung, ziel])] == [VERLEGUNG_OFFEN]

    geprueft = termin(kategorie="verlegt", thema="Bruchrechnung", verlegt_auf=ziel.id, geprueft=True)
    assert stundenplan_hinweise([geprueft, ziel]) == []


def test_verlegung_ist_erledigt_sobald_der_inhalt_am_ziel_steht():
    ziel = termin(sp=4, tag=TAG.replace(day=11), thema="Bruchrechnung")
    ursprung = termin(kategorie="verlegt", thema="Bruchrechnung", verlegt_auf=ziel.id)
    assert stundenplan_hinweise([ursprung, ziel]) == []


def test_verlegung_ohne_inhalt_am_ursprung_ist_nichts_zu_tun():
    ziel = termin(sp=4, tag=TAG.replace(day=11))
    ursprung = termin(kategorie="verlegt", verlegt_auf=ziel.id)
    assert stundenplan_hinweise([ursprung, ziel]) == []


def test_verlegung_ohne_zieltermin_wird_gemeldet():
    ursprung = termin(kategorie="verlegt", thema="Bruchrechnung", verlegt_auf=None)
    (h,) = stundenplan_hinweise([ursprung])
    assert h.art == VERLEGUNG_OHNE_ZIEL


def test_zieltermin_als_ausfall_gilt_nicht_als_aufnahme():
    ziel = termin(sp=4, tag=TAG.replace(day=11), kategorie="ausfall")
    ursprung = termin(kategorie="verlegt", thema="Bruchrechnung", verlegt_auf=ziel.id)
    assert stundenplan_hinweise([ursprung, ziel]) == []


def test_ruecknahme_mit_inhalt_bleibt_offen_bis_geprueft():
    s = termin(kategorie="unterricht", anpassung=True, thema="Titration")
    (h,) = stundenplan_hinweise([s])
    assert h.art == ZURUECKGENOMMEN
    s.anpassung_noetig = False
    assert stundenplan_hinweise([s]) == []


def test_von_hand_eingetragenes_gehoert_nicht_in_die_liste():
    s = termin(kategorie="ausfall", source="manual", anpassung=True, thema="Titration")
    assert stundenplan_hinweise([s]) == []


def test_reihenfolge_folgt_datum_und_stunde():
    spaet = termin(sp=5, kategorie="ausfall", anpassung=True, thema="A")
    frueh = termin(sp=2, kategorie="ausfall", anpassung=True, thema="B")
    hinweise = stundenplan_hinweise([spaet, frueh])
    assert [h.slot_id for h in hinweise] == [frueh.id, spaet.id]


# ── Zurückgenommene Verlegung, Stoff noch am Ziel (Nachtrag 18.12.) ─────────────


def test_zurueckgenommene_verlegung_zeigt_den_weg_zurueck():
    ursprung = termin(sp=5)
    ziel = termin(sp=3, tag=TAG + timedelta(days=1), thema="Ionenbindung", anpassung=True,
                  zurueck_von=ursprung.id)
    (h,) = stundenplan_hinweise([ursprung, ziel])
    assert h.art == VERLEGUNG_ZURUECKGENOMMEN and h.slot_id == ziel.id
    assert h.ziel_id == ursprung.id and h.zurueck_moeglich is True
    # Vom Abgleich angelegt: Stehenlassen ergäbe eine Stunde, die es nicht gibt.
    assert h.bleiben_moeglich is False
    assert "10.3., 5. Stunde" in h.text


def test_musterstunde_als_ziel_darf_den_stoff_behalten():
    ursprung = termin(sp=5)
    ziel = termin(sp=3, source="pattern", thema="Ionenbindung", zurueck_von=ursprung.id)
    (h,) = stundenplan_hinweise([ursprung, ziel])
    assert h.bleiben_moeglich is True


def test_belegter_oder_ausgefallener_ursprung_nimmt_nichts_zurueck():
    for ursprung in (termin(sp=5, thema="Anderes"), termin(sp=5, kategorie="ausfall")):
        ziel = termin(sp=3, thema="Ionenbindung", zurueck_von=ursprung.id)
        (h,) = stundenplan_hinweise([ursprung, ziel])
        assert h.zurueck_moeglich is False


def test_leeres_ziel_braucht_keinen_hinweis_und_keinen_zweiten():
    ursprung = termin(sp=5)
    leer = termin(sp=3, anpassung=True, zurueck_von=ursprung.id)
    assert stundenplan_hinweise([ursprung, leer]) == []
    # Mit Inhalt und `anpassung_noetig` aus dem Import: nur der neue Hinweis, nicht zusätzlich
    # „zurückgenommen“.
    voll = termin(sp=3, anpassung=True, thema="X", zurueck_von=ursprung.id)
    assert [h.art for h in stundenplan_hinweise([ursprung, voll])] == [VERLEGUNG_ZURUECKGENOMMEN]
