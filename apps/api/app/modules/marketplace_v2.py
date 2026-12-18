"""Simulated V2 marketplace through customer award. Server owns all transitions."""

from __future__ import annotations

import os
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from math import ceil
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from app.core.commands import canonical_hash, command, emit, serialize
from app.core.db import get_db
from app.core.security import buyer, current_actor, require_role, v2_project_access
from app.decision.allocation import optimize_portfolio, check_portfolio
from app.decision.common import DecisionError
from app.models import (
    DecisionRun, Membership, Organization, Profile, Project, User, V2Allocation, V2Award, V2Bid,
    V2Bom, V2BomRule, V2Category, V2ContractorCapability, V2Equipment, V2Invitation,
    V2Message, V2ProjectConfig, V2SupplierOffer, V2SupplierRequest,
    V2SupplierRequestLine, V2SupplierResponse, V2SupportTicket, V2Tender,
)
from app.v2_calculations import (
    ALGORITHM_VERSION, V2CalculationError, generate_bom,
    group_supplier_pairs, rank_bids, rank_contractors, rank_suppliers, weights_from_percent,
)

router = APIRouter(prefix="/api/v1/v2", tags=["V2 marketplace"])
ZERO = Decimal("0")
PUNJAB_DISTRICTS = {
    "amritsar", "barnala", "bathinda", "faridkot", "fatehgarh sahib", "fazilka",
    "ferozepur", "firozpur", "gurdaspur", "hoshiarpur", "jalandhar", "kapurthala",
    "ludhiana", "malerkotla", "mansa", "moga", "mohali", "s.a.s. nagar",
    "sahibzada ajit singh nagar", "pathankot", "patiala", "rupnagar", "ropar",
    "sangrur", "shaheed bhagat singh nagar", "sbs nagar", "nawanshahr", "sri muktsar sahib",
    "muktsar", "tarn taran",
}


def parse_financial_limits(settings):
    limits = {}
    for key, variable in (("works", "V2_WORKS_MAX_PCT"),
                          ("fee", "V2_FEE_MAX_PCT"),
                          ("contingency", "V2_CONTINGENCY_MAX_PCT")):
        raw = settings.get(variable, "100")
        if not str(raw).isdigit() or not 0 <= int(raw) <= 100:
            raise ValueError(f"{variable} must be a whole percentage from 0 to 100")
        limits[key] = int(raw)
    return limits


FINANCIAL_LIMITS = parse_financial_limits(os.environ)


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProjectCreate(Strict):
    name: str = Field(min_length=3, max_length=200)
    category_id: str
    location: str = Field(min_length=3, max_length=300)
    region: str = Field(min_length=2, max_length=100)
    ac_mw: Decimal = Field(gt=0)
    dc_ac_ratio: Decimal = Field(gt=0, le=2)
    site_acres: Decimal | None = Field(default=None, gt=0)
    additional_requirements: str = Field(default="", max_length=3000)
    budget_min_inr: Decimal = Field(ge=0)
    budget_max_inr: Decimal = Field(gt=0)
    planned_start_date: date | None = None
    target_completion_date: date | None = None
    target_duration_days: int = Field(gt=0, le=3650)
    tender_response_days: int = Field(gt=0, le=90)
    supplier_response_days: int = Field(gt=0, le=90)
    acceptance_response_days: int | None = Field(default=None, gt=0, le=90)
    cost_weight_pct: Decimal = Field(ge=0, le=100)
    quality_weight_pct: Decimal = Field(ge=0, le=100)
    schedule_weight_pct: Decimal = Field(ge=0, le=100)
    risk_weight_pct: Decimal = Field(ge=0, le=100)
    include_water_option: bool = False
    include_rental_option: bool = False
    max_suppliers: int | None = Field(default=None, ge=1, le=48)
    works_inr: Decimal = Field(default=ZERO, ge=0)
    contractor_fee_inr: Decimal = Field(default=ZERO, ge=0)
    contingency_inr: Decimal = Field(default=ZERO, ge=0)


class ProjectPlanning(ProjectCreate):
    expected_revision: int = Field(ge=1)


class ContractorConstraints(Strict):
    acceptable_brand: str | None = Field(default=None, min_length=1, max_length=120)
    max_unit_price_inr: Decimal | None = Field(default=None, gt=0)
    min_quality_score_100: Decimal | None = Field(default=None, ge=0, le=100)


class LineEdit(Strict):
    id: str
    quantity: Decimal = Field(gt=0)
    required_by: date | None = None
    specification: str | None = Field(default=None, max_length=1000)
    proposed_specification: str | None = Field(default=None, max_length=1000)
    reason: str | None = Field(default=None, max_length=500)
    constraints: ContractorConstraints | None = None


class LineAdd(Strict):
    item_id: str = Field(min_length=3, max_length=40)
    quantity: Decimal = Field(gt=0)
    required_by: date
    reason: str | None = Field(default=None, max_length=500)


class BomEdit(Strict):
    lines: list[LineEdit] = Field(default_factory=list)
    add_lines: list[LineAdd] = Field(default_factory=list)
    remove_ids: list[str] = Field(default_factory=list)
    reason: str = Field(min_length=5, max_length=1000)
    expected_revision: int = Field(ge=1)


class TenderCreate(Strict):
    org_ids: list[str] = Field(min_length=1, max_length=5)
    reason: str = Field(default="", max_length=1000)
    expected_revision: int = Field(ge=1)


class RespondInvitation(Strict):
    decision: str
    reason: str = Field(default="", max_length=1000)
    expected_revision: int = Field(ge=1)


class RequestCreate(Strict):
    selected: list[dict[str, str]] | None = None
    expected_revision: int = Field(ge=1)


class ResponseLine(Strict):
    request_line_id: str
    status: str
    quantity: Decimal | None = Field(default=None, gt=0)
    unit_price_inr: Decimal | None = Field(default=None, gt=0)
    brand: str | None = Field(default=None, max_length=120)
    model: str | None = Field(default=None, max_length=120)
    specification: str | None = Field(default=None, max_length=1000)
    unit: str | None = Field(default=None, max_length=30)
    delivery_date: date | None = None
    valid_until: datetime | None = None
    remarks: str = Field(default="", max_length=1000)
    included_charges_inr: Decimal = Field(default=ZERO, ge=0)
    warranty_months: int | None = Field(default=None, ge=0, le=360)
    commercial_conditions: str = Field(default="", max_length=1000)


class SupplierRespond(Strict):
    lines: list[ResponseLine] = Field(min_length=1)
    expected_revision: int = Field(ge=1)


class AllocationCreate(Strict):
    selection: dict[str, str] | None = None
    reason: str = Field(default="", max_length=1000)
    expected_revision: int = Field(ge=1)


class BidCreate(Strict):
    duration_days: int = Field(gt=0, le=3650)
    terms: str = Field(min_length=5, max_length=3000)
    scope_notes: str = Field(default="", max_length=3000)
    works_inr: Decimal | None = Field(default=None, ge=0)
    transportation_inr: Decimal = Field(default=ZERO, ge=0)
    additional_charges_inr: Decimal = Field(default=ZERO, ge=0)
    contractor_fee_inr: Decimal | None = Field(default=None, ge=0)
    contingency_inr: Decimal | None = Field(default=None, ge=0)
    expected_revision: int = Field(ge=1)


class AwardCreate(Strict):
    bid_id: str
    reason: str = Field(default="", max_length=1000)
    accept_variant: bool = False
    expected_revision: int = Field(ge=1)


class MessageCreate(Strict):
    text: str = Field(min_length=2, max_length=3000)
    expected_revision: int = Field(ge=1)


class TicketCreate(Strict):
    subject: str = Field(min_length=3, max_length=160)
    message: str = Field(min_length=5, max_length=3000)


class ContractorCapacity(Strict):
    capacity_mw: Decimal = Field(gt=0)
    committed_mw: Decimal = Field(ge=0)
    regions: list[str] = Field(min_length=1, max_length=20)
    expected_revision: int = Field(ge=1)


def fail(status: int, message: str):
    raise HTTPException(status, message)


def uuid(value: str):
    try:
        return str(UUID(value))
    except (TypeError, ValueError):
        fail(404, "Resource unavailable")


def now():
    return datetime.now(timezone.utc)


def local_today():
    return datetime.now(ZoneInfo("Asia/Kolkata")).date()


def tender_windows(tender, cfg):
    data = tender.data or {}
    issued = tender.created_at
    if issued.tzinfo is None:
        issued = issued.replace(tzinfo=timezone.utc)
    supplier = datetime.fromisoformat(data["supplier_deadline"]) if data.get("supplier_deadline") else issued + timedelta(days=cfg.supplier_response_days)
    if data.get("acceptance_deadline"):
        acceptance = datetime.fromisoformat(data["acceptance_deadline"])
    else:
        acceptance = supplier + (tender.deadline - supplier) / 2
    return {"supplier_deadline": supplier, "acceptance_deadline": acceptance,
            "bid_deadline": tender.deadline}


def new_tender_windows(cfg, issued):
    supplier = issued + timedelta(days=cfg.supplier_response_days)
    acceptance_days = cfg.options.get("acceptance_response_days")
    acceptance = issued + timedelta(days=acceptance_days) if acceptance_days else supplier + (
        timedelta(days=cfg.tender_response_days) - timedelta(days=cfg.supplier_response_days)) / 2
    return {"supplier_deadline": supplier.isoformat(),
            "acceptance_deadline": acceptance.isoformat(),
            "bid_deadline": (issued + timedelta(days=cfg.tender_response_days)).isoformat(),
            "timezone": "Asia/Kolkata"}


def exact_minor_units(value: Decimal, label: str):
    if value != value.quantize(Decimal("0.01")):
        fail(422, f"{label} must use whole INR paise")


def weight_data(body: ProjectCreate):
    data = {key: getattr(body, f"{key}_weight_pct") for key in ("cost", "quality", "schedule", "risk")}
    weights_from_percent(data)
    return {key: str(value) for key, value in data.items()}


def validate_planning(body: ProjectCreate):
    if body.region.strip() != "Punjab":
        fail(422, "This marketplace currently supports Punjab projects only")
    district, separator, site = body.location.partition(",")
    if not separator or district.strip().casefold() not in PUNJAB_DISTRICTS or len(site.strip()) < 3:
        fail(422, "Provide a Punjab district followed by a site address")
    if body.budget_min_inr > body.budget_max_inr:
        fail(422, "Minimum budget exceeds maximum")
    if body.supplier_response_days >= body.tender_response_days:
        fail(422, "Supplier response deadline must precede the bid deadline")
    if body.acceptance_response_days is not None and not (
        body.supplier_response_days < body.acceptance_response_days < body.tender_response_days
    ):
        fail(422, "Acceptance deadline must follow supplier responses and precede bids")
    for label, value in (("Minimum budget", body.budget_min_inr), ("Maximum budget", body.budget_max_inr),
                         ("Works", body.works_inr), ("Contractor fee", body.contractor_fee_inr),
                         ("Contingency", body.contingency_inr)):
        exact_minor_units(value, label)
    if body.works_inr + body.contractor_fee_inr + body.contingency_inr >= body.budget_max_inr:
        fail(422, "Planning provisions must leave a positive material budget")
    for label, value, key in (("Works", body.works_inr, "works"),
                              ("Contractor fee", body.contractor_fee_inr, "fee"),
                              ("Contingency", body.contingency_inr, "contingency")):
        if value * 100 > body.budget_max_inr * FINANCIAL_LIMITS[key]:
            fail(422, f"{label} provision exceeds the configured {FINANCIAL_LIMITS[key]}% project limit")
    if (body.planned_start_date is None) != (body.target_completion_date is None):
        fail(422, "Provide both the planned start and target completion dates")
    start = body.planned_start_date or local_today()
    end = body.target_completion_date or start + timedelta(days=body.target_duration_days)
    if start < local_today() or (end - start).days != body.target_duration_days:
        fail(422, "Project dates must be current or future and match the target duration")
    return start, end, weight_data(body)


def category(db, external_id):
    value = db.scalar(select(V2Category).where(V2Category.external_id == external_id))
    if not value:
        fail(422, "Unknown project category")
    return value


