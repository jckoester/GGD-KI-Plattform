"""Unit-Tests für den Editions-Fahrplan-Loader (app.context.editions)."""

from pathlib import Path

import pytest
import yaml

from app.context.editions import (
    Edition,
    aktive_bp_version,
    aktive_edition,
    load_edition_schedule,
    load_subjects_config,
    obergrenze,
    parse_schuljahr_start,
)


def _cfg(editionen):
    return {"bildungsplan_default": {"bp_basis": "BP2016BW", "editionen": editionen}}


# Fahrplan wie in der echten subjects.yaml — Basis · V2 (vollständig) · V3 (wächst).
_SCHEDULE = load_edition_schedule(
    _cfg(
        [
            {"suffix": ""},
            {"suffix": ".V2", "ab_schuljahr": "2016/17", "einstieg_stufen": [5, 13]},
            {"suffix": ".V3", "ab_schuljahr": "2026/27",
             "einstieg_stufen": [5, 7], "wachstum": "nach_oben"},
        ]
    )
)


def test_parse_schuljahr_start():
    assert parse_schuljahr_start("2026/27") == 2026
    assert parse_schuljahr_start("2016/17") == 2016
    with pytest.raises(ValueError):
        parse_schuljahr_start("kein-jahr")


def test_load_schedule_order_and_bp_version():
    # Reihenfolge im YAML bewusst durcheinander → Loader sortiert alt→neu.
    eds = load_edition_schedule(
        _cfg(
            [
                {"suffix": ".V3", "ab_schuljahr": "2026/27",
                 "einstieg_stufen": [5, 7], "wachstum": "nach_oben"},
                {"suffix": ""},
                {"suffix": ".V2", "ab_schuljahr": "2016/17",
                 "einstieg_stufen": [5, 13]},
            ]
        )
    )
    assert [e.suffix for e in eds] == ["", ".V2", ".V3"]
    assert [e.bp_version for e in eds] == ["2016", "2016.V2", "2016.V3"]
    assert eds[0].ab_jahr is None  # Basis = immer gültiger Fallback
    v3 = eds[2]
    assert v3.ab_jahr == 2026
    assert (v3.einstieg_min, v3.einstieg_max) == (5, 7)
    assert v3.wachstum == "nach_oben"
    assert eds[1].wachstum == "keine"  # Default


def test_fallback_to_global_suffix_when_no_schedule():
    eds = load_edition_schedule(
        {"bildungsplan_default": {"bp_basis": "BP2016BW", "suffix": ""}}
    )
    assert len(eds) == 1
    assert eds[0] == Edition("", "2016", None, None, None, "keine")


@pytest.mark.parametrize(
    "bad",
    [
        [{"suffix": "V2"}],                                  # Suffix ohne Punkt
        [{"suffix": ".V2"}, {"suffix": ".V2"}],              # Duplikat
        [{"suffix": ".V3", "einstieg_stufen": [7, 5]}],      # min > max
        [{"suffix": ".V3", "einstieg_stufen": [5]}],         # falsche Länge
        [{"suffix": ".V3", "wachstum": "seitwärts"}],        # unbekanntes wachstum
    ],
)
def test_validation_errors(bad):
    with pytest.raises(ValueError):
        load_edition_schedule(_cfg(bad))


def test_real_subjects_yaml_parses():
    p = Path(__file__).resolve().parents[3] / "config" / "subjects.yaml"
    if not p.exists():
        pytest.skip("config/subjects.yaml nicht gefunden")
    cfg = yaml.safe_load(p.read_text(encoding="utf-8"))
    by_suffix = {e.suffix: e for e in load_edition_schedule(cfg)}
    assert {"", ".V2", ".V3"} <= set(by_suffix)
    assert by_suffix[".V3"].ab_jahr == 2026
    assert (by_suffix[".V3"].einstieg_min, by_suffix[".V3"].einstieg_max) == (5, 7)
    assert by_suffix[".V2"].bp_version == "2016.V2"


@pytest.mark.parametrize(
    "jahr,stufe,erwartet",
    [
        (2026, 5, "2016.V3"),   # V3-Einstieg
        (2026, 7, "2016.V3"),   # oberer Rand des V3-Einstiegs
        (2026, 8, "2016.V2"),   # über der V3-Frontier → V2
        (2027, 8, "2016.V3"),   # Frontier ein Jahr gewachsen → 8 jetzt V3
        (2031, 12, "2016.V3"),  # V3 hat alle Stufen erreicht
        (2016, 5, "2016.V2"),   # V2 in Kraft, V3 noch nicht
        (2015, 5, "2016"),      # vor V2 → Basis-Fallback
    ],
)
def test_aktive_edition_jahrestabelle(jahr, stufe, erwartet):
    assert aktive_edition(_SCHEDULE, stufe, jahr).bp_version == erwartet


