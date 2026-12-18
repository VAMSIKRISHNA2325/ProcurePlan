"""Final marketplace monitoring and V2 execution records.

Revision ID: a93c7e2b142f
Revises: fba20f4fa8d0
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "a93c7e2b142f"
down_revision = "fba20f4fa8d0"
branch_labels = None
depends_on = None


def common():
    return (sa.Column("id", sa.Uuid(as_uuid=False), primary_key=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))


def uid(name, target, nullable=False):
    return sa.Column(name, sa.Uuid(as_uuid=False), sa.ForeignKey(target), nullable=nullable)


def upgrade():
    op.create_table(
        "v2_feedback", uid("org_id", "organizations.id"), uid("user_id", "users.id"),
        sa.Column("category", sa.String(30), nullable=False),
        sa.Column("subject", sa.String(160), nullable=False),
        sa.Column("message", sa.Text(), nullable=False), *common(),
        sa.CheckConstraint("category IN ('FEEDBACK','SUGGESTION','ISSUE')"),
    )
    op.create_table(
        "v2_execution_plans", uid("project_id", "projects.id"), uid("award_id", "v2_awards.id"),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("data", postgresql.JSONB(), nullable=False),
        uid("actor_id", "users.id"), uid("approved_by", "users.id", nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True)), *common(),
        sa.UniqueConstraint("project_id", "version"),
    )
    op.create_table(
        "v2_orders", uid("project_id", "projects.id"), uid("plan_id", "v2_execution_plans.id"),
        uid("supplier_org_id", "organizations.id"),
        sa.Column("status", sa.String(25), nullable=False),
        sa.Column("total", sa.Numeric(18, 2), nullable=False),
        sa.Column("data", postgresql.JSONB(), nullable=False),
        uid("actor_id", "users.id"), uid("released_by", "users.id", nullable=True),
        sa.Column("released_at", sa.DateTime(timezone=True)), *common(),
        sa.UniqueConstraint("project_id", "supplier_org_id"), sa.CheckConstraint("total > 0"),
    )
    op.create_table(
        "v2_delivery_updates", uid("project_id", "projects.id"), uid("order_id", "v2_orders.id"),
        sa.Column("line_id", sa.String(100), nullable=False),
        sa.Column("status", sa.String(25), nullable=False),
        sa.Column("quantity", sa.Numeric(18, 4), nullable=False),
        sa.Column("expected_date", sa.Date(), nullable=False),
        sa.Column("actual_date", sa.Date()),
        sa.Column("note", sa.Text(), nullable=False), uid("actor_id", "users.id"), *common(),
        sa.CheckConstraint("quantity > 0"),
        sa.CheckConstraint("status IN ('ACKNOWLEDGED','SHIPPED','DELIVERED','DELAYED')"),
    )
    op.create_table(
        "v2_receipts", uid("project_id", "projects.id"), uid("order_id", "v2_orders.id"),
        sa.Column("line_id", sa.String(100), nullable=False),
        sa.Column("quantity", sa.Numeric(18, 4), nullable=False),
        sa.Column("received_date", sa.Date(), nullable=False), uid("actor_id", "users.id"), *common(),
        sa.CheckConstraint("quantity > 0"),
    )
    op.create_table(
        "v2_inspections", uid("project_id", "projects.id"),
        uid("receipt_id", "v2_receipts.id"),
        sa.Column("accepted", sa.Numeric(18, 4), nullable=False),
        sa.Column("rejected", sa.Numeric(18, 4), nullable=False),
        sa.Column("note", sa.Text(), nullable=False), uid("actor_id", "users.id"), *common(),
        sa.UniqueConstraint("receipt_id"),
        sa.CheckConstraint("accepted >= 0 AND rejected >= 0"),
    )
    op.create_table(
        "v2_milestones", uid("project_id", "projects.id"),
        sa.Column("activity_id", sa.String(50), nullable=False),
        sa.Column("completed_date", sa.Date(), nullable=False),
        sa.Column("note", sa.Text(), nullable=False), uid("actor_id", "users.id"), *common(),
        sa.UniqueConstraint("project_id", "activity_id"),
    )
    for table in ("v2_feedback", "v2_delivery_updates", "v2_receipts", "v2_inspections", "v2_milestones"):
        op.execute(f"CREATE TRIGGER immutable_{table} BEFORE UPDATE OR DELETE ON {table} "
                   "FOR EACH ROW EXECUTE FUNCTION procureplan_immutable('')")
    op.execute("""
        CREATE FUNCTION v2_execution_frozen_guard() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'V2 execution evidence cannot be deleted';
            END IF;
            IF TG_TABLE_NAME = 'v2_execution_plans' AND OLD.status = 'APPROVED' THEN
                RAISE EXCEPTION 'Approved V2 engineering plan is immutable';
            END IF;
            IF TG_TABLE_NAME = 'v2_orders' AND OLD.released_at IS NOT NULL AND
               (OLD.data IS DISTINCT FROM NEW.data OR OLD.total IS DISTINCT FROM NEW.total OR
                OLD.supplier_org_id IS DISTINCT FROM NEW.supplier_org_id OR
                OLD.plan_id IS DISTINCT FROM NEW.plan_id OR OLD.released_at IS DISTINCT FROM NEW.released_at OR
                OLD.released_by IS DISTINCT FROM NEW.released_by) THEN
                RAISE EXCEPTION 'Released V2 order terms are immutable';
            END IF;
            RETURN NEW;
        END $$
    """)
    for table in ("v2_execution_plans", "v2_orders"):
        op.execute(f"CREATE TRIGGER frozen_{table} BEFORE UPDATE OR DELETE ON {table} "
                   "FOR EACH ROW EXECUTE FUNCTION v2_execution_frozen_guard()")


def downgrade():
    for table in ("v2_execution_plans", "v2_orders"):
        op.execute(f"DROP TRIGGER frozen_{table} ON {table}")
    op.execute("DROP FUNCTION v2_execution_frozen_guard()")
    for table in ("v2_feedback", "v2_delivery_updates", "v2_receipts", "v2_inspections", "v2_milestones"):
        op.execute(f"DROP TRIGGER immutable_{table} ON {table}")
    for table in ("v2_milestones", "v2_inspections", "v2_receipts", "v2_delivery_updates",
                  "v2_orders", "v2_execution_plans", "v2_feedback"):
        op.drop_table(table)
