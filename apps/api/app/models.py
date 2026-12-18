"""Relational aggregate roots and immutable domain snapshots.

JSONB contains typed version payloads; relationships, uniqueness, quantities and
commercial balances remain database constraints. IDs serialize as UUID strings.
"""

from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import uuid4
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utcnow():
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class Organization(Base):
    __tablename__ = "organizations"
    name: Mapped[str] = mapped_column(String(200))
    simulated: Mapped[bool] = mapped_column(Boolean, default=False)


class User(Base):
    __tablename__ = "users"
    email: Mapped[str] = mapped_column(String(254), unique=True)
    name: Mapped[str] = mapped_column(String(160))
    password_hash: Mapped[str] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Membership(Base):
    __tablename__ = "memberships"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    org_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    role: Mapped[str] = mapped_column(String(20))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    __table_args__ = (
        UniqueConstraint("user_id", "org_id", "role"),
        CheckConstraint("role IN ('customer','contractor','supplier','admin','observer')"),
    )


class Session(Base):
    __tablename__ = "sessions"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    membership_id: Mapped[str | None] = mapped_column(ForeignKey("memberships.id"))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    csrf_hash: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)


class Profile(Base):
    __tablename__ = "profiles"
    org_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    kind: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(30), default="UNVERIFIED")
    data: Mapped[dict] = mapped_column(JSONB, default=dict)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    __table_args__ = (UniqueConstraint("org_id", "kind"),)


class Project(Base):
    __tablename__ = "projects"
    owner_org_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    reviewer_org_id: Mapped[str | None] = mapped_column(ForeignKey("organizations.id"))
    contractor_org_id: Mapped[str | None] = mapped_column(ForeignKey("organizations.id"))
    name: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(40), default="DRAFT")
    capacity_dc: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    capacity_ac: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    location: Mapped[str] = mapped_column(String(300))
    region: Mapped[str] = mapped_column(String(100))
    budget: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    start_date: Mapped[date] = mapped_column(Date)
    target_date: Mapped[date] = mapped_column(Date)
    fee: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal(0))
    works: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal(0))
    contingency: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal(0))
    reserved: Mapped[Decimal] = mapped_column(Numeric(18, 2), default=Decimal(0))
    simulated: Mapped[bool] = mapped_column(Boolean, default=True)
    workflow_version: Mapped[int] = mapped_column(Integer, default=1, server_default=text("1"))
    revision: Mapped[int] = mapped_column(Integer, default=1)
    __table_args__ = (
        CheckConstraint("capacity_dc > 0 AND capacity_ac > 0 AND budget > 0"),
        CheckConstraint("fee >= 0 AND works >= 0 AND contingency >= 0 AND reserved >= 0"),
        CheckConstraint("target_date > start_date"),
        CheckConstraint(
            "status IN ('DRAFT','CONTRACTOR_PREQUALIFICATION','CONTRACTOR_SHORTLISTED','TENDER_OPEN','BID_EVALUATION','CONTRACTOR_RECOMMENDED','CONTRACTOR_AWARDED','DETAILED_BOQ_REVIEW','BOQ_APPROVED','SUPPLIER_SOURCING','SUPPLIER_EVALUATION','PROCUREMENT_APPROVAL','PO_RELEASED','IN_EXECUTION','COMPLETED','CANCELLED')"
        ),
    )


class Preference(Base):
    __tablename__ = "preferences"
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"))
    version: Mapped[int] = mapped_column(Integer)
    data: Mapped[dict] = mapped_column(JSONB)
    approved: Mapped[bool] = mapped_column(Boolean, default=True)
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    __table_args__ = (UniqueConstraint("project_id", "version"),)


class Tender(Base):
    __tablename__ = "tenders"
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"))
    version: Mapped[int] = mapped_column(Integer, default=1)
    deadline: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(30), default="OPEN")
    data: Mapped[dict] = mapped_column(JSONB)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    __table_args__ = (UniqueConstraint("project_id", "version"),)


