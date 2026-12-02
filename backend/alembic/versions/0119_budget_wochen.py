"""Wochenstatistik des Budgets und Zweck der Systemkosten (Päckchen AI, Teil A, Schritt 1)

Revision ID: 0119
Revises: 0118
Create Date: 2026-12-02

- **`budget_wochen`**: Verbrauch je Kalenderwoche (Montag, Berliner Zeit) und Gruppe (`stufe_5` …
  `stufe_12`, `lehrkraefte`, `unbekannt`), **ohne Pseudonym**. Sie überlebt die Löschung der Chats nach
  93 Tagen, aus denen `/budget` bisher Hochrechnung und Verlauf las. Die Spalten für Verfall und
  Nachschläge füllen spätere Schritte; bis dahin stehen sie auf 0.
- **`system_spend.zweck`**: Einbettung, Vorschlag, Aufgabe oder Messung. Der Primärschlüssel wird
  `(tag, zweck)`; Bestandszeilen bekommen `unbekannt` — wofür sie angefallen sind, weiß niemand mehr.

**Rücknahme:** `alembic downgrade 0118` — entfernt die Tabelle; die Systemkosten eines Tages werden über
die Zwecke zusammengefasst.
"""
import sqlalchemy as sa
from alembic import op

revision = "0119"
down_revision = "0118"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "budget_wochen",
        sa.Column("montag", sa.Date(), nullable=False),
        sa.Column("gruppe", sa.Text(), nullable=False),
        sa.Column("verbrauch_usd", sa.Numeric(12, 6), nullable=False, server_default=sa.text("0")),
        sa.Column("nachrichten", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("verfall_usd", sa.Numeric(12, 6), nullable=False, server_default=sa.text("0")),
        sa.Column("nachschlag_usd", sa.Numeric(12, 6), nullable=False, server_default=sa.text("0")),
        sa.Column("nachschlaege", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column(
            "aktualisiert_am", sa.TIMESTAMP(timezone=True),
            nullable=False, server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("montag", "gruppe"),
    )

    op.add_column(
        "system_spend",
        sa.Column("zweck", sa.Text(), nullable=False, server_default=sa.text("'unbekannt'")),
    )
    op.drop_constraint("system_spend_pkey", "system_spend", type_="primary")
    op.create_primary_key("system_spend_pkey", "system_spend", ["tag", "zweck"])


def downgrade() -> None:
    op.execute(
        "CREATE TEMP TABLE _ss AS SELECT tag, SUM(kosten_usd) AS kosten_usd, "
        "SUM(anfragen)::int AS anfragen FROM system_spend GROUP BY tag"
    )
    op.execute("DELETE FROM system_spend")
    op.drop_constraint("system_spend_pkey", "system_spend", type_="primary")
    op.drop_column("system_spend", "zweck")
    op.create_primary_key("system_spend_pkey", "system_spend", ["tag"])
    op.execute("INSERT INTO system_spend (tag, kosten_usd, anfragen) SELECT * FROM _ss")
    op.execute("DROP TABLE _ss")
    op.drop_table("budget_wochen")