def planning_bom(db, body, cat, site_acres, date_end):
    if not cat.min_ac_mw <= body.ac_mw <= cat.max_ac_mw:
        fail(422, "Capacity is outside the category range")
    equipment = {row.external_id: {"group_name": row.group_name, "item_name": row.name,
                "specification": row.specification, "unit": row.unit,
                "indicative_base_landed_inr": row.indicative_base_landed_inr}
                 for row in db.scalars(select(V2Equipment))}
    rules = [{"category_id": cat.external_id, "item_id": db.get(V2Equipment, rule.equipment_id).external_id,
              "quantity_basis": rule.quantity_basis, "rounding": rule.rounding, "multiplier": rule.multiplier,
              "default_include": rule.default_include, "optional": rule.optional}
             for rule in db.scalars(select(V2BomRule).where(V2BomRule.category_id == cat.id))]
    try:
        bom = generate_bom({"category_id": cat.external_id, "min_ac_mw": cat.min_ac_mw,
                            "max_ac_mw": cat.max_ac_mw, "inverter_kw": cat.inverter_kw,
                            "transformer_mva": cat.transformer_mva, "mount_type": cat.mount_type},
                           rules, equipment, ac_mw=body.ac_mw, dc_ac_ratio=body.dc_ac_ratio,
                           site_acres=site_acres, include_water=body.include_water_option,
                           include_rental=body.include_rental_option)
    except V2CalculationError as exc:
        fail(422, str(exc))
    for line in bom["lines"]:
        line["required_by"] = date_end.isoformat()
    return bom


def latest_bom(db, project_id, invitation_id=None):
    query = select(V2Bom).where(V2Bom.project_id == project_id, V2Bom.invitation_id == invitation_id)
    return db.scalar(query.order_by(V2Bom.version.desc()).limit(1))


def latest_tender(db, project_id):
    return db.scalar(select(V2Tender).where(V2Tender.project_id == project_id).order_by(V2Tender.version.desc()).limit(1))


def latest_bid(db, invitation_id):
    return db.scalar(select(V2Bid).where(V2Bid.invitation_id == invitation_id).order_by(V2Bid.version.desc()).limit(1))


def config(db, project_id):
    value = db.scalar(select(V2ProjectConfig).where(V2ProjectConfig.project_id == project_id))
    if not value:
        fail(409, "Project configuration is unavailable")
    return value


def invitation(db, actor, invitation_id):
    value = db.get(V2Invitation, uuid(invitation_id))
    if not value:
        fail(404, "Invitation unavailable")
    project = v2_project_access(db, actor, value.project_id)
    if actor.role == "contractor" and value.org_id != actor.org_id:
        fail(404, "Invitation unavailable")
    if actor.role != "customer" and actor.role != "contractor":
        fail(404, "Invitation unavailable")
    return project, value


def supplier_request(db, actor, request_id):
    value = db.get(V2SupplierRequest, uuid(request_id))
    if not value:
        fail(404, "Request unavailable")
    project = v2_project_access(db, actor, value.project_id)
    inv = db.get(V2Invitation, value.invitation_id)
    if not ((actor.role == "supplier" and value.supplier_org_id == actor.org_id) or
            (actor.role == "contractor" and inv.org_id == actor.org_id)):
        fail(404, "Request unavailable")
    return project, value, inv


def recipient_ids(db, org_id):
    # The existing outbox resolves organization IDs to active users at delivery.
    return [org_id]


def one_line_hash(line):
    return canonical_hash({key: line.get(key) for key in ("id", "item_id", "quantity", "unit", "specification",
                                                     "required_by", "contractor_constraints")})


def project_card(db, project):
    cfg = config(db, project.id)
    cat = db.get(V2Category, cfg.category_id)
    tender = latest_tender(db, project.id)
    award = db.scalar(select(V2Award).where(V2Award.project_id == project.id, V2Award.active.is_(True)))
    bids_received = (db.scalar(select(func.count(func.distinct(V2Bid.invitation_id)))
                    .join(V2Invitation, V2Invitation.id == V2Bid.invitation_id)
                    .where(V2Invitation.tender_id == tender.id)) or 0) if tender else 0
    invitation_statuses = list(db.scalars(select(V2Invitation.status).where(
        V2Invitation.tender_id == tender.id))) if tender else []
    windows = tender_windows(tender, cfg) if tender else {}
    return {"id": project.id, "name": project.name, "status": project.status,
            "revision": project.revision, "region": project.region, "location": project.location,
            "created_at": serialize(project.created_at), "customer_name": db.get(Organization, project.owner_org_id).name,
            "planned_start_date": project.start_date.isoformat(),
            "target_completion_date": project.target_date.isoformat(),
            "category": cat.name, "ac_mw": str(project.capacity_ac),
            "site_acres": str(cfg.site_acres),
            "mount_type": cat.mount_type,
            "additional_requirements": cfg.options.get("additional_requirements", ""),
            "budget_min_inr": str(cfg.budget_min_inr), "budget_max_inr": str(cfg.budget_max_inr),
            "bids_received": bids_received, "contractor_count": len(invitation_statuses),
            "responded_count": sum(status in {"ACCEPTED", "BID_SUBMITTED", "DECLINED"} for status in invitation_statuses),
            "sourcing_count": invitation_statuses.count("SOURCING"),
            "accepted_count": sum(status in {"ACCEPTED", "BID_SUBMITTED"} for status in invitation_statuses),
            "supplier_deadline": serialize(windows.get("supplier_deadline")),
            "acceptance_deadline": serialize(windows.get("acceptance_deadline")),
            "tender_deadline": serialize(tender.deadline) if tender else None,
            "award_id": award.id if award else None, "awarded_contractor_org_id": award.org_id if award else None,
            "simulated": True, "workflow_version": 2}


def project_details(db, actor, project):
    if actor.role == "supplier":
        return {"id": project.id, "name": project.name, "revision": project.revision,
                "status": project.status, "workflow_version": 2, "simulated": True}
    cfg = config(db, project.id)
    base = latest_bom(db, project.id)
    tend = latest_tender(db, project.id)
    card = project_card(db, project)
    card["config"] = serialize(cfg)
    card["planning"] = {
        "name": project.name, "category_id": db.get(V2Category, cfg.category_id).external_id,
        "location": project.location, "region": project.region, "ac_mw": str(project.capacity_ac),
        "dc_ac_ratio": str(cfg.dc_ac_ratio), "site_acres": str(cfg.site_acres),
        "additional_requirements": cfg.options.get("additional_requirements", ""),
        "budget_min_inr": str(cfg.budget_min_inr), "budget_max_inr": str(cfg.budget_max_inr),
        "planned_start_date": project.start_date.isoformat(),
        "target_completion_date": project.target_date.isoformat(),
        "target_duration_days": cfg.target_duration_days,
        "tender_response_days": cfg.tender_response_days,
        "supplier_response_days": cfg.supplier_response_days,
        "acceptance_response_days": cfg.options.get("acceptance_response_days"),
        **{f"{key}_weight_pct": cfg.weights[key] for key in ("cost", "quality", "schedule", "risk")},
        "include_water_option": cfg.options.get("include_water", False),
        "include_rental_option": cfg.options.get("include_rental", False),
        "max_suppliers": cfg.options.get("max_suppliers"),
        "works_inr": str(project.works), "contractor_fee_inr": str(project.fee),
        "contingency_inr": str(project.contingency),
    }
    card["bom"] = serialize(base) if actor.role == "customer" else None
    card["tender"] = serialize(tend) if actor.role == "customer" and tend else None
    if actor.role == "customer" and tend:
        card["invitations"] = [
            {**serialize(inv), "contractor_name": db.get(Organization, inv.org_id).name,
             "latest_bid": serialize(latest_bid(db, inv.id)) if latest_bid(db, inv.id) else None}
            for inv in db.scalars(select(V2Invitation).where(V2Invitation.tender_id == tend.id))
        ]
    if actor.role == "contractor":
        inv = db.scalar(select(V2Invitation).where(V2Invitation.project_id == project.id,
                                                    V2Invitation.org_id == actor.org_id).order_by(V2Invitation.created_at.desc()))
        card["invitation"] = serialize(inv) if inv else None
        card["bom"] = serialize(latest_bom(db, project.id, inv.id)) if inv and latest_bom(db, project.id, inv.id) else None
    return card


@router.get("/planning-limits")
def planning_limits(actor=Depends(current_actor)):
    require_role(actor, "customer")
    return FINANCIAL_LIMITS


@router.get("/categories")
def categories(db=Depends(get_db), actor=Depends(current_actor)):
    return [{"id": row.external_id, "name": row.name, "min_ac_mw": str(row.min_ac_mw),
             "max_ac_mw": str(row.max_ac_mw), "default_dc_ac_ratio": str(row.default_dc_ac_ratio),
             "planning_acres_per_mw_ac": str(row.planning_acres_per_mw_ac),
             "typical_min_days": row.typical_min_days, "mount_type": row.mount_type,
             "description": row.description}
            for row in db.scalars(select(V2Category).order_by(V2Category.external_id))]


@router.get("/equipment")
def equipment_catalog(db=Depends(get_db), actor=Depends(current_actor)):
    require_role(actor, "customer", "contractor")
    return [{"item_id": row.external_id, "item_name": row.name, "group_name": row.group_name,
             "specification": row.specification, "unit": row.unit,
             "estimated_unit_inr": str(row.indicative_base_landed_inr), "simulated": True}
            for row in db.scalars(select(V2Equipment).order_by(V2Equipment.external_id))]


@router.get("/regions")
def regions(db=Depends(get_db), actor=Depends(current_actor)):
    rows = db.scalars(select(Profile).where(Profile.kind == "contractor", Profile.status == "VERIFIED"))
    return sorted({region for row in rows for region in row.data.get("regions", [])})


@router.get("/contractor-profile")
def get_contractor_profile(db=Depends(get_db), actor=Depends(current_actor)):
    require_role(actor, "contractor")
    profile = db.scalar(select(Profile).where(Profile.org_id == actor.org_id, Profile.kind == "contractor"))
    if not profile:
        fail(404, "Contractor profile unavailable")
    return {"status": profile.status, "revision": profile.revision,
            "capacity_mw": profile.data.get("capacity_mw"),
            "committed_mw": profile.data.get("committed_mw"), "regions": profile.data.get("regions", [])}


@router.patch("/contractor-profile")
def update_contractor_profile(body: ContractorCapacity, key: str = Header(alias="Idempotency-Key"),
                              db=Depends(get_db), actor=Depends(current_actor)):
    require_role(actor, "contractor")
    def handler():
        profile = db.scalar(select(Profile).where(Profile.org_id == actor.org_id,
            Profile.kind == "contractor").with_for_update().execution_options(populate_existing=True))
        if not profile:
            fail(404, "Contractor profile unavailable")
        if profile.revision != body.expected_revision:
            fail(409, "Profile changed; reload before editing")
        valid_regions = {region for row in db.scalars(select(Profile).where(Profile.kind == "contractor"))
                         for region in row.data.get("regions", [])}
        if len(set(body.regions)) != len(body.regions) or not set(body.regions) <= valid_regions:
            fail(422, "Choose unique supported service regions")
        firm = db.scalar(select(func.coalesce(func.sum(Project.capacity_ac), 0)).where(
            Project.contractor_org_id == actor.org_id,
            Project.status.not_in(("COMPLETED", "CANCELLED")))) or ZERO
        if body.capacity_mw - body.committed_mw < firm:
            fail(409, "Capacity cannot be reduced below existing firm commitments")
        profile.data = {**profile.data, "capacity_mw": str(body.capacity_mw),
                        "committed_mw": str(body.committed_mw), "regions": sorted(body.regions)}
        profile.status = "UNVERIFIED"
        profile.revision += 1
        return {"revision": profile.revision, "status": profile.status}
    return command(db, actor, None, "v2.contractor.profile.edit", body.model_dump(mode="json"), key, None, handler)


