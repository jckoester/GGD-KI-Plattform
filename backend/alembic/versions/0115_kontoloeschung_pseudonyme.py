"""Kontolöschung: Pseudonyme, die nicht mit dem Konto gingen (Päckchen U)

Revision ID: 0115
Revises: 0114
Create Date: 2026-11-28

1. `budget_grants.erstellt_von` wird NULL-fähig. Die Kontolöschung setzt das Pseudonym der
   Person, die einen Zuschlag **vergeben** hat, auf NULL (U, F2); der Zuschlag bleibt für die
   Empfänger:in stehen. Gelesen wird die Spalte nirgends, nur beim Anlegen geschrieben.
2. **Datenmigration:** `owner_pseudonym` verschwindet aus jedem Knoten in
   `curriculum_snapshots.payload` (U, F3). `curriculum_verlauf.FELDER` hält es nicht mehr fest;
   „Rückgängig“ ändert keine Eigentümerschaft. Ohne diesen Schritt trügen die vorhandenen
   Stände die Pseudonyme weiter, auch die künftig gelöschter Konten.

**Rücknahme:** `alembic downgrade 0114` füllt genullte `erstellt_von` mit `'gelöscht'` und setzt
`NOT NULL` wieder. Die entfernten Pseudonyme in den Ständen kommen nicht zurück. ⚠️ Läuft danach
wieder 0.69, setzt „Rückgängig“ aus einem bereinigten Stand die Eigentümer:in der Knoten auf
NULL (0.69 schreibt den fehlenden Schlüssel als NULL zurück); bearbeiten können sie dann über
`write_scope` weiter die Fachschaft und Admins.
"""
import sqlalchemy as sa
from alembic import op

revision = "0115"
down_revision = "0114"
branch_labels = None
depends_on = None


# COALESCE: `jsonb_agg` über eine leere Liste ist NULL — und `jsonb_set` mit NULL leerte den
# ganzen Stand. Als Konstante, damit `test_migration_0115.py` genau diese Anweisung prüft.
STAENDE_OHNE_EIGENTUEMERIN = """
    UPDATE curriculum_snapshots
    SET payload = jsonb_set(payload, '{knoten}', COALESCE(
        (SELECT jsonb_agg(k - 'owner_pseudonym' ORDER BY i)
         FROM jsonb_array_elements(payload -> 'knoten') WITH ORDINALITY AS t(k, i)),
        '[]'::jsonb))
    WHERE jsonb_typeof(payload -> 'knoten') = 'array'
      AND payload::text LIKE '%owner_pseudonym%'
"""


def upgrade() -> None:
    op.alter_column("budget_grants", "erstellt_von", existing_type=sa.Text(), nullable=True)
    op.execute(STAENDE_OHNE_EIGENTUEMERIN)


def downgrade() -> None:
    op.execute("UPDATE budget_grants SET erstellt_von = 'gelöscht' WHERE erstellt_von IS NULL")
    op.alter_column("budget_grants", "erstellt_von", existing_type=sa.Text(), nullable=False)