class Boq(Base):
    __tablename__ = "boqs"
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"))
    version: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(30), default="IN_REVIEW")
    data: Mapped[dict] = mapped_column(JSONB)
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    reviewer_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    approver_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    __table_args__ = (UniqueConstraint("project_id", "version"),)


class Rfq(Base):
    __tablename__ = "rfqs"
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"))
    boq_id: Mapped[str] = mapped_column(ForeignKey("boqs.id"))
    package: Mapped[str] = mapped_column(String(100))
    version: Mapped[int] = mapped_column(Integer, default=1)
    deadline: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(30), default="OPEN")
    data: Mapped[dict] = mapped_column(JSONB)
    revision: Mapped[int] = mapped_column(Integer, default=1)


class Invitation(Base):
    __tablename__ = "invitations"
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"))
    tender_id: Mapped[str | None] = mapped_column(ForeignKey("tenders.id"))
    rfq_id: Mapped[str | None] = mapped_column(ForeignKey("rfqs.id"))
    org_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    kind: Mapped[str] = mapped_column(String(20))
    baseline_version: Mapped[int] = mapped_column(Integer, default=1)
    __table_args__ = (
        UniqueConstraint("tender_id", "org_id"),
        UniqueConstraint("rfq_id", "org_id"),
        CheckConstraint("(tender_id IS NULL) <> (rfq_id IS NULL)"),
    )


class Bid(Base):
    __tablename__ = "bids"
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"))
    tender_id: Mapped[str] = mapped_column(ForeignKey("tenders.id"))
    org_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    version: Mapped[int] = mapped_column(Integer)
    data: Mapped[dict] = mapped_column(JSONB)
    total: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    materials: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    fee: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    works: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    status: Mapped[str] = mapped_column(String(30), default="SUBMITTED")
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    __table_args__ = (
        UniqueConstraint("tender_id", "org_id", "version"),
        CheckConstraint("total > 0 AND materials >= 0 AND fee >= 0 AND works >= 0"),
    )


class Quote(Base):
    __tablename__ = "quotes"
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"))
    rfq_id: Mapped[str] = mapped_column(ForeignKey("rfqs.id"))
    org_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    version: Mapped[int] = mapped_column(Integer)
    baseline_version: Mapped[int] = mapped_column(Integer)
    data: Mapped[dict] = mapped_column(JSONB)
    total: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    status: Mapped[str] = mapped_column(String(30), default="SUBMITTED")
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    __table_args__ = (UniqueConstraint("rfq_id", "org_id", "version"), CheckConstraint("total > 0"))


class DecisionRun(Base):
    __tablename__ = "decision_runs"
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"))
    rfq_id: Mapped[str | None] = mapped_column(ForeignKey("rfqs.id"))
    kind: Mapped[str] = mapped_column(String(40))
    data: Mapped[dict] = mapped_column(JSONB)
    input_hash: Mapped[str] = mapped_column(String(64))
    algorithm_version: Mapped[str] = mapped_column(String(40), default="procureplan-1")
    status: Mapped[str] = mapped_column(String(30), default="CALCULATED")
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))


class Portfolio(Base):
    __tablename__ = "portfolios"
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"))
    run_ids: Mapped[list] = mapped_column(JSONB)
    data: Mapped[dict] = mapped_column(JSONB)
    total: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    status: Mapped[str] = mapped_column(String(30), default="PROPOSED")
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    approver_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    revision: Mapped[int] = mapped_column(Integer, default=1)
    __table_args__ = (CheckConstraint("total >= 0"),)


class Award(Base):
    __tablename__ = "awards"
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"))
    kind: Mapped[str] = mapped_column(String(20))
    resource_id: Mapped[str] = mapped_column(Uuid(as_uuid=False))
    org_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    bid_id: Mapped[str | None] = mapped_column(ForeignKey("bids.id"))
    quote_id: Mapped[str | None] = mapped_column(ForeignKey("quotes.id"))
    run_id: Mapped[str] = mapped_column(ForeignKey("decision_runs.id"))
    portfolio_id: Mapped[str | None] = mapped_column(ForeignKey("portfolios.id"))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    data: Mapped[dict] = mapped_column(JSONB)
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    approver_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    __table_args__ = (
        CheckConstraint(
            "(kind = 'contractor' AND bid_id IS NOT NULL AND quote_id IS NULL) OR (kind = 'supplier' AND quote_id IS NOT NULL AND bid_id IS NULL)"
        ),
        Index(
            "uq_active_contractor_award",
            "project_id",
            unique=True,
            postgresql_where=text("active AND kind = 'contractor'"),
        ),
        Index(
            "uq_active_supplier_award",
            "resource_id",
            unique=True,
            postgresql_where=text("active AND kind = 'supplier'"),
        ),
    )