@router.get("/directory/{kind}")
def directory(kind: str, q: str = "", page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=100),
              db=Depends(get_db), actor=Depends(current_actor)):
    require_role(actor, "observer")
    if kind not in {"customers", "contractors", "suppliers"}:
        fail(404, "Directory unavailable")
    role = kind[:-1]
    rows = []
    for profile in db.scalars(select(Profile).where(Profile.kind == role)):
        if profile.data.get("simulated") is not True or not profile.data.get("external_id"):
            continue
        org = db.get(Organization, profile.org_id)
        membership = db.scalar(select(Membership).where(Membership.org_id == profile.org_id,
            Membership.role == role).limit(1))
        user = db.get(User, membership.user_id) if membership else None
        searchable = " ".join((org.name if org else "", user.name if user else "",
                               user.email if user else "", profile.data.get("contact_name", "")))
        if org and user and q.casefold() in searchable.casefold():
            public = {"name": org.name, "contact_name": profile.data.get("contact_name") or user.name,
                      "email": user.email, "account_status": "ACTIVE" if user.active and membership.active else "INACTIVE",
                      "profile_status": profile.status, "registered_at": serialize(user.created_at),
                      "region": profile.data.get("home_region"),
                      "regions": profile.data.get("regions", []), "simulated": org.simulated}
            if role == "contractor":
                public["capacity_mw"] = profile.data.get("capacity_mw")
                public["quality_score_100"] = profile.data.get("quality_score_100")
            if role == "supplier":
                public["catalog_items"] = len(profile.data.get("categories", []))
            rows.append(public)
    rows.sort(key=lambda x: x["name"])
    return {"total": len(rows), "page": page, "size": size, "items": rows[(page-1)*size:page*size]}


@router.post("/projects")
def create_project(body: ProjectCreate, key: str = Header(alias="Idempotency-Key"),
                   db=Depends(get_db), actor=Depends(current_actor)):
    require_role(actor, "customer")
    date_start, date_end, weights = validate_planning(body)
    cat = category(db, body.category_id)
    site_acres = body.site_acres or (body.ac_mw * cat.planning_acres_per_mw_ac).quantize(Decimal("0.0001"))
    bom = planning_bom(db, body, cat, site_acres, date_end)
    project = Project(owner_org_id=actor.org_id, name=body.name, status="DRAFT",
                      capacity_dc=body.ac_mw*body.dc_ac_ratio, capacity_ac=body.ac_mw,
                      location=body.location, region=body.region, budget=body.budget_max_inr,
                      currency="INR", start_date=date_start, target_date=date_end,
                      fee=body.contractor_fee_inr, works=body.works_inr,
                      contingency=body.contingency_inr, reserved=ZERO, simulated=True, workflow_version=2)
    def handler():
        db.add(project)
        db.flush()
        cfg = V2ProjectConfig(project_id=project.id, category_id=cat.id, site_acres=site_acres,
              dc_ac_ratio=body.dc_ac_ratio, budget_min_inr=body.budget_min_inr,
              budget_max_inr=body.budget_max_inr, target_duration_days=body.target_duration_days,
              tender_response_days=body.tender_response_days, supplier_response_days=body.supplier_response_days,
              weights=weights, options={"include_water": body.include_water_option,
                                        "include_rental": body.include_rental_option,
                                        "max_suppliers": body.max_suppliers,
                                        "acceptance_response_days": body.acceptance_response_days,
                                        "additional_requirements": body.additional_requirements.strip()})
        db.add(cfg)
        snapshot = V2Bom(project_id=project.id, owner_key=project.id, scope="customer", version=1,
                         status="CURRENT", data=bom, reason="Generated planning BOM", actor_id=actor.user_id)
        db.add(snapshot)
        db.flush()
        return {"project_id": project.id, "bom_id": snapshot.id}
    return command(db, actor, None, "v2.project.create", body.model_dump(mode="json"), key, None, handler)


@router.get("/projects")
def list_projects(db=Depends(get_db), actor=Depends(current_actor)):
    if actor.role == "customer":
        ids = select(Project.id).where(Project.owner_org_id == actor.org_id, Project.workflow_version == 2)
    elif actor.role == "contractor":
        ids = select(V2Invitation.project_id).where(V2Invitation.org_id == actor.org_id)
    elif actor.role == "supplier":
        ids = select(V2SupplierRequest.project_id).where(V2SupplierRequest.supplier_org_id == actor.org_id)
    else:
        fail(403, "Marketplace workspace unavailable")
    return [project_details(db, actor, row) if actor.role == "supplier" else project_card(db, row)
            for row in db.scalars(select(Project).where(Project.id.in_(ids)).order_by(Project.created_at.desc()))]


@router.get("/projects/{project_id}")
def get_project(project_id: str, db=Depends(get_db), actor=Depends(current_actor)):
    return project_details(db, actor, v2_project_access(db, actor, project_id))


@router.patch("/projects/{project_id}/planning")
def update_project_planning(project_id: str, body: ProjectPlanning, key: str = Header(alias="Idempotency-Key"),
                            db=Depends(get_db), actor=Depends(current_actor)):
    project = v2_project_access(db, actor, project_id, write=True)
    buyer(actor, project)
    def handler():
        if project.status != "DRAFT":
            fail(409, "Planning can be changed only before invitations are issued")
        cfg = config(db, project.id)
        current = latest_bom(db, project.id)
        start, end, weights = validate_planning(body)
        cat = category(db, body.category_id)
        site_acres = body.site_acres or (body.ac_mw * cat.planning_acres_per_mw_ac).quantize(Decimal("0.0001"))
        regenerate = (cfg.category_id != cat.id or project.capacity_ac != body.ac_mw or
                      cfg.dc_ac_ratio != body.dc_ac_ratio or cfg.site_acres != site_acres or
                      bool(cfg.options.get("include_water")) != body.include_water_option or
                      bool(cfg.options.get("include_rental")) != body.include_rental_option or
                      project.target_date != end)
        if regenerate and current.version > 1 and current.reason not in {
            "Generated planning BOM", "Regenerated after planning update"
        }:
            fail(409, "The planning BOM has manual edits. Review it before changing category, capacity, options or target date")
        bom = planning_bom(db, body, cat, site_acres, end) if regenerate else None
        project.name = body.name
        project.location = body.location
        project.region = body.region
        project.capacity_ac = body.ac_mw
        project.capacity_dc = body.ac_mw * body.dc_ac_ratio
        project.budget = body.budget_max_inr
        project.start_date = start
        project.target_date = end
        project.works = body.works_inr
        project.fee = body.contractor_fee_inr
        project.contingency = body.contingency_inr
        cfg.category_id = cat.id
        cfg.site_acres = site_acres
        cfg.dc_ac_ratio = body.dc_ac_ratio
        cfg.budget_min_inr = body.budget_min_inr
        cfg.budget_max_inr = body.budget_max_inr
        cfg.target_duration_days = body.target_duration_days
        cfg.tender_response_days = body.tender_response_days
        cfg.supplier_response_days = body.supplier_response_days
        cfg.weights = weights
        cfg.options = {"include_water": body.include_water_option, "include_rental": body.include_rental_option,
                       "max_suppliers": body.max_suppliers,
                       "acceptance_response_days": body.acceptance_response_days,
                       "additional_requirements": body.additional_requirements.strip()}
        if bom:
            db.add(V2Bom(project_id=project.id, owner_key=project.id, scope="customer", version=current.version+1,
                         status="CURRENT", source_bom_id=current.id, data=bom,
                         reason="Regenerated after planning update", actor_id=actor.user_id))
        db.flush()
        result = project_details(db, actor, project)
        result["revision"] = project.revision + 1
        return result
    return command(db, actor, project, "v2.project.planning", body.model_dump(mode="json"), key,
                   body.expected_revision, handler)


def validate_lines(db, project, old, body, contractor=False, baseline=None):
    edits = body.lines
    existing = {row["id"]: row for row in old["lines"]}
    if len(existing) != len(old["lines"]) or len({line.id for line in edits}) != len(edits):
        fail(422, "Duplicate BOM line")
    retained_ids = {line.id for line in edits}
    removed_ids = set(body.remove_ids)
    if len(removed_ids) != len(body.remove_ids) or retained_ids & removed_ids or set(existing) != retained_ids | removed_ids:
        fail(422, "List every existing line exactly once as retained or removed")
    mandatory = {line["id"] for line in baseline["lines"]} if contractor and baseline else set()
    if removed_ids & mandatory:
        fail(422, "A contractor cannot remove a mandatory customer BOM line")
    added_ids = [line.item_id for line in body.add_lines]
    if len(added_ids) != len(set(added_ids)) or set(added_ids) & retained_ids:
        fail(422, "Each catalog item may appear only once in a BOM")
    updated = []
    deviations = [{"line_id": line_id, "reason": body.reason, "change": "REMOVED"}
                  for line_id in sorted(removed_ids)]
    for edit in edits:
        line = dict(existing[edit.id])
        sku = db.scalar(select(V2Equipment).where(V2Equipment.external_id == line["item_id"]))
        if not sku or line["unit"] != sku.unit:
            fail(409, "BOM catalog reference changed")
        if edit.specification and edit.specification != line["specification"]:
            if not contractor:
                fail(422, "Customer may adjust planning quantities and dates, not catalog specification")
            if sku.specification != edit.specification:
                fail(422, "Alternative does not meet the mandatory catalog specification")
        if contractor:
            proposed = (edit.proposed_specification or "").strip()
            if proposed and proposed != sku.specification:
                line["proposed_specification"] = proposed
            else:
                line.pop("proposed_specification", None)
        if edit.constraints is not None:
            if not contractor:
                fail(422, "Only a contractor may set supplier sourcing constraints")
            limits = edit.constraints
            if limits.acceptable_brand and not limits.acceptable_brand.strip():
                fail(422, "Required supplier brand cannot be blank")
            if limits.max_unit_price_inr is not None:
                exact_minor_units(limits.max_unit_price_inr, "Maximum supplier unit price")
            constraints = {key: str(value) if isinstance(value, Decimal) else value.strip()
                           for key, value in limits.model_dump(exclude_none=True).items()}
            if constraints:
                line["contractor_constraints"] = constraints
            else:
                line.pop("contractor_constraints", None)
        line["quantity"] = str(edit.quantity)
        required = edit.required_by or date.fromisoformat(line["required_by"])
        if required < date.today() or required > project.target_date:
            fail(422, "Required-by date must be within the active project window")
        line["required_by"] = required.isoformat()
        line["specification"] = edit.specification or line["specification"]
        rate = Decimal(line["estimated_unit_inr"])
        line["estimated_line_total_inr"] = str(rate * edit.quantity)
        if line != existing[edit.id]:
            deviations.append({"line_id": edit.id, "reason": edit.reason or "Planning line changed"})
        updated.append(line)
    for addition in body.add_lines:
        sku = db.scalar(select(V2Equipment).where(V2Equipment.external_id == addition.item_id))
        if not sku or not db.scalar(select(V2SupplierOffer.id).where(V2SupplierOffer.equipment_id == sku.id).limit(1)):
            fail(422, "Added item must have catalog supplier coverage")
        if addition.required_by < date.today() or addition.required_by > project.target_date:
            fail(422, "Required-by date must be within the active project window")
        rate = sku.indicative_base_landed_inr
        updated.append({"id": sku.external_id, "item_id": sku.external_id,
                        "group_name": sku.group_name, "item_name": sku.name,
                        "specification": sku.specification, "unit": sku.unit,
                        "quantity": str(addition.quantity), "estimated_unit_inr": str(rate),
                        "estimated_line_total_inr": str(rate * addition.quantity),
                        "required_by": addition.required_by.isoformat(),
                        "required": True, "simulated": True})
        deviations.append({"line_id": sku.external_id, "reason": addition.reason or body.reason,
                           "change": "ADDED"})
    if not updated:
        fail(422, "A project BOM needs at least one catalog item")
    if len({line["id"] for line in updated}) != len(updated):
        fail(422, "Each catalog item may appear only once in a BOM")
    return {**old, "lines": updated, "estimated_total_inr": str(sum(
        (Decimal(line["estimated_line_total_inr"]) for line in updated), ZERO)),
        "deviations": deviations}


