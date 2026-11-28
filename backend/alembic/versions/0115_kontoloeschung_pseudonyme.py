"""Kontolöschung: Pseudonyme, die nicht mit dem Konto gingen (Päckchen U)

Revision ID: 0115
Revises: 0114
Create Date: 2026-11-28

1. `budget_grants.erstellt_von` wird NULL-fähig. Die Kontolöschung setzt das Pseudonym der
   Person, die einen Zuschlag **vergeben** hat, auf NULL (U, F2); der Zuschlag bleibt für die
   Empfänger:in stehen. Gelesen wird die Spalte nirgends, nur beim Anlegen geschrieben.

**Rücknahme:** `alembic downgrade 0114` füllt genullte Zeilen mit `'gelöscht'` und setzt
`NOT NULL` wieder.
"""
import sqlalchemy as sa
from alembic import op

revision = "0115"
down_revision = "0114"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("budget_grants", "erstellt_von", existing_type=sa.Text(), nullable=True)


def downgrade() -> None:
    op.execute("UPDATE budget_grants SET erstellt_von = 'gelöscht' WHERE erstellt_von IS NULL")
    op.alter_column("budget_grants", "erstellt_von", existing_type=sa.Text(), nullable=False)
