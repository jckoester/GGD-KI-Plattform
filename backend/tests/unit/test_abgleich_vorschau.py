"""Das Ergebnis des Stundenplan-Abgleichs braucht die Gruppe an jeder Zeile.

Bis 0.92 galt das für die Vorschau (F, 0.80); seit 0.93 für die Übersicht danach.
"""

import os
from datetime import date

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://test:test@localhost/test")
os.environ.setdefault("SCHOOL_SECRET", "test-secret")
os.environ.setdefault("JWT_SECRET", "test-jwt")

from app.calendar.router import _plan_als_json
from app.calendar.sync import NeuerSlot, SlotChange, SyncConflict, SyncPlan


def test_jede_liste_traegt_die_gruppe():
    plan = SyncPlan()
    plan.changes.append(SlotChange(
        slot_id=1, group_id=7, datum=date(2026, 12, 8), start_period=3,
        von_kategorie="unterricht", nach_kategorie="ausfall", anpassung_noetig=True,
        notiz=None, external_uid=None, hat_inhalt=True,
    ))
    plan.conflicts.append(SyncConflict(
        date(2026, 12, 9), 2, "pinned", "x", group_id=8, slot_id=42, stundenplan="Entfall",
    ))
    plan.anzulegende.append(NeuerSlot(
        group_id=9, datum=date(2026, 12, 10), start_period=1, kategorie="unterricht",
        notiz=None, external_uid=None,
    ))
    daten = _plan_als_json(plan, {"kuerzel": "AB", "wochen": [date(2026, 12, 7)], "gruppen": [7, 8, 9]})
    assert daten["aenderungen"][0]["group_id"] == 7
    assert daten["konflikte"][0]["group_id"] == 8
    assert daten["angelegte"][0]["group_id"] == 9
    # Für „Termin entsperren“ in der Übersicht (0.93)
    assert daten["konflikte"][0]["slot_id"] == "42"
    assert daten["konflikte"][0]["stundenplan"] == "Entfall"
    # „Die Stunde hatte Inhalt“ nur, wenn sie welchen hatte — anpassung_noetig sagt das nicht.
    assert daten["aenderungen"][0]["hat_inhalt"] is True
