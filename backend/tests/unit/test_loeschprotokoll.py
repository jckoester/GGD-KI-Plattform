"""Löschprotokoll außerhalb der Datenbank (0.73, Päckchen BQ, F4–F5).

Wächter:
1. Jede eigene Pseudonym-Spalte aus `SPALTEN` ist entschieden: protokolliert (`ARTEN`) oder mit
   Grund ausgenommen (`AUSGENOMMEN`). Eine neue Tabelle mit eigenen Daten fällt sonst still
   durch — nach dem Zurückspielen einer Sicherung käme ihr Gelöschtes wieder.
2. Die Löschwege aus F4 rufen das Protokoll **vor** der Löschung auf.
3. Jeder Widerruf eines Zugangs (`revoked_at` an `PersonalAccessToken`) vermerkt ihn.

Dazu das Verhalten: Zeile ohne Inhalt, Rechte 600, wirft nie, Lesen ab Datum, Abräumen.
"""
import inspect
import json
import logging
import re
import stat
from datetime import date, datetime, timezone
from pathlib import Path
from uuid import uuid4

import pytest

from app.config import settings
from app.datenschutz import loeschprotokoll
from app.datenschutz.loeschprotokoll import ARTEN, AUSGENOMMEN
from app.datenschutz.pseudonymspalten import SPALTEN

APP = Path(__file__).resolve().parents[2] / "app"


# ── Wächter ──────────────────────────────────────────────────────────────────


def _eigene_tabellen() -> set[str]:
    return {k.split(".")[0] for k, v in SPALTEN.items() if v.eigen}


def test_jede_eigene_tabelle_ist_entschieden():
    entschieden = {a.tabelle for a in ARTEN.values()} | set(AUSGENOMMEN)
    offen = sorted(_eigene_tabellen() - entschieden)
    assert not offen, f"Eigene Daten ohne Entscheidung fürs Löschprotokoll: {offen}"


def test_ausnahmen_gehoeren_zu_eigenen_tabellen():
    assert not set(AUSGENOMMEN) - _eigene_tabellen()
    assert all(a.tabelle in _eigene_tabellen() for a in ARTEN.values())


def _quelle(modul: str, funktion: str) -> str:
    import importlib

    return inspect.getsource(getattr(importlib.import_module(modul), funktion))


@pytest.mark.parametrize("modul, funktion, aufruf, loeschung", [
    ("app.chat.router", "delete_conversation", 'vermerke("chat"', "chat_auf_wunsch_loeschen("),
    ("app.artifacts.router", "delete_artifact_endpoint", 'vermerke("produkt"', "store.delete_artifact("),
    ("app.feedback.service", "ziehe_zurueck", 'vermerke("rueckmeldung"', "await db.delete(eintrag)"),
    ("app.datenschutz.router", "post_inhalte_loeschen", 'vermerke("inhalte"', "await loesche_inhalte("),
    ("app.auth.router", "_widerspruch", 'vermerke("widerspruch"', "widerspruch_vollziehen("),
    ("app.auth.tokens", "widerrufe", "vermerke_widerruf(", "await db.commit()"),
    ("app.auth.jwt", "JwtService", 'vermerke("sitzung"', "await db.commit()"),
    ("app.api.admin.users", "revoke_sessions", 'vermerke("sitzungen"', "await db.commit()"),
    ("app.auth.audit", "upsert_pseudonym_audit", 'vermerke("sitzungen"', "await db.commit()"),
])
def test_loeschweg_vermerkt_vor_der_loeschung(modul, funktion, aufruf, loeschung):
    quelle = _quelle(modul, funktion)
    assert aufruf in quelle, f"{modul}.{funktion} ruft das Löschprotokoll nicht auf"
    assert quelle.index(aufruf) < quelle.index(loeschung), f"{modul}.{funktion}: Vermerk erst nach der Löschung"


def test_chat_vermerk_auch_beim_ausblenden():
    """Ein Chat mit Krisen-Hinweis wird nur ausgeblendet; zurückgespielt stünde er wieder im Verlauf.
    Ausblenden und Löschen stecken beide in `chat_auf_wunsch_loeschen` — die Route vermerkt davor."""
    assert "hidden_by_user = True" in _quelle("app.chat.loeschen", "chat_auf_wunsch_loeschen")
    assert "hidden_by_user" not in _quelle("app.chat.router", "delete_conversation")


#: Widerruft, ohne zu vermerken — mit Grund.
OHNE_VERMERK = {
    "datenschutz/nachholen.py": "holt Vermerke nach; ein neuer Vermerk verdoppelte die Zeile",
}


def test_jeder_widerruf_eines_zugangs_wird_vermerkt():
    funde = {}
    for datei in APP.rglob("*.py"):
        text = datei.read_text(encoding="utf-8")
        if "PersonalAccessToken" not in text or str(datei.relative_to(APP)) in OHNE_VERMERK:
            continue
        widerrufe = len(re.findall(r"\.values\(revoked_at=", text))
        vermerke = len(re.findall(r"vermerke_widerruf\(", text)) - text.count("def vermerke_widerruf(")
        if widerrufe != vermerke:
            funde[str(datei.relative_to(APP))] = (widerrufe, vermerke)
    assert not funde, f"Widerruf ohne Vermerk (Widerrufe, Vermerke): {funde}"