class PurchaseOrder(Base):
    __tablename__ = "purchase_orders"
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"))
    supplier_org_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    portfolio_id: Mapped[str] = mapped_column(ForeignKey("portfolios.id"))
    status: Mapped[str] = mapped_column(String(30), default="PENDING_APPROVAL")
    total: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    data: Mapped[dict] = mapped_column(JSONB)
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    approver_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revision: Mapped[int] = mapped_column(Integer, default=1)
    __table_args__ = (CheckConstraint("total > 0"),)


class Schedule(Base):
    __tablename__ = "schedules"
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"))
    version: Mapped[int] = mapped_column(Integer)
    data: Mapped[dict] = mapped_column(JSONB)
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    __table_args__ = (UniqueConstraint("project_id", "version"),)


class Delivery(Base):
    __tablename__ = "deliveries"
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"))
    po_id: Mapped[str] = mapped_column(ForeignKey("purchase_orders.id"))
    line_id: Mapped[str] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(30))
    data: Mapped[dict] = mapped_column(JSONB)
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))


class Receipt(Base):
    __tablename__ = "receipts"
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"))
    po_id: Mapped[str] = mapped_column(ForeignKey("purchase_orders.id"))
    line_id: Mapped[str] = mapped_column(String(100))
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    received_date: Mapped[date] = mapped_column(Date)
    data: Mapped[dict] = mapped_column(JSONB, default=dict)
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    __table_args__ = (CheckConstraint("quantity > 0"),)


class Inspection(Base):
    __tablename__ = "inspections"
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"))
    receipt_id: Mapped[str] = mapped_column(ForeignKey("receipts.id"), unique=True)
    accepted: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    rejected: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    data: Mapped[dict] = mapped_column(JSONB)
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    __table_args__ = (CheckConstraint("accepted >= 0 AND rejected >= 0"),)


class Note(Base):
    __tablename__ = "notes"
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"))
    resource_id: Mapped[str] = mapped_column(Uuid(as_uuid=False))
    kind: Mapped[str] = mapped_column(String(40))
    org_id: Mapped[str | None] = mapped_column(ForeignKey("organizations.id"))
    data: Mapped[dict] = mapped_column(JSONB)
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))


class Document(Base):
    __tablename__ = "documents"
    project_id: Mapped[str | None] = mapped_column(ForeignKey("projects.id"))
    org_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    resource_kind: Mapped[str] = mapped_column(String(30))
    resource_id: Mapped[str | None] = mapped_column(Uuid(as_uuid=False))
    filename: Mapped[str] = mapped_column(String(240))
    storage_key: Mapped[str] = mapped_column(String(80), unique=True)
    mime: Mapped[str] = mapped_column(String(100))
    size: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))


class Audit(Base):
    __tablename__ = "audit_logs"
    project_id: Mapped[str | None] = mapped_column(ForeignKey("projects.id"))
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    org_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    action: Mapped[str] = mapped_column(String(100))
    data: Mapped[dict] = mapped_column(JSONB)


class Outbox(Base):
    __tablename__ = "outbox"
    project_id: Mapped[str | None] = mapped_column(ForeignKey("projects.id"))
    event: Mapped[str] = mapped_column(String(100))
    dedupe_key: Mapped[str | None] = mapped_column(String(240), unique=True)
    data: Mapped[dict] = mapped_column(JSONB)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Notification(Base):
    __tablename__ = "notifications"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    project_id: Mapped[str | None] = mapped_column(ForeignKey("projects.id"))
    outbox_id: Mapped[str] = mapped_column(ForeignKey("outbox.id"))
    title: Mapped[str] = mapped_column(String(240))
    destination: Mapped[str] = mapped_column(String(240))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (UniqueConstraint("outbox_id", "user_id"),)


