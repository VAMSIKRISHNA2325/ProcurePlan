"""Deduplicate scheduled notification events.

Revision ID: 0003_outbox
Revises: 0002_immutable
"""

from alembic import op
import sqlalchemy as sa

revision = "0003_outbox"
down_revision = "0002_immutable"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("outbox", sa.Column("dedupe_key", sa.String(240), nullable=True))
    op.create_unique_constraint("uq_outbox_dedupe_key", "outbox", ["dedupe_key"])


def downgrade():
    op.drop_constraint("uq_outbox_dedupe_key", "outbox", type_="unique")
    op.drop_column("outbox", "dedupe_key")
