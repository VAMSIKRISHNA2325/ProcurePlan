"""Enforce immutable commercial snapshots and audit evidence in PostgreSQL.

Revision ID: 0002_immutable
Revises: d48effb319b7
"""

from alembic import op

revision = "0002_immutable"
down_revision = "d48effb319b7"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
    CREATE FUNCTION procureplan_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE allowed text[];
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'immutable evidence cannot be deleted: %', TG_TABLE_NAME;
        END IF;
        allowed := string_to_array(TG_ARGV[0], ',');
        IF (to_jsonb(NEW) - allowed) IS DISTINCT FROM (to_jsonb(OLD) - allowed) THEN
            RAISE EXCEPTION 'immutable snapshot cannot be overwritten: %', TG_TABLE_NAME;
        END IF;
        RETURN NEW;
    END $$;
    """)
    exceptions = {
        "audit_logs": "",
        "preferences": "",
        "bids": "status",
        "quotes": "status",
        "boqs": "status,reviewer_id,approver_id",
        "decision_runs": "status",
        "schedules": "",
        "config_templates": "",
        "receipts": "",
        "inspections": "",
        "deliveries": "",
        "awards": "active",
        "portfolios": "status,approver_id,revision",
        "tenders": "status,deadline,revision",
        "rfqs": "status,revision",
    }
    for table, allowed in exceptions.items():
        op.execute(
            f"CREATE TRIGGER immutable_{table} BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION procureplan_immutable('{allowed}')"
        )
    op.execute("""
    CREATE FUNCTION procureplan_frozen_po() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        IF OLD.released_at IS NOT NULL THEN
            IF TG_OP = 'DELETE' THEN RAISE EXCEPTION 'immutable released PO cannot be deleted'; END IF;
            IF (to_jsonb(NEW) - ARRAY['status','revision']) IS DISTINCT FROM (to_jsonb(OLD) - ARRAY['status','revision']) THEN
                RAISE EXCEPTION 'immutable released PO terms require a successor amendment';
            END IF;
        END IF;
        IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
        RETURN NEW;
    END $$;
    CREATE TRIGGER frozen_purchase_orders BEFORE UPDATE OR DELETE ON purchase_orders FOR EACH ROW EXECUTE FUNCTION procureplan_frozen_po();
    """)
    op.create_check_constraint(
        "ck_available_project_budget", "projects", "reserved + fee + works + contingency <= budget"
    )


def downgrade():
    # Operational rollback uses a compatible prior application image. Destructive
    # evidence removal is an explicit migration action, never automatic startup.
    op.drop_constraint("ck_available_project_budget", "projects", type_="check")
    op.execute("DROP TRIGGER frozen_purchase_orders ON purchase_orders")
    op.execute("DROP FUNCTION procureplan_frozen_po()")
    for table in [
        "audit_logs",
        "preferences",
        "bids",
        "quotes",
        "boqs",
        "decision_runs",
        "schedules",
        "config_templates",
        "receipts",
        "inspections",
        "deliveries",
        "awards",
        "portfolios",
        "tenders",
        "rfqs",
    ]:
        op.execute(f"DROP TRIGGER immutable_{table} ON {table}")
    op.execute("DROP FUNCTION procureplan_immutable()")
