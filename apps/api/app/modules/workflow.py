"""Authoritative procurement workflow, persisted snapshots and role projections.

Project locks serialize budget decisions; sorted profile locks serialize capacity
decisions across projects. Calculation functions receive frozen, explicit inputs.
"""

from __future__ import annotations

import csv
import io
from collections import defaultdict
from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Header, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.commands import command, emit, serialize
from app.core.db import get_db
from app.core.security import current_actor, require_role, project_access, awarded_contractor, reviewer, buyer
from app.models import (
    Project,
    Preference,
    Profile,
    Organization,
    Tender,
    Invitation,
    Bid,
    Boq,
    Rfq,
    Quote,
    DecisionRun,
    Portfolio,
    Award,
    PurchaseOrder,
    Schedule,
    Delivery,
    Receipt,
    Inspection,
    Note,
    Audit,
    Document,
    ConfigTemplate,
)
from app import decision
from app.modules import schemas as s

router = APIRouter(prefix="/api/v1", tags=["workflow"])
ALGORITHM = "procureplan-1"
TECHNICAL_WEIGHTS = {
    "boq_completeness": 0.2,
    "solution": 0.25,
    "schedule": 0.2,
    "quality": 0.15,
    "safety": 0.1,
    "support": 0.1,
}
SCOPE = [
    {"id": name, "description": title, "mandatory": True}
    for name, title in [
        ("modules", "PV modules"),
        ("inverters", "Inverters"),
        ("structures", "Mounting structures"),
        ("transformer", "Transformer"),
        ("cables", "DC/AC cables"),
        ("switchgear", "Switchgear and protection"),
        ("scada", "SCADA and monitoring"),
        ("civil", "Civil works and commissioning"),
    ]
]
CONFIDENTIAL_REPORTS = {"quotes", "ahp", "topsis", "portfolio", "study"}
REPORTS = {
    "brief",
    "shortlist",
    "scope",
    "contractor-ranking",
    "boq",
    "quotes",
    "ahp",
    "topsis",
    "portfolio",
    "awards",
    "purchase-orders",
    "schedule",
    "budget",
    "performance",
    "study",
    "operations",
}


def today() -> date:
    return datetime.now(ZoneInfo("Asia/Kolkata")).date()


def money(value: Any) -> Decimal:
    return Decimal(str(value)).quantize(Decimal(".01"), rounding=ROUND_HALF_UP)


def advance(project, stage):
    stages = [
        "DRAFT",
        "CONTRACTOR_PREQUALIFICATION",
        "CONTRACTOR_SHORTLISTED",
        "TENDER_OPEN",
        "BID_EVALUATION",
        "CONTRACTOR_RECOMMENDED",
        "CONTRACTOR_AWARDED",
        "DETAILED_BOQ_REVIEW",
        "BOQ_APPROVED",
        "SUPPLIER_SOURCING",
        "SUPPLIER_EVALUATION",
        "PROCUREMENT_APPROVAL",
        "PO_RELEASED",
        "IN_EXECUTION",
        "COMPLETED",
        "CANCELLED",
    ]
    if stages.index(stage) > stages.index(project.status):
        project.status = stage


def data(model: Any) -> dict:
    return model.model_dump(mode="json")


def fail(detail: str, status: int = 409):
    raise HTTPException(status, detail)


def load(db: Session, cls, resource_id: str):
    try:
        UUID(resource_id)
    except (ValueError, TypeError):
        fail("Resource not found", 404)
    obj = db.get(cls, resource_id)
    if obj is None:
        fail("Resource not found", 404)
    return obj


def rows(db: Session, cls, **filters):
    return list(db.scalars(select(cls).filter_by(**filters).order_by(cls.created_at, cls.id)))


def latest(db: Session, cls, **filters):
    return db.scalar(select(cls).filter_by(**filters).order_by(cls.version.desc()).limit(1))


def add(db: Session, cls, **values):
    obj = cls(**values)
    db.add(obj)
    db.flush()
    return obj


def named(db, obj):
    result = serialize(obj)
    org_id = getattr(obj, "org_id", None) or getattr(obj, "supplier_org_id", None)
    if org_id and (organization := db.get(Organization, org_id)):
        result["org_name"] = organization.name
        if hasattr(obj, "supplier_org_id"):
            result["supplier_org_name"] = organization.name
    return result


def mutate(db, actor, project, action, body, key, handler):
    def checked():
        try:
            return handler()
        except decision.DecisionError as exc:
            fail({"code": exc.code, "message": str(exc), "details": exc.details}, 422)

    return command(db, actor, project, action, data(body), key, body.expected_revision, checked)


def resource(db, actor, cls, resource_id, write=False):
    obj = load(db, cls, resource_id)
    return obj, project_access(db, actor, obj.project_id, write=write)


def verified(db, org_id, kind):
    profile = db.scalar(select(Profile).filter_by(org_id=org_id, kind=kind))
    if profile is None or profile.status != "VERIFIED":
        fail("A verified participation profile is required", 403)
    return profile


def staff(db, actor, project):
    if actor.role == "contractor":
        awarded_contractor(db, actor, project)
    elif actor.role == "admin":
        reviewer(db, actor, project)
    else:
        fail("Assigned contractor or technical reviewer required", 403)


def is_staff(db, actor, project):
    """Boolean form of staff() for read projections that add names only for staff viewers."""
    try:
        staff(db, actor, project)
    except HTTPException:
        return False
    return True


def view_quotes(db, actor, project):
    if actor.role == "supplier":
        return
    staff(db, actor, project)


def independent(actor, creator):
    if actor.user_id == creator:
        fail("A submission requires approval by a different person", 403)


def preference(db, project):
    pref = latest(db, Preference, project_id=project.id)
    if pref is None or not pref.approved:
        fail("Approved customer priorities are required")
    return pref


def source_snapshot(db, project, kind, rfq=None, tender=None):
    pref = preference(db, project)
    sources = {"preference_id": pref.id, "preference_version": pref.version}
    if tender is not None:
        sources.update(
            tender_id=tender.id,
            tender_version=tender.version,
            tender_revision=tender.revision,
            bids={bid.org_id: bid.id for bid in current_bids(db, tender)},
        )
        participants = {bid.org_id for bid in current_bids(db, tender)}
        sources["profiles"] = {
            p.org_id: {"revision": p.revision, "status": p.status}
            for p in rows(db, Profile, kind="contractor")
            if p.org_id in participants
        }
        sources["contractor_reservations"] = {
            p.id: {
                "org_id": p.contractor_org_id,
                "capacity_mw": str(p.capacity_dc),
                "start": p.start_date.isoformat(),
                "target": p.target_date.isoformat(),
            }
            for p in db.scalars(
                select(Project).where(
                    Project.contractor_org_id.in_(participants),
                    Project.id != project.id,
                    Project.status.notin_(["CANCELLED", "COMPLETED"]),
                    Project.start_date <= project.target_date,
                    Project.target_date >= project.start_date,
                )
            )
        }
    if rfq is not None:
        sources.update(rfq_id=rfq.id, rfq_version=rfq.version, rfq_revision=rfq.revision, boq_id=rfq.boq_id)
        current_boq = latest(db, Boq, project_id=project.id)
        sources["engineering_version"] = current_boq.version if current_boq else None
        if kind == "TOPSIS":
            sources["quotes"] = {q.org_id: q.id for q in current_quotes(db, rfq)}
            participants = {q.org_id for q in current_quotes(db, rfq)}
            sources["profiles"] = {
                p.org_id: {"revision": p.revision, "status": p.status}
                for p in rows(db, Profile, kind="supplier")
                if p.org_id in participants
            }
            sched = latest(db, Schedule, project_id=project.id)
            sources["schedule_id"] = sched.id if sched else None
            sources["performance_snapshots"] = {
                profile.org_id: (
                    history[-1].id
                    if (history := rows(db, Note, org_id=profile.org_id, kind="PERFORMANCE_SNAPSHOT"))
                    else None
                )
                for profile in rows(db, Profile, kind="supplier")
                if profile.org_id in participants
            }
    return sources


def invalidate(db, project, rfq_id=None, kinds=None):
    for run in rows(db, DecisionRun, project_id=project.id):
        if (
            run.status not in {"STALE", "REJECTED"}
            and (rfq_id is None or run.rfq_id == rfq_id)
            and (kinds is None or run.kind in kinds)
        ):
            run.status = "STALE"
    for portfolio in rows(db, Portfolio, project_id=project.id):
        if portfolio.status in {"PROPOSED", "REVIEWED"}:
            portfolio.status = "STALE"


def current_bids(db, tender):
    found = {}
    for bid in rows(db, Bid, tender_id=tender.id):
        if bid.status == "SUBMITTED" and (bid.org_id not in found or found[bid.org_id].version < bid.version):
            found[bid.org_id] = bid
    return sorted(found.values(), key=lambda item: item.id)


def current_quotes(db, rfq):
    found = {}
    for quote in rows(db, Quote, rfq_id=rfq.id):
        if quote.status == "SUBMITTED" and (quote.org_id not in found or found[quote.org_id].version < quote.version):
            found[quote.org_id] = quote
    return sorted(found.values(), key=lambda item: item.id)


def new_run(db, actor, project, kind, inputs, result, sources, rfq=None):
    snapshot = {"inputs": inputs, "result": result, "sources": sources, "as_of": today().isoformat()}
    snapshot = serialize(snapshot)
    return add(
        db,
        DecisionRun,
        project_id=project.id,
        rfq_id=rfq.id if rfq else None,
        kind=kind,
        data=snapshot,
        input_hash=decision.snapshot_hash({"algorithm": ALGORITHM, "inputs": inputs}, sources),
        algorithm_version=ALGORITHM,
        status="CALCULATED",
        actor_id=actor.user_id,
    )


def fresh_run(db, project, run, kind=None):
    if run.project_id != project.id or (kind and run.kind != kind):
        fail("Decision run belongs to a different resource", 422)
    if run.status in {"STALE", "REJECTED"}:
        fail("Decision inputs changed; calculate a new run")
    if run.algorithm_version != ALGORITHM:
        fail("Unsupported historical algorithm for a new commitment")
    sources = run.data["sources"]
    rfq = load(db, Rfq, run.rfq_id) if run.rfq_id else None
    tender = load(db, Tender, sources["tender_id"]) if "tender_id" in sources else None
    if rfq and rfq.status != "OPEN":
        fail("RFQ baseline is superseded or closed")
    if run.kind == "AHP":
        current = db.scalar(
            select(DecisionRun)
            .where(DecisionRun.rfq_id == run.rfq_id, DecisionRun.kind == "AHP")
            .order_by(DecisionRun.created_at.desc(), DecisionRun.id.desc())
            .limit(1)
        )
        if current and current.id != run.id:
            fail("A newer AHP judgment version exists; approve and use the current version")
    if source_snapshot(db, project, run.kind, rfq, tender) != sources:
        fail("Decision input versions are stale; recalculate")
    if run.kind == "TOPSIS":
        ahp = load(db, DecisionRun, run.data["inputs"]["ahp_run_id"])
        fresh_run(db, project, ahp, "AHP")
        if ahp.status != "APPROVED":
            fail("Customer-constrained AHP must be approved")
        cohort = quote_cohort(db, project, rfq)
        current_eligible = {item["id"] for item in cohort["eligible"]}
        frozen_eligible = set(run.data["result"].get("cohort", []))
        if current_eligible != frozen_eligible:
            fail("Quote validity or eligibility changed; rerank")
    return run


def profile_input(profile):
    raw = profile.data
    certificates = [
        {**c, "valid_until": c.get("valid_until", c.get("expires_at"))}
        for c in raw.get("certificates", [])
        if c.get("valid", True)
    ]
    return {
        "id": profile.org_id,
        "verified": profile.status == "VERIFIED",
        "regions": raw.get("regions", []),
        "capacities": raw.get("capacities", []),
        "certificates": certificates,
        "values": raw,
        "technical_compliant": True,
    }


def contractor_cohort(db, project):
    profiles = rows(db, Profile, kind="contractor")
    inputs = [profile_input(profile) for profile in profiles]
    requirements = {
        "region": project.region,
        "certificates": ["Simulated contractor compliance"] if project.simulated else [],
        "mandatory": [
            {
                "field": "values.capacity_mw",
                "op": "gte",
                "value": str(project.capacity_dc),
                "label": "Execution capacity (MW)",
            }
        ],
    }
    # Eligibility's field paths operate on the organization object; expose the
    # explicitly dimensioned contractor capacity as its own mandatory field.
    for item in inputs:
        item["name"] = db.get(Organization, item["id"]).name
        committed = list(
            db.scalars(
                select(Project).where(
                    Project.contractor_org_id == item["id"],
                    Project.id != project.id,
                    Project.status.notin_(["CANCELLED", "COMPLETED"]),
                    Project.start_date <= project.target_date,
                    Project.target_date >= project.start_date,
                )
            )
        )
        item["capacity_mw"] = str(
            max(
                Decimal(0),
                Decimal(str(item["values"].get("capacity_mw", 0)))
                - sum((p.capacity_dc for p in committed), Decimal(0)),
            )
        )
        item["capacity_reservations"] = [
            {
                "project_id": p.id,
                "capacity_mw": str(p.capacity_dc),
                "start_date": p.start_date.isoformat(),
                "target_date": p.target_date.isoformat(),
            }
            for p in committed
        ]
    requirements["mandatory"][0]["field"] = "capacity_mw"
    rules = preference(db, project).data.get("qualification_rules", {})
    requirements["certificates"] = rules.get("certificates", requirements["certificates"])
    requirements["mandatory"] += rules.get("mandatory", [])
    return inputs, requirements, decision.eligibility(inputs, requirements, today())


def shortlist_result(db, project):
    inputs, requirements, eligible = contractor_cohort(db, project)
    weights = preference(db, project).data["mapping"]["customer_weights"]
    criteria = [
        {"id": criterion, "weight": weights[group], "direction": direction, "rubric": rubric}
        for criterion, group, direction, rubric in [
            ("experience_mw", "experience", "benefit", False),
            ("on_time", "schedule", "benefit", True),
            ("quality", "quality", "benefit", True),
            ("safety", "risk", "benefit", True),
            ("resources", "cost", "benefit", True),
        ]
    ]
    ranked = decision.factor_rating(eligible["eligible"], criteria)
    excluded = [
        {
            **item,
            "reasons": [
                failure.get("message", failure.get("code", "Eligibility failure"))
                for failure in item.get("failures", [])
            ],
        }
        for item in ranked["excluded"] + eligible["excluded"]
    ]
    return {"organizations": inputs, "requirements": requirements, "criteria": criteria}, {
        **ranked,
        "excluded": excluded,
        "eligibility": eligible,
    }


def project_summary(db, actor, project):
    pref = latest(db, Preference, project_id=project.id)
    awards = [serialize(item) for item in rows(db, Award, project_id=project.id) if item.active]
    if actor.role == "contractor" and project.contractor_org_id != actor.org_id:
        # An invitation grants the common tender and the actor's own bid only.
        # It never grants post-award engineering or competing commercial data.
        awards = [a for a in awards if a["org_id"] == actor.org_id]
        pref = None
    # Customer/supplier projections expose accepted commitments, not offers.
    if actor.role == "supplier":
        awards = [a for a in awards if a["org_id"] == actor.org_id]
        for a in awards:
            a.pop("data", None)
        pref = None
    return {
        "project": project_projection(project, actor),
        "preferences": serialize(pref) if pref else None,
        "awards": awards,
        "next_action": {
            "DRAFT": "Submit project brief",
            "CONTRACTOR_PREQUALIFICATION": "Run contractor qualification",
            "CONTRACTOR_SHORTLISTED": "Invite shortlisted contractors",
            "TENDER_OPEN": "Submit bids before the deadline",
            "BID_EVALUATION": "Review technical compliance",
            "CONTRACTOR_RECOMMENDED": "Customer awards contractor",
            "CONTRACTOR_AWARDED": "Submit engineering BOQ",
            "DETAILED_BOQ_REVIEW": "Reviewer and customer approve BOQ",
            "BOQ_APPROVED": "Create supplier RFQs",
            "SUPPLIER_SOURCING": "Receive and evaluate quotations",
            "SUPPLIER_EVALUATION": "Calculate feasible supplier portfolio",
            "PROCUREMENT_APPROVAL": "Approve portfolio and prepare purchase orders",
            "PO_RELEASED": "Acknowledge and record delivery",
            "IN_EXECUTION": "Record receipts and inspections",
        }.get(project.status, "Review project records"),
    }


def project_projection(project, actor):
    result = serialize(project)
    if actor.role == "supplier" or (actor.role == "contractor" and project.contractor_org_id != actor.org_id):
        allowed = {
            "id",
            "created_at",
            "name",
            "status",
            "capacity_dc",
            "capacity_ac",
            "location",
            "region",
            "currency",
            "start_date",
            "target_date",
            "simulated",
            "revision",
        }
        result = {key: value for key, value in result.items() if key in allowed}
    return result


