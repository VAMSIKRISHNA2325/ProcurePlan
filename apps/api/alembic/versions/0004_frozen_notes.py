"""Preserve clarification, amendment, KPI and export evidence.

Revision ID: 0004_notes
Revises: 0003_outbox
"""

from alembic import op

revision = "0004_notes"
down_revision = "0003_outbox"
branch_labels = None
depends_on = None


def upgrade():
    op.execute(
        "CREATE TRIGGER immutable_notes BEFORE UPDATE OR DELETE ON notes FOR EACH ROW EXECUTE FUNCTION procureplan_immutable('')"
    )


def downgrade():
    op.execute("DROP TRIGGER immutable_notes ON notes")