def test_frontier_waechst_nicht_unter_einstieg():
    # Untere Grenze bleibt 5; eine (hypothetische) Stufe 4 fällt auf Basis zurück.
    assert aktive_edition(_SCHEDULE, 4, 2030).bp_version == "2016"


def test_inhalts_fallback():
    # V3 laut Fahrplan in Kraft (2026, Stufe 5), aber noch NICHT importiert:
    verf = {"2016", "2016.V2"}
    assert aktive_edition(_SCHEDULE, 5, 2026, verf).bp_version == "2016.V2"
    # sobald die V3-Knoten da sind, schaltet es selbsttätig um:
    assert aktive_edition(_SCHEDULE, 5, 2026, verf | {"2016.V3"}).bp_version == "2016.V3"


def test_obergrenze_waechst_jahrgangsweise():
    v3 = next(e for e in _SCHEDULE if e.suffix == ".V3")
    assert obergrenze(v3, 2026) == 7
    assert obergrenze(v3, 2027) == 8
    assert obergrenze(v3, 2031) == 12
    base = next(e for e in _SCHEDULE if e.suffix == "")
    assert obergrenze(base, 2026) is None  # Basis ist unbeschränkt


def test_keine_edition_wenn_liste_leer():
    assert aktive_edition([], 5, 2026) is None


def test_load_subjects_config_from_path(tmp_path):
    f = tmp_path / "s.yaml"
    f.write_text(
        "schuljahr: '2026/27'\nbildungsplan_default:\n  bp_basis: BP2016BW\n",
        encoding="utf-8",
    )
    cfg = load_subjects_config(f)
    assert cfg["schuljahr"] == "2026/27"


def test_aktive_bp_version_gegen_echte_subjects_yaml():
    # Nutzt den echten Fahrplan (Basis/V2/V3); Schuljahr explizit (keine I/O).
    # V3 laut Fahrplan in Kraft (2026, Stufe 5), aber nur Basis+V2 importiert → V2.
    assert aktive_bp_version(5, {"2016", "2016.V2"}, schuljahr_start=2026) == "2016.V2"
    # V3 importiert → V3.
    assert (
        aktive_bp_version(5, {"2016", "2016.V2", "2016.V3"}, schuljahr_start=2026)
        == "2016.V3"
    )
    # Stufe 9 in 2026: V3-Frontier (7) nicht erreicht → V2.
    assert (
        aktive_bp_version(9, {"2016", "2016.V2", "2016.V3"}, schuljahr_start=2026)
        == "2016.V2"
    )
    # Leerer Editionsbestand → None.
    assert aktive_bp_version(5, set(), schuljahr_start=2026) is None


# ── „Gilt noch nicht" vom Fahrplan erklären lassen (Paket 9, AP7) ────────────


class TestGiltAbSchuljahr:
    """Warum ein archivierter Bildungsplan-Knoten archiviert ist — soweit ableitbar.

    ⚠️ **Der Wert dieser Funktion liegt in dem, was sie *nicht* beantwortet.**
    Gemessen am Dev-Bestand (26.09.2026) stecken in `status = 'archived'` mindestens
    drei Ursachen: abgelöste Inhalte, eine alte `bp_id`-Schreibweise (326
    Mathematik-Knoten, gleicher Text, neue ID) und Editionen, die für ihr Fach noch
    nicht gelten. Nur die dritte kann der Fahrplan erklären. Für die anderen liefert
    die Funktion `None`, und die Oberfläche bleibt bei der neutralen Auskunft — sonst
    stünde an einem Knoten mit alter Schreibweise „gilt ab 2027/28", was schlicht
    falsch wäre.
    """

    def test_chemie_v3_gilt_ab_2027(self):
        """Der Fall, der das ausgelöst hat.

        V3 startet 2026/27 in den Stufen 5–7 und wächst jährlich nach oben; Chemie
        beginnt bei Stufe 8. Die Edition erreicht das Fach damit ein Jahr später.
        """
        from app.context.editions import gilt_ab_schuljahr

        assert gilt_ab_schuljahr("2016.V3", 8, 12, schuljahr_start=2026) == 2027

    def test_mathematik_v3_gilt_schon(self):
        """Dasselbe V3, anderes Fach: Mathematik hat die Stufen 5–7, also gilt es."""
        from app.context.editions import gilt_ab_schuljahr

        assert gilt_ab_schuljahr("2016.V3", 5, 13, schuljahr_start=2026) is None

    def test_geltende_edition_gibt_keinen_grund(self):
        from app.context.editions import gilt_ab_schuljahr

        assert gilt_ab_schuljahr("2016.V2", 8, 12, schuljahr_start=2026) is None

    def test_unbekannte_edition_gibt_keinen_grund(self):
        """⚠️ Das Gegenteil von „raten": Was nicht im Fahrplan steht, bleibt unerklärt."""
        from app.context.editions import gilt_ab_schuljahr

        assert gilt_ab_schuljahr("2099.V9", 8, 12, schuljahr_start=2026) is None

    def test_fach_ohne_stufen_gibt_keinen_grund(self):
        from app.context.editions import gilt_ab_schuljahr

        assert gilt_ab_schuljahr("2016.V3", None, None, schuljahr_start=2026) is None

    def test_spaeteres_jahr_verschiebt_die_antwort(self):
        """Ein Jahr später gilt V3 in Chemie — dann gibt es nichts mehr zu erklären."""
        from app.context.editions import gilt_ab_schuljahr

        assert gilt_ab_schuljahr("2016.V3", 8, 12, schuljahr_start=2027) is None

    def test_oberstufe_wartet_laenger(self):
        """Ein Fach, das erst in Klasse 11 beginnt, erreicht V3 erst 2030/31."""
        from app.context.editions import gilt_ab_schuljahr

        assert gilt_ab_schuljahr("2016.V3", 11, 12, schuljahr_start=2026) == 2030


