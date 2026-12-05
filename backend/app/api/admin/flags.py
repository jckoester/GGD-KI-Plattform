"""Krisenfälle aus Sicht des Admins: Aufträge zur Identifizierung (seit 0.85, Päckchen BV).

Bis 0.84 lagen hier die Liste der Meldungen und der Antrag auf Einsicht. Beides gehört seit BV
dem Krisenteam (`app/api/review.py`); der Admin sieht **keinen Inhalt** und keine Meldungen (F3,
F4). Die Aufträge folgen in Schritt 3.
"""

from fastapi import APIRouter

router = APIRouter(prefix="/flags", tags=["admin-flags"])