@router.patch("/projects/{project_id}/bom")
def edit_customer_bom(project_id: str, body: BomEdit, key: str = Header(alias="Idempotency-Key"),
                      db=Depends(get_db), actor=Depends(current_actor)):
    project = v2_project_access(db, actor, project_id, write=True)
    buyer(actor, project)
    def handler():
        current = latest_bom(db, project.id)
        if project.status not in {"DRAFT", "TENDER_OPEN"}:
            fail(409, "Shared planning BOM cannot be revised after contractor selection")
        previous_tender = latest_tender(db, project.id)
        if project.status == "TENDER_OPEN" and (not previous_tender or previous_tender.status != "OPEN"):
            fail(409, "No active tender is available to reissue")
        data = validate_lines(db, project, current.data, body)
        new = V2Bom(project_id=project.id, owner_key=project.id, scope="customer", version=current.version+1,
                    status="CURRENT", source_bom_id=current.id, data=data, reason=body.reason, actor_id=actor.user_id)
        db.add(new)
        db.flush()
        new_tender_id = None
        if previous_tender:
            old_invitations = list(db.scalars(select(V2Invitation).where(
                V2Invitation.tender_id == previous_tender.id)))
            previous_tender.status = "SUPERSEDED"
            for old_inv in old_invitations:
                old_inv.status = "SUPERSEDED"
                for request in db.scalars(select(V2SupplierRequest).where(
                    V2SupplierRequest.invitation_id == old_inv.id, V2SupplierRequest.status == "OPEN")):
                    request.status = "SUPERSEDED"
            cfg = config(db, project.id)
            issued = now()
            windows = new_tender_windows(cfg, issued)
            reissued = V2Tender(project_id=project.id, baseline_bom_id=new.id,
                version=previous_tender.version+1, deadline=issued+timedelta(days=cfg.tender_response_days),
                status="OPEN", data={**previous_tender.data, **windows,
                                     "reissued_from": previous_tender.id,
                                     "reason": body.reason}, actor_id=actor.user_id)
            db.add(reissued)
            db.flush()
            new_tender_id = reissued.id
            for old_inv in old_invitations:
                fresh = V2Invitation(project_id=project.id, tender_id=reissued.id,
                                     org_id=old_inv.org_id, status="PENDING")
                db.add(fresh)
                db.flush()
                emit(db, actor, project, "v2.tender.changed", {"invitation_id": fresh.id,
                    "tender_id": reissued.id}, recipient_ids(db, fresh.org_id),
                    f"/marketplace/invitations/{fresh.id}")
        return {"bom_id": new.id, "version": new.version, "bom": data,
                "reissued_tender_id": new_tender_id}
    return command(db, actor, project, "v2.bom.customer.edit", body.model_dump(mode="json"), key, body.expected_revision, handler)


def contractor_candidates(db, project, cfg, cat):
    candidates = []
    for cap in db.scalars(select(V2ContractorCapability).where(V2ContractorCapability.category_id == cat.id)):
        org = db.get(Organization, cap.org_id)
        profile = db.scalar(select(Profile).where(Profile.org_id == cap.org_id, Profile.kind == "contractor"))
        if not org or not profile:
            continue
        data = profile.data
        firm = db.scalar(select(func.coalesce(func.sum(Project.capacity_ac), 0)).where(
            Project.contractor_org_id == cap.org_id, Project.workflow_version == 2,
            Project.status.not_in(("COMPLETED", "CANCELLED")))) or ZERO
        legacy = db.scalar(select(func.coalesce(func.sum(Project.capacity_ac), 0)).where(
            Project.contractor_org_id == cap.org_id, Project.workflow_version == 1,
            Project.status.not_in(("COMPLETED", "CANCELLED")))) or ZERO
        candidates.append({
            "contractor_id": cap.external_contractor_id, "org_id": org.id,
            "company_name": org.name, "contact_name": data.get("contact_name"),
            "verification_status": profile.status.lower(), "active": True,
            "category_id": cat.external_id, "region": project.region,
            "serviceable": project.region in data.get("regions", []),
            "min_project_ac_mw": str(cap.min_project_ac_mw), "max_project_ac_mw": str(cap.max_project_ac_mw),
            "duration_factor": str(cap.duration_factor), "category_cost_index": str(cap.category_cost_index),
            "category_expertise_100": str(cap.category_expertise_100),
            "similar_project_count": cap.similar_project_count, "feedback_score_100": str(cap.feedback_score_100),
            "on_time_pct": str(cap.history_on_time_pct), "capacity_mw": data.get("capacity_mw"),
            "committed_mw": data.get("committed_mw"), "firm_reserved_mw": str(firm+legacy),
            "typical_min_days": cat.typical_min_days, "quality_score_100": data.get("quality_score_100"),
            "base_cost_index": data.get("base_cost_index"), "risk_score_1_to_5": data.get("risk_score_1_to_5"),
        })
    return candidates


def shortlist(db, project):
    cfg = config(db, project.id)
    cat = db.get(V2Category, cfg.category_id)
    cohort = contractor_candidates(db, project, cfg, cat)
    result = rank_contractors(cohort, {"ac_mw": project.capacity_ac, "target_duration_days": cfg.target_duration_days,
                                       "category_id": cat.external_id, "region": project.region}, cfg.weights)
    return result, cohort


@router.get("/projects/{project_id}/shortlist")
def get_shortlist(project_id: str, db=Depends(get_db), actor=Depends(current_actor)):
    project = v2_project_access(db, actor, project_id)
    buyer(actor, project)
    result, cohort = shortlist(db, project)
    cfg = config(db, project.id)
    by_id = {row["contractor_id"]: row for row in cohort}
    schedule_only = [by_id[row["external_id"]] for row in result["excluded"]
                     if row["reasons"] == ["Indicative schedule cannot meet the target"]]
    fastest = min((ceil(Decimal(row["duration_factor"]) * Decimal(row["typical_min_days"]))
                   for row in schedule_only), default=None)
    return {**result, "diagnostics": {"eligible_count": len(result["rankings"]),
            "excluded_count": len(result["excluded"]), "schedule_only_excluded": len(schedule_only),
            "target_duration_days": cfg.target_duration_days,
            "fastest_schedule_only_duration_days": fastest,
            "category_typical_min_days": db.get(V2Category, cfg.category_id).typical_min_days}}


@router.post("/projects/{project_id}/tender")
def create_tender(project_id: str, body: TenderCreate, key: str = Header(alias="Idempotency-Key"),
                  db=Depends(get_db), actor=Depends(current_actor)):
    project = v2_project_access(db, actor, project_id, write=True)
    buyer(actor, project)
    if len(body.org_ids) != len(set(body.org_ids)):
        fail(422, "Each contractor may be invited once")
    def handler():
        if project.status != "DRAFT" or latest_tender(db, project.id):
            fail(409, "A tender has already been issued")
        result, cohort = shortlist(db, project)
        eligible = {row["org_id"] for row in result["top_five"]}
        if not set(body.org_ids) <= eligible:
            fail(422, "Every invited contractor must be currently eligible")
        if len(body.org_ids) < min(5, len(result["rankings"])) and len(body.reason.strip()) < 5:
            fail(422, "Explain why fewer than the available top five are invited")
        base = latest_bom(db, project.id)
        cfg = config(db, project.id)
        run = DecisionRun(project_id=project.id, kind="V2_CONTRACTOR_SHORTLIST",
                          data={"inputs": cohort, "result": result, "baseline_bom_id": base.id},
                          input_hash=canonical_hash({"cohort": cohort, "weights": cfg.weights,
                                                     "baseline_bom_id": base.id}),
                          algorithm_version=ALGORITHM_VERSION, status="CALCULATED", actor_id=actor.user_id)
        db.add(run)
        db.flush()
        issued = now()
        deadline = issued + timedelta(days=cfg.tender_response_days)
        windows = new_tender_windows(cfg, issued)
        tender = V2Tender(project_id=project.id, baseline_bom_id=base.id, version=1, deadline=deadline,
                          status="OPEN", data={"shortlist_run_id": run.id, "reason": body.reason,
                                                "weights": cfg.weights, **windows}, actor_id=actor.user_id)
        db.add(tender)
        db.flush()
        invited = []
        for org_id in body.org_ids:
            row = V2Invitation(project_id=project.id, tender_id=tender.id, org_id=org_id, status="PENDING")
            db.add(row)
            db.flush()
            invited.append(row.id)
            emit(db, actor, project, "v2.tender.invited", {"invitation_id": row.id, "tender_id": tender.id},
                 recipient_ids(db, org_id), f"/marketplace/invitations/{row.id}")
        project.status = "TENDER_OPEN"
        return {"tender_id": tender.id, "invitation_ids": invited, "deadline": deadline,
                "supplier_deadline": windows["supplier_deadline"],
                "acceptance_deadline": windows["acceptance_deadline"]}
    return command(db, actor, project, "v2.tender.issue", body.model_dump(mode="json"), key, body.expected_revision, handler)


@router.get("/invitations")
def list_invitations(db=Depends(get_db), actor=Depends(current_actor)):
    require_role(actor, "contractor")
    rows = db.scalars(select(V2Invitation).where(V2Invitation.org_id == actor.org_id).order_by(V2Invitation.created_at.desc()))
    return [{**serialize(row), "project": project_card(db, db.get(Project, row.project_id)),
             **serialize(tender_windows(db.get(V2Tender, row.tender_id), config(db, row.project_id))),
             "tender_deadline": serialize(db.get(V2Tender, row.tender_id).deadline)} for row in rows]


@router.get("/invitations/{invitation_id}")
def get_invitation(invitation_id: str, db=Depends(get_db), actor=Depends(current_actor)):
    require_role(actor, "contractor")
    project, inv = invitation(db, actor, invitation_id)
    tender = db.get(V2Tender, inv.tender_id)
    proposal = latest_bom(db, project.id, inv.id)
    return {"invitation": serialize(inv), "project": project_card(db, project),
            "tender": serialize(tender), "baseline": serialize(db.get(V2Bom, tender.baseline_bom_id)),
            "deadlines": serialize(tender_windows(tender, config(db, project.id))),
            "proposal": serialize(proposal) if proposal else None,
            "bid": serialize(latest_bid(db, inv.id)) if latest_bid(db, inv.id) else None}


@router.post("/invitations/{invitation_id}/respond")
def respond_invitation(invitation_id: str, body: RespondInvitation, key: str = Header(alias="Idempotency-Key"),
                       db=Depends(get_db), actor=Depends(current_actor)):
    project, inv = invitation(db, actor, invitation_id)
    require_role(actor, "contractor")
    if body.decision not in {"PREPARE", "ACCEPT", "DECLINE"}:
        fail(422, "Choose prepare, accept or decline")
    def handler():
        tender = db.get(V2Tender, inv.tender_id)
        if tender.status != "OPEN" or tender.deadline <= now():
            fail(409, "Invitation is no longer open")
        windows = tender_windows(tender, config(db, project.id))
        if body.decision == "PREPARE" and (inv.status != "PENDING" or windows["supplier_deadline"] <= now()):
            fail(409, "Preliminary sourcing can no longer be started")
        if body.decision == "ACCEPT" and (inv.status != "SOURCING" or windows["acceptance_deadline"] <= now()):
            fail(409, "Formal acceptance is unavailable or its deadline has passed")
        if body.decision == "DECLINE" and inv.status not in {"PENDING", "SOURCING", "ACCEPTED"}:
            fail(409, "Invitation cannot be declined")
        if body.decision == "ACCEPT":
            proposal = latest_bom(db, project.id, inv.id)
            allocation = db.scalar(select(V2Allocation).where(V2Allocation.invitation_id == inv.id,
                V2Allocation.proposal_bom_id == proposal.id).order_by(V2Allocation.created_at.desc()).limit(1)) if proposal else None
            current, reason = current_allocation(db, project, inv, allocation) if proposal else (False, "Prepare a sourcing proposal first")
            if not current:
                fail(409, f"Cannot accept before every mandatory line has a current feasible allocation: {reason}")
            ranked, _ = shortlist(db, project)
            if inv.org_id not in {row["org_id"] for row in ranked["rankings"]}:
                fail(409, "Contractor capacity, region or schedule is no longer eligible")
        if body.decision == "DECLINE" and inv.status in {"SOURCING", "ACCEPTED"}:
            if latest_bid(db, inv.id):
                fail(409, "A submitted bid cannot be withdrawn as an invitation")
            for request in db.scalars(select(V2SupplierRequest).where(
                    V2SupplierRequest.invitation_id == inv.id, V2SupplierRequest.status == "OPEN")):
                request.status = "SUPERSEDED"
                emit(db, actor, project, "v2.tender.changed", {"request_id": request.id,
                    "status": "SUPERSEDED"}, recipient_ids(db, request.supplier_org_id),
                    f"/marketplace/requests/{request.id}")
        inv.status = {"PREPARE": "SOURCING", "ACCEPT": "ACCEPTED", "DECLINE": "DECLINED"}[body.decision]
        inv.reason = body.reason
        inv.revision += 1
        proposal_id = None
        if body.decision == "PREPARE":
            base = db.get(V2Bom, tender.baseline_bom_id)
            proposal = V2Bom(project_id=project.id, invitation_id=inv.id, source_bom_id=base.id,
                             owner_key=inv.id, scope="contractor", version=1, status="CURRENT",
                             data={**base.data, "deviations": []},
                             reason="Private preliminary sourcing proposal", actor_id=actor.user_id)
            db.add(proposal)
            db.flush()
            proposal_id = proposal.id
        emit(db, actor, project, "v2.tender.changed", {"invitation_id": inv.id, "status": inv.status},
             recipient_ids(db, project.owner_org_id), f"/marketplace/projects/{project.id}")
        return {"invitation_id": inv.id, "status": inv.status, "proposal_bom_id": proposal_id}
    return command(db, actor, project, "v2.invitation.respond", body.model_dump(mode="json"), key, body.expected_revision, handler)