class Idempotency(Base):
    __tablename__ = "idempotency"
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(100))
    key: Mapped[str] = mapped_column(String(100))
    payload_hash: Mapped[str] = mapped_column(String(64))
    response: Mapped[dict] = mapped_column(JSONB)
    __table_args__ = (UniqueConstraint("actor_id", "action", "key"),)


class ResetToken(Base):
    __tablename__ = "reset_tokens"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AuthAttempt(Base):
    __tablename__ = "auth_attempts"
    identity_hash: Mapped[str] = mapped_column(String(64), index=True)
    succeeded: Mapped[bool] = mapped_column(Boolean, default=False)


class ConfigTemplate(Base):
    __tablename__ = "config_templates"
    kind: Mapped[str] = mapped_column(String(30))
    name: Mapped[str] = mapped_column(String(160))
    version: Mapped[int] = mapped_column(Integer)
    data: Mapped[dict] = mapped_column(JSONB)
    reason: Mapped[str] = mapped_column(Text)
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    __table_args__ = (UniqueConstraint("kind", "version"), CheckConstraint("kind IN ('tender','supplier','project')"))


class V2Category(Base):
    __tablename__ = "v2_categories"
    external_id: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(160))
    mount_type: Mapped[str] = mapped_column(String(30))
    min_ac_mw: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    max_ac_mw: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    default_dc_ac_ratio: Mapped[Decimal] = mapped_column(Numeric(8, 4))
    planning_acres_per_mw_ac: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    inverter_kw: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    transformer_mva: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    typical_min_days: Mapped[int] = mapped_column(Integer)
    typical_max_days: Mapped[int] = mapped_column(Integer)
    description: Mapped[str] = mapped_column(Text)
    simulated: Mapped[bool] = mapped_column(Boolean, default=True)
    __table_args__ = (
        CheckConstraint("min_ac_mw > 0 AND max_ac_mw >= min_ac_mw"),
        CheckConstraint("default_dc_ac_ratio > 0 AND inverter_kw > 0 AND transformer_mva > 0"),
        CheckConstraint("typical_min_days > 0 AND typical_max_days >= typical_min_days"),
    )


class V2Equipment(Base):
    __tablename__ = "v2_equipment"
    external_id: Mapped[str] = mapped_column(String(40), unique=True)
    group_name: Mapped[str] = mapped_column(String(120))
    name: Mapped[str] = mapped_column(String(180))
    unit: Mapped[str] = mapped_column(String(30))
    specification: Mapped[str] = mapped_column(Text)
    indicative_base_landed_inr: Mapped[Decimal] = mapped_column(Numeric(18, 6))
    simulated: Mapped[bool] = mapped_column(Boolean, default=True)
    __table_args__ = (CheckConstraint("indicative_base_landed_inr >= 0"),)


class V2BomRule(Base):
    __tablename__ = "v2_bom_rules"
    category_id: Mapped[str] = mapped_column(ForeignKey("v2_categories.id"))
    equipment_id: Mapped[str] = mapped_column(ForeignKey("v2_equipment.id"))
    quantity_basis: Mapped[str] = mapped_column(String(40))
    multiplier: Mapped[Decimal] = mapped_column(Numeric(18, 8))
    rounding: Mapped[str] = mapped_column(String(20))
    default_include: Mapped[bool] = mapped_column(Boolean)
    optional: Mapped[bool] = mapped_column(Boolean)
    assumption: Mapped[str] = mapped_column(Text)
    simulated: Mapped[bool] = mapped_column(Boolean, default=True)
    __table_args__ = (
        UniqueConstraint("category_id", "equipment_id"),
        CheckConstraint("multiplier > 0"),
    )


