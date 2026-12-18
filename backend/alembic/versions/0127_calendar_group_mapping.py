"""Gespeicherte Zuordnung der Stundenplan-Lerngruppen (Päckchen F, Schritt 3)

Revision ID: 0127
Revises: 0126
Create Date: 2026-12-18

Bestätigt die Lehrkraft eine Zuordnung „Lerngruppe im Stundenplan → Unterrichtsgruppe“, wird sie
gespeichert und nicht mehr geraten. Die Tabelle `calendar_group_mapping`:

- `pseudonym`: wem die Zuordnung gehört; sie gilt nur für diese Lehrkraft.
- `lerngruppen_kennung`: `GroupKey.label` der Stundenplan-Lerngruppe (Kürzel wie `ET_5_BU` oder
  „Mathematik/5a“).
- `group_id`: die eigene Unterrichtsgruppe. Löscht man die Gruppe, fällt die Zuordnung mit ihr weg.

Eindeutig ist je Pseudonym und Kennung. Dass eine Gruppe mehrere Kennungen trägt (M und MD),
bleibt erlaubt.

**Rücknahme:** `alembic downgrade 0126` entfernt die Tabelle. Gespeicherte Zuordnungen gehen dabei
verloren; der Abgleich rät wieder wie vorher.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0127"
down_revision = "0126"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "calendar_group_mapping",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("pseudonym", sa.Text(), nullable=False),
        sa.Column("lerngruppen_kennung", sa.Text(), nullable=False),
        sa.Column(
            "group_id",
            sa.Integer(),
            sa.ForeignKey("groups.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "erstellt_am",
            postgresql.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.UniqueConstraint(
            "pseudonym", "lerngruppen_kennung", name="uq_calendar_group_mapping"
        ),
    )
    op.create_index(
        "idx_calendar_group_mapping_group", "calendar_group_mapping", ["group_id"]
    )


def downgrade() -> None:
    op.drop_index("idx_calendar_group_mapping_group", table_name="calendar_group_mapping")
    op.drop_table("calendar_group_mapping")