@router.patch("/invitations/{invitation_id}/proposal")
def edit_proposal(invitation_id: str, body: BomEdit, key: str = Header(alias="Idempotency-Key"),
                  db=Depends(get_db), actor=Depends(current_actor)):
    project, inv = invitation(db, actor, invitation_id)
    require_role(actor, "contractor")
    def handler():
        tender = db.get(V2Tender, inv.tender_id)
        if inv.status not in {"SOURCING", "ACCEPTED", "BID_SUBMITTED"} or tender.deadline <= now() or tender.status != "OPEN":
            fail(409, "Proposal is no longer editable")
        old = latest_bom(db, project.id, inv.id)
        baseline = db.get(V2Bom, tender.baseline_bom_id)
        data = validate_lines(db, project, old.data, body, contractor=True, baseline=baseline.data)
        baseline_lines = {line["id"]: line for line in baseline.data["lines"]}
        minimum = {line_id: Decimal(line["quantity"]) for line_id, line in baseline_lines.items()}
        if any(Decimal(line["quantity"]) < minimum[line["id"]]
               for line in data["lines"] if line["id"] in minimum):
            fail(422, "A contractor proposal cannot reduce a mandatory customer BOM quantity")
        deviations = []
        for line in data["lines"]:
            base_line = baseline_lines.get(line["id"])
            if base_line is None:
                deviations.append({"line_id": line["id"], "change": "ADDED", "reason": body.reason})
                continue
            proposed_specification = line.get("proposed_specification")
            if proposed_specification:
                deviations.append({"line_id": line["id"], "change": "PROPOSED_SPECIFICATION",
                                   "reason": body.reason,
                                   "original_specification": base_line["specification"],
                                   "proposed_specification": proposed_specification,
                                   "status": "CUSTOMER_REVIEW_REQUIRED"})
            if any(line[field] != base_line[field]
                   for field in ("quantity", "unit", "specification", "required_by")):
                deviations.append({"line_id": line["id"], "change": "CHANGED", "reason": body.reason})
        data["deviations"] = deviations
        new = V2Bom(project_id=project.id, invitation_id=inv.id, source_bom_id=old.id,
                    owner_key=inv.id, scope="contractor", version=old.version+1,
                    status="CURRENT", data=data, reason=body.reason, actor_id=actor.user_id)
        db.add(new)
        db.flush()
        for request in db.scalars(select(V2SupplierRequest).where(
                V2SupplierRequest.invitation_id == inv.id, V2SupplierRequest.status == "OPEN")):
            request.status = "SUPERSEDED"
            emit(db, actor, project, "v2.tender.changed", {"request_id": request.id,
                "status": "SUPERSEDED"}, recipient_ids(db, request.supplier_org_id),
                f"/marketplace/requests/{request.id}")
        if inv.status == "BID_SUBMITTED":
            inv.status = "ACCEPTED"
        inv.revision += 1
        return {"proposal_bom_id": new.id, "version": new.version, "deviations": data.get("deviations", [])}
    return command(db, actor, project, "v2.proposal.edit", body.model_dump(mode="json"), key, body.expected_revision, handler)


def firm_reservation_totals(db, excluding_project=None):
    totals = {}
    awards = db.scalars(select(V2Award).where(V2Award.active.is_(True)))
    for award in awards:
        if award.project_id == excluding_project:
            continue
        for item in award.data.get("selected", []):
            offer_id = item["offer_id"]
            totals[offer_id] = totals.get(offer_id, ZERO) + Decimal(item["quantity"])
    return totals


def firm_reservations(db, offer_id, excluding_project=None):
    return firm_reservation_totals(db, excluding_project).get(offer_id, ZERO)


def matching_offers(db, project, line, reservations=None, verified_orgs=None):
    equipment = db.scalar(select(V2Equipment).where(V2Equipment.external_id == line["item_id"]))
    if not equipment or line["unit"] != equipment.unit or line["specification"] != equipment.specification:
        return [], []
    qty = Decimal(line["quantity"])
    until = date.fromisoformat(line["required_by"])
    constraints = line.get("contractor_constraints", {})
    viable, excluded = [], []
    if reservations is None:
        reservations = firm_reservation_totals(db, project.id)
    if verified_orgs is None:
        verified_orgs = set(db.scalars(select(Profile.org_id).where(
            Profile.kind == "supplier", Profile.status == "VERIFIED")))
    for offer in db.scalars(select(V2SupplierOffer).where(V2SupplierOffer.equipment_id == equipment.id)):
        reasons = []
        if not offer.active or not offer.technically_compliant or offer.org_id not in verified_orgs:
            reasons.append("Supplier or offer is not verified and active")
        if offer.unit != line["unit"] or offer.specification != line["specification"]:
            reasons.append("Technical specification or unit differs")
        if offer.coverage.get("kind") != "all_demo_regions" and project.region not in offer.coverage.get("regions", []):
            reasons.append("Region is not covered")
        available = offer.available_quantity - reservations.get(offer.id, ZERO)
        if available < qty:
            reasons.append("Firm unreserved availability is insufficient")
        if local_today() + timedelta(days=offer.lead_days) > until:
            reasons.append("Delivery window is too short")
        if constraints.get("acceptable_brand") and offer.brand.casefold() != constraints["acceptable_brand"].casefold():
            reasons.append("Contractor required brand differs")
        if (constraints.get("max_unit_price_inr") and
                offer.indicative_landed_unit_inr > Decimal(constraints["max_unit_price_inr"])):
            reasons.append("Indicative unit price exceeds contractor limit")
        if (constraints.get("min_quality_score_100") and
                offer.quality_score_100 < Decimal(constraints["min_quality_score_100"])):
            reasons.append("Offer quality is below contractor minimum")
        if reasons:
            excluded.append({"offer_id": offer.id, "reasons": reasons})
            continue
        viable.append({"supplier_id": offer.external_supplier_id, "org_id": offer.org_id,
                       "offer_id": offer.id, "brand": offer.brand, "model": offer.model,
                       "specification": offer.specification,
                       "available_quantity": str(available), "unit_price": str(offer.indicative_landed_unit_inr),
                       "quality": str(offer.quality_score_100), "lead_days": offer.lead_days,
                       "on_time_pct": str(offer.on_time_pct),
                       "risk": str(offer.risk_score_1_to_5)})
    return viable, excluded


def line_matches(db, project, proposal, weights):
    matches = []
    reservations = firm_reservation_totals(db, project.id)
    verified_orgs = set(db.scalars(select(Profile.org_id).where(
        Profile.kind == "supplier", Profile.status == "VERIFIED")))
    for line in proposal.data["lines"]:
        offers, excluded = matching_offers(db, project, line, reservations, verified_orgs)
        result = rank_suppliers(offers, line["quantity"], weights)
        by_offer = {row["offer_id"]: row for row in offers}
        for match in result["rankings"]:
            match["supplier_name"] = db.get(Organization, match["org_id"]).name
            match.update({key: by_offer[match["offer_id"]][key]
                          for key in ("brand", "unit_price", "lead_days", "available_quantity",
                                      "on_time_pct")})
        matches.append({"line_id": line["id"], "item_name": line["item_name"],
                        "quantity": line["quantity"], "unit": line["unit"],
                        "top_five": result["top_five"], "all_eligible": result["rankings"],
                        "eligible_count": len(result["rankings"]),
                        "excluded": excluded, "algorithm_version": ALGORITHM_VERSION})
    return matches


@router.get("/invitations/{invitation_id}/matches")
def get_matches(invitation_id: str, db=Depends(get_db), actor=Depends(current_actor)):
    project, inv = invitation(db, actor, invitation_id)
    require_role(actor, "contractor")
    if inv.status not in {"PENDING", "SOURCING", "ACCEPTED", "BID_SUBMITTED"}:
        fail(409, "Supplier matching is unavailable for this invitation")
    tender = db.get(V2Tender, inv.tender_id)
    proposal = latest_bom(db, project.id, inv.id) or db.get(V2Bom, tender.baseline_bom_id)
    requested_pairs = db.execute(select(V2SupplierRequestLine.bom_line_id, V2SupplierRequestLine.offer_id)
        .join(V2SupplierRequest, V2SupplierRequest.id == V2SupplierRequestLine.request_id)
        .where(V2SupplierRequest.invitation_id == inv.id,
               V2SupplierRequest.proposal_bom_id == proposal.id,
               V2SupplierRequest.status == "OPEN")).all()
    return {"proposal_bom_id": proposal.id,
            "matches": line_matches(db, project, proposal, config(db, project.id).weights),
            "requested_pairs": [{"line_id": line_id, "offer_id": offer_id}
                                for line_id, offer_id in requested_pairs]}


@router.post("/invitations/{invitation_id}/requests")
def create_requests(invitation_id: str, body: RequestCreate, key: str = Header(alias="Idempotency-Key"),
                    db=Depends(get_db), actor=Depends(current_actor)):
    project, inv = invitation(db, actor, invitation_id)
    require_role(actor, "contractor")
    def handler():
        tender = db.get(V2Tender, inv.tender_id)
        cfg = config(db, project.id)
        supplier_deadline = tender_windows(tender, cfg)["supplier_deadline"]
        if inv.status not in {"SOURCING", "ACCEPTED"} or tender.status != "OPEN" or supplier_deadline <= now():
            fail(409, "Supplier sourcing is closed")
        proposal = latest_bom(db, project.id, inv.id)
        ranked = line_matches(db, project, proposal, cfg.weights)
        if any(not row["top_five"] for row in ranked):
            fail(409, "At least one BOM line has no eligible supplier")
        selected = {(row["line_id"], pair["offer_id"]) for row in ranked for pair in row["all_eligible"]}
        if body.selected is not None:
            requested = {(row.get("line_id"), row.get("offer_id")) for row in body.selected}
            if len(requested) != len(body.selected) or not requested <= selected:
                fail(422, "Selected supplier pairs must be unique current eligible matches")
            selected = requested
        if not selected:
            fail(422, "Select at least one supplier match")
        existing = list(db.scalars(select(V2SupplierRequest).where(V2SupplierRequest.invitation_id == inv.id,
                                                                   V2SupplierRequest.proposal_bom_id == proposal.id,
                                                                   V2SupplierRequest.status == "OPEN")))
        for req in existing:
            if req.deadline <= now():
                req.status = "EXPIRED"
        active_pairs = {(line.bom_line_id, line.offer_id) for req in existing if req.status == "OPEN" for line in db.scalars(
            select(V2SupplierRequestLine).where(V2SupplierRequestLine.request_id == req.id))}
        if selected & active_pairs:
            fail(409, "A current request already covers one or more selected pairs")
        line_by_id = {line["id"]: line for line in proposal.data["lines"]}
        grouped = group_supplier_pairs([{"supplier_id": db.get(V2SupplierOffer, offer_id).org_id,
                                         "line_id": line_id, "offer_id": offer_id}
                                        for line_id, offer_id in selected])
        current_batch = db.scalar(select(func.coalesce(func.max(V2SupplierRequest.batch_version), 0)).where(
            V2SupplierRequest.invitation_id == inv.id)) or 0
        batch = current_batch + 1
        deadline = supplier_deadline
        if deadline <= now():
            fail(409, "There is no remaining supplier response window")
        request_ids = []
        for org_id, group in grouped.items():
            pairs = [(line_by_id[pair["line_id"]], db.get(V2SupplierOffer, pair["offer_id"]))
                     for pair in group]
            req = V2SupplierRequest(project_id=project.id, invitation_id=inv.id, proposal_bom_id=proposal.id,
                                    supplier_org_id=org_id, batch_version=batch, deadline=deadline,
                                    status="OPEN", actor_id=actor.user_id)
            db.add(req)
            db.flush()
            for line, offer in sorted(pairs, key=lambda pair: pair[0]["id"]):
                db.add(V2SupplierRequestLine(request_id=req.id, bom_line_id=line["id"],
                    equipment_id=offer.equipment_id, offer_id=offer.id, line_hash=one_line_hash(line),
                    data={"line": line, "indicative_offer": {"brand": offer.brand, "model": offer.model,
                         "unit_price_inr": str(offer.indicative_landed_unit_inr), "lead_days": offer.lead_days}}))
            request_ids.append(req.id)
            emit(db, actor, project, "v2.supplier.requested", {"request_id": req.id, "line_count": len(pairs)},
                 recipient_ids(db, org_id), f"/marketplace/requests/{req.id}")
        return {"batch_version": batch, "request_ids": request_ids, "group_count": len(request_ids),
                "line_supplier_pair_count": len(selected)}
    return command(db, actor, project, "v2.supplier.request.create", body.model_dump(mode="json"), key,
                   body.expected_revision, handler)


