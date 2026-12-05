"""Krisen-Einsicht durch das Krisenteam, Auftrag zur Identifizierung (Päckchen BV, Schritt 1)

Revision ID: 0122
Revises: 0121
Create Date: 2026-12-05

Seit BV öffnet eine Person des Krisenteams (Rolle `review`) den Fall selbst; eine Zweitfreigabe
gibt es nicht mehr. Braucht das Team die Person hinter dem Pseudonym, erteilt es dem Admin einen
**Auftrag zur Identifizierung**. Die Spalten halten nur fest, wer ihn wann erteilt und erledigt hat
und ob es einen Treffer gab — **nie einen Namen**.

- `identification_requested_at` + `_requested_by_pseudonym`, `identification_done_at` +
  `_done_by_pseudonym`, `identification_result`
  (`treffer` | `kein_treffer`), je paarweise gesetzt.
- F10: Wer erledigt, ist weder die Person, die den Auftrag erteilt, noch die, die den Fall geöffnet
  hat — auch wenn jemand `admin` und `review` zugleich ist.
- Teilindex auf offene Aufträge (Liste und Zähler der Admins).

`pending`/`denied` bleiben im CHECK der Zustände, damit alte Zeilen gültig bleiben.

**Rücknahme:** `alembic downgrade 0121` — entfernt die Spalten; erteilte Aufträge gehen verloren.
"""
import sqlalchemy as sa
from alembic import op

revision = "0122"
down_revision = "0121"
branch_labels = None
depends_on = None

TABELLE = "conversation_access_requests"
ZEIT = sa.TIMESTAMP(timezone=True)


def upgrade() -> None:
    op.add_column(TABELLE, sa.Column("identification_requested_at", ZEIT, nullable=True))
    op.add_column(TABELLE, sa.Column("identification_requested_by_pseudonym", sa.Text(), nullable=True))
    op.add_column(TABELLE, sa.Column("identification_done_at", ZEIT, nullable=True))
    op.add_column(TABELLE, sa.Column("identification_done_by_pseudonym", sa.Text(), nullable=True))
    op.add_column(TABELLE, sa.Column("identification_result", sa.Text(), nullable=True))

    op.create_check_constraint(
        "check_identification_requested_pair", TABELLE,
        "(identification_requested_at IS NULL) = (identification_requested_by_pseudonym IS NULL)",
    )
    op.create_check_constraint(
        "check_identification_done_complete", TABELLE,
        "(identification_done_at IS NULL) = (identification_done_by_pseudonym IS NULL) "
        "AND (identification_done_at IS NULL) = (identification_result IS NULL)",
    )
    op.create_check_constraint(
        "check_identification_done_after_request", TABELLE,
        "identification_done_at IS NULL OR identification_requested_at IS NOT NULL",
    )
    op.create_check_constraint(
        "check_identification_result", TABELLE,
        "identification_result IS NULL OR identification_result IN ('treffer','kein_treffer')",
    )
    op.create_check_constraint(
        "check_identification_distinct_person", TABELLE,
        "identification_done_by_pseudonym IS NULL OR (identification_done_by_pseudonym <> identification_requested_by_pseudonym "
        "AND identification_done_by_pseudonym <> requested_by)",
    )
    op.create_index(
        "idx_access_requests_identification_open", TABELLE, ["identification_requested_at"],
        postgresql_where=sa.text(
            "identification_requested_at IS NOT NULL AND identification_done_at IS NULL"
        ),
    )


def downgrade() -> None:
    op.drop_index("idx_access_requests_identification_open", table_name=TABELLE)
    for name in (
        "check_identification_distinct_person",
        "check_identification_result",
        "check_identification_done_after_request",
        "check_identification_done_complete",
        "check_identification_requested_pair",
    ):
        op.drop_constraint(name, TABELLE, type_="check")
    for spalte in (
        "identification_result",
        "identification_done_by_pseudonym",
        "identification_done_at",
        "identification_requested_by_pseudonym",
        "identification_requested_at",
    ):
        op.drop_column(TABELLE, spalte)