@router.get("/projects")
def projects(db: Session = Depends(get_db), actor=Depends(current_actor)):
    allowed = []
    for project in rows(db, Project):
        try:
            project_access(db, actor, project.id)
        except HTTPException:
            continue
        allowed.append(project_projection(project, actor))
    return allowed


@router.post("/projects", status_code=201)
def create_project(
    body: s.ProjectCreate,
    db: Session = Depends(get_db),
    actor=Depends(current_actor),
    key: str = Header(alias="Idempotency-Key"),
):
    require_role(actor, "customer")
    org = db.scalar(select(Organization).where(Organization.id == actor.org_id).with_for_update())
    if org is None:
        fail("Organization is unavailable", 403)

    def handler():
        try:
            mapping = decision.customer_mapping(data(body.priorities), approved=True, version=1)
        except decision.DecisionError as exc:
            fail({"code": exc.code, "message": str(exc)}, 422)
        project = add(
            db,
            Project,
            owner_org_id=actor.org_id,
            name=body.name,
            status="DRAFT",
            capacity_dc=body.capacity_dc,
            capacity_ac=body.capacity_ac,
            location=body.location,
            region=body.region,
            budget=body.budget,
            currency="INR",
            start_date=body.start_date,
            target_date=body.target_date,
            fee=0,
            works=0,
            contingency=body.guardrails.contingency,
            reserved=0,
            simulated=org.simulated,
            revision=1,
        )
        template = latest(db, ConfigTemplate, kind="project")
        add(
            db,
            Preference,
            project_id=project.id,
            version=1,
            approved=True,
            actor_id=actor.user_id,
            data={
                "mapping": mapping,
                "guardrails": data(body.guardrails),
                "reference_scope": body.reference_scope
                if body.project_type == "custom"
                else (template.data.get("scope", SCOPE) if template else SCOPE),
                "project_type": body.project_type,
                "qualification_rules": template.data.get("qualification_rules", {}) if template else {},
                "template_id": template.id if template else None,
                "template_version": template.version if template else None,
                "reference_disclaimer": "Preliminary non-binding scope; engineering validation required",
            },
        )
        result = {**serialize(project), "project_revision": project.revision}
        emit(
            db,
            actor,
            project,
            "project.created",
            {"project_id": project.id, "simulated": project.simulated},
            [actor.org_id],
        )
        return result

    return command(db, actor, None, "project.create", data(body), key, None, handler)


@router.get("/projects/{project_id}")
def get_project(project_id: str, db: Session = Depends(get_db), actor=Depends(current_actor)):
    project = project_access(db, actor, project_id)
    return project_summary(db, actor, project)


@router.patch("/projects/{project_id}")
def patch_project(
    project_id: str,
    body: s.ProjectPatch,
    db: Session = Depends(get_db),
    actor=Depends(current_actor),
    key: str = Header(alias="Idempotency-Key"),
):
    project = project_access(db, actor, project_id, write=True)
    buyer(actor, project)

    def handler():
        if project.status != "DRAFT":
            fail("Only a draft project brief can be edited")
        for field in body.model_fields_set - {"expected_revision"}:
            value = getattr(body, field)
            if value is None:
                fail("Project fields cannot be cleared", 422)
            setattr(project, field, value)
        if project.target_date <= project.start_date or project.capacity_ac > project.capacity_dc:
            fail("Invalid project capacities or date sequence", 422)
        return serialize(project)

    return mutate(db, actor, project, "project.edit", body, key, handler)


@router.post("/projects/{project_id}/submit")
def submit_project(
    project_id: str,
    body: s.Mutation,
    db: Session = Depends(get_db),
    actor=Depends(current_actor),
    key: str = Header(alias="Idempotency-Key"),
):
    project = project_access(db, actor, project_id, write=True)
    buyer(actor, project)

    def handler():
        if project.status != "DRAFT":
            fail("Project brief was already submitted")
        preference(db, project)
        project.status = "CONTRACTOR_PREQUALIFICATION"
        return serialize(project)

    return mutate(db, actor, project, "project.submit", body, key, handler)


@router.post("/projects/{project_id}/preferences")
def change_preferences(
    project_id: str,
    body: s.PreferenceCreate,
    db: Session = Depends(get_db),
    actor=Depends(current_actor),
    key: str = Header(alias="Idempotency-Key"),
):
    project = project_access(db, actor, project_id, write=True)
    buyer(actor, project)

    def handler():
        old = preference(db, project)
        if project.fee + project.works + project.reserved + body.guardrails.contingency > project.budget:
            fail("Guardrail amendment conflicts with reserved commitments")
        version = old.version + 1
        mapping = decision.customer_mapping(data(body.priorities), approved=True, version=version)
        pref = add(
            db,
            Preference,
            project_id=project.id,
            version=version,
            approved=True,
            actor_id=actor.user_id,
            data={
                "mapping": mapping,
                "guardrails": data(body.guardrails),
                "reason": body.reason,
                "reference_scope": old.data.get("reference_scope", SCOPE),
                "reference_disclaimer": old.data.get("reference_disclaimer", "Preliminary non-binding scope"),
            },
        )
        project.contingency = body.guardrails.contingency
        invalidate(db, project)
        return serialize(pref)

    return mutate(db, actor, project, "preference.approve", body, key, handler)


@router.get("/projects/{project_id}/shortlist")
def get_shortlist(project_id: str, db: Session = Depends(get_db), actor=Depends(current_actor)):
    project = project_access(db, actor, project_id)
    if actor.role == "customer":
        buyer(actor, project)
    else:
        reviewer(db, actor, project)
    runs = rows(db, DecisionRun, project_id=project.id, kind="SHORTLIST")
    return serialize(runs[-1]) if runs else None


@router.post("/projects/{project_id}/shortlist/run")
def run_shortlist(
    project_id: str,
    body: s.Mutation,
    db: Session = Depends(get_db),
    actor=Depends(current_actor),
    key: str = Header(alias="Idempotency-Key"),
):
    project = project_access(db, actor, project_id, write=True)
    if actor.role == "customer":
        buyer(actor, project)
    else:
        reviewer(db, actor, project)

    def handler():
        if project.status not in {"CONTRACTOR_PREQUALIFICATION", "CONTRACTOR_SHORTLISTED"}:
            fail("Project is not in contractor qualification")
        inputs, result = shortlist_result(db, project)
        run = new_run(db, actor, project, "SHORTLIST", inputs, result, source_snapshot(db, project, "SHORTLIST"))
        project.status = "CONTRACTOR_SHORTLISTED"
        return serialize(run)

    return mutate(db, actor, project, "shortlist.calculate", body, key, handler)


@router.post("/projects/{project_id}/tenders", status_code=201)
def create_tender(
    project_id: str,
    body: s.TenderCreate,
    db: Session = Depends(get_db),
    actor=Depends(current_actor),
    key: str = Header(alias="Idempotency-Key"),
):
    project = project_access(db, actor, project_id, write=True)
    buyer(actor, project)

    def handler():
        if project.status != "CONTRACTOR_SHORTLISTED":
            fail("Create a current contractor shortlist first")
        if body.deadline <= datetime.now(timezone.utc):
            fail("Deadline must be in the future", 422)
        if len(set(body.org_ids)) != len(body.org_ids):
            fail("Duplicate invitation", 422)
        inputs, result = shortlist_result(db, project)
        eligible = {item["id"] for item in result["rankings"]}
        if not set(body.org_ids) <= eligible:
            fail("Only currently eligible contractors can be invited", 422)
        old = latest(db, Tender, project_id=project.id)
        pref = preference(db, project)
        template = latest(db, ConfigTemplate, kind="tender")
        config = template.data if template else {}
        tender = add(
            db,
            Tender,
            project_id=project.id,
            version=old.version + 1 if old else 1,
            deadline=body.deadline,
            status="OPEN",
            revision=1,
            data={
                "scope": config.get("scope", pref.data.get("reference_scope", SCOPE)),
                "technical_weights": config.get("technical_weights", TECHNICAL_WEIGHTS),
                "technical_threshold": config.get("technical_threshold", 70),
                "technical_ratio": config.get("technical_ratio", 0.7),
                "commercial_ratio": config.get("commercial_ratio", 0.3),
                "template_id": template.id if template else None,
                "template_version": template.version if template else None,
                "brief": serialize(project),
                "preference_version": pref.version,
                "invitation_reason": body.reason,
                "reference_disclaimer": "Preliminary non-binding comparison scope",
            },
        )
        for org_id in body.org_ids:
            add(
                db,
                Invitation,
                project_id=project.id,
                tender_id=tender.id,
                rfq_id=None,
                org_id=org_id,
                kind="contractor",
                baseline_version=tender.version,
            )
        project.status = "TENDER_OPEN"
        emit(
            db,
            actor,
            project,
            "tender.invitation",
            {"tender_id": tender.id, "deadline": body.deadline.isoformat()},
            body.org_ids,
        )
        return serialize(tender)

    return mutate(db, actor, project, "tender.create", body, key, handler)


@router.get("/projects/{project_id}/tenders")
def project_tenders(project_id: str, db: Session = Depends(get_db), actor=Depends(current_actor)):
    project = project_access(db, actor, project_id)
    if actor.role == "supplier":
        fail("Tender access denied", 403)
    result = rows(db, Tender, project_id=project.id)
    if actor.role == "contractor":
        invited = {
            i.tender_id for i in rows(db, Invitation, project_id=project.id, org_id=actor.org_id, kind="contractor")
        }
        result = [t for t in result if t.id in invited]
    return [serialize(t) for t in result]


def tender_access(db, actor, tender):
    project = project_access(db, actor, tender.project_id)
    if actor.role == "contractor":
        if not db.scalar(select(Invitation).filter_by(tender_id=tender.id, org_id=actor.org_id)):
            fail("Tender invitation required", 403)
    elif actor.role == "customer":
        buyer(actor, project)
    elif actor.role == "admin":
        reviewer(db, actor, project)
    else:
        fail("Tender access denied", 403)
    return project


@router.get("/tenders/{tender_id}")
def get_tender(tender_id: str, db: Session = Depends(get_db), actor=Depends(current_actor)):
    tender = load(db, Tender, tender_id)
    tender_access(db, actor, tender)
    return {
        **serialize(tender),
        "clarifications": [serialize(n) for n in rows(db, Note, resource_id=tender.id, kind="TENDER_CLARIFICATION")],
    }


@router.get("/tenders/{tender_id}/bids")
def tender_bids(tender_id: str, db: Session = Depends(get_db), actor=Depends(current_actor)):
    tender = load(db, Tender, tender_id)
    tender_access(db, actor, tender)
    result = rows(db, Bid, tender_id=tender.id)
    if actor.role == "contractor":
        result = [b for b in result if b.org_id == actor.org_id]
    return [named(db, b) for b in result]


@router.post("/tenders/{tender_id}/bids", status_code=201)
def submit_bid(
    tender_id: str,
    body: s.BidCreate,
    db: Session = Depends(get_db),
    actor=Depends(current_actor),
    key: str = Header(alias="Idempotency-Key"),
):
    tender = load(db, Tender, tender_id)
    project = tender_access(db, actor, tender)
    require_role(actor, "contractor")

    def handler():
        verified(db, actor.org_id, "contractor")
        _, _, cohort = contractor_cohort(db, project)
        if actor.org_id not in {o["id"] for o in cohort["eligible"]}:
            fail("Contractor is no longer eligible", 422)
        if tender.status != "OPEN" or datetime.now(timezone.utc) > tender.deadline:
            fail("Tender deadline has passed; the buyer must reopen it")
        scope = body.data.get("scope")
        if not isinstance(scope, list) or not scope:
            fail("Bid must explicitly classify every reference-scope line", 422)
        classifications = {"included", "excluded", "alternative", "lower-spec"}
        line_ids = [line.get("line_id", line.get("id")) for line in scope]
        if len(line_ids) != len(set(line_ids)) or set(line_ids) != {line["id"] for line in tender.data["scope"]}:
            fail("Bid scope must match the common tender baseline exactly", 422)
        if any(line.get("status", line.get("classification")) not in classifications for line in scope):
            fail("Scope classification must be included, excluded, alternative or lower-spec", 422)
        old = latest(db, Bid, tender_id=tender.id, org_id=actor.org_id)
        bid = add(
            db,
            Bid,
            project_id=project.id,
            tender_id=tender.id,
            org_id=actor.org_id,
            version=old.version + 1 if old else 1,
            data=body.data,
            total=body.total,
            materials=body.materials,
            fee=body.fee,
            works=body.works,
            status="SUBMITTED",
            actor_id=actor.user_id,
        )
        invalidate(db, project)
        return serialize(bid)

    return mutate(db, actor, project, "bid.submit", body, key, handler)


@router.post("/tenders/{tender_id}/clarifications")
def tender_clarification(
    tender_id: str,
    body: s.Clarification,
    db: Session = Depends(get_db),
    actor=Depends(current_actor),
    key: str = Header(alias="Idempotency-Key"),
):
    tender = load(db, Tender, tender_id)
    project = tender_access(db, actor, tender)

    def handler():
        if tender.status != "OPEN":
            fail("Tender is closed")
        # Every clarification is published to the same cohort; submitted offers
        # are never copied into the common clarification thread.
        if actor.role == "contractor" and body.org_id not in {None, actor.org_id}:
            fail("Invalid clarification author", 403)
        note = add(
            db,
            Note,
            project_id=project.id,
            resource_id=tender.id,
            kind="TENDER_CLARIFICATION",
            org_id=None,
            data={"message": body.message},
            actor_id=actor.user_id,
        )
        emit(
            db,
            actor,
            project,
            "tender.clarification",
            {"tender_id": tender.id},
            [i.org_id for i in rows(db, Invitation, tender_id=tender.id)],
        )
        return serialize(note)

    return mutate(db, actor, project, "tender.clarify", body, key, handler)


@router.post("/tenders/{tender_id}/reopen")
def reopen_tender(
    tender_id: str,
    body: s.Deadline,
    db: Session = Depends(get_db),
    actor=Depends(current_actor),
    key: str = Header(alias="Idempotency-Key"),
):
    tender, project = resource(db, actor, Tender, tender_id, True)
    buyer(actor, project)

    def handler():
        if project.contractor_org_id:
            fail("An awarded tender cannot be reopened")
        if body.deadline <= datetime.now(timezone.utc):
            fail("Deadline must be in the future", 422)
        tender.deadline = body.deadline
        tender.status = "OPEN"
        tender.revision += 1
        invalidate(db, project)
        project.status = "TENDER_OPEN"
        emit(
            db,
            actor,
            project,
            "tender.reopened",
            {"tender_id": tender.id},
            [i.org_id for i in rows(db, Invitation, tender_id=tender.id)],
        )
        return serialize(tender)

    return mutate(db, actor, project, "tender.reopen", body, key, handler)


@router.post("/tenders/{tender_id}/evaluate")
def evaluate_tender(
    tender_id: str,
    body: s.TenderEvaluation,
    db: Session = Depends(get_db),
    actor=Depends(current_actor),
    key: str = Header(alias="Idempotency-Key"),
):
    tender, project = resource(db, actor, Tender, tender_id, True)
    reviewer(db, actor, project)

    def handler():
        if project.contractor_org_id:
            fail("Contractor award is already active")
        if datetime.now(timezone.utc) < tender.deadline:
            fail("Evaluate after the common deadline")
        bids = {b.id: b for b in current_bids(db, tender)}
        if not bids or set(bids) != {e.bid_id for e in body.evaluations} or len(body.evaluations) != len(bids):
            fail("Evaluate every current bid exactly once", 422)
        eligibility_organizations, eligibility_requirements, eligibility = contractor_cohort(db, project)
        eligible_orgs = {o["id"] for o in eligibility["eligible"]}
        normalized = []
        for evaluation in body.evaluations:
            bid = bids[evaluation.bid_id]
            independent(actor, bid.actor_id)
            if any(m.org_id == bid.org_id for m in getattr(actor, "memberships", [])):
                fail("A contractor's member cannot technically evaluate its commercial bid", 403)
            if set(evaluation.technical_scores) != set(tender.data["technical_weights"]):
                fail("Technical scores must match the frozen tender criteria", 422)
            scope = []
            adjustments = [{**data(a), "reviewer": actor.user_id} for a in evaluation.adjustments]
            adjustment_ids = {a["scope_id"] for a in adjustments}
            for line in bid.data["scope"]:
                scope_id = line.get("line_id", line.get("id"))
                classification = line.get("status", line.get("classification"))
                mandatory = next(reference for reference in tender.data["scope"] if reference["id"] == scope_id).get(
                    "mandatory", True
                )
                if mandatory and classification == "excluded" and scope_id not in adjustment_ids:
                    fail("Every mandatory omission requires evidenced cost/responsibility adjustment", 422)
                scope.append(
                    {
                        "id": scope_id,
                        "classification": classification,
                        "mandatory": mandatory,
                        "equivalent_approved": False,
                        "remedied": False,
                    }
                )
            normalized.append(
                {
                    "id": bid.id,
                    "quoted_total": str(bid.total),
                    "technical_scores": evaluation.technical_scores,
                    "compliant": evaluation.compliant and bid.org_id in eligible_orgs,
                    "adjustments": adjustments,
                    "scope": scope,
                }
            )
        inputs = {
            "bids": normalized,
            "technical_weights": tender.data["technical_weights"],
            "technical_threshold": tender.data["technical_threshold"],
            "technical_share": tender.data["technical_ratio"],
            "eligibility": {"organizations": eligibility_organizations, "requirements": eligibility_requirements},
        }
        result = decision.normalize_tender(**{k: v for k, v in inputs.items() if k != "eligibility"})
        result["eligibility"] = eligibility
        run = new_run(
            db, actor, project, "TENDER", inputs, result, source_snapshot(db, project, "TENDER", tender=tender)
        )
        project.status = "CONTRACTOR_RECOMMENDED" if result["rankings"] else "BID_EVALUATION"
        return serialize(run)

    return mutate(db, actor, project, "tender.evaluate", body, key, handler)


