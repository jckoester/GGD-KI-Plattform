"""Unit-Tests: Zuordnung eines Krisenfalls (Päckchen BV, Schritt 4).

Reine Funktionen (`kontonamen`, `suche_treffer`) und die Kommandozeile des Skripts; den Weg über
die Datenbank prüft `tests/integration/test_krisenfall_zuordnen.py`.
"""

import importlib.util
import io
import os
from pathlib import Path

import pytest

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://test:test@localhost/test")
os.environ.setdefault("SCHOOL_SECRET", "test-secret")
os.environ.setdefault("JWT_SECRET", "test-jwt")
os.environ.setdefault("PUBLIC_STUDENT_GRADES", "[5,6,7,8,9,10,11,12]")

from app.auth.pseudonym import pseudonymize
from app.crisis import identifizierung as ident

GEHEIM = "schulgeheimnis"
SKRIPT = Path(__file__).resolve().parents[2] / "scripts" / "krisenfall_zuordnen.py"


def _skript():
    # `backend/scripts` ist kein Paket (Konflikt mit `scripts/` der Wurzel, CLAUDE.md).
    spec = importlib.util.spec_from_file_location("krisenfall_zuordnen", SKRIPT)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


def test_kontonamen_ohne_leere_und_kommentare():
    zeilen = ["max.muster\n", "\n", "  # Klasse 8a\n", "  erika.beispiel  \n"]
    assert ident.kontonamen(zeilen) == ["max.muster", "erika.beispiel"]


def test_treffer_unter_vielen():
    namen = [f"person.{i}" for i in range(750)]
    ziel = pseudonymize("person.417", GEHEIM)
    assert ident.suche_treffer(ziel, namen, GEHEIM) == "person.417"


def test_kein_treffer():
    assert ident.suche_treffer(pseudonymize("fremd", GEHEIM), ["a", "b"], GEHEIM) is None


def test_export_in_grossschreibung_trifft_trotzdem():
    ziel = pseudonymize("max.muster", GEHEIM)
    assert ident.suche_treffer(ziel, ["Max.Muster"], GEHEIM) == "max.muster"


def test_anderes_geheimnis_trifft_nicht():
    ziel = pseudonymize("max.muster", "anderes")
    assert ident.suche_treffer(ziel, ["max.muster"], GEHEIM) is None


def _main(monkeypatch, capsys, *, eingabe, ergebnis=None, fehler=None, tty=False):
    modul = _skript()
    stdin = io.StringIO(eingabe)
    stdin.isatty = lambda: tty
    monkeypatch.setattr(modul.sys, "stdin", stdin)
    monkeypatch.setattr(modul.sys, "argv", ["x", "--fall", "3f9c2b81", "--admin", "a3f9c2b81e04"])
    gesehen = {}

    async def lauf(fall, admin, namen):
        gesehen["namen"] = namen
        if fehler:
            raise fehler
        return ergebnis

    monkeypatch.setattr(modul, "lauf", lauf)
    code = modul.main()
    return code, capsys.readouterr(), gesehen


def test_cli_treffer(monkeypatch, capsys):
    code, out, gesehen = _main(monkeypatch, capsys, eingabe="a\nb\n", ergebnis="b")
    assert code == 0
    assert "Treffer: b" in out.out
    assert gesehen["namen"] == ["a", "b"]


def test_cli_kein_treffer_nennt_keinen_namen(monkeypatch, capsys):
    code, out, _ = _main(monkeypatch, capsys, eingabe="anna.x\nbert.y\n", ergebnis=None)
    assert code == 1
    assert "Kein Treffer unter 2 Kontonamen" in out.out
    assert "anna.x" not in out.out and "bert.y" not in out.out


def test_cli_ohne_standardeingabe(monkeypatch, capsys):
    code, out, gesehen = _main(monkeypatch, capsys, eingabe="", tty=True)
    assert code == 2
    assert "Standardeingabe" in out.err
    assert "namen" not in gesehen


def test_cli_fehler_wird_lesbar(monkeypatch, capsys):
    code, out, _ = _main(monkeypatch, capsys, eingabe="a\n",
                         fehler=ident.AuftragFehler(404, "Zu dieser Fall-Nummer gibt es keinen offenen Auftrag."))
    assert code == 2
    assert "keinen offenen Auftrag" in out.err


@pytest.mark.parametrize("kennung", ["abc", "xyzxyzxyzxyz"])
async def test_kennung_ungueltig(kennung):
    with pytest.raises(ident.AuftragFehler) as exc:
        await ident.admin_zur_kennung(None, kennung)
    assert exc.value.status == 422