def latest_response(db, request_line_id):
    return db.scalar(select(V2SupplierResponse).where(V2SupplierResponse.request_line_id == request_line_id)
                     .order_by(V2SupplierResponse.version.desc()).limit(1))


def request_projection(db, request, with_lines=False):
    org = db.get(Organization, request.supplier_org_id)
    inv = db.get(V2Invitation, request.invitation_id)
    result = {**serialize(request), "supplier_name": org.name,
              "contractor_name": db.get(Organization, inv.org_id).name,
              "project_name": db.get(Project, request.project_id).name,
              "bid_deadline": serialize(db.get(V2Tender, inv.tender_id).deadline),
              "timezone": "Asia/Kolkata"}
    line_ids = list(db.scalars(select(V2SupplierRequestLine.id).where(V2SupplierRequestLine.request_id == request.id)))
    result["line_count"] = len(line_ids)
    result["responded_count"] = sum(1 for line_id in line_ids if latest_response(db, line_id))
    if with_lines:
        result["lines"] = []
        for line in db.scalars(select(V2SupplierRequestLine).where(V2SupplierRequestLine.request_id == request.id)
                               .order_by(V2SupplierRequestLine.bom_line_id)):
            response = latest_response(db, line.id)
            result["lines"].append({**serialize(line), "response": serialize(response) if response else None})
    return result


@router.get("/requests")
def list_requests(db=Depends(get_db), actor=Depends(current_actor)):
    require_role(actor, "supplier", "contractor")
    if actor.role == "supplier":
        query = select(V2SupplierRequest).where(V2SupplierRequest.supplier_org_id == actor.org_id)
    else:
        query = select(V2SupplierRequest).join(V2Invitation,
                  V2SupplierRequest.invitation_id == V2Invitation.id).where(V2Invitation.org_id == actor.org_id)
    return [request_projection(db, row) for row in db.scalars(query.order_by(V2SupplierRequest.created_at.desc()))]


@router.get("/requests/{request_id}")
def get_request(request_id: str, db=Depends(get_db), actor=Depends(current_actor)):
    _, request, _ = supplier_request(db, actor, request_id)
    return request_projection(db, request, with_lines=True)


def validate_confirmation(db, request, request_line, body):
    if body.status == "DECLINED":
        return {"remarks": body.remarks}
    if body.status not in {"CONFIRMED", "ALTERNATIVE"}:
        fail(422, "Choose confirmed, alternative or declined")
    fields = (body.quantity, body.unit_price_inr, body.brand, body.model, body.specification,
              body.unit, body.delivery_date, body.valid_until)
    if any(value is None for value in fields):
        fail(422, "A confirmation needs quantity, price, product, unit, delivery and validity")
    line = request_line.data["line"]
    offer = db.get(V2SupplierOffer, request_line.offer_id)
    if body.unit != line["unit"] or body.specification != line["specification"]:
        fail(422, "Product unit and mandatory specification must match the request")
    if body.status == "CONFIRMED" and (body.model != offer.model or body.brand != offer.brand):
        fail(422, "Confirmed product must match the verified catalog offer")
    if body.status == "CONFIRMED" and body.quantity < Decimal(line["quantity"]):
        fail(422, "A single-source confirmation must cover the full line quantity")
    exact_minor_units(body.unit_price_inr, "Landed unit price")
    exact_minor_units(body.included_charges_inr, "Included charges")
    if body.included_charges_inr > body.unit_price_inr:
        fail(422, "Included charges cannot exceed the landed unit price")
    exact_minor_units(body.unit_price_inr * Decimal(line["quantity"]), "Confirmed line total")
    if body.status == "CONFIRMED" and body.quantity > offer.available_quantity - firm_reservations(db, offer.id, request.project_id):
        fail(409, "Confirmed quantity exceeds unreserved supplier availability")
    if body.delivery_date < local_today() or (body.status == "CONFIRMED" and
            body.delivery_date > date.fromisoformat(line["required_by"])):
        fail(422, "Delivery date does not meet the required-by date")
    tender = db.get(V2Tender, db.get(V2Invitation, request.invitation_id).tender_id)
    if body.valid_until.tzinfo is None or (body.status == "CONFIRMED" and body.valid_until <= tender.deadline):
        fail(422, "Confirmation must remain valid through the contractor tender deadline")
    return {"quantity": str(body.quantity), "unit_price_inr": str(body.unit_price_inr),
            "line_total_inr": str(body.unit_price_inr * Decimal(line["quantity"])),
            "brand": body.brand, "model": body.model, "specification": body.specification,
            "unit": body.unit, "delivery_date": body.delivery_date.isoformat(),
            "valid_until": body.valid_until.isoformat(), "remarks": body.remarks,
            "included_charges_inr": str(body.included_charges_inr),
            "warranty_months": body.warranty_months,
            "commercial_conditions": body.commercial_conditions}


@router.post("/requests/{request_id}/responses")
def respond_request(request_id: str, body: SupplierRespond, key: str = Header(alias="Idempotency-Key"),
                    db=Depends(get_db), actor=Depends(current_actor)):
    project, request, inv = supplier_request(db, actor, request_id)
    require_role(actor, "supplier")
    def handler():
        if (request.status != "OPEN" or request.deadline <= now() or
                request.proposal_bom_id != latest_bom(db, project.id, inv.id).id):
            fail(409, "Supplier response window has closed")
        lines = {row.id: row for row in db.scalars(select(V2SupplierRequestLine).where(
            V2SupplierRequestLine.request_id == request.id))}
        if len({row.request_line_id for row in body.lines}) != len(body.lines) or not {row.request_line_id for row in body.lines} <= set(lines):
            fail(422, "Response lines must be unique and belong to this grouped request")
        submitted = []
        for item in body.lines:
            line = lines[item.request_line_id]
            if line.line_hash != one_line_hash(line.data["line"]):
                fail(409, "Request baseline changed")
            data = validate_confirmation(db, request, line, item)
            prior = latest_response(db, line.id)
            response = V2SupplierResponse(request_line_id=line.id, version=(prior.version+1 if prior else 1),
                                          status=item.status, data=data, actor_id=actor.user_id)
            db.add(response)
            db.flush()
            submitted.append({"request_line_id": line.id, "response_id": response.id,
                              "version": response.version, "status": response.status})
        emit(db, actor, project, "v2.supplier.responded", {"request_id": request.id,
             "responses": submitted}, recipient_ids(db, inv.org_id), f"/marketplace/requests/{request.id}")
        return {"request_id": request.id, "responses": submitted}
    return command(db, actor, project, "v2.supplier.respond", body.model_dump(mode="json"), key,
                   body.expected_revision, handler)


@router.post("/requests/{request_id}/messages")
def message_supplier(request_id: str, body: MessageCreate, key: str = Header(alias="Idempotency-Key"),
                     db=Depends(get_db), actor=Depends(current_actor)):
    project, request, inv = supplier_request(db, actor, request_id)
    def handler():
        if request.status != "OPEN":
            fail(409, "Negotiation is closed")
        recipient = inv.org_id if actor.role == "supplier" else request.supplier_org_id
        row = V2Message(project_id=project.id, invitation_id=inv.id, request_id=request.id,
                        kind="SUPPLIER", recipient_org_id=recipient,
                        data={"text": body.text, "sent_at": now().isoformat()}, actor_id=actor.user_id)
        db.add(row)
        db.flush()
        emit(db, actor, project, "v2.supplier.message", {"message_id": row.id, "request_id": request.id},
             recipient_ids(db, recipient), f"/marketplace/requests/{request.id}")
        return {"message_id": row.id}
    return command(db, actor, project, "v2.supplier.message", body.model_dump(mode="json"), key,
                   body.expected_revision, handler)


@router.get("/requests/{request_id}/messages")
def supplier_messages(request_id: str, db=Depends(get_db), actor=Depends(current_actor)):
    _, request, _ = supplier_request(db, actor, request_id)
    return [serialize(row) for row in db.scalars(select(V2Message).where(V2Message.request_id == request.id)
            .order_by(V2Message.created_at))]


def valid_confirmations(db, project, inv, proposal):
    tender = db.get(V2Tender, inv.tender_id)
    by_line = {line["id"]: [] for line in proposal.data["lines"]}
    counts = {"pending": 0, "declined": 0, "alternative": 0, "expired": 0}
    reservations = firm_reservation_totals(db, project.id)
    verified_orgs = set(db.scalars(select(Profile.org_id).where(
        Profile.kind == "supplier", Profile.status == "VERIFIED")))
    for request in db.scalars(select(V2SupplierRequest).where(V2SupplierRequest.invitation_id == inv.id,
                                                                V2SupplierRequest.proposal_bom_id == proposal.id)):
        if request.status != "OPEN":
            continue
        for request_line in db.scalars(select(V2SupplierRequestLine).where(
                V2SupplierRequestLine.request_id == request.id)):
            if request_line.bom_line_id not in by_line:
                continue
            response = latest_response(db, request_line.id)
            if not response:
                counts["pending"] += 1
                continue
            if response.status != "CONFIRMED":
                counts["alternative" if response.status == "ALTERNATIVE" else "declined"] += 1
                continue
            line = next(row for row in proposal.data["lines"] if row["id"] == request_line.bom_line_id)
            offer = db.get(V2SupplierOffer, request_line.offer_id)
            data = response.data
            valid_until = datetime.fromisoformat(data["valid_until"])
            valid = (
                request_line.line_hash == one_line_hash(line) and offer.active and offer.technically_compliant
                and offer.specification == line["specification"] and offer.unit == line["unit"]
                and data["specification"] == line["specification"] and data["unit"] == line["unit"]
                and data["brand"] == offer.brand and data["model"] == offer.model
                and Decimal(data["quantity"]) >= Decimal(line["quantity"])
                and valid_until > max(now(), tender.deadline)
                and date.fromisoformat(data["delivery_date"]) <= date.fromisoformat(line["required_by"])
                and offer.available_quantity - reservations.get(offer.id, ZERO) >= Decimal(line["quantity"])
            )
            limits = line.get("contractor_constraints", {})
            if limits.get("acceptable_brand") and data["brand"].casefold() != limits["acceptable_brand"].casefold():
                valid = False
            if (limits.get("max_unit_price_inr") and
                    Decimal(data["unit_price_inr"]) > Decimal(limits["max_unit_price_inr"])):
                valid = False
            if (limits.get("min_quality_score_100") and
                    offer.quality_score_100 < Decimal(limits["min_quality_score_100"])):
                valid = False
            if offer.org_id not in verified_orgs:
                valid = False
            if not valid:
                counts["expired"] += 1
                continue
            by_line[line["id"]].append({"response": response, "offer": offer, "line": line,
                                         "request_line": request_line})
    return by_line, counts


