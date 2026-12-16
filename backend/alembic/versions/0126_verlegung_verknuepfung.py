"""Verlegung: Verknüpfung Ursprung → Ziel und Kategorie `verlegt`

Revision ID: 0126
Revises: 0125
Create Date: 2026-12-16

⚠️ **Warum eine Spalte am Ursprung und keine Tabelle.** Eine Verlegung ist eine Beziehung
zwischen zwei Terminen derselben Gruppe. Der Ursprung trägt sie: `verlegt_auf_slot_id`
zeigt auf den Zieltermin. Der Zieltermin braucht keine Gegenspalte; wer ihn sucht, fragt
nach dem Ursprung, der darauf zeigt.

**Kategorie `verlegt`.** Der Ursprung einer Verlegung ist nicht ausgefallen — die Stunde
findet nur an einem anderen Termin statt. Eigene Kategorie, damit die Oberfläche „verlegt
auf …“ zeigt statt „Ausfall“ und die Umplanungsfolge ausbleibt. Die Stundenbilanz zählt
`verlegt` wie `ausfall` nicht als gehalten am Ursprung; die Stellen dafür folgen in
Schritt 2 des Päckchens F.

**Abbau.** `verlegt` wird beim Downgrade zu `ausfall` mit Herkunft `stundenplan`, der
vorsichtigen Annahme aus 0075: Der Stundenplan hat den Termin markiert, und ein
Abgleich darf ihn dann weiter bestimmen.
"""
import sqlalchemy as sa
from alembic import op

revision = "0126"
down_revision = "0125"
branch_labels = None
depends_on = None

_KATEGORIEN_ALT = "'unterricht','pruefung','ausfall','puffer','vertretung'"
_KATEGORIEN_NEU = "'unterricht','pruefung','ausfall','puffer','vertretung','verlegt'"


def upgrade() -> None:
    op.add_column(
        "lesson_slots",
        sa.Column(
            "verlegt_auf_slot_id",
            sa.UUID(),
            sa.ForeignKey("lesson_slots.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.execute("ALTER TABLE lesson_slots DROP CONSTRAINT check_ls_kategorie")
    op.execute(
        "ALTER TABLE lesson_slots ADD CONSTRAINT check_ls_kategorie "
        f"CHECK (kategorie IN ({_KATEGORIEN_NEU}))"
    )


def downgrade() -> None:
    op.execute(
        "UPDATE lesson_slots SET kategorie = 'ausfall', ausfall_herkunft = 'stundenplan' "
        "WHERE kategorie = 'verlegt'"
    )
    op.execute("ALTER TABLE lesson_slots DROP CONSTRAINT check_ls_kategorie")
    op.execute(
        "ALTER TABLE lesson_slots ADD CONSTRAINT check_ls_kategorie "
        f"CHECK (kategorie IN ({_KATEGORIEN_ALT}))"
    )
    op.drop_column("lesson_slots", "verlegt_auf_slot_id")