class V2ContractorCapability(Base):
    __tablename__ = "v2_contractor_capabilities"
    org_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    category_id: Mapped[str] = mapped_column(ForeignKey("v2_categories.id"))
    external_contractor_id: Mapped[str] = mapped_column(String(40))
    min_project_ac_mw: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    max_project_ac_mw: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    category_expertise_100: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    similar_project_count: Mapped[int] = mapped_column(Integer)
    category_cost_index: Mapped[Decimal] = mapped_column(Numeric(12, 6))
    duration_factor: Mapped[Decimal] = mapped_column(Numeric(12, 6))
    feedback_score_100: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    history_on_time_pct: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    __table_args__ = (
        UniqueConstraint("org_id", "category_id"),
        CheckConstraint("min_project_ac_mw >= 0 AND max_project_ac_mw >= min_project_ac_mw"),
        CheckConstraint("category_expertise_100 BETWEEN 0 AND 100 AND feedback_score_100 BETWEEN 0 AND 100"),
        CheckConstraint("category_cost_index > 0 AND duration_factor > 0 AND similar_project_count >= 0"),
    )


class V2SupplierOffer(Base):
    __tablename__ = "v2_supplier_offers"
    external_id: Mapped[str] = mapped_column(String(60), unique=True)
    external_supplier_id: Mapped[str] = mapped_column(String(40))
    org_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    equipment_id: Mapped[str] = mapped_column(ForeignKey("v2_equipment.id"))
    unit: Mapped[str] = mapped_column(String(30))
    brand: Mapped[str] = mapped_column(String(120))
    model: Mapped[str] = mapped_column(String(120))
    specification: Mapped[str] = mapped_column(Text)
    indicative_landed_unit_inr: Mapped[Decimal] = mapped_column(Numeric(18, 6))
    available_quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    lead_days: Mapped[int] = mapped_column(Integer)
    quality_score_100: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    on_time_pct: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    risk_score_1_to_5: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    coverage: Mapped[dict] = mapped_column(JSONB)
    technically_compliant: Mapped[bool] = mapped_column(Boolean)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    simulated: Mapped[bool] = mapped_column(Boolean, default=True)
    __table_args__ = (
        CheckConstraint("indicative_landed_unit_inr >= 0 AND available_quantity >= 0 AND lead_days >= 0"),
        CheckConstraint("quality_score_100 BETWEEN 0 AND 100 AND risk_score_1_to_5 BETWEEN 1 AND 5"),
    )


class V2ProjectConfig(Base):
    __tablename__ = "v2_project_configs"
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), unique=True)
    category_id: Mapped[str] = mapped_column(ForeignKey("v2_categories.id"))
    site_acres: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    dc_ac_ratio: Mapped[Decimal] = mapped_column(Numeric(8, 4))
    budget_min_inr: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    budget_max_inr: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    target_duration_days: Mapped[int] = mapped_column(Integer)
    tender_response_days: Mapped[int] = mapped_column(Integer)
    supplier_response_days: Mapped[int] = mapped_column(Integer)
    weights: Mapped[dict] = mapped_column(JSONB)
    options: Mapped[dict] = mapped_column(JSONB)
    __table_args__ = (
        CheckConstraint("site_acres > 0 AND dc_ac_ratio > 0"),
        CheckConstraint("budget_min_inr >= 0 AND budget_max_inr >= budget_min_inr AND budget_max_inr > 0"),
        CheckConstraint("target_duration_days > 0 AND tender_response_days > 0 AND supplier_response_days > 0"),
    )


class V2Bom(Base):
    __tablename__ = "v2_boms"
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"))
    invitation_id: Mapped[str | None] = mapped_column(
        ForeignKey("v2_invitations.id", use_alter=True, name="fk_v2_boms_invitation_id")
    )
    source_bom_id: Mapped[str | None] = mapped_column(ForeignKey("v2_boms.id"))
    owner_key: Mapped[str] = mapped_column(String(36))
    scope: Mapped[str] = mapped_column(String(20))
    version: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20))
    data: Mapped[dict] = mapped_column(JSONB)
    reason: Mapped[str] = mapped_column(Text)
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    __table_args__ = (
        UniqueConstraint("owner_key", "version"),
        CheckConstraint("scope IN ('customer','contractor') AND version > 0"),
    )


