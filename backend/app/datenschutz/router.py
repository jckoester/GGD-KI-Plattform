"""„Meine Daten“: was die Plattform zu einer Person speichert (Auskunft, Art. 15 DSGVO; 0.72, BP).

Die Übersicht entsteht aus derselben Tabelle wie die Kontolöschung
(`app/datenschutz/pseudonymspalten.py`): je Pseudonym-Spalte die Zahl der Zeilen der Person,
der Zeitraum und die Frist. Der Wächter `test_pseudonym_deletion_coverage.py` verlangt für jede
Pseudonym-Spalte des Datenmodells einen Eintrag dort, also fehlt hier keine.

**Gesperrt in der Vorschau** (F8): Das Token trägt dann die Rolle einer Schüler:in, das Pseudonym
aber ist das der Lehrkraft. Die Übersicht zeigte deren Daten unter falscher Rolle. Zugangstoken
erreichen den Pfad nicht (`app/auth/scopes.py`, deny-by-default).
"""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import get_current_user
from app.auth.jwt import JwtPayload
from app.datenschutz.pseudonymspalten import SPALTEN
from app.db.models import Base
from app.db.session import get_db

router = APIRouter(prefix="/datenschutz", tags=["datenschutz"])

#: Was nicht in den Tabellen der Plattform steht — feste Sätze, für jede Schule gleich. Was eine
#: Schule darüber hinaus regelt (Anbieter, Sicherungen), steht in ihrer Datenschutzerklärung.
AUSSERHALB = [
    {"bezeichnung": "Abrechnung beim Vermittler zu den KI-Anbietern",
     "inhalt": "Je Anfrage Zeitpunkt, Modell und Kosten, ohne Inhalte",
     "frist": "wird nach der Frist gelöscht, die in der Einstellung des Vermittlers steht "
              "(empfohlen 93 Tage), spätestens mit dem Konto"},
    {"bezeichnung": "Tagessummen beim Vermittler",
     "inhalt": "Kosten je Tag, ohne Inhalte",
     "frist": "lassen sich dort nicht einzeln löschen"},
    {"bezeichnung": "KI-Anbieter",
     "inhalt": "Erhalten deine Nachrichten zur Beantwortung, mit dem Pseudonym statt deines Namens",
     "frist": "ob und wie lange sie etwas aufbewahren, regelt der Vertrag der Schule; "
              "siehe Datenschutzerklärung"},
    {"bezeichnung": "Datensicherungen",
     "inhalt": "Kopien der Datenbank für den Notfall",
     "frist": "nach der Frist, die die Schule für Sicherungen festgelegt hat"},
]


async def meine_daten(db: AsyncSession, pseudonym: str) -> dict:
    """Je Spalte aus `SPALTEN`: Anzahl, ältester und jüngster Eintrag der Person."""
    tabellen = Base.metadata.tables
    eigene, spuren = [], []
    for schluessel, spalte in SPALTEN.items():
        tabellenname, spaltenname = schluessel.split(".", 1)
        tabelle = tabellen[tabellenname]
        felder = [sa.func.count()]
        if spalte.zeit:
            felder += [sa.func.min(tabelle.c[spalte.zeit]), sa.func.max(tabelle.c[spalte.zeit])]
        zeile = (await db.execute(
            sa.select(*felder).select_from(tabelle).where(tabelle.c[spaltenname] == pseudonym)
        )).one()
        von = zeile[1] if spalte.zeit else None
        bis = zeile[2] if spalte.zeit else None
        eintrag = {
            "schluessel": schluessel,
            "bezeichnung": spalte.bezeichnung,
            "anzahl": int(zeile[0] or 0),
            "von": von.isoformat() if von else None,
            "bis": bis.isoformat() if bis else None,
            "frist": spalte.frist,
        }
        (eigene if spalte.eigen else spuren).append(eintrag)
    return {"eigene": eigene, "spuren": spuren, "ausserhalb": AUSSERHALB}


@router.get("/meine-daten")
async def get_meine_daten(
    db: AsyncSession = Depends(get_db),
    current_user: JwtPayload = Depends(get_current_user),
) -> dict:
    if current_user.preview is not None:
        raise HTTPException(status_code=403, detail="In der Vorschau nicht verfügbar.")
    return await meine_daten(db, current_user.sub)


@router.get("/meine-daten/export")
async def get_meine_daten_export(
    db: AsyncSession = Depends(get_db),
    current_user: JwtPayload = Depends(get_current_user),
) -> Response:
    """Kopie nach Art. 15 Abs. 3 als JSON-Datei (Schritt 6, E1 a). Gesperrt in der Vorschau."""
    from app.datenschutz.export import als_json, exportiere

    if current_user.preview is not None:
        raise HTTPException(status_code=403, detail="In der Vorschau nicht verfügbar.")
    jetzt = datetime.now(timezone.utc)
    inhalt = als_json(await exportiere(db, current_user.sub, jetzt=jetzt))
    return Response(
        content=inhalt, media_type="application/json; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="meine-daten-{jetzt:%Y-%m-%d}.json"'},
    )


#: Das Wort, das die Person eintippt (F8). Kein Klick ohne Absicht.
BESTAETIGUNG = "löschen"


class InhalteLoeschen(BaseModel):
    bestaetigung: str


@router.post("/inhalte-loeschen")
async def post_inhalte_loeschen(
    body: InhalteLoeschen,
    db: AsyncSession = Depends(get_db),
    current_user: JwtPayload = Depends(get_current_user),
) -> dict:
    """„Alle meine Inhalte löschen“ (F2 b): Konto und Budget bleiben, siehe `loesche_inhalte`.

    In der Vorschau greift die Schreibsperre (`app.auth.vorschau`), Zugangstoken erreichen den
    Pfad nicht.
    """
    from app.chat.image_store import unlink_paths
    from app.core.audit import audit
    from app.datenschutz.kontoloeschung import loesche_inhalte

    if body.bestaetigung.strip().casefold() != BESTAETIGUNG:
        raise HTTPException(status_code=422, detail=f"Zum Bestätigen „{BESTAETIGUNG}“ eintippen.")
    from app.datenschutz import loeschprotokoll
    loeschprotokoll.vermerke("inhalte", pseudonym=current_user.sub)  # 0.73, BQ
    ergebnis = await loesche_inhalte(db, current_user.sub, krisenschutz_zum=datetime.now(timezone.utc))
    zahlen = {
        "chats": ergebnis.chats, "chats_aufbewahrt": ergebnis.chats_aufbewahrt,
        "werkstatt": ergebnis.werkstatt, "bausteine": ergebnis.bausteine,
        "assistenten": ergebnis.assistenten, "zugaenge": ergebnis.zugaenge,
    }
    await audit(db, "auth", "own_content_deleted", akteur=current_user, daten=zahlen)
    await db.commit()
    unlink_paths(ergebnis.pfade)
    return zahlen