# ── Verhalten ────────────────────────────────────────────────────────────────


@pytest.fixture
def ordner(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "loeschprotokoll_dir", str(tmp_path / "lp"))
    return tmp_path / "lp"


def test_vermerk_ohne_inhalt_und_nur_fuer_den_eigentuemer_lesbar(ordner):
    kennung = uuid4()
    zeit = datetime(2026, 11, 29, 14, 5, tzinfo=timezone.utc)
    loeschprotokoll.vermerke("chat", kennung=kennung, jetzt=zeit)
    loeschprotokoll.vermerke("inhalte", pseudonym="pseudo-1", jetzt=zeit)

    datei = ordner / "2026-11-29.jsonl"
    zeilen = [json.loads(z) for z in datei.read_text().splitlines()]
    assert zeilen == [
        {"zeit": zeit.isoformat(), "art": "chat", "kennung": str(kennung)},
        {"zeit": zeit.isoformat(), "art": "inhalte", "pseudonym": "pseudo-1"},
    ]
    assert stat.S_IMODE(datei.stat().st_mode) == 0o600
    assert stat.S_IMODE(ordner.stat().st_mode) == 0o700


def test_vermerk_wirft_nie(tmp_path, monkeypatch, caplog):
    blockiert = tmp_path / "datei"
    blockiert.write_text("x")
    monkeypatch.setattr(settings, "loeschprotokoll_dir", str(blockiert / "lp"))
    with caplog.at_level(logging.ERROR):
        loeschprotokoll.vermerke("chat", kennung=uuid4())        # Verzeichnis nicht anlegbar
        loeschprotokoll.vermerke("chat")                         # Kennung fehlt
        loeschprotokoll.vermerke("gibt-es-nicht", kennung="x")   # unbekannte Art
    assert caplog.text.count("Löschprotokoll") == 3


def test_lies_ab_datum_und_ueberspringt_kaputte_zeilen(ordner, caplog):
    for tag in (27, 28, 29):
        loeschprotokoll.vermerke("produkt", kennung=f"id-{tag}",
                                 jetzt=datetime(2026, 11, tag, 12, tzinfo=timezone.utc))
    with (ordner / "2026-11-28.jsonl").open("a") as f:
        f.write("{kaputt\n")
    (ordner / "notiz.jsonl").write_text("{}\n")

    with caplog.at_level(logging.WARNING):
        eintraege = loeschprotokoll.lies(date(2026, 11, 28))
    assert [e["kennung"] for e in eintraege] == ["id-28", "id-29"]
    assert "unlesbar" in caplog.text
    assert loeschprotokoll.lies(date(2026, 11, 1), bis=date(2026, 11, 27))[0]["kennung"] == "id-27"


def test_lies_ohne_verzeichnis(ordner):
    assert loeschprotokoll.lies(date(2026, 1, 1)) == []


def test_raeume_auf_haelt_aufbewahrung_plus_einen_tag(ordner):
    for tag in range(18, 30):
        loeschprotokoll.vermerke("chat", kennung="x", jetzt=datetime(2026, 11, tag, tzinfo=timezone.utc))
    weg = loeschprotokoll.raeume_auf(heute=date(2026, 11, 29), aufbewahrung_tage=7)
    # 7 + 1 Tage zurück ist der 21.11. — er bleibt, der 20.11. geht.
    assert weg == [f"2026-11-{t}.jsonl" for t in range(18, 21)]
    assert sorted(p.name for p in ordner.iterdir())[0] == "2026-11-21.jsonl"


def test_raeume_auf_nimmt_die_einstellung(ordner, monkeypatch):
    monkeypatch.setattr(settings, "backup_keep_days", 2)
    for tag in (25, 26, 27, 28, 29):
        loeschprotokoll.vermerke("chat", kennung="x", jetzt=datetime(2026, 11, tag, tzinfo=timezone.utc))
    assert loeschprotokoll.raeume_auf(heute=date(2026, 11, 29)) == ["2026-11-25.jsonl"]


def test_sitzung_mit_ablauf_und_pseudonym(ordner):
    zeit = datetime(2026, 11, 29, 9, tzinfo=timezone.utc)
    bis = datetime(2026, 12, 29, 9, tzinfo=timezone.utc)
    loeschprotokoll.vermerke("sitzung", kennung="jti-1", pseudonym="p", bis=bis, jetzt=zeit)
    loeschprotokoll.vermerke("sitzungen", pseudonym="p", ab=zeit, jetzt=zeit)
    loeschprotokoll.vermerke("sitzung", kennung="jti-2", pseudonym="p", jetzt=zeit)   # bis fehlt
    assert loeschprotokoll.lies(date(2026, 11, 29)) == [
        {"zeit": zeit.isoformat(), "art": "sitzung", "kennung": "jti-1", "pseudonym": "p", "bis": bis.isoformat()},
        {"zeit": zeit.isoformat(), "art": "sitzungen", "pseudonym": "p", "ab": zeit.isoformat()},
    ]
