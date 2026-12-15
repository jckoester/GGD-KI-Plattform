"""Betreiber-Konfiguration in der Datenbank (BY, Stufe B, Schritt 3).

Die drei Prüfungen aus dem Plan: Übernahme genau einmal · Zeile gewinnt gegen Datei ·
kaputte Datei verhindert den Start nicht und wird gemeldet.
"""

from pathlib import Path

import pytest
import pytest_asyncio
from pydantic import BaseModel
from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core import betreiber_konfiguration as bk
from app.db.models import AuditLog, BetreiberKonfiguration


class Probe(BaseModel):
    zahl: int


@pytest.fixture
def datei(tmp_path) -> Path:
    return tmp_path / "probe.yaml"


@pytest_asyncio.fixture
async def fabrik(async_engine):
    return async_sessionmaker(async_engine, class_=AsyncSession, expire_on_commit=False)


@pytest_asyncio.fixture
async def bereich(fabrik, datei, monkeypatch):
    """Ein Testbereich, der nach dem Test wieder verschwindet — samt Zeile und Prozesszustand."""
    monkeypatch.setattr(bk, "REGISTER", {})
    eigener = bk.Bereich("probe", Probe, lambda: datei)
    bk.registriere(eigener)
    bk.zuruecksetzen()
    yield eigener
    async with fabrik() as db:
        await db.execute(delete(BetreiberKonfiguration).where(BetreiberKonfiguration.bereich == "probe"))
        # audit_log ist nur zum Anhängen (ADR-010 §2.5). Das Aufräumen läuft wie beim Aufräum-Lauf:
        # die Sitzungsvariable gilt nur für diese Transaktion.
        await db.execute(text("SET LOCAL audit.aufraeumen = 'on'"))
        await db.execute(delete(AuditLog).where(AuditLog.category == "admin",
                                                AuditLog.event_type.like("konfiguration_%")))
        await db.commit()
    bk.zuruecksetzen()


def _datei(pfad: Path, zahl) -> None:
    pfad.write_text(f"zahl: {zahl}\n", encoding="utf-8")


async def _zeile(fabrik):
    async with fabrik() as db:
        return await db.get(BetreiberKonfiguration, "probe")


@pytest.mark.asyncio
async def test_datei_wird_genau_einmal_uebernommen(bereich, datei, fabrik):
    _datei(datei, 3)

    assert await bk.beim_start(fabrik) == {"probe": "uebernommen"}
    assert bk.wert("probe") == Probe(zahl=3)

    # Zweiter Start, die Datei ist inzwischen anders: die Zeile gilt, nichts wird neu übernommen.
    _datei(datei, 9)
    bk.zuruecksetzen()
    assert await bk.beim_start(fabrik) == {"probe": "vorhanden"}
    assert bk.wert("probe") == Probe(zahl=3)


@pytest.mark.asyncio
async def test_uebernahme_schreibt_audit_eintrag(bereich, datei, fabrik):
    _datei(datei, 3)
    await bk.beim_start(fabrik)

    async with fabrik() as db:
        eintraege = (await db.execute(
            select(AuditLog).where(AuditLog.event_type == "konfiguration_uebernommen")
        )).scalars().all()
    assert len(eintraege) == 1
    assert eintraege[0].payload == {"quelle": "probe.yaml"}
    assert eintraege[0].target_id == "probe"


@pytest.mark.asyncio
async def test_zeile_gewinnt_gegen_datei(bereich, datei, fabrik):
    async with fabrik() as db:
        await bk.speichern(db, bereich, Probe(zahl=5), akteur=None)
    _datei(datei, 9)

    bk.zuruecksetzen()
    assert await bk.beim_start(fabrik) == {"probe": "vorhanden"}
    assert bk.wert("probe") == Probe(zahl=5)


@pytest.mark.asyncio
async def test_kaputte_datei_verhindert_den_start_nicht(bereich, datei, fabrik, caplog):
    datei.write_text("zahl: nicht-eine-zahl\n", encoding="utf-8")

    ergebnis = await bk.beim_start(fabrik)  # darf nicht werfen

    assert ergebnis == {"probe": "kaputt"}
    assert bk.wert("probe") is None
    assert await _zeile(fabrik) is None  # die Datei bleibt unberührt und ungeschrieben
    assert "nicht übernehmbar" in caplog.text


@pytest.mark.asyncio
async def test_fehlende_datei_ist_kein_fehler(bereich, datei, fabrik):
    assert not datei.exists()
    assert await bk.beim_start(fabrik) == {"probe": "keine_datei"}
    assert bk.wert("probe") is None


@pytest.mark.asyncio
async def test_speichern_schreibt_zeile_und_audit_zusammen(bereich, fabrik):
    async with fabrik() as db:
        await bk.speichern(db, bereich, Probe(zahl=7), akteur="abc123def456")

    zeile = await _zeile(fabrik)
    assert zeile is not None
    assert zeile.inhalt == {"zahl": 7}
    assert zeile.updated_by == "abc123def456"
    assert bk.wert("probe") == Probe(zahl=7)

    async with fabrik() as db:
        eintraege = (await db.execute(
            select(AuditLog).where(AuditLog.event_type == "konfiguration_geaendert")
        )).scalars().all()
    assert len(eintraege) == 1
    assert eintraege[0].actor_pseudonym == "abc123def456"
