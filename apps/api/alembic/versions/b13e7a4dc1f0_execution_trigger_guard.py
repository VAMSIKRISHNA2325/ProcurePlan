"""Use table-specific guards for V2 execution snapshots.

Revision ID: b13e7a4dc1f0
Revises: a93c7e2b142f
"""

from alembic import op

revision = "b13e7a4dc1f0"
down_revision = "a93c7e2b142f"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE OR REPLACE FUNCTION v2_execution_frozen_guard() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'V2 execution evidence cannot be deleted';
            END IF;
            IF TG_TABLE_NAME = 'v2_execution_plans' THEN
                IF OLD.status = 'APPROVED' THEN
                    RAISE EXCEPTION 'Approved V2 engineering plan is immutable';
                END IF;
            ELSIF TG_TABLE_NAME = 'v2_orders' THEN
                IF OLD.released_at IS NOT NULL AND
                   (OLD.data IS DISTINCT FROM NEW.data OR OLD.total IS DISTINCT FROM NEW.total OR
                    OLD.supplier_org_id IS DISTINCT FROM NEW.supplier_org_id OR
                    OLD.plan_id IS DISTINCT FROM NEW.plan_id OR OLD.released_at IS DISTINCT FROM NEW.released_at OR
                    OLD.released_by IS DISTINCT FROM NEW.released_by) THEN
                    RAISE EXCEPTION 'Released V2 order terms are immutable';
                END IF;
            END IF;
            RETURN NEW;
        END $$
    """)


def downgrade():
    # Rolling back the guard would weaken already released evidence. An
    # operational rollback uses the prior application image with this schema.
    pass