class V2Tender(Base):
    __tablename__ = "v2_tenders"
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"))
    baseline_bom_id: Mapped[str] = mapped_column(ForeignKey("v2_boms.id"))
    version: Mapped[int] = mapped_column(Integer)
    deadline: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(20))
    data: Mapped[dict] = mapped_column(JSONB)
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    __table_args__ = (UniqueConstraint("project_id", "version"),)


class V2Invitation(Base):
    __tablename__ = "v2_invitations"
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"))
    tender_id: Mapped[str] = mapped_column(ForeignKey("v2_tenders.id"))
    org_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    status: Mapped[str] = mapped_column(String(30))
    reason: Mapped[str] = mapped_column(Text, default="")
    revision: Mapped[int] = mapped_column(Integer, default=1)
    __table_args__ = (UniqueConstraint("tender_id", "org_id"),)


class V2SupplierRequest(Base):
    __tablename__ = "v2_supplier_requests"
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"))
    invitation_id: Mapped[str] = mapped_column(ForeignKey("v2_invitations.id"))
    proposal_bom_id: Mapped[str] = mapped_column(ForeignKey("v2_boms.id"))
    supplier_org_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    batch_version: Mapped[int] = mapped_column(Integer)
    deadline: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(30))
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    __table_args__ = (UniqueConstraint("invitation_id", "batch_version", "supplier_org_id"),)


class V2SupplierRequestLine(Base):
    __tablename__ = "v2_supplier_request_lines"
    request_id: Mapped[str] = mapped_column(ForeignKey("v2_supplier_requests.id"))
    bom_line_id: Mapped[str] = mapped_column(String(100))
    equipment_id: Mapped[str] = mapped_column(ForeignKey("v2_equipment.id"))
    offer_id: Mapped[str] = mapped_column(ForeignKey("v2_supplier_offers.id"))
    line_hash: Mapped[str] = mapped_column(String(64))
    data: Mapped[dict] = mapped_column(JSONB)
    __table_args__ = (UniqueConstraint("request_id", "bom_line_id"),)


class V2SupplierResponse(Base):
    __tablename__ = "v2_supplier_responses"
    request_line_id: Mapped[str] = mapped_column(ForeignKey("v2_supplier_request_lines.id"))
    version: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(30))
    data: Mapped[dict] = mapped_column(JSONB)
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    __table_args__ = (UniqueConstraint("request_line_id", "version"),)


class V2Allocation(Base):
    __tablename__ = "v2_allocations"
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"))
    invitation_id: Mapped[str] = mapped_column(ForeignKey("v2_invitations.id"))
    proposal_bom_id: Mapped[str] = mapped_column(ForeignKey("v2_boms.id"))
    total: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    status: Mapped[str] = mapped_column(String(30))
    data: Mapped[dict] = mapped_column(JSONB)
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    __table_args__ = (CheckConstraint("total >= 0"),)


class V2Bid(Base):
    __tablename__ = "v2_bids"
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"))
    invitation_id: Mapped[str] = mapped_column(ForeignKey("v2_invitations.id"))
    proposal_bom_id: Mapped[str] = mapped_column(ForeignKey("v2_boms.id"))
    allocation_id: Mapped[str] = mapped_column(ForeignKey("v2_allocations.id"))
    version: Mapped[int] = mapped_column(Integer)
    total: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    status: Mapped[str] = mapped_column(String(30))
    data: Mapped[dict] = mapped_column(JSONB)
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    __table_args__ = (
        UniqueConstraint("invitation_id", "version"),
        CheckConstraint("total > 0"),
    )


class V2Award(Base):
    __tablename__ = "v2_awards"
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"))
    bid_id: Mapped[str] = mapped_column(ForeignKey("v2_bids.id"), unique=True)
    org_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    run_id: Mapped[str] = mapped_column(ForeignKey("decision_runs.id"))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    data: Mapped[dict] = mapped_column(JSONB)
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    __table_args__ = (
        Index("uq_v2_active_contractor_award", "project_id", unique=True, postgresql_where=text("active")),
    )


