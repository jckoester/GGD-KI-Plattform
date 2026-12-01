"""Halbjahreswechsel (Päckchen BT)

Revision ID: 0118
Revises: 0117
Create Date: 2026-12-01

- **`groups.endet_am`** (Datum, leer = läuft): Eine Unterrichtsgruppe, die zum Halbjahr endet. Ab dem
  Tag danach gilt sie als früher (`app/groups/aktualitaet.py`) — vor allen anderen Regeln, auch für
  Gruppen aus dem Schulkonto.
- **`calendar_sync_status.neu_erzeugen`** (JSONB-Liste): Gruppen, deren vorläufiges Halbjahr der
  Stundenplan nicht mehr trägt, wie sie der letzte Abgleich gemeldet hat. Daraus lesen die Hinweise
  in Planer und Startseite.
- **`calendar_sync_status.beenden_vorschlag`** (JSONB-Liste): eigene Gruppen, die der Stundenplan nach
  dem Halbjahreswechsel nicht mehr nennt — der Vorschlag, sie zum Halbjahr zu beenden.
- **Snapshot-Grund `gruppe_beendet`:** Beim Beenden werden die Termine nach dem Ende gelöscht; der
  Snapshot trägt sie vollständig, damit die Rücknahme sie wieder anlegen kann.

**Rücknahme:** `alembic downgrade 0117` — entfernt die drei Spalten; Snapshots mit Grund
`gruppe_beendet` werden dabei zu `manual`.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0118"
down_revision = "0117"
branch_labels = None
depends_on = None

_GRUENDE_ALT = "'manual','edit','swap','regeneration','restore','assistant','reflow','mcp'"


def upgrade() -> None:
    op.add_column("groups", sa.Column("endet_am", sa.Date(), nullable=True))
    op.add_column(
        "calendar_sync_status",
        sa.Column("neu_erzeugen", JSONB(), nullable=False, server_default=sa.text("'[]'")),
    )
    op.add_column(
        "calendar_sync_status",
        sa.Column("beenden_vorschlag", JSONB(), nullable=False, server_default=sa.text("'[]'")),
    )
    op.drop_constraint("check_sps_reason", "slot_plan_snapshots", type_="check")
    op.create_check_constraint(
        "check_sps_reason", "slot_plan_snapshots", f"reason IN ({_GRUENDE_ALT},'gruppe_beendet')"
    )


def downgrade() -> None:
    op.execute("UPDATE slot_plan_snapshots SET reason = 'manual' WHERE reason = 'gruppe_beendet'")
    op.drop_constraint("check_sps_reason", "slot_plan_snapshots", type_="check")
    op.create_check_constraint("check_sps_reason", "slot_plan_snapshots", f"reason IN ({_GRUENDE_ALT})")
    op.drop_column("calendar_sync_status", "beenden_vorschlag")
    op.drop_column("calendar_sync_status", "neu_erzeugen")
    op.drop_column("groups", "endet_am")
