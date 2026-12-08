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