class V2Message(Base):
    __tablename__ = "v2_messages"
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"))
    invitation_id: Mapped[str] = mapped_column(ForeignKey("v2_invitations.id"))
    request_id: Mapped[str | None] = mapped_column(ForeignKey("v2_supplier_requests.id"))
    kind: Mapped[str] = mapped_column(String(30))
    recipient_org_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    data: Mapped[dict] = mapped_column(JSONB)
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))


class V2SupportTicket(Base):
    __tablename__ = "v2_support_tickets"
    org_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    subject: Mapped[str] = mapped_column(String(160))
    message: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="OPEN")


class V2Feedback(Base):
    __tablename__ = "v2_feedback"
    org_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    category: Mapped[str] = mapped_column(String(30))
    subject: Mapped[str] = mapped_column(String(160))
    message: Mapped[str] = mapped_column(Text)
    __table_args__ = (CheckConstraint("category IN ('FEEDBACK','SUGGESTION','ISSUE')"),)


class V2ExecutionPlan(Base):
    __tablename__ = "v2_execution_plans"
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"))
    award_id: Mapped[str] = mapped_column(ForeignKey("v2_awards.id"))
    version: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="DRAFT")
    data: Mapped[dict] = mapped_column(JSONB)
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    approved_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (UniqueConstraint("project_id", "version"),)


class V2Order(Base):
    __tablename__ = "v2_orders"
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"))
    plan_id: Mapped[str] = mapped_column(ForeignKey("v2_execution_plans.id"))
    supplier_org_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    status: Mapped[str] = mapped_column(String(25), default="DRAFT")
    total: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    data: Mapped[dict] = mapped_column(JSONB)
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    released_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (UniqueConstraint("project_id", "supplier_org_id"), CheckConstraint("total > 0"))


class V2DeliveryUpdate(Base):
    __tablename__ = "v2_delivery_updates"
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"))
    order_id: Mapped[str] = mapped_column(ForeignKey("v2_orders.id"))
    line_id: Mapped[str] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(25))
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    expected_date: Mapped[date] = mapped_column(Date)
    actual_date: Mapped[date | None] = mapped_column(Date)
    note: Mapped[str] = mapped_column(Text, default="")
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    __table_args__ = (
        CheckConstraint("quantity > 0"),
        CheckConstraint("status IN ('ACKNOWLEDGED','SHIPPED','DELIVERED','DELAYED')"),
    )


class V2Receipt(Base):
    __tablename__ = "v2_receipts"
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"))
    order_id: Mapped[str] = mapped_column(ForeignKey("v2_orders.id"))
    line_id: Mapped[str] = mapped_column(String(100))
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    received_date: Mapped[date] = mapped_column(Date)
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    __table_args__ = (CheckConstraint("quantity > 0"),)


class V2Inspection(Base):
    __tablename__ = "v2_inspections"
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"))
    receipt_id: Mapped[str] = mapped_column(ForeignKey("v2_receipts.id"), unique=True)
    accepted: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    rejected: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    note: Mapped[str] = mapped_column(Text, default="")
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    __table_args__ = (CheckConstraint("accepted >= 0 AND rejected >= 0"),)


class V2Milestone(Base):
    __tablename__ = "v2_milestones"
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"))
    activity_id: Mapped[str] = mapped_column(String(50))
    completed_date: Mapped[date] = mapped_column(Date)
    note: Mapped[str] = mapped_column(Text, default="")
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    __table_args__ = (UniqueConstraint("project_id", "activity_id"),)


class V2ActivityProgress(Base):
    __tablename__ = "v2_activity_progress"
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"))
    schedule_id: Mapped[str] = mapped_column(ForeignKey("schedules.id"))
    activity_id: Mapped[str] = mapped_column(String(50))
    version: Mapped[int] = mapped_column(Integer)
    actual_start_date: Mapped[date | None] = mapped_column(Date)
    progress_pct: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    note: Mapped[str] = mapped_column(Text, default="")
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    __table_args__ = (
        UniqueConstraint("project_id", "activity_id", "version"),
        CheckConstraint("version > 0 AND progress_pct >= 0 AND progress_pct <= 100"),
    )