@router.post("/projects/{project_id}/contractor-award")
def award_contractor(
    project_id: str,
    body: s.ContractorAward,
    db: Session = Depends(get_db),
    actor=Depends(current_actor),
    key: str = Header(alias="Idempotency-Key"),
):
    project = project_access(db, actor, project_id, write=True)
    buyer(actor, project)

    def handler():
        if project.contractor_org_id:
            fail("A contractor award is already active")
        run = fresh_run(db, project, load(db, DecisionRun, body.run_id), "TENDER")
        ranking = next((r for r in run.data["result"]["rankings"] if r["id"] == body.bid_id), None)
        if ranking is None:
            fail("Only technically compliant ranked bids may be awarded", 422)
        bid = load(db, Bid, body.bid_id)
        db.scalar(
            select(Profile)
            .where(Profile.org_id == bid.org_id, Profile.kind == "contractor")
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        independent(actor, bid.actor_id)
        if any(m.org_id == bid.org_id for m in getattr(actor, "memberships", [])):
            fail("A contractor's member cannot approve its commercial award", 403)
        _, _, cohort = contractor_cohort(db, project)
        if bid.org_id not in {o["id"] for o in cohort["eligible"]}:
            fail("Contractor is no longer eligible", 422)
        if bid.fee + bid.works + project.contingency >= project.budget:
            fail("Contractor fee and works leave no material procurement budget", 422)
        if money(ranking["evaluated_cost"]) + project.contingency > project.budget:
            fail("Evaluated contractor cost exceeds the customer budget", 422)
        award = add(
            db,
            Award,
            project_id=project.id,
            kind="contractor",
            resource_id=bid.tender_id,
            org_id=bid.org_id,
            bid_id=bid.id,
            quote_id=None,
            run_id=run.id,
            portfolio_id=None,
            active=True,
            actor_id=actor.user_id,
            approver_id=actor.user_id,
            data={
                "reason": body.reason,
                "ranking": ranking,
                "non_top": ranking["rank"] != 1,
                "scope_adjustments": next(x for x in run.data["inputs"]["bids"] if x["id"] == bid.id)["adjustments"],
                "provisional_materials": str(bid.materials),
                "open_book": True,
            },
        )
        project.contractor_org_id = bid.org_id
        project.fee, project.works = bid.fee, bid.works
        project.status = "CONTRACTOR_AWARDED"
        run.status = "APPROVED"
        tender = load(db, Tender, bid.tender_id)
        tender.status = "AWARDED"
        emit(db, actor, project, "contractor.awarded", {"award_id": award.id}, [bid.org_id])
        return serialize(award)

    return mutate(db, actor, project, "contractor.award", body, key, handler)


@router.post("/projects/{project_id}/reject-bids")
def reject_bids(
    project_id: str,
    body: s.Reason,
    db: Session = Depends(get_db),
    actor=Depends(current_actor),
    key: str = Header(alias="Idempotency-Key"),
):
    project = project_access(db, actor, project_id, write=True)
    buyer(actor, project)

    def handler():
        if project.contractor_org_id:
            fail("Cancel the active award before rejecting bids")
        tender = latest(db, Tender, project_id=project.id)
        if tender is None:
            fail("No tender exists")
        tender.status = "REJECTED"
        for bid in current_bids(db, tender):
            bid.status = "REJECTED"
        invalidate(db, project)
        project.status = "CONTRACTOR_PREQUALIFICATION"
        return serialize(project)

    return mutate(db, actor, project, "tender.reject", body, key, handler)


@router.post("/projects/{project_id}/cancel-award")
def cancel_award(
    project_id: str,
    body: s.Reason,
    db: Session = Depends(get_db),
    actor=Depends(current_actor),
    key: str = Header(alias="Idempotency-Key"),
):
    project = project_access(db, actor, project_id, write=True)
    buyer(actor, project)

    def handler():
        if not project.contractor_org_id:
            fail("No active contractor award")
        if project.reserved > 0 or any(
            po.status not in {"CANCELLED"} for po in rows(db, PurchaseOrder, project_id=project.id)
        ):
            fail("Resolve procurement reservations and purchase orders before cancellation")
        if any(a.active and a.kind == "supplier" for a in rows(db, Award, project_id=project.id)):
            fail("Resolve supplier awards before contractor cancellation")
        for award in rows(db, Award, project_id=project.id, kind="contractor"):
            if award.active:
                award.active = False
        project.contractor_org_id = None
        project.fee = project.works = Decimal("0")
        project.status = "CONTRACTOR_PREQUALIFICATION"
        invalidate(db, project)
        return serialize(project)

    return mutate(db, actor, project, "contractor.cancel", body, key, handler)


def completeness(lines):
    ids = {line["id"] for line in lines}
    warnings = []
    for line in lines:
        for dependency in line.get("dependencies", []):
            if dependency not in ids:
                warnings.append(
                    {
                        "parent": line["id"],
                        "missing_dependency": dependency,
                        "message": "Dependent item or service is missing",
                    }
                )
        if not line.get("activity_id"):
            warnings.append({"parent": line["id"], "message": "Map this line to a project activity before PO release"})
    return warnings


@router.get("/projects/{project_id}/boqs")
def project_boqs(project_id: str, db: Session = Depends(get_db), actor=Depends(current_actor)):
    project = project_access(db, actor, project_id)
    if actor.role == "supplier":
        fail("Engineering BOQ access denied", 403)
    if actor.role == "contractor":
        awarded_contractor(db, actor, project)
    return [serialize(b) for b in rows(db, Boq, project_id=project.id)]


@router.post("/projects/{project_id}/boqs", status_code=201)
def create_boq(
    project_id: str,
    body: s.BoqCreate,
    db: Session = Depends(get_db),
    actor=Depends(current_actor),
    key: str = Header(alias="Idempotency-Key"),
):
    project = project_access(db, actor, project_id, write=True)
    awarded_contractor(db, actor, project)

    def handler():
        lines = [data(line) for line in body.lines]
        ids = [line["id"] for line in lines]
        if len(set(ids)) != len(ids):
            fail("BOQ line IDs must be unique and stable", 422)
        old = latest(db, Boq, project_id=project.id)
        boq = add(
            db,
            Boq,
            project_id=project.id,
            version=old.version + 1 if old else 1,
            status="SUBMITTED",
            actor_id=actor.user_id,
            data={
                "lines": lines,
                "change_summary": body.change_summary,
                "warnings": completeness(lines),
                "independent_engineering": True,
                "supersedes": old.id if old else None,
            },
        )
        invalidate(db, project)
        advance(project, "DETAILED_BOQ_REVIEW")
        emit(
            db,
            actor,
            project,
            "boq.submitted",
            {"boq_id": boq.id},
            [project.owner_org_id] + ([project.reviewer_org_id] if project.reviewer_org_id else []),
        )
        return serialize(boq)

    return mutate(db, actor, project, "boq.submit", body, key, handler)


@router.post("/boqs/{boq_id}/review")
def review_boq(
    boq_id: str,
    body: s.Approval,
    db: Session = Depends(get_db),
    actor=Depends(current_actor),
    key: str = Header(alias="Idempotency-Key"),
):
    boq, project = resource(db, actor, Boq, boq_id, True)
    reviewer(db, actor, project)

    def handler():
        independent(actor, boq.actor_id)
        if boq.status != "SUBMITTED" or latest(db, Boq, project_id=project.id).id != boq.id:
            fail("Only the latest submitted engineering version can be reviewed")
        if body.decision == "approve":
            missing = [w for w in boq.data["warnings"] if "missing_dependency" in w]
            if missing:
                fail({"message": "Resolve missing dependent items before approval", "warnings": missing}, 422)
            boq.status = "REVIEWED"
        else:
            boq.status = "REJECTED" if body.decision == "reject" else "CHANGES_REQUESTED"
        boq.reviewer_id = actor.user_id
        emit(
            db,
            actor,
            project,
            "boq.reviewed",
            {"boq_id": boq.id, "decision": body.decision},
            [project.owner_org_id, project.contractor_org_id],
        )
        return serialize(boq)

    return mutate(db, actor, project, "boq.review", body, key, handler)


@router.post("/boqs/{boq_id}/approve")
def approve_boq(
    boq_id: str,
    body: s.Approval,
    db: Session = Depends(get_db),
    actor=Depends(current_actor),
    key: str = Header(alias="Idempotency-Key"),
):
    boq, project = resource(db, actor, Boq, boq_id, True)
    buyer(actor, project)

    def handler():
        independent(actor, boq.actor_id)
        if boq.status != "REVIEWED" or latest(db, Boq, project_id=project.id).id != boq.id:
            fail("Technical review of the current BOQ must precede customer approval")
        boq.approver_id = actor.user_id
        boq.status = {"approve": "APPROVED", "reject": "REJECTED", "request_changes": "CHANGES_REQUESTED"}[
            body.decision
        ]
        if body.decision == "approve":
            advance(project, "BOQ_APPROVED")
        invalidate(db, project)
        emit(
            db,
            actor,
            project,
            "boq.customer_decision",
            {"boq_id": boq.id, "decision": body.decision},
            [project.contractor_org_id],
        )
        return serialize(boq)

    return mutate(db, actor, project, "boq.approve", body, key, handler)


@router.get("/boqs/{boq_id}/diff")
def boq_diff(boq_id: str, db: Session = Depends(get_db), actor=Depends(current_actor)):
    boq, project = resource(db, actor, Boq, boq_id)
    if actor.role == "supplier":
        fail("Engineering BOQ access denied", 403)
    if actor.role == "contractor":
        awarded_contractor(db, actor, project)
    older = db.scalar(
        select(Boq).where(Boq.project_id == project.id, Boq.version < boq.version).order_by(Boq.version.desc()).limit(1)
    )
    old_lines = {line["id"]: line for line in older.data["lines"]} if older else {}
    new_lines = {line["id"]: line for line in boq.data["lines"]}
    return {
        "boq_id": boq.id,
        "version": boq.version,
        "previous_version": older.version if older else None,
        "added": [new_lines[k] for k in sorted(new_lines.keys() - old_lines.keys())],
        "removed": [old_lines[k] for k in sorted(old_lines.keys() - new_lines.keys())],
        "changed": [
            {"line_id": k, "before": old_lines[k], "after": new_lines[k]}
            for k in sorted(old_lines.keys() & new_lines.keys())
            if old_lines[k] != new_lines[k]
        ],
        "change_summary": boq.data["change_summary"],
        "warnings": boq.data["warnings"],
    }


def rfq_access(db, actor, rfq):
    project = project_access(db, actor, rfq.project_id)
    if actor.role == "supplier":
        if not db.scalar(select(Invitation).filter_by(rfq_id=rfq.id, org_id=actor.org_id)):
            fail("RFQ invitation required", 403)
    elif actor.role == "customer":
        buyer(actor, project)
    else:
        staff(db, actor, project)
    return project


@router.get("/projects/{project_id}/rfqs")
def project_rfqs(project_id: str, db: Session = Depends(get_db), actor=Depends(current_actor)):
    project = project_access(db, actor, project_id)
    result = rows(db, Rfq, project_id=project.id)
    if actor.role == "supplier":
        invited = {i.rfq_id for i in rows(db, Invitation, project_id=project.id, org_id=actor.org_id, kind="supplier")}
        result = [rfq for rfq in result if rfq.id in invited]
    elif actor.role == "contractor":
        awarded_contractor(db, actor, project)
    return [serialize(rfq) for rfq in result]


def rfq_lines(db, project, boq_id, line_ids):
    boq = load(db, Boq, boq_id)
    if boq.project_id != project.id or boq.status != "APPROVED" or latest(db, Boq, project_id=project.id).id != boq.id:
        fail("RFQs require the latest customer-approved engineering BOQ")
    lines = {line["id"]: line for line in boq.data["lines"]}
    if len(set(line_ids)) != len(line_ids) or not set(line_ids) <= set(lines):
        fail("Invalid BOQ line selection", 422)
    picked = [lines[line_id] for line_id in line_ids]
    if len({(line["category"], line["unit"]) for line in picked}) > 1:
        fail("A procurement package must use one comparable capacity category and unit", 422)
    return boq, picked


def invite_suppliers(db, actor, project, rfq, org_ids):
    if len(set(org_ids)) != len(org_ids):
        fail("Duplicate supplier invitation", 422)
    category = rfq.data["lines"][0]["category"]
    for org_id in org_ids:
        profile = verified(db, org_id, "supplier")
        if project.region not in profile.data.get("regions", []) or category not in profile.data.get("categories", []):
            fail("Invited supplier must serve the region and procurement category", 422)
        add(
            db,
            Invitation,
            project_id=project.id,
            tender_id=None,
            rfq_id=rfq.id,
            org_id=org_id,
            kind="supplier",
            baseline_version=rfq.version,
        )
    emit(db, actor, project, "rfq.invitation", {"rfq_id": rfq.id, "package": rfq.package}, org_ids)


@router.post("/projects/{project_id}/rfqs", status_code=201)
def create_rfq(
    project_id: str,
    body: s.RfqCreate,
    db: Session = Depends(get_db),
    actor=Depends(current_actor),
    key: str = Header(alias="Idempotency-Key"),
):
    project = project_access(db, actor, project_id, write=True)
    awarded_contractor(db, actor, project)

    def handler():
        if body.deadline <= datetime.now(timezone.utc):
            fail("Deadline must be in the future", 422)
        boq, lines = rfq_lines(db, project, body.boq_id, body.line_ids)
        existing = latest(db, Rfq, project_id=project.id, package=body.package)
        if existing and existing.status == "OPEN":
            fail("An open RFQ already exists for this package; amend its baseline")
        selected_ids = {line["id"] for line in lines}
        for other in rows(db, Rfq, project_id=project.id):
            if other.status == "OPEN" and selected_ids & {line["id"] for line in other.data["lines"]}:
                fail("An engineering line cannot be sourced in two active packages")
        sched = latest(db, Schedule, project_id=project.id)
        dates = material_dates(sched) if sched else {}
        criterion_template = latest(db, ConfigTemplate, kind="supplier")
        rfq = add(
            db,
            Rfq,
            project_id=project.id,
            boq_id=boq.id,
            package=body.package,
            version=existing.version + 1 if existing else 1,
            deadline=body.deadline,
            status="OPEN",
            revision=1,
            data={
                "lines": lines,
                "warranty_months": body.warranty,
                "procurement_dates": dates,
                "required_on_site": {
                    line["id"]: dates.get(line["id"], {}).get("required_on_site", project.target_date.isoformat())
                    for line in lines
                },
                "capacity_window": "default",
                "documents": body.documents,
                "required_certificates": body.required_certificates
                if body.required_certificates is not None
                else (["Simulated supplier compliance"] if project.simulated else []),
                "criteria": criterion_template.data["criteria"]
                if criterion_template
                else [
                    {"id": "cost", "group": "cost", "direction": "cost"},
                    {"id": "quality", "group": "quality", "direction": "benefit"},
                    {"id": "lead", "group": "schedule", "direction": "cost"},
                    {"id": "risk", "group": "risk", "direction": "cost"},
                ],
                "criteria_template_id": criterion_template.id if criterion_template else None,
                "criteria_template_version": criterion_template.version if criterion_template else 1,
                "terms": "Academic simulated RFQ; no real commercial commitment",
            },
        )
        invite_suppliers(db, actor, project, rfq, body.org_ids)
        advance(project, "SUPPLIER_SOURCING")
        return serialize(rfq)

    return mutate(db, actor, project, "rfq.create", body, key, handler)


@router.get("/rfqs/{rfq_id}")
def get_rfq(rfq_id: str, db: Session = Depends(get_db), actor=Depends(current_actor)):
    rfq = load(db, Rfq, rfq_id)
    rfq_access(db, actor, rfq)
    notes = rows(db, Note, resource_id=rfq.id, kind="NEGOTIATION")
    if actor.role == "supplier":
        notes = [n for n in notes if n.org_id == actor.org_id]
    elif actor.role == "customer":
        notes = []
    return {**serialize(rfq), "negotiations": [serialize(n) for n in notes]}


@router.post("/rfqs/{rfq_id}/amend")
def amend_rfq(
    rfq_id: str,
    body: s.Amendment,
    db: Session = Depends(get_db),
    actor=Depends(current_actor),
    key: str = Header(alias="Idempotency-Key"),
):
    old, project = resource(db, actor, Rfq, rfq_id, True)
    awarded_contractor(db, actor, project)

    def handler():
        if old.status != "OPEN":
            fail("Only the current open RFQ can be amended")
        if any(a.active for a in rows(db, Award, resource_id=old.id, kind="supplier")):
            fail("An awarded baseline cannot be amended; use a controlled procurement change")
        if body.deadline <= datetime.now(timezone.utc):
            fail("Deadline must be in the future", 422)
        allowed = {"boq_id", "line_ids", "warranty_months", "documents", "terms", "capacity_window"}
        if not set(body.data) <= allowed:
            fail("RFQ amendment contains unsupported fields", 422)
        if "terms" in body.data and (
            not isinstance(body.data["terms"], str) or not 2 <= len(body.data["terms"]) <= 4000
        ):
            fail("RFQ terms must be text between 2 and 4000 characters", 422)
        if "capacity_window" in body.data and (
            not isinstance(body.data["capacity_window"], str) or not 1 <= len(body.data["capacity_window"]) <= 100
        ):
            fail("Capacity window must be a bounded resource identifier", 422)
        if "documents" in body.data and (
            not isinstance(body.data["documents"], list)
            or any(not isinstance(d, str) or not d for d in body.data["documents"])
        ):
            fail("Mandatory evidence must be a list of document names", 422)
        boq_id = body.data.get("boq_id", old.boq_id)
        line_ids = body.data.get("line_ids", [line["id"] for line in old.data["lines"]])
        boq, lines = rfq_lines(db, project, boq_id, line_ids)
        selected_ids = {line["id"] for line in lines}
        for other in rows(db, Rfq, project_id=project.id):
            if (
                other.id != old.id
                and other.status == "OPEN"
                and selected_ids & {line["id"] for line in other.data["lines"]}
            ):
                fail("An amended package cannot duplicate another active package's engineering lines", 422)
        new_data = {
            **old.data,
            **{k: v for k, v in body.data.items() if k not in {"boq_id", "line_ids"}},
            "lines": lines,
            "amendment_reason": body.reason,
            "supersedes": old.id,
        }
        if not isinstance(new_data["warranty_months"], int) or new_data["warranty_months"] < 0:
            fail("Warranty must be nonnegative months", 422)
        new = add(
            db,
            Rfq,
            project_id=project.id,
            boq_id=boq.id,
            package=old.package,
            version=old.version + 1,
            deadline=body.deadline,
            status="OPEN",
            revision=1,
            data=new_data,
        )
        old.status = "SUPERSEDED"
        old.revision += 1
        org_ids = [i.org_id for i in rows(db, Invitation, rfq_id=old.id)]
        invite_suppliers(db, actor, project, new, org_ids)
        invalidate(db, project, old.id)
        return serialize(new)

    return mutate(db, actor, project, "rfq.amend", body, key, handler)


def quote_projection(quote, actor, db=None):
    return named(db, quote) if db else serialize(quote)


@router.get("/rfqs/{rfq_id}/quotes")
def rfq_quotes(rfq_id: str, db: Session = Depends(get_db), actor=Depends(current_actor)):
    rfq = load(db, Rfq, rfq_id)
    project = rfq_access(db, actor, rfq)
    view_quotes(db, actor, project)
    result = rows(db, Quote, rfq_id=rfq.id)
    if actor.role == "supplier":
        result = [q for q in result if q.org_id == actor.org_id]
    return [quote_projection(q, actor, db) for q in result]


@router.get("/quotes/{quote_id}")
def get_quote(quote_id: str, db: Session = Depends(get_db), actor=Depends(current_actor)):
    quote, project = resource(db, actor, Quote, quote_id)
    if actor.role == "supplier" and quote.org_id != actor.org_id:
        fail("A supplier can read only its own quotation", 403)
    view_quotes(db, actor, project)
    return quote_projection(quote, actor, db)


def line_landed(line):
    base = Decimal(str(line["quantity"])) * Decimal(str(line["unit_rate"]))
    result = money(
        base
        + Decimal(str(line.get("tax", 0)))
        + Decimal(str(line.get("freight", 0)))
        - Decimal(str(line.get("discount", 0)))
    )
    if result <= 0:
        fail("Every landed quote line must have positive cost", 422)
    return result


@router.post("/rfqs/{rfq_id}/quotes", status_code=201)
def submit_quote(
    rfq_id: str,
    body: s.QuoteCreate,
    db: Session = Depends(get_db),
    actor=Depends(current_actor),
    key: str = Header(alias="Idempotency-Key"),
):
    rfq = load(db, Rfq, rfq_id)
    project = rfq_access(db, actor, rfq)
    require_role(actor, "supplier")

    def handler():
        verified(db, actor.org_id, "supplier")
        if rfq.status != "OPEN" or datetime.now(timezone.utc) > rfq.deadline:
            fail("RFQ baseline is closed or submission deadline has passed")
        if any(a.active for a in rows(db, Award, resource_id=rfq.id, kind="supplier")):
            fail("An awarded quotation cannot be revised; use controlled PO amendment")
        baseline = {line["id"]: line for line in rfq.data["lines"]}
        lines = [data(line) for line in body.data.lines]
        if len(lines) != len(baseline) or {line["line_id"] for line in lines} != set(baseline):
            fail("Quote must cover every RFQ line exactly once", 422)
        for line in lines:
            expected = baseline[line["line_id"]]
            if Decimal(line["quantity"]) != Decimal(str(expected["quantity"])) or line["unit"] != expected["unit"]:
                fail("Quote quantity/unit must match the common RFQ baseline", 422)
        total = sum((line_landed(line) for line in lines), Decimal("0"))
        if total != money(body.total):
            fail("Quoted total does not reconcile with landed line costs", 422)
        if body.data.valid_until < today():
            fail("Submitted quotation is already expired", 422)
        quote_data = data(body.data)
        for document_id in quote_data["documents"]:
            document = load(db, Document, document_id)
            if document.org_id != actor.org_id or document.project_id not in {None, project.id}:
                fail("Quote attachment must be authorized evidence owned by the supplier", 403)
        quote_data["landed_components"] = {line["line_id"]: str(line_landed(line)) for line in lines}
        old = latest(db, Quote, rfq_id=rfq.id, org_id=actor.org_id)
        quote = add(
            db,
            Quote,
            project_id=project.id,
            rfq_id=rfq.id,
            org_id=actor.org_id,
            version=old.version + 1 if old else 1,
            baseline_version=rfq.version,
            data=quote_data,
            total=total,
            status="SUBMITTED",
            actor_id=actor.user_id,
        )
        # A negotiated revision never silently replaces the old result.
        invalidate(db, project, rfq.id, kinds={"TOPSIS"})
        emit(
            db,
            actor,
            project,
            "quote.revised" if old else "quote.submitted",
            {"rfq_id": rfq.id, "quote_id": quote.id},
            [project.contractor_org_id],
        )
        return serialize(quote)

    return mutate(db, actor, project, "quote.submit", body, key, handler)


@router.post("/rfqs/{rfq_id}/negotiations")
def negotiate(
    rfq_id: str,
    body: s.Negotiation,
    db: Session = Depends(get_db),
    actor=Depends(current_actor),
    key: str = Header(alias="Idempotency-Key"),
):
    rfq = load(db, Rfq, rfq_id)
    project = rfq_access(db, actor, rfq)
    if actor.role == "supplier":
        if body.org_id != actor.org_id:
            fail("Negotiation thread belongs to another supplier", 403)
    else:
        awarded_contractor(db, actor, project)

    def handler():
        if rfq.status != "OPEN":
            fail("RFQ is closed")
        if not db.scalar(select(Invitation).filter_by(rfq_id=rfq.id, org_id=body.org_id)):
            fail("Negotiation recipient is not invited", 422)
        note = add(
            db,
            Note,
            project_id=project.id,
            resource_id=rfq.id,
            kind="NEGOTIATION",
            org_id=body.org_id,
            data={"message": body.message},
            actor_id=actor.user_id,
        )
        recipient = project.contractor_org_id if actor.role == "supplier" else body.org_id
        emit(db, actor, project, "rfq.negotiation", {"rfq_id": rfq.id}, [recipient])
        return serialize(note)

    return mutate(db, actor, project, "rfq.negotiate", body, key, handler)


def quote_cohort(db, project, rfq):
    from datetime import timedelta

    guardrails = preference(db, project).data["guardrails"]
    line = rfq.data["lines"][0]
    quantity = sum((Decimal(str(item["quantity"])) for item in rfq.data["lines"]), Decimal("0"))
    requirements = {
        "region": project.region,
        "certificates": rfq.data.get(
            "required_certificates", ["Simulated supplier compliance"] if project.simulated else []
        ),
        "capacity": {
            "category": line["category"],
            "unit": line["unit"],
            "window": rfq.data.get("capacity_window", "default"),
            "amount": str(quantity),
        },
        "warranty_min": rfq.data["warranty_months"],
        "mandatory": [
            {
                "field": "quote_capacity",
                "op": "gte",
                "value": str(quantity),
                "label": "Quoted production capacity is insufficient",
            },
            {
                "field": "quality",
                "op": "gte",
                "value": guardrails.get("min_quality", 0),
                "label": "Customer minimum quality is not satisfied",
            },
        ],
    }
    current_dates = material_dates(latest(db, Schedule, project_id=project.id))
    required_dates = [
        current_dates.get(line["id"], {}).get(
            "required_on_site", rfq.data.get("required_on_site", {}).get(line["id"], project.target_date.isoformat())
        )
        for line in rfq.data["lines"]
    ]
    if guardrails.get("latest_delivery"):
        required_dates.append(guardrails["latest_delivery"])
    if required_dates:
        requirements["latest_delivery"] = min(required_dates)
    organizations, expired = [], []
    for quote in current_quotes(db, rfq):
        profile = db.scalar(select(Profile).filter_by(org_id=quote.org_id, kind="supplier"))
        if profile is None:
            expired.append(
                {
                    "id": quote.id,
                    "eligible": False,
                    "failures": [{"code": "UNVERIFIED", "message": "Supplier profile missing"}],
                }
            )
            continue
        if quote.baseline_version != rfq.version or date.fromisoformat(quote.data["valid_until"]) < today():
            expired.append(
                {
                    "id": quote.id,
                    "eligible": False,
                    "failures": [
                        {"code": "STALE_OR_EXPIRED", "message": "Quote baseline or validity is no longer current"}
                    ],
                }
            )
            continue
        attached = [db.get(Document, ident) for ident in quote.data.get("documents", [])]
        missing_documents = [
            required
            for required in rfq.data.get("documents", [])
            if not any(
                doc and doc.org_id == quote.org_id and doc.filename.casefold() == required.casefold()
                for doc in attached
            )
        ]
        if missing_documents:
            expired.append(
                {
                    "id": quote.id,
                    "eligible": False,
                    "failures": [
                        {
                            "code": "MISSING_DOCUMENT",
                            "message": "Missing required quote evidence: " + ", ".join(missing_documents),
                        }
                    ],
                }
            )
            continue
        item = profile_input(profile)
        item["id"] = quote.id
        item["org_id"] = quote.org_id
        reserved = defaultdict(Decimal)
        for portfolio in db.scalars(
            select(Portfolio).where(Portfolio.status == "APPROVED", Portfolio.project_id != project.id)
        ):
            for chosen in portfolio.data["result"]["selected"]:
                if chosen["supplier_id"] == quote.org_id:
                    reserved[(chosen["category"], chosen["unit"], chosen["window"])] += Decimal(str(chosen["quantity"]))
        item["capacities"] = [
            {
                **capacity,
                "amount": str(
                    max(
                        Decimal(0),
                        Decimal(str(capacity["amount"]))
                        - reserved[(capacity["category"], capacity["unit"], capacity["window"])],
                    )
                ),
            }
            for capacity in item["capacities"]
        ]
        item["technical_compliant"] = quote.data["compliant"] and line["category"] in profile.data.get("categories", [])
        item["warranty"] = quote.data["warranty_months"]
        item["delivery_date"] = (today() + timedelta(days=quote.data["lead_days"])).isoformat()
        item["quote_capacity"] = quote.data["capacity"]
        values = dict(quote.data["criteria"])
        values.update(
            {
                "cost": float(quote.total),
                "price": float(quote.total),
                "landed_cost": float(quote.total),
                "lead": quote.data["lead_days"],
                "lead_days": quote.data["lead_days"],
                "schedule": quote.data["lead_days"],
                "warranty": quote.data["warranty_months"],
                "warranty_months": quote.data["warranty_months"],
            }
        )
        # Verified profile quality supplies the mandatory guardrail independently
        # of a supplier's claimed custom criterion value.
        item["quality"] = profile.data.get("quality", 0)
        item["values"] = {**values, "quote_capacity": quote.data["capacity"], "quality": profile.data.get("quality", 0)}
        history = [
            entry
            for entry in rows(db, Note, org_id=quote.org_id, kind="PERFORMANCE_SNAPSHOT")
            if date.fromisoformat(entry.data["as_of"]) <= today()
        ]
        if history:
            evidence = next(
                (entry for entry in history[-1].data["evidence"]["suppliers"] if entry["org_id"] == quote.org_id), None
            )
            if evidence:
                for criterion, value in {
                    "otd": evidence["kpis"]["otd"],
                    "qar": evidence["kpis"]["qar"],
                    "reliability": evidence["reliability"]["value"],
                }.items():
                    if value is not None:
                        item["values"][criterion] = value
                item["performance_evidence"] = {
                    "snapshot_id": history[-1].id,
                    "as_of": history[-1].data["as_of"],
                    "sample_count": history[-1].data["sample_count"],
                    "confidence": history[-1].data["confidence"],
                }
        item["version"] = quote.version
        organizations.append(item)
    cohort = decision.eligibility(organizations, requirements, today())
    cohort["excluded"] += expired
    cohort["results"] += expired
    cohort["requirements"] = requirements
    cohort["inputs"] = {"organizations": organizations, "requirements": requirements, "external_exclusions": expired}
    return cohort


@router.post("/rfqs/{rfq_id}/ahp")
def create_ahp(
    rfq_id: str,
    body: s.AhpCreate,
    db: Session = Depends(get_db),
    actor=Depends(current_actor),
    key: str = Header(alias="Idempotency-Key"),
):
    rfq, project = resource(db, actor, Rfq, rfq_id, True)
    staff(db, actor, project)

    def handler():
        if rfq.status != "OPEN":
            fail("RFQ baseline is closed")
        mapping = preference(db, project).data["mapping"]
        required_groups = {key for key, weight in mapping["supplier_weights"].items() if weight > 0}
        if {g.id for g in body.groups} != required_groups or len({g.id for g in body.groups}) != len(body.groups):
            fail("AHP must preserve every positive customer supplier-group weight exactly", 422)
        criteria = [data(c) for c in body.criteria]
        ids = [c["id"] for c in criteria]
        if len(set(ids)) != len(ids):
            fail("Criterion IDs must be unique", 422)
        groups = {g.id: {"criteria": g.criterion_ids, "matrix": g.matrix} for g in body.groups}
        for g in body.groups:
            if set(g.criterion_ids) != {c.id for c in body.criteria if c.group == g.id}:
                fail("Every criterion must appear in exactly its declared strategic group", 422)
        if {c.group for c in body.criteria} != required_groups:
            fail("Criteria cannot create a strategic group the customer did not approve", 422)
        inputs = {
            "group_weights": {g: w for g, w in mapping["supplier_weights"].items() if w > 0},
            "groups": groups,
            "criteria": criteria,
        }
        result = decision.global_weights(inputs["group_weights"], inputs["groups"])
        run = new_run(db, actor, project, "AHP", inputs, result, source_snapshot(db, project, "AHP", rfq=rfq), rfq)
        invalidate(db, project, rfq.id, kinds={"TOPSIS"})
        if not result["acceptable"]:
            run.status = "INCONSISTENT"
        advance(project, "SUPPLIER_EVALUATION")
        return serialize(run)

    return mutate(db, actor, project, "ahp.calculate", body, key, handler)


@router.post("/runs/{run_id}/approve")
def approve_run(
    run_id: str,
    body: s.Mutation,
    db: Session = Depends(get_db),
    actor=Depends(current_actor),
    key: str = Header(alias="Idempotency-Key"),
):
    run, project = resource(db, actor, DecisionRun, run_id, True)
    staff(db, actor, project)

    def handler():
        fresh_run(db, project, run, "AHP")
        if run.status == "APPROVED":
            fail("AHP run already approved")
        if not run.data["result"]["acceptable"]:
            fail("AHP consistency ratio exceeds 0.10; revise comparisons", 422)
        run.status = "APPROVED"
        return serialize(run)

    return mutate(db, actor, project, "ahp.approve", body, key, handler)


@router.post("/rfqs/{rfq_id}/rank")
def rank_suppliers(
    rfq_id: str,
    body: s.RankCreate,
    db: Session = Depends(get_db),
    actor=Depends(current_actor),
    key: str = Header(alias="Idempotency-Key"),
):
    rfq, project = resource(db, actor, Rfq, rfq_id, True)
    staff(db, actor, project)

    def handler():
        ahp = fresh_run(db, project, load(db, DecisionRun, body.ahp_run_id), "AHP")
        if ahp.rfq_id != rfq.id or ahp.status != "APPROVED":
            fail("Approved AHP from this RFQ baseline is required")
        cohort = quote_cohort(db, project, rfq)
        criteria = [
            {"id": c["id"], "direction": c["direction"], "weight": ahp.data["result"]["weights"][c["id"]]}
            for c in ahp.data["inputs"]["criteria"]
        ]
        alternatives = [
            {
                "id": o["id"],
                "values": o["values"],
                "eligible": True,
                "version": o["version"],
                "current": True,
                "comparable": True,
                "unexpired": True,
            }
            for o in cohort["eligible"]
        ]
        inputs = {
            "alternatives": alternatives,
            "criteria": criteria,
            "ahp_run_id": ahp.id,
            "landed_totals": {quote.id: str(quote.total) for quote in current_quotes(db, rfq)},
            "eligibility": cohort["inputs"],
        }
        result = decision.topsis(alternatives, criteria)
        result["eligibility"] = cohort
        run = new_run(
            db, actor, project, "TOPSIS", inputs, result, source_snapshot(db, project, "TOPSIS", rfq=rfq), rfq
        )
        advance(project, "SUPPLIER_EVALUATION")
        return serialize(run)

    return mutate(db, actor, project, "topsis.calculate", body, key, handler)


def run_projection(run, actor):
    if actor.role == "customer":
        if run.kind in {"AHP", "TOPSIS"}:
            if run.status != "APPROVED":
                return None
            if run.kind == "TOPSIS":
                return {
                    "id": run.id,
                    "kind": run.kind,
                    "status": run.status,
                    "algorithm_version": run.algorithm_version,
                    "data": {
                        "approved_summary": True,
                        "criteria": run.data["inputs"]["criteria"],
                        "warnings": run.data["result"].get("warnings", []),
                    },
                }
    return serialize(run)


@router.get("/projects/{project_id}/runs")
def project_runs(project_id: str, db: Session = Depends(get_db), actor=Depends(current_actor)):
    project = project_access(db, actor, project_id)
    if actor.role in {"supplier", "contractor"}:
        staff(db, actor, project)
    projected = [run_projection(run, actor) for run in rows(db, DecisionRun, project_id=project.id)]
    return [run for run in projected if run is not None]


@router.get("/runs/{run_id}")
def get_run(run_id: str, db: Session = Depends(get_db), actor=Depends(current_actor)):
    run, project = resource(db, actor, DecisionRun, run_id)
    if actor.role == "customer":
        result = run_projection(run, actor)
        if result is None:
            fail("Only approved supplier decision summaries are visible to the customer", 403)
        return result
    staff(db, actor, project)
    return serialize(run)


@router.post("/runs/{run_id}/replay")
def replay_run(run_id: str, db: Session = Depends(get_db), actor=Depends(current_actor)):
    run, project = resource(db, actor, DecisionRun, run_id)
    if actor.role == "customer" and run.kind not in {"SHORTLIST", "TENDER", "AHP"}:
        fail("Raw supplier decision replay is confidential", 403)
    elif actor.role != "customer":
        staff(db, actor, project)
    if run.algorithm_version != ALGORITHM:
        fail("Historical algorithm version is unavailable", 422)
    inputs = run.data["inputs"]
    try:
        if run.kind == "SHORTLIST":
            cohort = decision.eligibility(inputs["organizations"], inputs["requirements"], run.data["as_of"])
            ranked = decision.factor_rating(cohort["eligible"], inputs["criteria"])
            excluded = [
                {
                    **item,
                    "reasons": [
                        failure.get("message", failure.get("code", "Eligibility failure"))
                        for failure in item.get("failures", [])
                    ],
                }
                for item in ranked["excluded"] + cohort["excluded"]
            ]
            actual = {**ranked, "excluded": excluded, "eligibility": cohort}
        elif run.kind == "TENDER":
            actual = decision.normalize_tender(**{k: v for k, v in inputs.items() if k != "eligibility"})
            actual["eligibility"] = decision.eligibility(
                inputs["eligibility"]["organizations"], inputs["eligibility"]["requirements"], run.data["as_of"]
            )
        elif run.kind == "AHP":
            actual = decision.global_weights(inputs["group_weights"], inputs["groups"])
        elif run.kind == "TOPSIS":
            actual = decision.topsis(inputs["alternatives"], inputs["criteria"])
            pinned = inputs["eligibility"]
            cohort = decision.eligibility(pinned["organizations"], pinned["requirements"], run.data["as_of"])
            cohort["excluded"] += pinned["external_exclusions"]
            cohort["results"] += pinned["external_exclusions"]
            cohort["requirements"] = pinned["requirements"]
            cohort["inputs"] = pinned
            actual["eligibility"] = cohort
        else:
            fail("This run has no registered replay implementation", 422)
    except decision.DecisionError as exc:
        fail({"code": exc.code, "message": str(exc)}, 422)
    fingerprint = decision.snapshot_hash({"algorithm": ALGORITHM, "inputs": inputs}, run.data["sources"])
    return {
        "run_id": run.id,
        "algorithm_version": run.algorithm_version,
        "input_hash_matches": fingerprint == run.input_hash,
        "result_matches": decision.replay_matches(run.data["result"], actual),
        "result": serialize(actual),
    }


def available_budget(project):
    # The bid's provisional material number is a comparison estimate only. It is
    # never added to real reservations or to released POs a second time.
    return money(project.budget - project.fee - project.works - project.contingency - project.reserved)


def portfolio_offers(db, project, run_ids):
    if len(set(run_ids)) != len(run_ids):
        fail("Duplicate decision run", 422)
    offers, seen_packages = [], set()
    for run_id in run_ids:
        run = fresh_run(db, project, load(db, DecisionRun, run_id), "TOPSIS")
        if run.rfq_id in seen_packages:
            fail("Use exactly one current ranking per package", 422)
        seen_packages.add(run.rfq_id)
        rfq = load(db, Rfq, run.rfq_id)
        if any(a.active for a in rows(db, Award, resource_id=rfq.id, kind="supplier")):
            fail("This package already has an active supplier award")
        first_line = rfq.data["lines"][0]
        category, unit, window = first_line["category"], first_line["unit"], rfq.data.get("capacity_window", "default")
        for ranked in run.data["result"]["rankings"]:
            quote = load(db, Quote, ranked["id"])
            offers.append(
                {
                    "id": quote.id,
                    "package_id": rfq.id,
                    "supplier_id": quote.org_id,
                    "score": ranked["closeness"],
                    "rank": ranked["rank"],
                    "cost": str(quote.total),
                    "quantity": str(sum(Decimal(str(line["quantity"])) for line in quote.data["lines"])),
                    "category": category,
                    "unit": unit,
                    "window": window,
                    "eligible": True,
                    "capacity_key": "|".join([quote.org_id, category, unit, window]),
                    "run_id": run.id,
                    "quote_version": quote.version,
                }
            )
    return offers


def capacity_balances(db, offers, exclude_portfolio=None, exclude_project=None, lock=False):
    supplier_ids = sorted({o["supplier_id"] for o in offers})
    query = select(Profile).where(Profile.kind == "supplier", Profile.org_id.in_(supplier_ids)).order_by(Profile.org_id)
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    profiles = list(db.scalars(query))
    capacities = {}
    for profile in profiles:
        if profile.status != "VERIFIED":
            fail("Supplier verification changed; recalculate eligibility")
        for resource in profile.data.get("capacities", []):
            key = "|".join([profile.org_id, resource["category"], resource["unit"], resource["window"]])
            capacities[key] = capacities.get(key, Decimal("0")) + Decimal(str(resource["amount"]))
    reservations = defaultdict(Decimal)
    for portfolio in db.scalars(select(Portfolio).where(Portfolio.status == "APPROVED")):
        if portfolio.id == exclude_portfolio or portfolio.project_id == exclude_project:
            continue
        for selected in portfolio.data["result"]["selected"]:
            if selected["supplier_id"] in supplier_ids:
                reservations[selected["capacity_key"]] += Decimal(str(selected["quantity"]))
    return capacities, dict(reservations)


def committed_offers(db, project, exclude_portfolio=None):
    committed = []
    coordination_paid = Decimal("0")
    for portfolio in rows(db, Portfolio, project_id=project.id):
        if portfolio.status == "APPROVED" and portfolio.id != exclude_portfolio:
            committed.extend(portfolio.data["result"]["selected"])
            coordination_paid += Decimal(str(portfolio.data["result"]["coordination_cost"]))
    return committed, coordination_paid


def global_portfolio(db, project, offers, selection=None, lock=False, exclude_portfolio=None):
    """Optimize new packages with existing awards fixed, across the whole project."""
    fixed, paid_coordination = committed_offers(db, project, exclude_portfolio)
    combined = fixed + offers
    guardrails = preference(db, project).data["guardrails"]
    capacities, reservations = capacity_balances(db, combined, exclude_project=project.id, lock=lock)
    fixed_selection = {offer["package_id"]: offer["id"] for offer in fixed}
    kwargs = {
        "budget": money(project.budget - project.fee - project.works - project.contingency),
        "max_suppliers": guardrails["max_suppliers"],
        "coordination_cost": guardrails.get("coordination_cost", 0),
        "capacities": capacities,
        "reservations": reservations,
        "gamma": guardrails.get("gamma", 0),
    }
    if selection is None:
        result = decision.optimize_portfolio(combined, **kwargs)
    else:
        result = decision.check_portfolio({**fixed_selection, **selection}, combined, **kwargs)
    if not result["feasible"]:
        return result
    new_ids = {offer["id"] for offer in offers}
    new_selected = [offer for offer in result["selected"] if offer["id"] in new_ids]
    incremental_coordination = max(Decimal("0"), Decimal(str(result["coordination_cost"])) - paid_coordination)
    purchase = sum((Decimal(str(offer["cost"])) for offer in new_selected), Decimal("0"))
    incremental_total = money(purchase + incremental_coordination)
    if incremental_total > available_budget(project):
        result["feasible"] = False
        result["status"] = "INFEASIBLE"
        result["violations"].append(
            {"code": "BUDGET", "actual": str(incremental_total), "limit": str(available_budget(project))}
        )
    return {
        **result,
        "project_selection": result["selection"],
        "project_effective_cost": result["effective_cost"],
        "project_supplier_count": result["supplier_count"],
        "selection": {offer["package_id"]: offer["id"] for offer in new_selected},
        "selected": new_selected,
        "purchase_cost": str(purchase),
        "coordination_cost": str(incremental_coordination),
        "effective_cost": str(incremental_total),
        "score": sum(offer["score"] for offer in new_selected),
    }


def portfolio_projection(portfolio, actor):
    output = serialize(portfolio)
    if actor.role == "customer":
        details = output["data"]
        result = dict(details["result"])
        result.pop("alternatives", None)
        output["data"] = {
            "selection": details["selection"],
            "result": result,
            "reason": details.get("reason"),
            "disclosures": details.get("disclosures", {}),
            "guardrails": details["guardrails"],
            "sources": details["sources"],
            "requires_review": details.get("requires_review", False),
            "comparison": details.get("comparison", {}),
        }
    return output


@router.post("/projects/{project_id}/portfolios", status_code=201)
def create_portfolio(
    project_id: str,
    body: s.PortfolioCreate,
    db: Session = Depends(get_db),
    actor=Depends(current_actor),
    key: str = Header(alias="Idempotency-Key"),
):
    project = project_access(db, actor, project_id, write=True)
    awarded_contractor(db, actor, project)

    def handler():
        offers = portfolio_offers(db, project, body.run_ids)
        guardrails = preference(db, project).data["guardrails"]
        optimized = global_portfolio(db, project, offers)
        fixed, _ = committed_offers(db, project)
        combined = fixed + offers
        capacities, reservations = capacity_balances(db, combined, exclude_project=project.id)
        study_inputs = {
            "offers": serialize(combined),
            "constraints": {
                "budget": str(money(project.budget - project.fee - project.works - project.contingency)),
                "max_suppliers": guardrails["max_suppliers"],
                "coordination_cost": guardrails.get("coordination_cost", 0),
                "gamma": guardrails.get("gamma", 0),
                "capacities": serialize(capacities),
                "reservations": serialize(reservations),
                "as_of": today().isoformat(),
                "sources": {"runs": {r: load(db, DecisionRun, r).input_hash for r in body.run_ids}},
            },
        }
        if body.selections is not None:
            result = global_portfolio(db, project, offers, selection=body.selections)
            if body.selections != optimized.get("selection") and not body.reason:
                fail("A non-recommended allocation requires an impact reason", 422)
        else:
            result = optimized
        if not result["feasible"]:
            fail({"message": "No portfolio satisfies the approved constraints", "result": result}, 422)
        selection = result["selection"]
        non_top = any(item.get("rank", 1) != 1 for item in result["selected"])
        related = any(bool(value) for value in body.disclosures.values())
        if non_top and not body.reason:
            fail("A non-top supplier selection requires a reason and impact explanation", 422)
        chosen_suppliers = {item["supplier_id"] for item in result["selected"]}
        actor_orgs = {m.org_id for m in getattr(actor, "memberships", [])}
        if chosen_suppliers & actor_orgs and not related:
            fail("Disclose organization relationships before submitting the allocation", 422)
        portfolio = add(
            db,
            Portfolio,
            project_id=project.id,
            run_ids=body.run_ids,
            total=money(result["effective_cost"]),
            status="PROPOSED",
            actor_id=actor.user_id,
            revision=1,
            data={
                "selection": selection,
                "result": serialize(result),
                "offers": offers,
                "study_inputs": study_inputs,
                "study_input_hash": decision.snapshot_hash(study_inputs),
                "reason": body.reason,
                "disclosures": body.disclosures,
                "requires_review": related,
                "guardrails": guardrails,
                "sources": {
                    "preference_id": preference(db, project).id,
                    "runs": {r: load(db, DecisionRun, r).input_hash for r in body.run_ids},
                },
                "comparison": {
                    "recommended_cost": optimized.get("effective_cost"),
                    "recommended_score": optimized.get("score"),
                    "chosen_score": result.get("score"),
                    "non_top": non_top,
                    "supplier_count": result["supplier_count"],
                },
            },
        )
        advance(project, "PROCUREMENT_APPROVAL")
        emit(
            db,
            actor,
            project,
            "portfolio.proposed",
            {"portfolio_id": portfolio.id},
            [project.owner_org_id] + ([project.reviewer_org_id] if related and project.reviewer_org_id else []),
        )
        return portfolio_projection(portfolio, actor)

    return mutate(db, actor, project, "portfolio.propose", body, key, handler)


@router.get("/projects/{project_id}/portfolios")
def project_portfolios(project_id: str, db: Session = Depends(get_db), actor=Depends(current_actor)):
    project = project_access(db, actor, project_id)
    if actor.role == "supplier":
        fail("Allocation comparison is confidential", 403)
    if actor.role == "contractor":
        awarded_contractor(db, actor, project)
    return [portfolio_projection(p, actor) for p in rows(db, Portfolio, project_id=project.id)]


@router.post("/portfolios/{portfolio_id}/approve")
def approve_portfolio(
    portfolio_id: str,
    body: s.Reason,
    db: Session = Depends(get_db),
    actor=Depends(current_actor),
    key: str = Header(alias="Idempotency-Key"),
):
    portfolio, project = resource(db, actor, Portfolio, portfolio_id, True)
    if actor.role == "admin":
        reviewer(db, actor, project)
    else:
        buyer(actor, project)

    def handler():
        independent(actor, portfolio.actor_id)
        if portfolio.status not in {"PROPOSED", "REVIEWED"}:
            fail("Portfolio is no longer awaiting approval")
        offers = portfolio_offers(db, project, portfolio.run_ids)
        pref = preference(db, project)
        if portfolio.data["sources"]["preference_id"] != pref.id:
            fail("Customer guardrails changed; propose a new portfolio")
        # Lock shared supplier capacity before querying all committed portfolios;
        # a competing approval on another project waits and observes the winner.
        result = global_portfolio(
            db, project, offers, selection=portfolio.data["selection"], lock=True, exclude_portfolio=portfolio.id
        )
        # Recheck the pinned evidence after shared capacity locks refresh supplier
        # profile revisions; earlier unlocked eligibility is never award authority.
        portfolio_offers(db, project, portfolio.run_ids)
        if not result["feasible"]:
            fail({"message": "Budget or capacity is no longer available", "violations": result["violations"]})
        for selected in result["selected"]:
            selected_quote = load(db, Quote, selected["id"])
            independent(actor, selected_quote.actor_id)
            if any(m.org_id == selected_quote.org_id for m in actor.memberships):
                fail("An interested supplier member cannot review or approve its commercial award", 403)
        if actor.role == "admin":
            if portfolio.status != "PROPOSED" or not portfolio.data["requires_review"]:
                fail("This portfolio does not require an independent conflict review")
            portfolio.status = "REVIEWED"
            portfolio.approver_id = actor.user_id
            portfolio.revision += 1
            return portfolio_projection(portfolio, actor)
        if portfolio.data["requires_review"] and portfolio.status != "REVIEWED":
            fail("An independent reviewer must resolve the relationship disclosure first")
        for chosen in result["selected"]:
            quote = load(db, Quote, chosen["id"])
            independent(actor, quote.actor_id)
            if any(m.org_id == quote.org_id for m in getattr(actor, "memberships", [])):
                fail("A supplier's member cannot approve its commercial award", 403)
            ranking = load(db, DecisionRun, chosen["run_id"])
            award = add(
                db,
                Award,
                project_id=project.id,
                kind="supplier",
                resource_id=quote.rfq_id,
                org_id=quote.org_id,
                bid_id=None,
                quote_id=quote.id,
                run_id=ranking.id,
                portfolio_id=portfolio.id,
                active=True,
                actor_id=portfolio.actor_id,
                approver_id=actor.user_id,
                data={
                    "quote_version": quote.version,
                    "score": chosen["score"],
                    "rank": chosen["rank"],
                    "non_top": chosen["rank"] != 1,
                    "reason": body.reason,
                    "disclosures": portfolio.data["disclosures"],
                    "amount": str(quote.total),
                },
            )
            ranking.status = "APPROVED"
            emit(
                db,
                actor,
                project,
                "supplier.awarded",
                {"award_id": award.id},
                [quote.org_id, project.contractor_org_id],
            )
        portfolio.status = "APPROVED"
        portfolio.approver_id = actor.user_id
        portfolio.revision += 1
        project.reserved += money(result["effective_cost"])
        for other in rows(db, Portfolio, project_id=project.id):
            if other.id != portfolio.id and other.status in {"PROPOSED", "REVIEWED"}:
                other.status = "STALE"
        return portfolio_projection(portfolio, actor)

    return mutate(db, actor, project, "portfolio.approve", body, key, handler)


def material_dates(schedule):
    if schedule is None:
        return {}
    result = schedule.data["result"]
    if "material_requirements" in result:
        return {item["id"]: item for item in result["material_requirements"]}
    return {material["id"]: material for activity in result["activities"] for material in activity["materials"]}


def frozen_commitments(db, project):
    commitments = []
    for po in rows(db, PurchaseOrder, project_id=project.id):
        if po.released_at is not None and po.status != "SUPERSEDED":
            for line in po.data["lines"]:
                commitments.append(
                    {
                        "id": line["line_id"],
                        "material_id": line["line_id"],
                        "po_id": po.id,
                        "promised_arrival": line["promised_arrival"],
                        "required_on_site": line["required_on_site"],
                    }
                )
    return commitments


@router.get("/projects/{project_id}/schedule")
def project_schedule(project_id: str, db: Session = Depends(get_db), actor=Depends(current_actor)):
    project = project_access(db, actor, project_id)
    if actor.role == "supplier":
        own_pos = [
            po
            for po in rows(db, PurchaseOrder, project_id=project.id)
            if po.supplier_org_id == actor.org_id and po.released_at
        ]
        line_ids = {line["line_id"] for po in own_pos for line in po.data["lines"]}
        schedule = latest(db, Schedule, project_id=project.id)
        return {
            "version": schedule.version if schedule else None,
            "material_requirements": [v for k, v in material_dates(schedule).items() if k in line_ids],
        }
    if actor.role == "contractor":
        awarded_contractor(db, actor, project)
    return [serialize(schedule) for schedule in rows(db, Schedule, project_id=project.id)]


@router.post("/projects/{project_id}/schedule", status_code=201)
def create_schedule(
    project_id: str,
    body: s.ScheduleCreate,
    db: Session = Depends(get_db),
    actor=Depends(current_actor),
    key: str = Header(alias="Idempotency-Key"),
):
    project = project_access(db, actor, project_id, write=True)
    awarded_contractor(db, actor, project)

    def handler():
        boq = latest(db, Boq, project_id=project.id)
        if boq is None or boq.status != "APPROVED":
            fail("Schedule needs an approved engineering baseline")
        line_ids = {line["id"] for line in boq.data["lines"]}
        activities = [data(activity) for activity in body.activities]
        activity_ids = [a["id"] for a in activities]
        if len(set(activity_ids)) != len(activity_ids):
            fail("Activity IDs must be unique", 422)
        links = [data(link) for link in body.links]
        if len({link["line_id"] for link in links}) != len(links):
            fail("Each BOQ line must have exactly one activity link", 422)
        for link in links:
            if link["line_id"] not in line_ids or link["activity_id"] not in activity_ids:
                fail("Schedule links must reference this project's BOQ and activities", 422)
        for activity in activities:
            if activity.get("earliest_start") is None:
                activity.pop("earliest_start", None)
            activity["project_id"] = project.id
            activity["materials"] = [
                {
                    "id": link["line_id"],
                    "staging": link["staging_days"],
                    "lead": link["lead_days"],
                    "safety": link["safety_days"],
                    "approval": link["approval_days"],
                }
                for link in links
                if link["activity_id"] == activity["id"]
            ]
        commitments = frozen_commitments(db, project)
        inputs = {
            "activities": activities,
            "project_start": project.start_date.isoformat(),
            "as_of": today().isoformat(),
            "target_completion": project.target_date.isoformat(),
            "released_commitments": commitments,
        }
        result = decision.schedule_dag(**inputs)
        old = latest(db, Schedule, project_id=project.id)
        new = add(
            db,
            Schedule,
            project_id=project.id,
            version=old.version + 1 if old else 1,
            data={
                "activities": [data(activity) for activity in body.activities],
                "links": links,
                "inputs": inputs,
                "result": result,
                "boq_id": boq.id,
                "change_summary": body.change_summary,
                "unmapped_lines": sorted(line_ids - {link["line_id"] for link in links}),
            },
            actor_id=actor.user_id,
        )
        for run in rows(db, DecisionRun, project_id=project.id, kind="TOPSIS"):
            if run.status != "APPROVED":
                run.status = "STALE"
        for portfolio in rows(db, Portfolio, project_id=project.id):
            if portfolio.status in {"PROPOSED", "REVIEWED"}:
                portfolio.status = "STALE"
        recipients = {project.owner_org_id}
        recipients.update(
            po.supplier_org_id for po in rows(db, PurchaseOrder, project_id=project.id) if po.released_at is not None
        )
        emit(
            db,
            actor,
            project,
            "schedule.changed",
            {"schedule_id": new.id, "alerts": result["alerts"]},
            sorted(recipients),
        )
        return serialize(new)

    return mutate(db, actor, project, "schedule.revise", body, key, handler)


def po_access(db, actor, po, write=False):
    project = project_access(db, actor, po.project_id, write=write)
    if actor.role == "supplier":
        if po.supplier_org_id != actor.org_id or po.released_at is None:
            fail("A supplier can access only its own released order", 403)
    elif actor.role == "contractor":
        awarded_contractor(db, actor, project)
    elif actor.role == "customer":
        buyer(actor, project)
    else:
        reviewer(db, actor, project)
    return project


def po_projection(db, po, actor):
    result = serialize(po)
    result["deliveries"] = [serialize(d) for d in rows(db, Delivery, po_id=po.id)]
    result["receipts"] = [receipt_projection(db, r) for r in rows(db, Receipt, po_id=po.id)]
    proposals = rows(db, Note, resource_id=po.id, kind="PO_AMENDMENT")
    result["amendments"] = [
        {
            **serialize(n),
            "reviews": [serialize(r) for r in rows(db, Note, resource_id=n.id, kind="PO_AMENDMENT_REVIEW")],
        }
        for n in proposals
    ]
    return result


@router.get("/projects/{project_id}/purchase-orders")
def project_orders(project_id: str, db: Session = Depends(get_db), actor=Depends(current_actor)):
    project = project_access(db, actor, project_id)
    result = rows(db, PurchaseOrder, project_id=project.id)
    if actor.role == "supplier":
        result = [po for po in result if po.supplier_org_id == actor.org_id and po.released_at is not None]
    elif actor.role == "contractor":
        awarded_contractor(db, actor, project)
    return [named(db, po) for po in result]


@router.get("/purchase-orders/{po_id}")
def get_order(po_id: str, db: Session = Depends(get_db), actor=Depends(current_actor)):
    po = load(db, PurchaseOrder, po_id)
    po_access(db, actor, po)
    return po_projection(db, po, actor)


def verify_award_sources(db, project, portfolio):
    if portfolio.status != "APPROVED":
        fail("Purchase orders require an approved supplier portfolio")
    current_boq = latest(db, Boq, project_id=project.id)
    if current_boq is None or current_boq.status != "APPROVED":
        fail("Current engineering version is not approved")
    pref = preference(db, project)
    guardrails = pref.data["guardrails"]
    committed_suppliers = {a.org_id for a in rows(db, Award, project_id=project.id, kind="supplier") if a.active}
    if len(committed_suppliers) > guardrails["max_suppliers"]:
        fail("Current customer supplier-count guardrail conflicts with existing awards")
    if project.fee + project.works + project.contingency + project.reserved > project.budget:
        fail("Current commitments exceed the customer budget")
    for selected in portfolio.data["result"]["selected"]:
        quote = load(db, Quote, selected["id"])
        rfq = load(db, Rfq, quote.rfq_id)
        if rfq.boq_id != current_boq.id or quote.baseline_version != rfq.version or rfq.status != "OPEN":
            fail("Award sources differ from the current approved engineering baseline")
        if latest(db, Quote, rfq_id=rfq.id, org_id=quote.org_id).id != quote.id:
            fail("A newer quotation exists; obtain a fresh award")
        if date.fromisoformat(quote.data["valid_until"]) < today():
            fail("Awarded quotation expired before release")
        cohort = quote_cohort(db, project, rfq)
        if quote.id not in {o["id"] for o in cohort["eligible"]}:
            fail("Awarded supplier no longer satisfies mandatory eligibility")
    return current_boq


@router.post("/projects/{project_id}/purchase-orders", status_code=201)
def prepare_orders(
    project_id: str,
    body: s.PurchaseOrderCreate,
    db: Session = Depends(get_db),
    actor=Depends(current_actor),
    key: str = Header(alias="Idempotency-Key"),
):
    project = project_access(db, actor, project_id, write=True)
    awarded_contractor(db, actor, project)

    def handler():
        portfolio = load(db, Portfolio, body.portfolio_id)
        if portfolio.project_id != project.id:
            fail("Portfolio belongs to another project", 422)
        verify_award_sources(db, project, portfolio)
        previous_orders = rows(db, PurchaseOrder, portfolio_id=portfolio.id)
        if any(order.released_at is not None for order in previous_orders):
            fail("A released portfolio cannot be prepared again")
        for old_order in previous_orders:
            if old_order.status == "DRAFT":
                old_order.status = "CANCELLED"
                old_order.revision += 1
        schedule = latest(db, Schedule, project_id=project.id)
        if schedule is None:
            fail("Map engineering lines to a project schedule before preparing purchase orders")
        dates = material_dates(schedule)
        grouped = defaultdict(list)
        terms = defaultdict(list)
        for selected in portfolio.data["result"]["selected"]:
            quote = load(db, Quote, selected["id"])
            rfq = load(db, Rfq, quote.rfq_id)
            award = db.scalar(select(Award).filter_by(quote_id=quote.id, active=True, kind="supplier"))
            if award is None:
                fail("Approved supplier award is missing")
            baseline = {line["id"]: line for line in rfq.data["lines"]}
            for quote_line in quote.data["lines"]:
                line_id = quote_line["line_id"]
                if line_id not in dates:
                    fail("Every purchase-order line must map to a scheduled project activity", 422)
                scheduling = dates[line_id]
                line = {
                    **quote_line,
                    "description": baseline[line_id]["description"],
                    "category": baseline[line_id]["category"],
                    "specification": baseline[line_id]["specification"],
                    "boq_id": rfq.boq_id,
                    "award_id": award.id,
                    "quote_id": quote.id,
                    "quote_version": quote.version,
                    "rfq_id": rfq.id,
                    "total": str(line_landed(quote_line)),
                    "required_on_site": scheduling["required_on_site"],
                    "promised_arrival": scheduling["required_on_site"],
                    "procurement_dates": scheduling,
                    "lead_days": quote.data["lead_days"],
                    "warranty_months": quote.data["warranty_months"],
                }
                # Quote lead time, rather than an estimate from the schedule form,
                # controls the release/initiation dates of the chosen supplier.
                from datetime import timedelta

                linked = next(link for link in schedule.data["links"] if link["line_id"] == line_id)
                early_start = date.fromisoformat(scheduling["required_on_site"]) + timedelta(
                    days=linked["staging_days"]
                )
                line["procurement_dates"] = decision.procurement_dates(
                    early_start,
                    linked["staging_days"],
                    quote.data["lead_days"],
                    linked["safety_days"],
                    linked["approval_days"],
                    today(),
                )
                line["date_inputs"] = {
                    "early_start": early_start.isoformat(),
                    "staging_days": linked["staging_days"],
                    "lead_days": quote.data["lead_days"],
                    "safety_days": linked["safety_days"],
                    "approval_days": linked["approval_days"],
                }
                grouped[quote.org_id].append(line)
            terms[quote.org_id].append(
                {"quote_id": quote.id, "terms": quote.data["terms"], "documents": quote.data.get("documents", [])}
            )
        pos = []
        for supplier_id, lines in sorted(grouped.items()):
            po = add(
                db,
                PurchaseOrder,
                project_id=project.id,
                supplier_org_id=supplier_id,
                portfolio_id=portfolio.id,
                status="DRAFT",
                total=sum((Decimal(line["total"]) for line in lines), Decimal("0")),
                data={
                    "lines": lines,
                    "terms": terms[supplier_id],
                    "schedule_id": schedule.id,
                    "schedule_version": schedule.version,
                    "preference_id": preference(db, project).id,
                    "tranches": [
                        {
                            "id": line["line_id"],
                            "line_id": line["line_id"],
                            "quantity": line["quantity"],
                            "due_date": line["promised_arrival"],
                        }
                        for line in lines
                    ],
                    "simulated": project.simulated,
                    "buyer_org_id": project.owner_org_id,
                    "disclaimer": "Academic simulated purchase order; no real commercial commitment"
                    if project.simulated
                    else "",
                },
                actor_id=actor.user_id,
                revision=1,
            )
            pos.append(serialize(po))
        return {"purchase_orders": pos}

    return mutate(db, actor, project, "purchase_order.prepare", body, key, handler)


@router.post("/purchase-orders/{po_id}/release")
def release_order(
    po_id: str,
    body: s.Mutation,
    db: Session = Depends(get_db),
    actor=Depends(current_actor),
    key: str = Header(alias="Idempotency-Key"),
):
    po = load(db, PurchaseOrder, po_id)
    project = po_access(db, actor, po, True)
    buyer(actor, project)

    def handler():
        independent(actor, po.actor_id)
        if po.status != "DRAFT" or po.released_at is not None:
            fail("Only a draft purchase order can be released")
        portfolio = load(db, Portfolio, po.portfolio_id)
        verify_award_sources(db, project, portfolio)
        schedule = latest(db, Schedule, project_id=project.id)
        if schedule is None or po.data["schedule_id"] != schedule.id:
            fail("Schedule changed after PO preparation; rebuild the draft against current dates")
        dates = material_dates(schedule)
        if any(line["line_id"] not in dates for line in po.data["lines"]):
            fail("Unmapped order line cannot be released", 422)
        if any(m.org_id == po.supplier_org_id for m in getattr(actor, "memberships", [])):
            fail("A supplier's member cannot release its purchase order", 403)
        chosen = portfolio.data["result"]["selected"]
        capacities, reservations = capacity_balances(db, chosen, exclude_portfolio=portfolio.id, lock=True)
        check = decision.check_portfolio(
            portfolio.data["selection"],
            chosen,
            portfolio.total,
            preference(db, project).data["guardrails"]["max_suppliers"],
            capacities=capacities,
            reservations=reservations,
        )
        if not check["feasible"]:
            fail(
                {
                    "message": "Reserved supplier capacity no longer satisfies the order",
                    "violations": check["violations"],
                }
            )
        verify_award_sources(db, project, portfolio)
        po.status = "RELEASED"
        po.approver_id = actor.user_id
        po.released_at = datetime.now(timezone.utc)
        po.revision += 1
        advance(project, "PO_RELEASED")
        # Approval already reserved the effective cost. Release consumes that
        # reservation; it does not add the same material value a second time.
        emit(
            db,
            actor,
            project,
            "purchase_order.released",
            {"po_id": po.id},
            [po.supplier_org_id, project.contractor_org_id],
        )
        return serialize(po)

    return mutate(db, actor, project, "purchase_order.release", body, key, handler)


@router.post("/purchase-orders/{po_id}/acknowledge")
def acknowledge_order(
    po_id: str,
    body: s.Mutation,
    db: Session = Depends(get_db),
    actor=Depends(current_actor),
    key: str = Header(alias="Idempotency-Key"),
):
    po = load(db, PurchaseOrder, po_id)
    project = po_access(db, actor, po, True)
    require_role(actor, "supplier")

    def handler():
        if po.status != "RELEASED":
            fail("Only a released order can be acknowledged")
        po.status = "ACKNOWLEDGED"
        po.revision += 1
        advance(project, "IN_EXECUTION")
        emit(
            db,
            actor,
            project,
            "purchase_order.acknowledged",
            {"po_id": po.id},
            [project.owner_org_id, project.contractor_org_id],
        )
        return serialize(po)

    return mutate(db, actor, project, "purchase_order.acknowledge", body, key, handler)


@router.post("/purchase-orders/{po_id}/close")
def close_order(
    po_id: str,
    body: s.Reason,
    db: Session = Depends(get_db),
    actor=Depends(current_actor),
    key: str = Header(alias="Idempotency-Key"),
):
    po = load(db, PurchaseOrder, po_id)
    project = po_access(db, actor, po, True)
    awarded_contractor(db, actor, project)

    def handler():
        if not po.released_at or po.status in {"CLOSED", "SUPERSEDED", "CANCELLED"}:
            fail("Only a current released order can be reconciled and closed")
        for line in po.data["lines"]:
            receipts = rows(db, Receipt, po_id=po.id, line_id=line["line_id"])
            ordered = Decimal(str(line["quantity"]))
            original = sum((r.quantity for r in receipts if not r.data.get("replacement_for")), Decimal(0))
            inspections = [db.scalar(select(Inspection).where(Inspection.receipt_id == r.id)) for r in receipts]
            if (
                original != ordered
                or any(i is None for i in inspections)
                or sum((i.accepted for i in inspections if i), Decimal(0)) != ordered
            ):
                fail(
                    "Original quantities, final inspections and accepted replacement obligations must all reconcile before closure",
                    422,
                )
        po.status = "CLOSED"
        po.revision += 1
        return serialize(po)

    return mutate(db, actor, project, "purchase_order.close", body, key, handler)


@router.post("/projects/{project_id}/complete")
def complete_project(
    project_id: str,
    body: s.Reason,
    db: Session = Depends(get_db),
    actor=Depends(current_actor),
    key: str = Header(alias="Idempotency-Key"),
):
    project = project_access(db, actor, project_id, write=True)
    buyer(actor, project)

    def handler():
        boq = latest(db, Boq, project_id=project.id)
        if not boq or boq.status != "APPROVED":
            fail("A current approved engineering baseline is required")
        orders = [
            po for po in rows(db, PurchaseOrder, project_id=project.id) if po.status not in {"CANCELLED", "SUPERSEDED"}
        ]
        covered = {line["line_id"] for po in orders if po.status == "CLOSED" for line in po.data["lines"]}
        if (
            not orders
            or any(po.status != "CLOSED" for po in orders)
            or covered != {line["id"] for line in boq.data["lines"]}
        ):
            fail(
                "Every engineering line and current purchase order must be fulfilled and closed before project completion",
                422,
            )
        for baseline in boq.data["lines"]:
            delivered = [line for po in orders for line in po.data["lines"] if line["line_id"] == baseline["id"]]
            if any(
                line["unit"] != baseline["unit"] or line.get("specification") != baseline["specification"]
                for line in delivered
            ) or sum((Decimal(str(line["quantity"])) for line in delivered), Decimal(0)) != Decimal(
                str(baseline["quantity"])
            ):
                fail(
                    "Closed order quantities, units and specifications must reconcile with the current approved engineering baseline",
                    422,
                )
        if any(p.status in {"PROPOSED", "REVIEWED"} for p in rows(db, Portfolio, project_id=project.id)):
            fail("Resolve pending procurement approvals before completing the project")
        project.status = "COMPLETED"
        return serialize(project)

    return mutate(db, actor, project, "project.complete", body, key, handler)


@router.post("/portfolios/{portfolio_id}/cancel")
def cancel_portfolio(
    portfolio_id: str,
    body: s.Reason,
    db: Session = Depends(get_db),
    actor=Depends(current_actor),
    key: str = Header(alias="Idempotency-Key"),
):
    portfolio, project = resource(db, actor, Portfolio, portfolio_id, True)
    buyer(actor, project)

    def handler():
        orders = rows(db, PurchaseOrder, portfolio_id=portfolio.id)
        if portfolio.status != "APPROVED" or any(po.released_at for po in orders):
            fail("Only an approved portfolio without released commitments can be cancelled")
        capacity_balances(db, portfolio.data["result"]["selected"], lock=True)
        for award in rows(db, Award, portfolio_id=portfolio.id, kind="supplier"):
            award.active = False
        for po in orders:
            po.status = "CANCELLED"
            po.revision += 1
        portfolio.status = "CANCELLED"
        portfolio.revision += 1
        project.reserved -= portfolio.total
        invalidate(db, project, kinds={"TOPSIS"})
        return serialize(portfolio)

    return mutate(db, actor, project, "portfolio.cancel", body, key, handler)


@router.post("/purchase-orders/{po_id}/amend")
def amend_order(
    po_id: str,
    body: s.PoAmend,
    db: Session = Depends(get_db),
    actor=Depends(current_actor),
    key: str = Header(alias="Idempotency-Key"),
):
    po = load(db, PurchaseOrder, po_id)
    project = po_access(db, actor, po, True)
    stage = body.data.get("stage", "propose")
    if stage == "propose":
        awarded_contractor(db, actor, project)
    elif stage == "review":
        reviewer(db, actor, project)
    elif stage == "approve":
        buyer(actor, project)
    else:
        fail("Amendment stage must be propose, review or approve", 422)

    def handler():
        if po.released_at is None or po.status == "SUPERSEDED":
            fail("Controlled amendments require a current released PO")
        if rows(db, Receipt, po_id=po.id) or rows(db, Delivery, po_id=po.id):
            fail("Execution records exist; resolve them through a new engineering/procurement change")
        if stage == "propose":
            changes = body.data.get("changes", {})
            if not isinstance(changes, dict) or not changes or not set(changes) <= {"terms", "line_dates"}:
                fail(
                    "Controlled PO amendments support terms and line dates; quantities and prices require a new approved procurement baseline",
                    422,
                )
            if "line_dates" in changes and not isinstance(changes["line_dates"], dict):
                fail("Line dates must be a mapping from order line ID to ISO date", 422)
            if "terms" in changes and not isinstance(changes["terms"], (str, list)):
                fail("Amended terms must be text or the preserved structured terms list", 422)
            line_ids = {line["line_id"] for line in po.data["lines"]}
            for line_id, due_date in changes.get("line_dates", {}).items():
                if line_id not in line_ids:
                    fail("Unknown amended order line", 422)
                try:
                    date.fromisoformat(due_date)
                except (ValueError, TypeError):
                    fail("Amended dates must use YYYY-MM-DD", 422)
            proposal = add(
                db,
                Note,
                project_id=project.id,
                resource_id=po.id,
                kind="PO_AMENDMENT",
                org_id=None,
                data={"changes": changes, "reason": body.reason, "po_revision": po.revision},
                actor_id=actor.user_id,
            )
            return serialize(proposal)
        proposal = load(db, Note, body.data.get("proposal_id", ""))
        if (
            proposal.kind != "PO_AMENDMENT"
            or proposal.resource_id != po.id
            or proposal.data["po_revision"] != po.revision
        ):
            fail("Amendment proposal is stale or belongs to another order")
        independent(actor, proposal.actor_id)
        reviews = [n for n in rows(db, Note, resource_id=proposal.id, kind="PO_AMENDMENT_REVIEW")]
        if stage == "review":
            if reviews:
                fail("Amendment proposal was already reviewed")
            review = add(
                db,
                Note,
                project_id=project.id,
                resource_id=proposal.id,
                kind="PO_AMENDMENT_REVIEW",
                org_id=None,
                data={"approved": True, "reason": body.reason},
                actor_id=actor.user_id,
            )
            return serialize(review)
        if not reviews or not reviews[-1].data["approved"]:
            fail("Independent technical review must precede buyer approval")
        independent(actor, po.actor_id)
        if any(m.org_id == po.supplier_org_id for m in getattr(actor, "memberships", [])):
            fail("A supplier's member cannot approve its amendment", 403)
        changes = proposal.data["changes"]
        new_data = {
            **po.data,
            "lines": [dict(line) for line in po.data["lines"]],
            "supersedes": po.id,
            "amendment_proposal_id": proposal.id,
            "review_id": reviews[-1].id,
            "amendment_reason": body.reason,
        }
        if "terms" in changes:
            new_data["terms"] = changes["terms"]
        for line in new_data["lines"]:
            if line["line_id"] in changes.get("line_dates", {}):
                line["promised_arrival"] = changes["line_dates"][line["line_id"]]
        new_data["tranches"] = [
            {
                "id": line["line_id"],
                "line_id": line["line_id"],
                "quantity": line["quantity"],
                "due_date": line["promised_arrival"],
            }
            for line in new_data["lines"]
        ]
        successor = add(
            db,
            PurchaseOrder,
            project_id=project.id,
            supplier_org_id=po.supplier_org_id,
            portfolio_id=po.portfolio_id,
            status="RELEASED",
            total=po.total,
            data=new_data,
            actor_id=proposal.actor_id,
            approver_id=actor.user_id,
            released_at=datetime.now(timezone.utc),
            revision=po.revision + 1,
        )
        po.status = "SUPERSEDED"
        po.revision += 1
        emit(
            db,
            actor,
            project,
            "purchase_order.amended",
            {"po_id": successor.id, "supersedes": po.id},
            [po.supplier_org_id, project.contractor_org_id],
        )
        return serialize(successor)

    return mutate(db, actor, project, "purchase_order.amend", body, key, handler)


def order_line(po, line_id):
    line = next((line for line in po.data["lines"] if line["line_id"] == line_id), None)
    if line is None:
        fail("Line does not belong to this purchase order", 422)
    return line


def executable_order(po):
    if po.released_at is None or po.status not in {"ACKNOWLEDGED", "RELEASED", "IN_EXECUTION"}:
        fail("Execution requires a current released purchase order")


@router.post("/purchase-orders/{po_id}/deliveries")
def update_delivery(
    po_id: str,
    body: s.DeliveryCreate,
    db: Session = Depends(get_db),
    actor=Depends(current_actor),
    key: str = Header(alias="Idempotency-Key"),
):
    po = load(db, PurchaseOrder, po_id)
    project = po_access(db, actor, po, True)
    require_role(actor, "supplier")

    def handler():
        executable_order(po)
        if po.status == "RELEASED":
            fail("Acknowledge the order before updating supplier progress")
        order_line(po, body.line_id)
        allowed = {"message", "expected_arrival", "documents", "tracking_reference"}
        if not set(body.data) <= allowed:
            fail("Unsupported supplier progress fields", 422)
        if "expected_arrival" in body.data:
            try:
                date.fromisoformat(body.data["expected_arrival"])
            except (ValueError, TypeError):
                fail("Expected arrival must use YYYY-MM-DD", 422)
        for document_id in body.data.get("documents", []):
            document = load(db, Document, document_id)
            if document.org_id != actor.org_id or document.project_id not in {None, project.id}:
                fail("Delivery attachment must be supplier-owned authorized evidence", 403)
        previous = rows(db, Delivery, po_id=po.id, line_id=body.line_id)
        stages = {"PRODUCTION": 1, "DISPATCHED": 2, "IN_TRANSIT": 3, "DELIVERED": 4}
        if previous and stages[body.status] < stages[previous[-1].status]:
            fail("Supplier progress cannot move backwards")
        delivery = add(
            db,
            Delivery,
            project_id=project.id,
            po_id=po.id,
            line_id=body.line_id,
            status=body.status,
            data=body.data,
            actor_id=actor.user_id,
        )
        # DELIVERED is supplier-reported progress. Only an independent physical
        # receipt changes inventory or performance quantities.
        advance(project, "IN_EXECUTION")
        emit(
            db,
            actor,
            project,
            "delivery.updated",
            {"po_id": po.id, "delivery_id": delivery.id},
            [project.owner_org_id, project.contractor_org_id],
        )
        return serialize(delivery)

    return mutate(db, actor, project, "delivery.update", body, key, handler)


def receipt_projection(db, receipt):
    inspection = db.scalar(select(Inspection).filter_by(receipt_id=receipt.id))
    return {**serialize(receipt), "inspection": serialize(inspection) if inspection else None}


@router.get("/purchase-orders/{po_id}/receipts")
def order_receipts(po_id: str, db: Session = Depends(get_db), actor=Depends(current_actor)):
    po = load(db, PurchaseOrder, po_id)
    po_access(db, actor, po)
    return [receipt_projection(db, r) for r in rows(db, Receipt, po_id=po.id)]


@router.post("/purchase-orders/{po_id}/receipts")
def receive_goods(
    po_id: str,
    body: s.ReceiptCreate,
    db: Session = Depends(get_db),
    actor=Depends(current_actor),
    key: str = Header(alias="Idempotency-Key"),
):
    po = load(db, PurchaseOrder, po_id)
    project = po_access(db, actor, po, True)
    awarded_contractor(db, actor, project)

    def handler():
        executable_order(po)
        line = order_line(po, body.line_id)
        if (
            body.received_date > today()
            or body.received_date < po.released_at.astimezone(ZoneInfo("Asia/Kolkata")).date()
        ):
            fail("Physical receipt date must fall between PO release and today", 422)
        previous = rows(db, Receipt, po_id=po.id, line_id=body.line_id)
        if body.replacement_for:
            source = load(db, Receipt, body.replacement_for)
            inspection = db.scalar(select(Inspection).filter_by(receipt_id=source.id))
            if (
                source.po_id != po.id
                or source.line_id != body.line_id
                or inspection is None
                or inspection.rejected <= 0
            ):
                fail("Replacement must reference an inspected rejected receipt of the same PO line", 422)
            if source.received_date > body.received_date:
                fail("Replacement cannot predate its rejection source", 422)
            replacements = sum(
                (r.quantity for r in previous if r.data.get("replacement_for") == source.id), Decimal("0")
            )
            if replacements + body.quantity > inspection.rejected:
                fail("Replacement quantity exceeds its separate rejection obligation", 422)
        else:
            original = sum((r.quantity for r in previous if not r.data.get("replacement_for")), Decimal("0"))
            if original + body.quantity > Decimal(str(line["quantity"])):
                fail("Original received quantity exceeds the ordered quantity", 422)
        receipt = add(
            db,
            Receipt,
            project_id=project.id,
            po_id=po.id,
            line_id=body.line_id,
            quantity=body.quantity,
            received_date=body.received_date,
            data={
                "replacement_for": body.replacement_for,
                "tranche_id": body.line_id,
                "supplier_org_id": po.supplier_org_id,
            },
            actor_id=actor.user_id,
        )
        advance(project, "IN_EXECUTION")
        emit(
            db,
            actor,
            project,
            "receipt.recorded",
            {"po_id": po.id, "receipt_id": receipt.id},
            [po.supplier_org_id, project.owner_org_id],
        )
        return receipt_projection(db, receipt)

    return mutate(db, actor, project, "receipt.record", body, key, handler)


@router.post("/receipts/{receipt_id}/inspect")
def inspect_receipt(
    receipt_id: str,
    body: s.InspectionCreate,
    db: Session = Depends(get_db),
    actor=Depends(current_actor),
    key: str = Header(alias="Idempotency-Key"),
):
    receipt, project = resource(db, actor, Receipt, receipt_id, True)
    awarded_contractor(db, actor, project)

    def handler():
        if db.scalar(select(Inspection).filter_by(receipt_id=receipt.id)):
            fail("This receipt already has a final inspection")
        if body.accepted + body.rejected != receipt.quantity:
            fail("Final inspection must reconcile accepted + rejected with physically received quantity", 422)
        inspection = add(
            db,
            Inspection,
            project_id=project.id,
            receipt_id=receipt.id,
            accepted=body.accepted,
            rejected=body.rejected,
            data={"reason": body.reason, "finalized": True},
            actor_id=actor.user_id,
        )
        po = load(db, PurchaseOrder, receipt.po_id)
        metrics = performance_data(db, project, supplier_org_id=po.supplier_org_id)
        add(
            db,
            Note,
            project_id=project.id,
            resource_id=inspection.id,
            kind="PERFORMANCE_SNAPSHOT",
            org_id=po.supplier_org_id,
            data={
                "as_of": today().isoformat(),
                "evidence": metrics,
                "confidence": "simulated" if project.simulated else "recorded",
                "sample_count": sum(item["kpis"]["samples"]["receipts"] for item in metrics["suppliers"]),
            },
            actor_id=actor.user_id,
        )
        emit(
            db,
            actor,
            project,
            "inspection.finalized",
            {"inspection_id": inspection.id, "po_id": po.id},
            [po.supplier_org_id, project.owner_org_id],
        )
        return serialize(inspection)

    return mutate(db, actor, project, "inspection.finalize", body, key, handler)


def performance_data(db, project, supplier_org_id=None):
    grouped = defaultdict(list)
    for po in rows(db, PurchaseOrder, project_id=project.id):
        if (
            po.released_at is not None
            and po.status != "SUPERSEDED"
            and (supplier_org_id is None or supplier_org_id == po.supplier_org_id)
        ):
            grouped[po.supplier_org_id].append(po)
    output = []
    for org_id, pos in sorted(grouped.items()):
        tranches, receipts = [], []
        for po in pos:
            for tranche in po.data["tranches"]:
                tranches.append({**tranche, "id": po.id + ":" + tranche["id"]})
            for receipt in rows(db, Receipt, po_id=po.id):
                inspection = db.scalar(select(Inspection).filter_by(receipt_id=receipt.id))
                receipts.append(
                    {
                        "id": receipt.id,
                        "tranche_id": po.id + ":" + receipt.line_id,
                        "quantity": str(receipt.quantity),
                        "received_date": receipt.received_date.isoformat(),
                        "accepted": str(inspection.accepted) if inspection else "0",
                        "rejected": str(inspection.rejected) if inspection else "0",
                        "inspection_finalized": inspection is not None,
                        "replacement_for": receipt.data.get("replacement_for"),
                    }
                )
        kpis = decision.delivery_kpis(tranches, receipts, today())
        profile = db.scalar(select(Profile).filter_by(org_id=org_id, kind="supplier"))
        quoted = sum((Decimal(line["total"]) for po in pos for line in po.data["lines"]), Decimal("0"))
        final = sum((po.total for po in pos), Decimal("0"))
        price = decision.price_accuracy(quoted, final)
        reliability = decision.reliability_index(
            {
                "otd": kpis["otd"],
                "qar": kpis["qar"],
                "price_accuracy": price["raw"],
                "service": profile.data.get("service_score") if profile else None,
                "rating": profile.data.get("rating") if profile else None,
            }
        )
        output.append(
            {
                "org_id": org_id,
                "kpis": kpis,
                "price_accuracy": price,
                "reliability": reliability,
                "as_of": today().isoformat(),
                "evidence": {"po_ids": [po.id for po in pos], "receipt_ids": [r["id"] for r in receipts]},
                "confidence": "simulated" if project.simulated else "recorded",
            }
        )
    return {"project_id": project.id, "as_of": today().isoformat(), "simulated": project.simulated, "suppliers": output}


@router.get("/projects/{project_id}/performance")
def project_performance(project_id: str, db: Session = Depends(get_db), actor=Depends(current_actor)):
    project = project_access(db, actor, project_id)
    if actor.role == "contractor":
        awarded_contractor(db, actor, project)
    return performance_data(db, project, actor.org_id if actor.role == "supplier" else None)


def audit_projection(db, actor, project):
    records = rows(db, Audit, project_id=project.id)
    if actor.role == "supplier":
        records = [a for a in records if a.org_id == actor.org_id]
    elif actor.role == "customer":
        # Command audit contains raw inputs for reproducibility. Only the actor's
        # organization sees those inputs; shared milestone history is redacted.
        return [
            serialize(a)
            if a.org_id == actor.org_id
            else {
                "id": a.id,
                "created_at": a.created_at.isoformat(),
                "action": a.action,
                "actor_id": a.actor_id,
                "data": {"redacted": True},
            }
            for a in records
            if a.org_id == actor.org_id
            or a.action
            in {
                "boq.submitted",
                "boq.reviewed",
                "boq.review",
                "supplier.awarded",
                "purchase_order.released",
                "purchase_order.acknowledged",
                "delivery.updated",
                "receipt.recorded",
                "inspection.finalized",
                "schedule.changed",
            }
        ]
    elif actor.role == "contractor":
        awarded_contractor(db, actor, project)
    return [serialize(a) for a in records]


@router.get("/projects/{project_id}/audit")
def project_audit(project_id: str, db: Session = Depends(get_db), actor=Depends(current_actor)):
    project = project_access(db, actor, project_id)
    return audit_projection(db, actor, project)


def operations_metrics(db, project):
    runs = rows(db, DecisionRun, project_id=project.id)

    def rate(numerator, denominator, cohort):
        return {
            "numerator": numerator,
            "denominator": denominator,
            "percent": 100 * numerator / denominator if denominator else None,
            "cohort": cohort,
        }

    shortlists = [r for r in runs if r.kind == "SHORTLIST"]
    tenders = rows(db, Tender, project_id=project.id)
    bids = rows(db, Bid, project_id=project.id)
    ahps = [r for r in runs if r.kind == "AHP"]
    rankings = [r for r in runs if r.kind == "TOPSIS"]
    evaluations = [r for r in runs if r.kind == "TENDER"]
    awards = [a for a in rows(db, Award, project_id=project.id) if a.active]
    invitations = rows(db, Invitation, project_id=project.id, kind="contractor")
    schedule = latest(db, Schedule, project_id=project.id)
    dates = material_dates(schedule) if schedule else {}
    orders = [
        po
        for po in rows(db, PurchaseOrder, project_id=project.id)
        if po.status not in {"CLOSED", "CANCELLED", "SUPERSEDED"}
    ]
    tender_response = len({(b.tender_id, b.org_id) for b in bids})
    technical_pass = sum(len(r.data["result"]["rankings"]) for r in evaluations)
    technical_total = sum(len(r.data["inputs"]["bids"]) for r in evaluations)
    qualified = sum(len(r.data["result"]["rankings"]) for r in shortlists)
    applicants = sum(len(r.data["inputs"]["organizations"]) for r in shortlists)
    mandatory_by_tender = {
        t.id: {line["id"] for line in t.data.get("scope", []) if line.get("mandatory")} for t in tenders
    }
    scope_denominator = sum(len(mandatory_by_tender.get(b.tender_id, set())) for b in bids)
    scope_included = sum(
        sum(
            line.get("status") == "included" and line.get("line_id") in mandatory_by_tender.get(b.tender_id, set())
            for line in b.data.get("scope", [])
        )
        for b in bids
    )
    return {
        "qualification_rate": rate(
            qualified, applicants, "Every stored shortlist run; repeated versions count as separate observations"
        ),
        "bid_scope_completeness_rate": rate(
            scope_included,
            scope_denominator,
            "Mandatory included lines across submitted bid versions / baseline mandatory lines for those versions",
        ),
        "tender_response_rate": rate(
            tender_response, len(invitations), "Unique contractor response per tender round / invitation records"
        ),
        "technical_qualification_rate": rate(
            technical_pass, technical_total, "Evaluated bids across frozen evaluation versions"
        ),
        "supplier_eligibility_rate": rate(
            sum(len(r.data["result"]["rankings"]) for r in rankings),
            sum(len(r.data["result"]["rankings"]) + len(r.data["result"].get("excluded", [])) for r in rankings),
            "Alternative observations across frozen TOPSIS versions",
        ),
        "ahp_consistency_pass_rate": rate(
            sum(r.data["result"]["acceptable"] for r in ahps),
            len(ahps),
            "All calculated AHP versions, including inconsistent judgments",
        ),
        "override_rate": rate(
            sum(bool(a.data.get("non_top")) for a in awards), len(awards), "Active contractor and supplier awards"
        ),
        "cost_variance_remaining": str(available_budget(project)),
        "active_supplier_count": len({a.org_id for a in awards if a.kind == "supplier"}),
        "coordination_cost": str(
            sum(
                (
                    Decimal(str(p.data["result"]["coordination_cost"]))
                    for p in rows(db, Portfolio, project_id=project.id)
                    if p.status == "APPROVED"
                ),
                Decimal(0),
            )
        ),
        "material_procurement_slack": [{"line_id": k, "slack": v.get("slack")} for k, v in dates.items()],
        "overdue_release_line_count": sum(
            po.status == "DRAFT"
            and any(
                date.fromisoformat(line["procurement_dates"]["latest_release"]) < today() for line in po.data["lines"]
            )
            for po in orders
        ),
        "decision_lead_times_days": [
            {
                "award_id": a.id,
                "days": (a.created_at - project.created_at).total_seconds() / 86400,
                "basis": "Project record creation to recorded award; not participant task timing",
            }
            for a in awards
        ],
        "disclosure": "Observed workflow cohorts only; zero denominators are unmeasured. Repeated decision versions are disclosed, never treated as new organizations.",
    }


def report_data(db, actor, project, family):
    if family not in REPORTS:
        fail("Unknown report family", 404)
    if family in CONFIDENTIAL_REPORTS:
        staff(db, actor, project)
    elif actor.role == "contractor":
        awarded_contractor(db, actor, project)
    elif actor.role == "supplier" and family not in {"brief", "awards", "purchase-orders", "schedule", "performance"}:
        fail("This report is not part of the supplier's relationship", 403)
    content = None
    if family == "brief":
        content = project_summary(db, actor, project)
    elif family == "shortlist":
        content = [serialize(r) for r in rows(db, DecisionRun, project_id=project.id, kind="SHORTLIST")]
    elif family in {"scope", "contractor-ranking"}:
        content = [serialize(r) for r in rows(db, DecisionRun, project_id=project.id, kind="TENDER")]
    elif family == "boq":
        content = [serialize(b) for b in rows(db, Boq, project_id=project.id)]
    elif family == "quotes":
        eligibility = {
            item["id"]: item
            for rfq in rows(db, Rfq, project_id=project.id)
            for item in quote_cohort(db, project, rfq)["results"]
        }
        content = [
            {
                **named(db, q),
                "eligibility": eligibility.get(q.id, {"eligible": False, "reason": "Historical quote version"}),
            }
            for q in rows(db, Quote, project_id=project.id)
        ]
    elif family in {"ahp", "topsis"}:
        content = [serialize(r) for r in rows(db, DecisionRun, project_id=project.id, kind=family.upper())]
    elif family == "portfolio":
        content = [portfolio_projection(p, actor) for p in rows(db, Portfolio, project_id=project.id)]
    elif family == "awards":
        content = [
            {
                **named(db, a),
                "negotiation_history": [
                    serialize(n)
                    for n in rows(db, Note, project_id=project.id, kind="NEGOTIATION")
                    if n.org_id == a.org_id
                ]
                if actor.role in {"admin", "contractor", "supplier"}
                else [],
            }
            for a in rows(db, Award, project_id=project.id)
            if actor.role != "supplier" or a.org_id == actor.org_id
        ]
    elif family == "purchase-orders":
        content = [
            serialize(po)
            for po in rows(db, PurchaseOrder, project_id=project.id)
            if actor.role != "supplier" or (po.supplier_org_id == actor.org_id and po.released_at is not None)
        ]
    elif family == "schedule":
        content = project_schedule(project.id, db, actor)
    elif family == "budget":
        provisional = [
            a.data.get("provisional_materials")
            for a in rows(db, Award, project_id=project.id, kind="contractor")
            if a.active
        ]
        content = {
            "budget": str(project.budget),
            "fee": str(project.fee),
            "works": str(project.works),
            "contingency": str(project.contingency),
            "reserved_material_commitments": str(project.reserved),
            "available_procurement_budget": str(available_budget(project)),
            "effective_cost": str(project.fee + project.works + project.reserved),
            "provisional_materials_comparison_only": provisional,
            "released_purchase_value": str(
                sum(
                    (
                        po.total
                        for po in rows(db, PurchaseOrder, project_id=project.id)
                        if po.released_at is not None and po.status != "SUPERSEDED"
                    ),
                    Decimal("0"),
                )
            ),
            "disclosure": "Final supplier commitments replace provisional materials; approved reservations are counted once",
        }
    elif family == "performance":
        content = performance_data(db, project, actor.org_id if actor.role == "supplier" else None)
    elif family == "operations":
        content = operations_metrics(db, project)
    elif family == "study":
        from app.modules import study

        runs = rows(db, DecisionRun, project_id=project.id)
        by_id = {run.id: run for run in runs}
        shortlist = next((run for run in runs if run.kind == "SHORTLIST"), None)
        content = []
        for run in runs:
            if run.kind == "TENDER":
                result = study.study_tender(serialize(run), serialize(shortlist) if shortlist else None)
                content.append({"id": run.id, "kind": "CONTRACTOR_COMPARISON", "data": result})
            elif run.kind == "TOPSIS":
                ahp = by_id.get(run.data["inputs"].get("ahp_run_id"))
                result = study.study_topsis(serialize(run), serialize(ahp) if ahp else None)
                content.append({"id": run.id, "kind": "SUPPLIER_SENSITIVITY", "data": result})
        for portfolio in rows(db, Portfolio, project_id=project.id):
            inputs = portfolio.data.get("study_inputs")
            if inputs:
                constraints = {
                    **inputs["constraints"],
                    "portfolio_id": portfolio.id,
                    "input_hash": portfolio.data["study_input_hash"],
                }
                content.append(
                    {
                        "id": portfolio.id,
                        "kind": "ALLOCATION_COMPARISON",
                        "data": study.study_portfolio(inputs["offers"], constraints),
                    }
                )
            else:
                content.append(
                    {
                        "id": portfolio.id,
                        "kind": "ALLOCATION_COMPARISON",
                        "data": {
                            "status": "NOT_AVAILABLE",
                            "reason": "Historical portfolio predates frozen study constraints",
                        },
                    }
                )
        for schedule in rows(db, Schedule, project_id=project.id):
            content.append(
                {"id": schedule.id, "kind": "SCHEDULING_COMPARISON", "data": study.study_schedule(serialize(schedule))}
            )
    return {
        "project_id": project.id,
        "project_name": project.name,
        "project_revision": project.revision,
        "family": family,
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "as_of": today().isoformat(),
        "algorithm_version": ALGORITHM,
        "simulated": project.simulated,
        "disclaimer": "Simulated academic case; these results do not establish verified savings or field performance"
        if project.simulated
        else "",
        "content": content,
    }


def csv_cell(value):
    text = str(value)
    if text.lstrip().startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + text
    return text


def csv_response(snapshot):
    return Response(
        content=snapshot["csv"],
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="procureplan-{snapshot["family"]}-{snapshot["snapshot_id"]}.csv"',
            "Cache-Control": "private, no-store",
            "X-Report-Snapshot-ID": snapshot["snapshot_id"],
        },
    )


