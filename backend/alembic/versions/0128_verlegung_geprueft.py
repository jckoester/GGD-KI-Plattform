"""Verlegung geprüft: eigene Entscheidung der Lehrkraft am Ursprung (Päckchen F, Nachtrag)

Revision ID: 0128
Revises: 0127
Create Date: 2026-12-18

Der Verlegungs-Hinweis „Verlegung offen“ verschwand bisher nur, wenn der Inhalt verschoben
oder am Ursprung gelöscht wurde. Mit „Geprüft, passt so“ bestätigt die Lehrkraft, dass am
alten Termin nichts mehr zu tun ist — der Hinweis bleibt sonst bestehen. Die Spalte ist
bewusst nicht `anpassung_noetig`: Der Stundenplan-Abgleich setzt dieses Feld bei Verlegungen
selbst auf „nein“.

Die Spalte gilt nur für den Ursprung einer Verlegung (`kategorie == 'verlegt'`). Vorgabe ist
„nein“ für alle bestehenden Zeilen: Der Hinweis erscheint dort wie bisher, bis die Lehrkraft
ihn quittiert.

**Rücknahme:** `alembic downgrade 0127` entfernt die Spalte. Gesetzte Prüfungen gehen dabei
verloren; offene Verlegungshinweise erscheinen wieder.
"""
import sqlalchemy as sa
from alembic import op

revision = "0128"
down_revision = "0127"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "lesson_slots",
        sa.Column(
            "verlegung_geprueft", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
    )


def downgrade() -> None:
    op.drop_column("lesson_slots", "verlegung_geprueft")
