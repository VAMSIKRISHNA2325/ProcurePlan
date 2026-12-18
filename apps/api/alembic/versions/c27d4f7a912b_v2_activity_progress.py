"""Append-only actual activity start and progress evidence.

Revision ID: c27d4f7a912b
Revises: b13e7a4dc1f0
"""

import sqlalchemy as sa
from alembic import op

revision = "c27d4f7a912b"
down_revision = "b13e7a4dc1f0"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "v2_activity_progress",
        sa.Column("project_id", sa.Uuid(as_uuid=False), sa.ForeignKey("projects.id"), nullable=False),
        sa.Column("schedule_id", sa.Uuid(as_uuid=False), sa.ForeignKey("schedules.id"), nullable=False),
        sa.Column("activity_id", sa.String(50), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("actual_start_date", sa.Date()),
        sa.Column("progress_pct", sa.Numeric(5, 2), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("actor_id", sa.Uuid(as_uuid=False), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("id", sa.Uuid(as_uuid=False), primary_key=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("project_id", "activity_id", "version"),
        sa.CheckConstraint("version > 0 AND progress_pct >= 0 AND progress_pct <= 100"),
    )
    op.execute("CREATE TRIGGER immutable_v2_activity_progress BEFORE UPDATE OR DELETE "
               "ON v2_activity_progress FOR EACH ROW EXECUTE FUNCTION procureplan_immutable('')")


def downgrade():
    # Do not silently destroy recorded actuals during an operational rollback.
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM v2_activity_progress) THEN
                RAISE EXCEPTION 'V2 activity progress evidence cannot be dropped';
            END IF;
        END $$
    """)
    op.execute("DROP TRIGGER immutable_v2_activity_progress ON v2_activity_progress")
    op.drop_table("v2_activity_progress")
