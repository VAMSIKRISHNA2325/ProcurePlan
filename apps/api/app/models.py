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
        CheckConstraint("role IN ('customer','contractor','supplier','admin')"),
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
