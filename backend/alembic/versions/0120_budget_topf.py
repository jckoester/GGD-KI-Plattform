"""Schultopf: Buchungen je Topf (Päckchen AI, Teil A, Schritt 3)

Revision ID: 0120
Revises: 0119
Create Date: 2026-12-02

- **`budget_topf`**: Buchungen in den Schultopf (`schueler`, `lehrkraefte`), **ohne Pseudonym**.
  Arten: `reserve` (Startfüllung, von Hand), `verfall` (was die Kappung im Montagslauf abschneidet,
  eine Zeile je Woche und Topf, laufend aufaddiert), `nachschlag` (Entnahme, negativ),
  `korrektur`. Der Topfstand ist die Summe der Zeilen des Schuljahres; mit dem Schuljahr verfällt er.

**Rücknahme:** `alembic downgrade 0119` — entfernt die Tabelle samt Buchungen.
"""
import sqlalchemy as sa
from alembic import op

revision = "0120"
down_revision = "0119"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "budget_topf",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("schuljahr", sa.Text(), nullable=False),
        sa.Column("topf", sa.Text(), nullable=False),
        sa.Column("art", sa.Text(), nullable=False),
        sa.Column("betrag_usd", sa.Numeric(12, 6), nullable=False),
        sa.Column("montag", sa.Date(), nullable=True),
        sa.Column("grund", sa.Text(), nullable=True),
        sa.Column(
            "erstellt_am", sa.TIMESTAMP(timezone=True),
            nullable=False, server_default=sa.text("now()"),
        ),
        sa.CheckConstraint("topf IN ('schueler','lehrkraefte')", name="check_budget_topf_topf"),
        sa.CheckConstraint(
            "art IN ('reserve','verfall','nachschlag','korrektur')", name="check_budget_topf_art"
        ),
    )
    op.create_index("ix_budget_topf_schuljahr_topf", "budget_topf", ["schuljahr", "topf"])
    # Verfall: eine Zeile je Schuljahr, Topf und Woche — der Montagslauf addiert je Person auf.
    op.create_index(
        "uq_budget_topf_verfall", "budget_topf", ["schuljahr", "topf", "montag"],
        unique=True, postgresql_where=sa.text("art = 'verfall'"),
    )


def downgrade() -> None:
    op.drop_index("uq_budget_topf_verfall", table_name="budget_topf")
    op.drop_index("ix_budget_topf_schuljahr_topf", table_name="budget_topf")
    op.drop_table("budget_topf")
