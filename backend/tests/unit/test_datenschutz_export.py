"""Wächter für den Export „Meine Daten“ (0.72, Päckchen BP, Schritt 6).

1. Jede Tabelle, die an Chats oder Nachrichten hängt, ist entschieden: geht mit (`KINDER`) oder
   bewusst nicht (`NICHT_IM_EXPORT`). Eine neue Tabelle am Chat ist sonst still im Export oder
   still nicht — beides soll auffallen.
2. Jede exportierte Spalte, deren Name nach Geheimnis aussieht, ist entschieden: ausgeschlossen
   (`AUSGESCHLOSSEN`) oder hier mit Grund erlaubt. Ein neuer `…_key` geht sonst unbemerkt hinaus.

Mit Gegenprobe an einer erfundenen Tabelle.
"""
import re

import sqlalchemy as sa

from app.datenschutz.export import AUSGESCHLOSSEN, KINDER, NICHT_IM_EXPORT
from app.datenschutz.pseudonymspalten import SPALTEN
from app.db.models import Base

_GEHEIM = re.compile(r"hash|key|secret|token|embedding|passw|challenge|jti")

#: Sieht nach Geheimnis aus, ist keins.
ERLAUBT_TROTZ_NAME = {
    "messages.tokens_input": "Zahl der Eingabe-Tokens",
    "messages.tokens_output": "Zahl der Ausgabe-Tokens",
    "assistants.max_tokens": "Einstellung des eigenen Assistenten",
}


def _exportierte_tabellen() -> set[str]:
    eigene = {k.split(".")[0] for k, v in SPALTEN.items() if v.eigen}
    return eigene | set(KINDER)


def _verdaechtig(tabellen) -> list[str]:
    offen = []
    for t in tabellen:
        weg = AUSGESCHLOSSEN.get(t.name, {})
        for c in t.columns:
            schluessel = f"{t.name}.{c.name}"
            if _GEHEIM.search(c.name) and c.name not in weg and schluessel not in ERLAUBT_TROTZ_NAME:
                offen.append(schluessel)
    return sorted(offen)


def test_jede_tabelle_am_chat_ist_entschieden():
    am_chat = {
        t.name for t in Base.metadata.sorted_tables
        for fk in t.foreign_keys if fk.column.table.name in ("conversations", "messages")
    }
    offen = sorted(am_chat - set(KINDER) - set(NICHT_IM_EXPORT))
    assert not offen, f"Tabelle(n) am Chat ohne Entscheidung für den Export: {offen}"


def test_krisenverfahren_geht_nicht_hinaus():
    """E2: Flags und Einsicht bleiben draußen — ausdrücklich, nicht nur zufällig."""
    assert "conversation_flags" in NICHT_IM_EXPORT
    assert "conversation_access_requests" in NICHT_IM_EXPORT
    assert not {"conversation_flags", "conversation_access_requests"} & _exportierte_tabellen()


def test_keine_geheimnisse_im_export():
    tabellen = [Base.metadata.tables[n] for n in sorted(_exportierte_tabellen())]
    offen = _verdaechtig(tabellen)
    assert not offen, (
        f"Spalte(n) sehen nach Geheimnis aus und gingen in den Export: {offen}. "
        "In `AUSGESCHLOSSEN` eintragen oder hier in `ERLAUBT_TROTZ_NAME` mit Grund."
    )


def test_ausschluesse_gehoeren_zu_echten_spalten():
    tabellen = Base.metadata.tables
    falsch = [f"{t}.{c}" for t, cs in AUSGESCHLOSSEN.items() for c in cs
              if t not in tabellen or c not in tabellen[t].columns]
    assert not falsch, falsch


def test_gegenprobe_neuer_schluessel_ist_rot():
    t = sa.Table("erfunden", sa.MetaData(), sa.Column("id", sa.Integer), sa.Column("api_key", sa.Text))
    assert _verdaechtig([t]) == ["erfunden.api_key"]
