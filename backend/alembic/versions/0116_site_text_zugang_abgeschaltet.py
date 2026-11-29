"""Site-Text „Wieder Zugang bekommen“ nach einem Widerspruch (0.72, Päckchen BP, F5)

Revision ID: 0116
Revises: 0115
Create Date: 2026-11-29

Legt die leere Zeile `zugang_abgeschaltet` in `site_config` an — der Admin-Endpunkt überschreibt
nur vorhandene Schlüssel. Der Text erscheint auf `/access-disabled`, der Seite für Personen, die
der Verarbeitung widersprochen haben: wie sie wieder Zugang bekommen. Leer heißt: Dort steht ein
Standardsatz („Wende dich an deine Schule“).

**Rücknahme:** `alembic downgrade 0115` entfernt die Zeile samt Text.
"""
from alembic import op

revision = "0116"
down_revision = "0115"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "INSERT INTO site_config (key, value) VALUES ('zugang_abgeschaltet', NULL) "
        "ON CONFLICT (key) DO NOTHING"
    )


def downgrade() -> None:
    op.execute("DELETE FROM site_config WHERE key = 'zugang_abgeschaltet'")
