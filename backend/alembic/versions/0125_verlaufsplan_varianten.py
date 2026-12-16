"""Varianten der Jahresverlaufspläne (Päckchen BJ, Schritt 1)

Revision ID: 0125
Revises: 0124
Create Date: 2026-12-16

Je Fach, Stufe und Schuljahr darf es jetzt mehrere Pläne geben, die Varianten. Sie unterscheiden
sich über `metadata.variante` (Name) und sind über den Index
`uq_context_nodes_verlaufsplan` eindeutig je Variante. Genau eine je Stufe und Schuljahr ist die
Standardvariante (`metadata.standard = true`); sie hat der zweite Index `..._standard` eindeutig.

1. Index `uq_context_nodes_verlaufsplan`: Schlüssel um `metadata->>'variante'` erweitert.
2. Index `uq_context_nodes_verlaufsplan_standard` (neu): höchstens eine Standardvariante je Fach,
   Stufe und Schuljahr.
3. Bestehende Pläne erhalten `variante = 'Standard'` und `standard = true`. Sie sind schon je
   Stufe und Schuljahr einzeln, also ist die Eindeutigkeit gewahrt.
4. `groups.verlaufsplan_id`: die Variante, die eine Gruppe fährt (leer = Standardvariante).
   Ohne Fremdschlüssel (Variante B): zeigt die ID auf einen gelöschten Plan, fällt die Auswahl auf
   die Standardvariante zurück. Ein Fremdschlüssel würde `TRUNCATE context_nodes … CASCADE` in den
   Integrationstests bis in `groups` durchreichen.

**Rücknahme:** `alembic downgrade 0124` löscht alle Varianten außer der Standardvariante und
stellt den alten Index je Fach, Stufe und Schuljahr her. Gruppenwahlen gehen dabei verloren
(die Gruppe fällt auf die einzige Standardvariante zurück).
"""
import sqlalchemy as sa
from alembic import op

revision = "0125"
down_revision = "0124"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_index("uq_context_nodes_verlaufsplan", table_name="context_nodes")
    op.execute(
        """
        UPDATE context_nodes
           SET metadata = metadata || '{"variante": "Standard", "standard": true}'::jsonb
         WHERE content_type = 'verlaufsplan'
        """
    )
    op.create_index(
        "uq_context_nodes_verlaufsplan",
        "context_nodes",
        ["subject_id", "min_grade", sa.text("(metadata ->> 'schuljahr')"), sa.text("(metadata ->> 'variante')")],
        unique=True,
        postgresql_where=sa.text("content_type = 'verlaufsplan' AND status IN ('draft','active')"),
    )
    op.create_index(
        "uq_context_nodes_verlaufsplan_standard",
        "context_nodes",
        ["subject_id", "min_grade", sa.text("(metadata ->> 'schuljahr')")],
        unique=True,
        postgresql_where=sa.text(
            "content_type = 'verlaufsplan' AND status IN ('draft','active') "
            "AND metadata ->> 'standard' = 'true'"
        ),
    )
    op.add_column(
        "groups",
        sa.Column("verlaufsplan_id", sa.UUID(), nullable=True),
    )
    op.create_index(
        "idx_groups_verlaufsplan_id", "groups", ["verlaufsplan_id"],
        postgresql_where=sa.text("verlaufsplan_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("idx_groups_verlaufsplan_id", table_name="groups")
    op.drop_column("groups", "verlaufsplan_id")
    op.drop_index("uq_context_nodes_verlaufsplan_standard", table_name="context_nodes")
    op.drop_index("uq_context_nodes_verlaufsplan", table_name="context_nodes")
    # Varianten außer der Standardvariante weg, dann passt der alte Index je Fach, Stufe, Schuljahr.
    op.execute(
        """
        DELETE FROM context_nodes
         WHERE content_type = 'verlaufsplan'
           AND COALESCE(metadata ->> 'standard', 'false') <> 'true'
        """
    )
    op.create_index(
        "uq_context_nodes_verlaufsplan",
        "context_nodes",
        ["subject_id", "min_grade", sa.text("(metadata ->> 'schuljahr')")],
        unique=True,
        postgresql_where=sa.text("content_type = 'verlaufsplan' AND status IN ('draft','active')"),
    )