@router.get("/invitations/{invitation_id}/readiness")
def readiness(invitation_id: str, db=Depends(get_db), actor=Depends(current_actor)):
    project, inv = invitation(db, actor, invitation_id)
    require_role(actor, "contractor")
    proposal = latest_bom(db, project.id, inv.id)
    if not proposal:
        fail(409, "Prepare a private sourcing proposal first")
    by_line, counts = valid_confirmations(db, project, inv, proposal)
    missing = [line["id"] for line in proposal.data["lines"] if not by_line[line["id"]]]
    allocation = db.scalar(select(V2Allocation).where(V2Allocation.invitation_id == inv.id,
        V2Allocation.proposal_bom_id == proposal.id).order_by(V2Allocation.created_at.desc()).limit(1))
    current, reason = current_allocation(db, project, inv, allocation) if allocation else (False, "Build a feasible allocation")
    tender = db.get(V2Tender, inv.tender_id)
    windows = tender_windows(tender, config(db, project.id))
    return {"total_lines": len(by_line), "covered_lines": len(by_line)-len(missing),
            "missing_line_ids": missing, "counts": counts,
            "allocation_id": allocation.id if allocation else None,
            "allocation_current": current, "allocation_reason": reason or None,
            "ready_to_accept": inv.status == "SOURCING" and not missing and current and
                               windows["acceptance_deadline"] > now(),
            "ready_to_bid": inv.status in {"ACCEPTED", "BID_SUBMITTED"} and not missing and current and
                            tender.deadline > now()}


def allocation_candidates(db, project, inv, proposal):
    by_line, counts = valid_confirmations(db, project, inv, proposal)
    missing = [line for line, entries in by_line.items() if not entries]
    if missing:
        fail(409, {"message": "Confirmed full-quantity supplier quotes are missing", "line_ids": missing})
    cfg = config(db, project.id)
    candidates = []
    capacities = {}
    reservations = firm_reservation_totals(db, project.id)
    for line_id, entries in by_line.items():
        offers = [{"supplier_id": entry["offer"].external_supplier_id, "org_id": entry["offer"].org_id,
                   "offer_id": entry["offer"].id, "unit_price": entry["response"].data["unit_price_inr"],
                   "quality": str(entry["offer"].quality_score_100), "lead_days": entry["offer"].lead_days,
                   "risk": str(entry["offer"].risk_score_1_to_5)} for entry in entries]
        scores = {row["offer_id"]: row["score"] for row in rank_suppliers(
            offers, entries[0]["line"]["quantity"], cfg.weights)["rankings"]}
        for entry in entries:
            offer, response, line = entry["offer"], entry["response"], entry["line"]
            qty = Decimal(line["quantity"])
            key = f"{offer.id}|{line['unit']}"
            capacities[key] = str(offer.available_quantity - reservations.get(offer.id, ZERO))
            candidates.append({"id": response.id, "package_id": line_id, "supplier_id": offer.org_id,
                               "offer_id": offer.id, "response_id": response.id, "score": scores[offer.id],
                               "cost": str(Decimal(response.data["unit_price_inr"])*qty),
                               "quantity": str(qty), "capacity_key": key,
                               "category": line["item_id"], "unit": line["unit"], "window": line["required_by"]})
    candidates.sort(key=lambda row: (row["package_id"], row["supplier_id"], row["id"]))
    return candidates, capacities


def selected_details(db, selection, candidates):
    by_id = {row["id"]: row for row in candidates}
    selected = []
    for line_id, response_id in sorted(selection.items()):
        row = by_id[response_id]
        offer = db.get(V2SupplierOffer, row["offer_id"])
        response = db.get(V2SupplierResponse, response_id)
        selected.append({"line_id": line_id, "offer_id": offer.id, "response_id": response.id,
                         "supplier_org_id": offer.org_id, "supplier_name": db.get(Organization, offer.org_id).name,
                         "item_id": db.get(V2Equipment, offer.equipment_id).external_id,
                         "brand": response.data["brand"], "model": response.data["model"],
                         "specification": response.data["specification"], "unit": response.data["unit"],
                         "quantity": row["quantity"], "unit_price_inr": response.data["unit_price_inr"],
                         "line_total_inr": row["cost"], "delivery_date": response.data["delivery_date"],
                         "valid_until": response.data["valid_until"],
                         "warranty_months": response.data.get("warranty_months"),
                         "quality_score_100": str(offer.quality_score_100),
                         "risk_score_1_to_5": str(offer.risk_score_1_to_5)})
    return selected


@router.post("/invitations/{invitation_id}/allocation")
def create_allocation(invitation_id: str, body: AllocationCreate, key: str = Header(alias="Idempotency-Key"),
                      db=Depends(get_db), actor=Depends(current_actor)):
    project, inv = invitation(db, actor, invitation_id)
    require_role(actor, "contractor")
    def handler():
        tender = db.get(V2Tender, inv.tender_id)
        if inv.status not in {"SOURCING", "ACCEPTED"} or tender.status != "OPEN" or tender.deadline <= now():
            fail(409, "Tender is closed")
        proposal = latest_bom(db, project.id, inv.id)
        candidates, capacities = allocation_candidates(db, project, inv, proposal)
        cfg = config(db, project.id)
        budget = cfg.budget_max_inr - project.works - project.fee - project.contingency
        supplier_limit = cfg.options.get("max_suppliers") or len(proposal.data["lines"])
        if budget <= ZERO:
            fail(409, "No material budget remains after works, fee and contingency")
        try:
            if body.selection:
                if len(body.reason.strip()) < 5:
                    fail(422, "Explain a manual supplier allocation")
                outcome = check_portfolio(body.selection, candidates, str(budget), supplier_limit,
                                          capacities=capacities)
                if not outcome["feasible"]:
                    fail(409, {"message": "Manual allocation is infeasible", "violations": outcome["violations"]})
                outcome["status"] = "FEASIBLE_MANUAL"
            else:
                outcome = optimize_portfolio(candidates, str(budget), supplier_limit,
                                             capacities=capacities, time_limit_seconds=20)
                if outcome["status"] != "OPTIMAL":
                    fail(409, "Allocation optimality could not be proven; review and retry")
        except DecisionError as exc:
            fail(409, f"Supplier allocation is infeasible: {exc}")
        selected = selected_details(db, outcome["selection"], candidates)
        total = sum((Decimal(item["line_total_inr"]) for item in selected), ZERO)
        run = DecisionRun(project_id=project.id, kind="V2_SUPPLIER_ALLOCATION",
            data={"inputs": candidates, "result": outcome, "proposal_bom_id": proposal.id},
            input_hash=canonical_hash({"candidates": candidates, "budget": budget, "capacities": capacities}),
            algorithm_version=ALGORITHM_VERSION, status="CALCULATED", actor_id=actor.user_id)
        db.add(run)
        db.flush()
        allocation = V2Allocation(project_id=project.id, invitation_id=inv.id, proposal_bom_id=proposal.id,
            total=total, status=outcome["status"], data={"run_id": run.id, "selected": selected,
            "selection": outcome["selection"], "candidate_hash": canonical_hash(candidates),
            "budget_inr": str(budget), "reason": body.reason}, actor_id=actor.user_id)
        db.add(allocation)
        db.flush()
        return {"allocation_id": allocation.id, "status": allocation.status,
                "material_total_inr": str(total), "selected": selected}
    return command(db, actor, project, "v2.allocation.create", body.model_dump(mode="json"), key,
                   body.expected_revision, handler)


def current_allocation(db, project, inv, allocation):
    proposal = latest_bom(db, project.id, inv.id)
    if not allocation or allocation.proposal_bom_id != proposal.id:
        return False, "Proposal changed after allocation"
    try:
        candidates, capacities = allocation_candidates(db, project, inv, proposal)
    except HTTPException:
        return False, "A selected supplier confirmation is missing or expired"
    if allocation.data.get("candidate_hash") != canonical_hash(candidates):
        return False, "Supplier quotes or availability changed after allocation"
    selected = allocation.data.get("selected", [])
    if len(selected) != len(proposal.data["lines"]):
        return False, "Supplier allocation does not cover every line"
    fresh = {row["response_id"]: row for row in candidates}
    for item in selected:
        response = db.get(V2SupplierResponse, item["response_id"])
        if not response or item["response_id"] not in fresh:
            return False, "A selected supplier quote is no longer current"
        line = db.get(V2SupplierRequestLine, response.request_line_id)
        if latest_response(db, line.id).id != response.id:
            return False, "A supplier revised a selected quote"
    cfg = config(db, project.id)
    budget = cfg.budget_max_inr - project.works - project.fee - project.contingency
    supplier_limit = cfg.options.get("max_suppliers") or len(proposal.data["lines"])
    try:
        check = check_portfolio(allocation.data["selection"], candidates, str(budget),
                                supplier_limit, capacities=capacities)
    except DecisionError:
        return False, "Supplier allocation constraints changed"
    if not check["feasible"]:
        return False, "Supplier allocation is no longer feasible"
    return True, ""


def bid_projection(db, bid):
    inv = db.get(V2Invitation, bid.invitation_id)
    org = db.get(Organization, inv.org_id)
    data = bid.data
    return {"id": bid.id, "invitation_id": inv.id, "contractor_org_id": org.id,
            "contractor_name": org.name, "version": bid.version, "status": bid.status,
            "total_inr": str(bid.total), "material_total_inr": data["material_total_inr"],
            "works_inr": data["works_inr"], "fee_inr": data["fee_inr"],
            "transportation_inr": data.get("transportation_inr", "0"),
            "additional_charges_inr": data.get("additional_charges_inr", "0"),
            "contingency_inr": data["contingency_inr"], "duration_days": data["duration_days"],
            "terms": data["terms"], "scope_notes": data["scope_notes"],
            "deviations": data.get("deviations", []), "items": data["items"],
            "submitted_at": data["submitted_at"], "simulated": True}


@router.post("/invitations/{invitation_id}/bid")
def submit_bid(invitation_id: str, body: BidCreate, key: str = Header(alias="Idempotency-Key"),
               db=Depends(get_db), actor=Depends(current_actor)):
    project, inv = invitation(db, actor, invitation_id)
    require_role(actor, "contractor")
    def handler():
        tender = db.get(V2Tender, inv.tender_id)
        cfg = config(db, project.id)
        if inv.status not in {"ACCEPTED", "BID_SUBMITTED"} or tender.status != "OPEN" or tender.deadline <= now():
            fail(409, "Contractor tender is closed")
        if body.duration_days > cfg.target_duration_days:
            fail(422, "Promised duration exceeds the customer target")
        proposal = latest_bom(db, project.id, inv.id)
        allocation = db.scalar(select(V2Allocation).where(V2Allocation.invitation_id == inv.id,
            V2Allocation.proposal_bom_id == proposal.id).order_by(V2Allocation.created_at.desc()).limit(1))
        current, reason = current_allocation(db, project, inv, allocation)
        if not current:
            fail(409, reason)
        works = body.works_inr if body.works_inr is not None else project.works
        transportation = body.transportation_inr
        additional_charges = body.additional_charges_inr
        fee = body.contractor_fee_inr if body.contractor_fee_inr is not None else project.fee
        contingency = body.contingency_inr if body.contingency_inr is not None else project.contingency
        for label, value in (("Actual works", works), ("Transportation", transportation),
                             ("Additional charges", additional_charges), ("Actual fee", fee),
                             ("Actual contingency", contingency)):
            exact_minor_units(value, label)
        total = allocation.total + works + transportation + additional_charges + fee + contingency
        if total > cfg.budget_max_inr or total < cfg.budget_min_inr:
            fail(409, "Bid total is outside the customer budget range")
        previous = latest_bid(db, inv.id)
        data = {"allocation_id": allocation.id, "material_total_inr": str(allocation.total),
                "works_inr": str(works), "fee_inr": str(fee),
                "transportation_inr": str(transportation),
                "additional_charges_inr": str(additional_charges),
                "contingency_inr": str(contingency), "duration_days": body.duration_days,
                "planning_provisions_inr": {"works": str(project.works), "fee": str(project.fee),
                                            "contingency": str(project.contingency)},
                "terms": body.terms, "scope_notes": body.scope_notes,
                "deviations": proposal.data.get("deviations", []),
                "items": allocation.data["selected"], "submitted_at": now().isoformat(),
                "tender_id": tender.id, "baseline_bom_id": tender.baseline_bom_id}
        bid = V2Bid(project_id=project.id, invitation_id=inv.id, proposal_bom_id=proposal.id,
                    allocation_id=allocation.id, version=previous.version+1 if previous else 1,
                    total=total, status="SUBMITTED", data=data, actor_id=actor.user_id)
        db.add(bid)
        inv.status = "BID_SUBMITTED"
        inv.revision += 1
        db.flush()
        emit(db, actor, project, "v2.bid.submitted", {"bid_id": bid.id, "invitation_id": inv.id},
             recipient_ids(db, project.owner_org_id), f"/marketplace/projects/{project.id}")
        return {"bid": bid_projection(db, bid)}
    return command(db, actor, project, "v2.bid.submit", body.model_dump(mode="json"), key,
                   body.expected_revision, handler)


