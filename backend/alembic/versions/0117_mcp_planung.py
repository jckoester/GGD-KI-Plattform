"""Unterrichtsplanung über MCP (0.75, Päckchen BC)

Revision ID: 0117
Revises: 0116
Create Date: 2026-11-30

- **Nutzungsvereinbarung an der Verbindung** (F4, ergänzt 29.11.): Wer einem KI-Programm die
  Unterrichtsplanung freigibt, bestätigt die Vereinbarung; gespeichert werden Fassung und Zeitpunkt
  an der Verbindung (`personal_access_tokens`) und auf dem Weg dorthin am Code (`oauth_codes`).
  Gelöscht wird beides mit der Verbindung bzw. dem Konto.
- **Site-Text `nutzungsvereinbarung_mcp`:** der Text der Vereinbarung, gepflegt unter
  /settings/texts. Leer heißt: Die Planung lässt sich nicht freigeben.
- **Snapshot-Grund `mcp`** (Befund Schritt 1, Jan 30.11.): Änderungen über die Schnittstelle sind im
  Verlauf des Planers als solche erkennbar.

**Rücknahme:** `alembic downgrade 0116` — entfernt Spalten und Text; Snapshots mit Grund `mcp`
werden dabei zu `assistant`.
"""
import sqlalchemy as sa
from alembic import op

revision = "0117"
down_revision = "0116"
branch_labels = None
depends_on = None

_GRUENDE_ALT = "'manual','edit','swap','regeneration','restore','assistant','reflow'"


def upgrade() -> None:
    for tabelle in ("personal_access_tokens", "oauth_codes"):
        op.add_column(tabelle, sa.Column("nutzungsvereinbarung_fassung", sa.Text(), nullable=True))
        op.add_column(tabelle, sa.Column("nutzungsvereinbarung_am", sa.TIMESTAMP(timezone=True), nullable=True))
    op.execute("INSERT INTO site_config (key, value) VALUES ('nutzungsvereinbarung_mcp', NULL) "
               "ON CONFLICT (key) DO NOTHING")
    op.drop_constraint("check_sps_reason", "slot_plan_snapshots", type_="check")
    op.create_check_constraint("check_sps_reason", "slot_plan_snapshots", f"reason IN ({_GRUENDE_ALT},'mcp')")


def downgrade() -> None:
    op.execute("UPDATE slot_plan_snapshots SET reason = 'assistant' WHERE reason = 'mcp'")
    op.drop_constraint("check_sps_reason", "slot_plan_snapshots", type_="check")
    op.create_check_constraint("check_sps_reason", "slot_plan_snapshots", f"reason IN ({_GRUENDE_ALT})")
    op.execute("DELETE FROM site_config WHERE key = 'nutzungsvereinbarung_mcp'")
    for tabelle in ("oauth_codes", "personal_access_tokens"):
        op.drop_column(tabelle, "nutzungsvereinbarung_am")
        op.drop_column(tabelle, "nutzungsvereinbarung_fassung")