# ── Schuljahre der Vernetzung der Fächer (0.88.6) ────────────────────────────


class TestVernetzungJahre:
    """Bis 0.88.5 bot die Vernetzung nur das laufende und das kommende Schuljahr an. Ein
    V3-Curriculum für Kl. 10 gilt aber erst 2029/30 — seine Vernetzung war nicht zu sehen."""

    def test_ganz_ab_wartet_auf_die_oberste_stufe(self):
        from app.context.editions import ganz_ab

        # Kl. 8–10: V3 erreicht Kl. 8 2027/28, aber erst 2029/30 alle drei
        assert ganz_ab(_SCHEDULE, "2016.V3", 8, 10, 2026) == 2029
        assert ganz_ab(_SCHEDULE, "2016.V3", 10, None, 2026) == 2029

    def test_ganz_ab_none_wenn_schon_alles_gilt(self):
        from app.context.editions import ganz_ab

        assert ganz_ab(_SCHEDULE, "2016.V3", 5, 7, 2026) is None
        assert ganz_ab(_SCHEDULE, "2016.V2", 8, 10, 2026) is None
        assert ganz_ab(_SCHEDULE, "2099.V9", 8, 10, 2026) is None
        assert ganz_ab(_SCHEDULE, "2016.V3", None, None, 2026) is None

    def test_fahrplan_bis_reicht_bis_zur_letzten_einfuehrung(self):
        from app.context.editions import fahrplan_bis

        assert fahrplan_bis(_SCHEDULE, [10], 2026) == 2029
        assert fahrplan_bis(_SCHEDULE, [5, 6, 7, 8, 9, 10, 11, 12, 13], 2026) == 2032
        # Nichts mehr zu ändern: mindestens das kommende Jahr
        assert fahrplan_bis(_SCHEDULE, [5, 6, 7], 2026) == 2027
        assert fahrplan_bis(_SCHEDULE, [], 2026) == 2027
        assert fahrplan_bis(_SCHEDULE, [10], 2030) == 2031

    def test_curriculum_kennt_sein_jahr_der_vernetzung(self, monkeypatch):
        # Der Weg vom Curriculum in die Vernetzung öffnet das Jahr, ab dem es ganz gilt.
        from app.context import editions
        from app.context.router import _vernetzung_schuljahr

        monkeypatch.setattr(editions, "aktuelles_schuljahr_start", lambda: 2026)
        monkeypatch.setattr(editions, "load_subjects_config", lambda: _cfg([
            {"suffix": ""},
            {"suffix": ".V2", "ab_schuljahr": "2016/17", "einstieg_stufen": [5, 13]},
            {"suffix": ".V3", "ab_schuljahr": "2026/27", "einstieg_stufen": [5, 7], "wachstum": "nach_oben"},
        ]))
        baum = {"metadata": {"bp_version": "2016.V3"}, "min_grade": 9, "max_grade": 10}
        assert _vernetzung_schuljahr(baum) == "2029/30"
        assert _vernetzung_schuljahr({**baum, "min_grade": 5, "max_grade": 6}) is None
        assert _vernetzung_schuljahr({**baum, "metadata": {}}) is None
