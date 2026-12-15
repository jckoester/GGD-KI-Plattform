"""Betreiber-Konfiguration in der Datenbank (BY, Stufe B, Schritt 3)

Revision ID: 0124
Revises: 0123
Create Date: 2026-12-15

- **`betreiber_konfiguration`**: eine Zeile je Bereich (`budget_tiers`, `school_year`, …).
  `inhalt` trägt den geprüften Wert als JSONB; `updated_by` das Pseudonym der Person, die zuletzt
  geändert hat (leer bei der Übernahme aus der Datei). Die Tabelle ist die Quelle; die Dateien unter
  `config/` werden nur einmal übernommen (Plan F3 a).

Die Tabelle `site_config` bleibt den Seitentexten vorbehalten (F2).

**Rücknahme:** `alembic downgrade 0123` — entfernt die Tabelle samt Werten; die Dateien unter
`config/` sind davon unberührt.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0124"
down_revision = "0123"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "betreiber_konfiguration",
        sa.Column("bereich", sa.Text(), primary_key=True),
        sa.Column("inhalt", postgresql.JSONB(), nullable=False),
        sa.Column(
            "updated_at", sa.TIMESTAMP(timezone=True),
            nullable=False, server_default=sa.text("now()"),
        ),
        sa.Column("updated_by", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("betreiber_konfiguration")
