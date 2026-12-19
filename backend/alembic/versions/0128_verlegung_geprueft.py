"""Verlegung geprüft und zurückgenommene Verlegung (Päckchen F, Nachtrag)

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

`zurueckgenommen_von_slot_id` steht am **Zieltermin** einer Verlegung, die der Stundenplan
zurückgenommen hat, solange dort noch Inhalt liegt. Sie zeigt auf den Ursprung — dorthin gehört
der Stoff zurück. Beim Lösen der Verlegung wird `verlegt_auf_slot_id` am Ursprung geleert; ohne
diese Spalte wüsste danach niemand mehr, woher der Stoff kam. Wird der Ursprung gelöscht, wird
sie leer (`ON DELETE SET NULL`).

**Rücknahme:** `alembic downgrade 0127` entfernt beide Spalten. Gesetzte Prüfungen gehen dabei
verloren; offene Verlegungshinweise erscheinen wieder. Zurückgenommene Verlegungen mit Inhalt am
Ziel zeigen danach keinen Hinweis mehr.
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
    op.add_column(
        "lesson_slots",
        sa.Column(
            "zurueckgenommen_von_slot_id",
            sa.UUID(),
            sa.ForeignKey("lesson_slots.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("lesson_slots", "zurueckgenommen_von_slot_id")
    op.drop_column("lesson_slots", "verlegung_geprueft")