@router.get("/projects/{project_id}/reports/{family}.csv")
def export_report(project_id: str, family: str, db: Session = Depends(get_db), actor=Depends(current_actor)):
    import json

    project = project_access(db, actor, project_id)
    project = db.scalar(
        select(Project)
        .where(Project.id == project.id)
        .with_for_update(read=True)
        .execution_options(populate_existing=True)
    )
    report = report_data(db, actor, project, family)
    snapshot_id = str(uuid4())
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(
        [
            "snapshot_id",
            "project_id",
            "project_revision",
            "family",
            "exported_at",
            "simulated",
            "disclaimer",
            "record_json",
        ]
    )
    content = report["content"] if isinstance(report["content"], list) else [report["content"]]
    for record in content:
        writer.writerow(
            [
                csv_cell(cell)
                for cell in [
                    snapshot_id,
                    project.id,
                    project.revision,
                    family,
                    report["exported_at"],
                    project.simulated,
                    report["disclaimer"],
                    json.dumps(serialize(record), ensure_ascii=False, sort_keys=True),
                ]
            ]
        )
    snapshot = {"snapshot_id": snapshot_id, "family": family, "report": report, "csv": output.getvalue()}
    db.add(
        Note(
            id=snapshot_id,
            project_id=project.id,
            resource_id=project.id,
            kind="REPORT_SNAPSHOT",
            org_id=actor.org_id,
            data=snapshot,
            actor_id=actor.user_id,
        )
    )
    db.add(
        Audit(
            project_id=project.id,
            actor_id=actor.user_id,
            org_id=actor.org_id,
            action="report.exported",
            data={
                "snapshot_id": snapshot_id,
                "family": family,
                "project_revision": project.revision,
                "sha256": decision.snapshot_hash(report),
            },
        )
    )
    db.commit()
    return csv_response(snapshot)


@router.get("/projects/{project_id}/exports")
def previous_exports(project_id: str, db: Session = Depends(get_db), actor=Depends(current_actor)):
    project_access(db, actor, project_id)
    return [
        {
            "id": note.id,
            "family": note.data["family"],
            "created_at": note.created_at.isoformat(),
            "project_revision": note.data["report"]["project_revision"],
        }
        for note in rows(db, Note, project_id=project_id, kind="REPORT_SNAPSHOT", org_id=actor.org_id)
    ]


@router.get("/exports/{snapshot_id}")
def frozen_export(snapshot_id: str, db: Session = Depends(get_db), actor=Depends(current_actor)):
    note = load(db, Note, snapshot_id)
    project = project_access(db, actor, note.project_id)
    if note.kind != "REPORT_SNAPSHOT" or note.org_id != actor.org_id:
        fail("Export unavailable", 404)
    # Reapply current authority; prior authorship never bypasses a revoked award.
    report_data(db, actor, project, note.data["family"])
    return csv_response(note.data)


@router.get("/projects/{project_id}/reports/{family}")
def get_report(project_id: str, family: str, db: Session = Depends(get_db), actor=Depends(current_actor)):
    project = project_access(db, actor, project_id)
    return report_data(db, actor, project, family)
