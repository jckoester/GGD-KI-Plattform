"""Die Hilfe in den Kontextspeicher übernehmen — beim Start, im Hintergrund (BI, 0.69, F4 a).

Je Abschnitt aus :mod:`app.context.hilfe` ein Knoten ``hilfe_abschnitt``. Erkannt wird ein
Abschnitt an ``metadata.schluessel`` (Seite und Anker), eine Änderung am Hash:

- **neu** → angelegt;
- **geändert** oder zuvor archiviert → überschrieben, aktiv, Vektor neu;
- **verschwunden** → archiviert;
- **gleich** → nichts geschrieben.

Danach bekommen alle Abschnitte ohne Vektor einen (``backfill_embeddings``). Das holt auch
nach, was ein früherer Lauf wegen eines Netzfehlers nicht geschafft hat.

⚠️ **Fehlt die Hilfe ganz** (kein ``docs/user/hilfe.yaml``, etwa ein Abbild ohne die Dateien),
bricht der Lauf ab, **ohne zu archivieren**. Sonst verschwände mit einem kaputten Abbild die
ganze Hilfe aus dem Chat, und das fiele niemandem auf.

Mehrere Prozesse (Worker) starten den Lauf gleichzeitig. Eine Advisory-Sperre lässt nur einen
schreiben; die anderen gehen leer aus.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.context import hilfe
from app.db.models import ContextNode

logger = logging.getLogger(__name__)

TYP = "hilfe_abschnitt"
KATEGORIE = "document"
#: Schlüssel der Advisory-Sperre ("BI" + Laufnummer, frei gewählt, nur hier benutzt).
SPERRE = 0x4249_0069


@dataclass
class Ergebnis:
    neu: int = 0
    geaendert: int = 0
    archiviert: int = 0
    gleich: int = 0
    eingebettet: int = 0
    uebersprungen: str | None = None   # Grund, wenn der Lauf nichts tat
    fehler: list[str] = field(default_factory=list)

    def zeile(self) -> str:
        if self.uebersprungen:
            return f"Hilfe-Abgleich übersprungen: {self.uebersprungen}"
        return (f"Hilfe-Abgleich: {self.neu} neu, {self.geaendert} geändert, "
                f"{self.archiviert} archiviert, {self.gleich} unverändert, "
                f"{self.eingebettet} eingebettet")


def _metadata(a: hilfe.Abschnitt) -> dict:
    return {"schluessel": a.schluessel, "seite": a.seite, "anker": a.anker, "pfad": a.pfad,
            "rolle": a.rolle, "hash": a.hash}


def _werte(a: hilfe.Abschnitt) -> dict:
    return {"title": a.anzeigetitel, "content": a.text, "metadata_": _metadata(a)}


async def abgleichen(db: AsyncSession, verzeichnis: Path | None = None, *,
                     einbetten: bool = True) -> Ergebnis:
    """Ein Lauf. Schreibt und committet selbst."""
    ergebnis = Ergebnis()
    verzeichnis = verzeichnis or hilfe.standard_verzeichnis()
    if not (verzeichnis / "hilfe.yaml").is_file():
        ergebnis.uebersprungen = f"{verzeichnis / 'hilfe.yaml'} fehlt — nichts archiviert"
        return ergebnis

    if not (await db.execute(sa.select(sa.func.pg_try_advisory_xact_lock(SPERRE)))).scalar():
        ergebnis.uebersprungen = "läuft schon in einem anderen Prozess"
        return ergebnis

    abschnitte = hilfe.abschnitte(verzeichnis)
    vorhanden = {
        (n.metadata_ or {}).get("schluessel"): n
        for n in (await db.execute(
            sa.select(ContextNode).where(ContextNode.content_type == TYP,
                                         ContextNode.status != "deleted")
        )).scalars()
    }

    jetzt = datetime.now(timezone.utc)
    gesehen = set()
    for a in abschnitte:
        gesehen.add(a.schluessel)
        knoten = vorhanden.get(a.schluessel)
        if knoten is None:
            db.add(ContextNode(category=KATEGORIE, content_type=TYP, status="active",
                               read_scope="global", write_scope="global", **_werte(a)))
            ergebnis.neu += 1
        elif (knoten.metadata_ or {}).get("hash") != a.hash or knoten.status != "active":
            for k, v in _werte(a).items():
                setattr(knoten, k, v)
            knoten.status, knoten.archived_at, knoten.embedding = "active", None, None
            ergebnis.geaendert += 1
        else:
            ergebnis.gleich += 1

    for schluessel, knoten in vorhanden.items():
        if schluessel not in gesehen and knoten.status == "active":
            knoten.status, knoten.archived_at = "archived", jetzt
            ergebnis.archiviert += 1

    await db.commit()   # gibt auch die Sperre frei (xact)

    if einbetten:
        from app.config import settings
        if settings.embeddings_enabled:
            from app.crons.embedding_backfill_service import backfill_embeddings
            stats = await backfill_embeddings(db, content_types=[TYP])
            ergebnis.eingebettet = stats.ok
            if stats.errors:
                ergebnis.fehler.append(f"{stats.errors} Abschnitte ohne Vektor")
    return ergebnis


async def beim_start() -> None:
    """Hintergrundlauf aus ``lifespan``. Fehler landen im Log, der Start geht weiter."""
    from app.config import settings
    from app.db.session import AsyncSessionLocal

    if not settings.hilfe_abgleich:
        logger.info("Hilfe-Abgleich abgeschaltet (HILFE_ABGLEICH=false)")
        return
    async with AsyncSessionLocal() as db:
        ergebnis = await abgleichen(db)
    # Ein Abbild ohne Hilfe ist ein Baufehler (alter Build-Kontext), kein Normalfall.
    (logger.warning if ergebnis.uebersprungen and "fehlt" in ergebnis.uebersprungen
     else logger.info)(ergebnis.zeile())
    for f in ergebnis.fehler:
        logger.warning("Hilfe-Abgleich: %s", f)
