"""Export „Meine Daten“ als JSON — Kopie nach Art. 15 Abs. 3 DSGVO (0.72, Päckchen BP, Schritt 6).

**Woraus.** Aus derselben Tabelle wie Übersicht und Kontolöschung (`pseudonymspalten.SPALTEN`):
je **eigene** Pseudonym-Spalte die Zeilen der Person. Dazu die Tabellen, die an ihren Chats
hängen, ohne selbst ein Pseudonym zu tragen (`KINDER`: Nachrichten, Bewertungen …). Spuren in
Daten anderer erscheinen nur als Zahl (E3), Dateien aus Werkstatt und Bilderzeugung nur als
Angaben, ohne Inhalt (E1 a).

**Was nicht hinausgeht.**

* `AUSGESCHLOSSEN`: Geheimnisse und technische Felder ohne Aussage über die Person (Key beim
  Proxy, Hashes von Zugangstoken, Vektoren). Der Wächter `test_datenschutz_export.py` verlangt
  für jede Spalte, deren Name nach Geheimnis aussieht, eine Entscheidung hier.
* `NICHT_IM_EXPORT`: Tabellen am Chat, die bewusst fehlen — Krisen-Flags und das
  Einsichtsverfahren (E2). Die Ausnahme ist in der DSFA als Frage an den DSB festgehalten.
"""
import json
from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.datenschutz.pseudonymspalten import SPALTEN
from app.db.models import Base

#: Tabelle → Spalten, die nie in den Export gehen, mit Grund.
AUSGESCHLOSSEN: dict[str, dict[str, str]] = {
    "pseudonym_audit": {"litellm_key": "Schlüssel beim Proxy — ein Geheimnis"},
    "personal_access_tokens": {"token_hash": "Hash des Zugangstokens"},
    "oauth_codes": {"code_hash": "Hash des Codes", "code_challenge": "PKCE-Prüfwert"},
    "jwt_revocations": {"jti": "Kennung einer Sitzung"},
    "context_nodes": {"embedding": "Vektor für die Suche, keine Aussage über die Person"},
    "conversations": {"system_prompt_snapshot": "Anweisung des Assistenten, nicht von der Person"},
}

#: Tabellen am Chat ohne eigenes Pseudonym, die mitgehen: Tabelle → (Spalte, Eltern, Bezeichnung).
KINDER: dict[str, tuple[str, str, str]] = {
    "messages": ("conversation_id", "conversations", "Nachrichten in deinen Chats"),
    "zug_ausloeser": ("conversation_id", "conversations",
                      "Auslöser für Vorschläge eines anderen Assistenten in deinen Chats"),
    "chat_artifacts": ("chat_id", "conversations", "Produkte, die an deinen Chats hängen"),
    "chat_context_nodes": ("chat_id", "conversations", "Bausteine, die an deinen Chats hängen"),
    "message_ratings": ("message_id", "messages", "Deine Bewertungen von Antworten"),
    "message_context_nodes": ("message_id", "messages", "Bausteine, die eine Antwort verwendet hat"),
}

#: Tabellen am Chat, die bewusst **nicht** mitgehen.
NICHT_IM_EXPORT: dict[str, str] = {
    "conversation_flags": "Krisen-Hinweise (E2): Ausnahme, Frage an den DSB in der DSFA",
    "conversation_access_requests": "Einsichtsverfahren im Krisenfall (E2)",
    "generated_images": "steht schon über die eigene Pseudonym-Spalte im Export",
}

HINWEIS = (
    "Kopie der Daten, die die Plattform zu deinem Pseudonym speichert. Dateien aus der Werkstatt "
    "und erzeugte Bilder stehen nur mit ihren Angaben darin; herunterladen kannst du sie in der "
    "Werkstatt. Arten von Daten, zu denen nichts gespeichert ist, sind weggelassen. Nicht "
    "enthalten sind Vermerke aus dem Schutzverfahren der Schule; Auskunft dazu gibt die Schule."
)


def _wert(v):
    if isinstance(v, datetime | date):
        return v.isoformat()
    if isinstance(v, UUID):
        return str(v)
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, bytes | memoryview):
        return None
    return v


def _zeilen(ergebnis, tabelle: str) -> list[dict]:
    weg = AUSGESCHLOSSEN.get(tabelle, {})
    return [{k: _wert(v) for k, v in zeile._mapping.items() if k not in weg} for zeile in ergebnis]


def _spalten(tabelle):
    weg = AUSGESCHLOSSEN.get(tabelle.name, {})
    return [c for c in tabelle.columns if c.name not in weg]


async def exportiere(db: AsyncSession, pseudonym: str, *, jetzt: datetime | None = None) -> dict:
    tabellen = Base.metadata.tables
    aus: dict[str, dict] = {}
    spuren: list[dict] = []
    for schluessel, spalte in SPALTEN.items():
        name, spaltenname = schluessel.split(".", 1)
        t = tabellen[name]
        if not spalte.eigen:
            anzahl = (await db.execute(
                sa.select(sa.func.count()).select_from(t).where(t.c[spaltenname] == pseudonym)
            )).scalar_one()
            spuren.append({"bezeichnung": spalte.bezeichnung, "anzahl": int(anzahl or 0)})
            continue
        ergebnis = await db.execute(sa.select(*_spalten(t)).where(t.c[spaltenname] == pseudonym))
        aus[name] = {"bezeichnung": spalte.bezeichnung, "frist": spalte.frist,
                     "zeilen": _zeilen(ergebnis, name)}

    # Kinder der eigenen Chats und Nachrichten, Eltern vor Kindern.
    ids = {"conversations": [z["id"] for z in aus.get("conversations", {}).get("zeilen", [])]}
    for name in ("messages", *[k for k in KINDER if k != "messages"]):
        fk, eltern, bezeichnung = KINDER[name]
        t = tabellen[name]
        eltern_ids = ids.get(eltern, [])
        if eltern_ids:
            ergebnis = await db.execute(sa.select(*_spalten(t)).where(t.c[fk].in_(eltern_ids)))
            zeilen = _zeilen(ergebnis, name)
        else:
            zeilen = []
        aus[name] = {"bezeichnung": bezeichnung, "zeilen": zeilen}
        if name == "messages":
            ids["messages"] = [z["id"] for z in zeilen]

    from app.datenschutz.router import AUSSERHALB

    return {
        "erstellt": (jetzt or datetime.now(timezone.utc)).isoformat(),
        "hinweis": HINWEIS,
        # Nur Arten mit Einträgen (Jan, 29.11.2026): Eine Schülerin liest sonst „Anträge auf
        # Einsicht in einen Krisenfall, die du gestellt hast: 0“ — Arten, die sie gar nicht
        # betreffen können. Nach der Anzahl gefiltert, nicht nach Rolle: Eine Rollenliste, die
        # irrt, verschwiege echte Daten; eine leere Art zu verschweigen verschweigt nichts.
        "daten": {name: teil for name, teil in aus.items() if teil["zeilen"]},
        "spuren_in_daten_anderer": [s for s in spuren if s["anzahl"]],
        "ausserhalb": AUSSERHALB,
    }


def als_json(daten: dict) -> str:
    return json.dumps(daten, ensure_ascii=False, indent=1, default=str)
