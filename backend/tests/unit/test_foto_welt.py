"""Die Foto-Welt (BL Teil B, Schritt 9) löscht ihre Datenbank beim Aufbau — sie darf nie eine andere treffen."""
import importlib.util
from pathlib import Path

import pytest

_PFAD = Path(__file__).resolve().parents[2] / "scripts" / "foto_welt.py"


def _modul():
    spec = importlib.util.spec_from_file_location("foto_welt", _PFAD)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


@pytest.mark.parametrize("url", ["postgresql+asyncpg://u:p@localhost:5432/ggd_ki",
                                 "postgresql+asyncpg://u:p@localhost:5432/ggd_ki_test", ""])
def test_bricht_ohne_foto_datenbank_ab(monkeypatch, url):
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("FOTO_PASSWORT", "x")
    with pytest.raises(SystemExit):
        _modul()._pruefe_umgebung()


def test_nimmt_die_foto_datenbank(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://u:p@localhost:5432/ggd_ki_foto")
    monkeypatch.setenv("FOTO_PASSWORT", "x")
    assert _modul()._pruefe_umgebung().endswith("/ggd_ki_foto")


def test_ohne_passwort_kein_aufbau(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://u:p@localhost:5432/ggd_ki_foto")
    monkeypatch.delenv("FOTO_PASSWORT", raising=False)
    with pytest.raises(SystemExit):
        _modul()._pruefe_umgebung()


# ── Verteilung der Termine (Jan, 08.12.2026: Klassenarbeiten, Puffer verteilt) ──────────────

from datetime import date, timedelta  # noqa: E402
from types import SimpleNamespace  # noqa: E402


def _termine(von: date, bis: date, ferien):
    """Dienstags eine Doppelstunde, außer in den Ferien."""
    tage, d = [], von
    while d <= bis:
        if d.weekday() == 1 and not any(f.von <= d <= f.bis for f in ferien):
            tage.append(SimpleNamespace(id=f"s{d}", date=d, periods=2))
        d += timedelta(days=1)
    return tage


def _ferien(von, bis):
    return SimpleNamespace(von=von, bis=bis)


def test_verteilung_wie_im_alltag():
    m = _modul()
    ferien = [_ferien(date(2026, 10, 26), date(2026, 11, 1)), _ferien(date(2026, 12, 23), date(2027, 1, 10))]
    slots = _termine(date(2026, 9, 14), date(2027, 1, 31), ferien)
    kapitel = [{"id": 1, "title": "A", "std": 4}, {"id": 2, "title": "B", "std": 7}]
    ablauf = m._verteilen(slots, kapitel, ferien)
    art = {t.date: (a, inhalt) for a, inhalt, ts in ablauf for t in ts}

    assert art[date(2026, 12, 8)][0] == "pruefung"                 # Klassenarbeit
    assert art[date(2026, 10, 20)][0] == "puffer"                  # letzter Termin vor den Herbstferien
    assert art[date(2026, 12, 22)][0] == "puffer"                  # vor den Weihnachtsferien
    assert all(art[t.date][0] == "puffer" for t in slots[-2:])     # zwei vor dem Ende
    unterricht = {k: sum(len(ts) for a, x, ts in ablauf if a == "kapitel" and x["id"] == k) for k in (1, 2)}
    assert unterricht == {1: 2, 2: 3}                              # 7 Stunden → 3 Doppelstunden, kein Überhang
    # Kapitel in ihrer Reihenfolge, jeder Termin genau einmal verplant.
    reihe = [x["id"] for a, x, ts in ablauf if a == "kapitel"]
    assert reihe == sorted(reihe)
    assert sum(len(ts) for _, _, ts in ablauf) == len(slots)


def test_verteilung_reicht_es_nicht_fallen_ferienpuffer_weg():
    m = _modul()
    ferien = [_ferien(date(2026, 10, 26), date(2026, 11, 1))]
    slots = _termine(date(2026, 9, 14), date(2026, 11, 17), ferien)   # 9 Termine
    kapitel = [{"id": 1, "title": "A", "std": 12}]                   # braucht 6
    ablauf = m._verteilen(slots, kapitel, ferien)
    assert sum(len(ts) for a, _, ts in ablauf if a == "kapitel") == 6


def test_fachschaftsplan_grob_und_deckungsgleich():
    m = _modul()
    ferien = [_ferien(date(2026, 10, 26), date(2026, 11, 1)), _ferien(date(2026, 12, 23), date(2027, 1, 10))]
    slots = _termine(date(2026, 9, 14), date(2027, 1, 31), ferien)
    kapitel = [{"id": 1, "title": "A", "std": 4}, {"id": 2, "title": "B", "std": 7}]
    plan = m._fachschaftsplan(m._verteilen(slots, kapitel, ferien))
    assert [a["titel"] for a in plan if not a.get("puffer")] == ["A", "B"]   # je Kapitel ein Abschnitt
    assert sum(a["wochen"] for a in plan) == len(slots)                      # liegt auf dem Planer
    assert all(not (x.get("puffer") and y.get("puffer")) for x, y in zip(plan, plan[1:]))  # Puffer zusammengefasst


def test_zeitstempel_nur_in_der_foto_datenbank(monkeypatch):
    """`zeitstempel` schreibt in jede Tabelle — wie `aufbauen` nur, wenn die Datenbank „foto“ heißt."""
    import asyncio

    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://u:p@localhost:5432/ggd_ki")
    with pytest.raises(SystemExit):
        asyncio.run(_modul().zeitstempel())