def live_bid(db, project, inv, bid):
    tender = db.get(V2Tender, inv.tender_id)
    if not bid or bid.status != "SUBMITTED" or tender.status != "OPEN":
        return False, "No current submitted bid"
    if bid.proposal_bom_id != latest_bom(db, project.id, inv.id).id:
        return False, "Contractor proposal changed"
    allocation = db.get(V2Allocation, bid.allocation_id)
    current, reason = current_allocation(db, project, inv, allocation)
    if not current:
        return False, reason
    cfg = config(db, project.id)
    if bid.total > cfg.budget_max_inr or bid.total < cfg.budget_min_inr:
        return False, "Bid no longer fits customer budget"
    if bid.data["duration_days"] > cfg.target_duration_days:
        return False, "Bid no longer meets target duration"
    return True, ""


def comparison(db, project):
    cfg = config(db, project.id)
    tender = latest_tender(db, project.id)
    if not tender:
        fail(409, "No contractor tender has been issued")
    candidates, excluded = [], []
    visible = []
    for inv in db.scalars(select(V2Invitation).where(V2Invitation.tender_id == tender.id)):
        bid = latest_bid(db, inv.id)
        if not bid:
            continue
        projected = bid_projection(db, bid)
        valid, reason = live_bid(db, project, inv, bid)
        projected["eligible"] = valid
        projected["ineligible_reason"] = reason or None
        visible.append(projected)
        if not valid:
            excluded.append({"bid_id": bid.id, "reason": reason})
            continue
        profile = db.scalar(select(Profile).where(Profile.org_id == inv.org_id, Profile.kind == "contractor"))
        if not profile or profile.status != "VERIFIED":
            excluded.append({"bid_id": bid.id, "reason": "Contractor profile is no longer verified"})
            projected["eligible"] = False
            projected["ineligible_reason"] = "Contractor profile is no longer verified"
            continue
        selected = bid.data["items"]
        candidates.append({"contractor_id": profile.data["external_id"], "bid_id": bid.id,
            "total": str(bid.total), "duration_days": bid.data["duration_days"],
            "contractor_quality": profile.data["quality_score_100"],
            "contractor_risk": profile.data["risk_score_1_to_5"],
            "selected_quality": [item["quality_score_100"] for item in selected],
            "selected_risk": [item["risk_score_1_to_5"] for item in selected]})
    ranked = rank_bids(candidates, cfg.weights)
    return {"bids": visible, "ranking": ranked["rankings"],
            "excluded": excluded + ranked["excluded"], "weights": cfg.weights,
            "tender_deadline": serialize(tender.deadline), "tender_status": tender.status,
            "algorithm_version": ALGORITHM_VERSION}, candidates


@router.get("/projects/{project_id}/comparison")
def compare_bids(project_id: str, db=Depends(get_db), actor=Depends(current_actor)):
    project = v2_project_access(db, actor, project_id)
    buyer(actor, project)
    if project.status in {"CONTRACTOR_AWARDED", "IN_EXECUTION", "COMPLETED"}:
        award = db.scalar(select(V2Award).where(V2Award.project_id == project.id, V2Award.active.is_(True)))
        return {"award": serialize(award), "selected_bid": bid_projection(db, db.get(V2Bid, award.bid_id))}
    result, _ = comparison(db, project)
    return result


@router.post("/projects/{project_id}/award")
def select_contractor(project_id: str, body: AwardCreate, key: str = Header(alias="Idempotency-Key"),
                      db=Depends(get_db), actor=Depends(current_actor)):
    project = v2_project_access(db, actor, project_id)
    buyer(actor, project)
    def handler():
        if project.status != "TENDER_OPEN" or db.scalar(select(V2Award.id).where(
                V2Award.project_id == project.id, V2Award.active.is_(True))):
            fail(409, "A contractor has already been selected")
        tender = latest_tender(db, project.id)
        invites = list(db.scalars(select(V2Invitation).where(V2Invitation.tender_id == tender.id)))
        windows = tender_windows(tender, config(db, project.id))
        if windows["acceptance_deadline"] > now() and any(
            invited.status in {"PENDING", "SOURCING"} for invited in invites
        ):
            fail(409, "Wait for the contractor acceptance deadline or remaining decisions")
        if tender.deadline > now() and any(invited.status == "ACCEPTED" for invited in invites):
            fail(409, "Wait for accepted contractors to bid or for the bid deadline")
        result, candidates = comparison(db, project)
        ranking = result["ranking"]
        eligible_bid_ids = {row["bid_id"] for row in ranking}
        if body.bid_id not in eligible_bid_ids:
            fail(409, "Selected bid is stale or ineligible")
        if ranking[0]["bid_id"] != body.bid_id and len(body.reason.strip()) < 5:
            fail(422, "Explain selection of a bid below the top rank")
        bid = db.get(V2Bid, body.bid_id)
        inv = db.get(V2Invitation, bid.invitation_id)
        if bid.data.get("deviations") and not body.accept_variant:
            fail(422, "Acknowledge the disclosed proposal changes before selection; catalog specifications remain binding")
        # Lock every selected catalog resource, then re-evaluate against firm V2 awards.
        allocation = db.get(V2Allocation, bid.allocation_id)
        offer_ids = sorted({item["offer_id"] for item in allocation.data["selected"]})
        list(db.scalars(select(V2SupplierOffer).where(V2SupplierOffer.id.in_(offer_ids))
                        .order_by(V2SupplierOffer.id).with_for_update()
                        .execution_options(populate_existing=True)))
        db.scalar(select(Organization).where(Organization.id == inv.org_id).with_for_update())
        valid, reason = live_bid(db, project, inv, bid)
        if not valid:
            fail(409, reason)
        profile = db.scalar(select(Profile).where(Profile.org_id == inv.org_id, Profile.kind == "contractor"))
        remaining = Decimal(profile.data["capacity_mw"]) - Decimal(profile.data["committed_mw"])
        firm = db.scalar(select(func.coalesce(func.sum(Project.capacity_ac), 0)).where(
            Project.contractor_org_id == inv.org_id,
            Project.status.not_in(("COMPLETED", "CANCELLED")))) or ZERO
        if remaining - firm < project.capacity_ac:
            fail(409, "Contractor firm capacity changed after bid submission")
        run = DecisionRun(project_id=project.id, kind="V2_BID_COMPARISON",
            data={"inputs": candidates, "result": result, "selected_bid_id": bid.id},
            input_hash=canonical_hash({"candidates": candidates, "weights": config(db, project.id).weights}),
            algorithm_version=ALGORITHM_VERSION, status="CALCULATED", actor_id=actor.user_id)
        db.add(run)
        db.flush()
        award = V2Award(project_id=project.id, bid_id=bid.id, org_id=inv.org_id, run_id=run.id,
            active=True, data={"reason": body.reason, "accepted_variant": body.accept_variant,
                               "selected_at": now().isoformat(), "amount_inr": str(bid.total),
                               "selected": allocation.data["selected"], "simulated": True}, actor_id=actor.user_id)
        db.add(award)
        tender.status = "CLOSED"
        project.contractor_org_id = inv.org_id
        project.status = "CONTRACTOR_AWARDED"
        # Aggregate nonmaterial direct costs in the project ledger; the bid keeps each component itemized.
        project.works = (Decimal(bid.data["works_inr"])
                         + Decimal(bid.data.get("transportation_inr", "0"))
                         + Decimal(bid.data.get("additional_charges_inr", "0")))
        project.fee = Decimal(bid.data["fee_inr"])
        project.contingency = Decimal(bid.data["contingency_inr"])
        # Reserve selected material once; other costs are tracked in their own fields.
        project.reserved = allocation.total
        db.flush()
        from app.modules.execution_v2 import create_provisional_schedule
        provisional = create_provisional_schedule(db, project, award, actor)
        for other in invites:
            if other.id != inv.id:
                other.status = "NOT_SELECTED"
            emit(db, actor, project, "v2.contractor.selected",
                 {"invitation_id": other.id, "selected": other.id == inv.id,
                  "outcome": "SELECTED" if other.id == inv.id else "NOT_SELECTED",
                  "winning_bid_id": bid.id if other.id == inv.id else None},
                 recipient_ids(db, other.org_id), f"/marketplace/invitations/{other.id}")
        for request in db.scalars(select(V2SupplierRequest).where(V2SupplierRequest.project_id == project.id)):
            request.status = "CLOSED"
            if request.invitation_id != inv.id:
                emit(db, actor, project, "v2.supplier.request.closed",
                     {"request_id": request.id, "reason": "Another contractor was selected"},
                     recipient_ids(db, request.supplier_org_id), f"/marketplace/requests/{request.id}")
        return {"award_id": award.id, "selected_bid": bid_projection(db, bid),
                "provisional_schedule_id": provisional.id, "status": "CONTRACTOR_AWARDED"}
    return command(db, actor, project, "v2.contractor.award", body.model_dump(mode="json"), key,
                   body.expected_revision, handler)


@router.post("/invitations/{invitation_id}/messages")
def message_bid(invitation_id: str, body: MessageCreate, key: str = Header(alias="Idempotency-Key"),
                db=Depends(get_db), actor=Depends(current_actor)):
    project, inv = invitation(db, actor, invitation_id)
    def handler():
        if not latest_bid(db, inv.id) or project.status != "TENDER_OPEN":
            fail(409, "Bid clarification is available only after submission")
        recipient = project.owner_org_id if actor.role == "contractor" else inv.org_id
        row = V2Message(project_id=project.id, invitation_id=inv.id, kind="BID",
                        recipient_org_id=recipient, data={"text": body.text, "sent_at": now().isoformat()},
                        actor_id=actor.user_id)
        db.add(row)
        db.flush()
        emit(db, actor, project, "v2.bid.message", {"message_id": row.id, "invitation_id": inv.id},
             recipient_ids(db, recipient), f"/marketplace/invitations/{inv.id}")
        return {"message_id": row.id}
    return command(db, actor, project, "v2.bid.message", body.model_dump(mode="json"), key,
                   body.expected_revision, handler)


@router.get("/invitations/{invitation_id}/messages")
def bid_messages(invitation_id: str, db=Depends(get_db), actor=Depends(current_actor)):
    _, inv = invitation(db, actor, invitation_id)
    return [serialize(row) for row in db.scalars(select(V2Message).where(V2Message.invitation_id == inv.id,
            V2Message.kind == "BID").order_by(V2Message.created_at))]


FAQ = [
    {"title": "Are supplier confirmations purchase orders?", "answer": "No. They are simulated, nonbinding pre-award indications."},
    {"title": "Who chooses the contractor?", "answer": "The customer selects an eligible submitted bid."},
    {"title": "When is a bid ready?", "answer": "Every required line needs a current full-quantity supplier confirmation and feasible allocation."},
]


@router.get("/help")
def help_desk(q: str = "", db=Depends(get_db), actor=Depends(current_actor)):
    require_role(actor, "customer", "contractor", "supplier")
    return {"faq": [item for item in FAQ if q.casefold() in (item["title"]+item["answer"]).casefold()],
            "tickets": [serialize(row) for row in db.scalars(select(V2SupportTicket).where(
                V2SupportTicket.org_id == actor.org_id).order_by(V2SupportTicket.created_at.desc()))]}


@router.post("/help/tickets")
def create_ticket(body: TicketCreate, key: str = Header(alias="Idempotency-Key"),
                  db=Depends(get_db), actor=Depends(current_actor)):
    require_role(actor, "customer", "contractor", "supplier")
    def handler():
        ticket = V2SupportTicket(org_id=actor.org_id, user_id=actor.user_id, subject=body.subject,
                                 message=body.message, status="OPEN")
        db.add(ticket)
        db.flush()
        return {"ticket_id": ticket.id}
    return command(db, actor, None, "v2.help.ticket", body.model_dump(mode="json"), key, None, handler)
