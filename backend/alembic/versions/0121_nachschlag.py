"""Nachschlag aus dem Schultopf (Päckchen AI, Teil A, Schritt 4)

Revision ID: 0121
Revises: 0120
Create Date: 2026-12-02

- **`budget_grants.art`**: `zuschlag` (von der Verwaltung, wie bisher) oder `nachschlag` (von der Person
  selbst aus dem Schultopf geholt). Bestand: `zuschlag`. Beide heben den Deckel der Aufstockung gleich an.

**Rücknahme:** `alembic downgrade 0120` — entfernt die Spalte; Nachschläge sehen danach wie Zuschläge aus.
"""
import sqlalchemy as sa
from alembic import op

revision = "0121"
down_revision = "0120"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "budget_grants",
        sa.Column("art", sa.Text(), nullable=False, server_default=sa.text("'zuschlag'")),
    )
    op.create_check_constraint(
        "check_budget_grants_art", "budget_grants", "art IN ('zuschlag','nachschlag')"
    )


def downgrade() -> None:
    op.drop_constraint("check_budget_grants_art", "budget_grants", type_="check")
    op.drop_column("budget_grants", "art")
