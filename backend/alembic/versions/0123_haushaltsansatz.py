"""Haushaltsansatz je Haushaltsjahr (Päckchen AI, Teil B, Schritt 1)

Revision ID: 0123
Revises: 0122
Create Date: 2026-12-05

- **`budget_ansatz`**: ein Eintrag je Haushaltsjahr mit drei Posten in Euro — Schüler:innen,
  Lehrkräfte, System (E20, E27). Das Haushaltsjahr 2027 umfasst den Verbrauch vom 01.12.2026
  bis 30.11.2027 (E26). Bearbeitbar sind nur das laufende und das nächste Jahr (E35); ältere
  Einträge bleiben als Archiv stehen. **Ohne Pseudonym**; wer geändert hat, steht im Audit-Log.
- `planung` (JSONB, optional): vorgeplante Wochenbeträge und Nutzerzahlen für dieses
  Haushaltsjahr (`{"betraege": {key: eur}, "personen": {key: n}}`). Wird nie automatisch
  angewendet; `/budget` bietet sie im laufenden Jahr zum Übernehmen an.

**Rücknahme:** `alembic downgrade 0122` — entfernt die Tabelle samt eingetragener Ansätze.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0123"
down_revision = "0122"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "budget_ansatz",
        sa.Column("haushaltsjahr", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("schueler_eur", sa.Numeric(12, 2), nullable=False),
        sa.Column("lehrkraefte_eur", sa.Numeric(12, 2), nullable=False),
        sa.Column("system_eur", sa.Numeric(12, 2), nullable=False),
        sa.Column("planung", postgresql.JSONB(), nullable=True),
        sa.Column(
            "geaendert_am", sa.TIMESTAMP(timezone=True),
            nullable=False, server_default=sa.text("now()"),
        ),
        sa.CheckConstraint(
            "schueler_eur >= 0 AND lehrkraefte_eur >= 0 AND system_eur >= 0",
            name="check_budget_ansatz_nicht_negativ",
        ),
        sa.CheckConstraint(
            "haushaltsjahr BETWEEN 2000 AND 2999", name="check_budget_ansatz_jahr"
        ),
    )


def downgrade() -> None:
    op.drop_table("budget_ansatz")
