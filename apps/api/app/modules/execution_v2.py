"""Awarded V2 project execution. All records are simulated and project scoped."""

from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_CEILING
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from app.core.commands import command, emit, serialize
from app.core.db import get_db
from app.core.security import buyer, current_actor, require_role, v2_project_access
from app.decision.common import DecisionError
from app.decision.schedule import delivery_variance_days, schedule_dag
from app.models import (
    Organization, Project, Schedule, V2ActivityProgress, V2Award, V2Bid, V2Bom, V2Category, V2ContractorCapability,
    V2DeliveryUpdate, V2Equipment, V2ExecutionPlan, V2Inspection, V2Milestone, V2Order,
    V2ProjectConfig, V2Receipt, V2SupplierOffer, V2SupplierResponse,
)
from app.v2_schedule_templates import (
    DEFAULT_ANNUAL_HOLDING_RATE, DEFAULT_APPROVAL_DAYS, DEFAULT_SAFETY_DAYS,
    DEFAULT_STAGING_DAYS, TEMPLATE_VERSION, build_solar_activities,
)

router = APIRouter(prefix="/api/v1/v2/projects/{project_id}/execution", tags=["V2 execution"])
orders_router = APIRouter(prefix="/api/v1/v2", tags=["V2 supplier orders"])
ZERO = Decimal("0")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PlanCreate(Strict):
    notes: str = Field(min_length=5, max_length=3000)
    line_notes: dict[str, str] = Field(default_factory=dict)
    expected_revision: int = Field(ge=1)


class Revision(Strict):
    expected_revision: int = Field(ge=1)


class ActivityInput(Strict):
    id: str = Field(min_length=1, max_length=50)
    name: str = Field(min_length=3, max_length=160)
    duration: int = Field(ge=0, le=3650)
    predecessors: list[str] = Field(default_factory=list)
    material_line_ids: list[str] = Field(default_factory=list)


class ScheduleCreate(Strict):
    activities: list[ActivityInput] = Field(min_length=1, max_length=100)
    staging_days: int = Field(default=2, ge=0, le=90)
    safety_days: int = Field(default=3, ge=0, le=90)
    approval_days: int = Field(default=2, ge=0, le=90)
    annual_holding_rate: Decimal = Field(default=Decimal(DEFAULT_ANNUAL_HOLDING_RATE), ge=0, le=1)
    reason: str = Field(default="", max_length=1000)
    expected_revision: int = Field(ge=1)


class DeliveryCreate(Strict):
    line_id: str
    status: str
    quantity: Decimal = Field(gt=0)
    expected_date: date
    actual_date: date | None = None
    note: str = Field(default="", max_length=1000)
    expected_revision: int = Field(ge=1)


class ReceiptCreate(Strict):
    line_id: str
    quantity: Decimal = Field(gt=0)
    received_date: date
    expected_revision: int = Field(ge=1)


class InspectionCreate(Strict):
    accepted: Decimal = Field(ge=0)
    rejected: Decimal = Field(ge=0)
    note: str = Field(default="", max_length=1000)
    expected_revision: int = Field(ge=1)


class MilestoneCreate(Strict):
    activity_id: str
    completed_date: date
    note: str = Field(default="", max_length=1000)
    expected_revision: int = Field(ge=1)


class ActivityProgressCreate(Strict):
    actual_start_date: date
    progress_pct: Decimal = Field(ge=0, le=100)
    note: str = Field(default="", max_length=1000)
    expected_revision: int = Field(ge=1)


def fail(status, message):
    raise HTTPException(status, message)


def uuid(value):
    try:
        return str(UUID(value))
    except (TypeError, ValueError):
        fail(404, "Resource unavailable")


def scope(db, actor, project_id):
    project = v2_project_access(db, actor, project_id)
    award = db.scalar(select(V2Award).where(V2Award.project_id == project.id, V2Award.active.is_(True)))
    if not award or actor.role not in {"customer", "contractor"}:
        fail(404, "Execution unavailable")
    if actor.role == "contractor" and actor.org_id != award.org_id:
        fail(404, "Execution unavailable")
    return project, award


def contractor(actor, award):
    require_role(actor, "contractor")
    if actor.org_id != award.org_id:
        fail(404, "Execution unavailable")


def plan_for(db, project):
    return db.scalar(select(V2ExecutionPlan).where(V2ExecutionPlan.project_id == project.id)
                     .order_by(V2ExecutionPlan.version.desc()).limit(1))


def approved_plan(db, project):
    plan = plan_for(db, project)
    if not plan or plan.status != "APPROVED":
        fail(409, "Customer approval of the engineering BOQ is required")
    return plan


def schedule_for(db, project):
    return db.scalar(select(Schedule).where(Schedule.project_id == project.id)
                     .order_by(Schedule.version.desc()).limit(1))


def project_day() -> date:
    """The project planning calendar is Asia/Kolkata, in whole calendar days."""
    return datetime.now(ZoneInfo("Asia/Kolkata")).date()


def create_provisional_schedule(db, project, award, actor):
    """Create the award-time forecast in the caller's award transaction.

    This is deliberately distinct from an approved engineering schedule and
    cannot authorize preparing or releasing a purchase order.
    """
    config = db.scalar(select(V2ProjectConfig).where(V2ProjectConfig.project_id == project.id))
    category = db.get(V2Category, config.category_id)
    capability = db.scalar(select(V2ContractorCapability).where(
        V2ContractorCapability.org_id == award.org_id,
        V2ContractorCapability.category_id == category.id))
    selected = []
    for item in award.data["selected"]:
        offer = db.get(V2SupplierOffer, item["offer_id"])
        equipment = db.get(V2Equipment, offer.equipment_id)
        selected.append({**item, "group_name": equipment.group_name,
                         "lead_days": offer.lead_days})
    activities = build_solar_activities(
        selected, typical_min_days=category.typical_min_days,
        typical_max_days=category.typical_max_days,
        min_ac_mw=category.min_ac_mw, max_ac_mw=category.max_ac_mw,
        duration_factor=capability.duration_factor if capability else Decimal("1"),
        capacity_ac_mw=project.capacity_ac,
        staging_days=DEFAULT_STAGING_DAYS, safety_days=DEFAULT_SAFETY_DAYS,
        approval_days=DEFAULT_APPROVAL_DAYS,
    )
    result = schedule_dag(activities, project.start_date, project_day(), project.target_date,
                          enforce_material_readiness=True,
                          annual_holding_rate=DEFAULT_ANNUAL_HOLDING_RATE)
    previous = schedule_for(db, project)
    row = Schedule(project_id=project.id, version=(previous.version + 1) if previous else 1,
                   data={"status": "PROVISIONAL", "source_award_id": award.id,
                         "plan_id": None, "inputs": activities, "result": result,
                         "assumptions": {"template_version": TEMPLATE_VERSION,
                                         "category_id": category.external_id,
                                         "capacity_ac_mw": str(project.capacity_ac),
                                         "category_typical_min_days": category.typical_min_days,
                                         "category_typical_max_days": category.typical_max_days,
                                         "category_min_ac_mw": str(category.min_ac_mw),
                                         "category_max_ac_mw": str(category.max_ac_mw),
                                         "contractor_duration_factor": str(capability.duration_factor) if capability else "1",
                                         "calendar": "CALENDAR_DAYS", "timezone": "Asia/Kolkata",
                                         "staging_days": DEFAULT_STAGING_DAYS,
                                         "safety_days": DEFAULT_SAFETY_DAYS,
                                         "approval_days": DEFAULT_APPROVAL_DAYS,
                                         "annual_holding_rate": DEFAULT_ANNUAL_HOLDING_RATE,
                                         "pending_prerequisites": ["Engineering BOQ approval", "Customer PO release"],
                                         "supplier_dates": "Confirmed quotations; no delivery commitment until PO release"},
                         "simulated": True}, actor_id=actor.user_id)
    db.add(row)
    db.flush()
    return row


def live_forecast_inputs(db, project, activities):
    """Overlay immutable PO terms with latest delivery and progress evidence."""
    released = list(db.scalars(select(V2Order).where(
        V2Order.project_id == project.id, V2Order.released_at.is_not(None))))
    order_lines = {line["line_id"]: (order, line)
                   for order in released for line in order.data["lines"]}
    latest_delivery = {row.line_id: row for row in db.scalars(select(V2DeliveryUpdate).where(
        V2DeliveryUpdate.project_id == project.id).order_by(V2DeliveryUpdate.created_at))}
    latest_progress = {row.activity_id: row for row in db.scalars(select(V2ActivityProgress).where(
        V2ActivityProgress.project_id == project.id).order_by(V2ActivityProgress.version))}
    completed = {row.activity_id: row for row in db.scalars(select(V2Milestone).where(
        V2Milestone.project_id == project.id))}
    receipts = list(db.scalars(select(V2Receipt).where(V2Receipt.project_id == project.id)))
    accepted_receipt_ids = {row.receipt_id for row in db.scalars(select(V2Inspection).where(
        V2Inspection.project_id == project.id)) if row.accepted > 0}
    commitments, uncertainties, forecast_late, forecast_activities = [], [], [], []
    for activity in activities:
        row = {**activity, "materials": [dict(material) for material in activity["materials"]]}
        progress = latest_progress.get(row["id"])
        milestone = completed.get(row["id"])
        if milestone:
            row["completed_on"] = milestone.completed_date.isoformat()
            if progress and progress.actual_start_date:
                row["actual_start"] = progress.actual_start_date.isoformat()
            row["remaining_duration"] = 0
        elif progress and progress.progress_pct > 0:
            remaining = Decimal(row["duration"]) * (Decimal(100) - progress.progress_pct) / Decimal(100)
            row["remaining_duration"] = max(1, int(remaining.to_integral_value(rounding=ROUND_CEILING)))
            row["recorded_progress_pct"] = str(progress.progress_pct)
        for material in row["materials"]:
            line_id = material["id"]
            if line_id not in order_lines:
                continue
            order, line = order_lines[line_id]
            committed = line["delivery_date"]
            update = latest_delivery.get(line_id)
            accepted = line_totals(db, order, line_id)["accepted"]
            complete_receipt = accepted >= Decimal(line["quantity"])
            released_on = order.released_at.astimezone(ZoneInfo("Asia/Kolkata")).date().isoformat()
            material.update({"released": True, "released_on": released_on,
                             "committed_arrival": committed, "accepted_full": complete_receipt})
            commitments.append({"material_id": line_id, "promised_arrival": committed,
                                "released_date": released_on})
            if complete_receipt:
                received_on = max((receipt.received_date for receipt in receipts
                                   if receipt.id in accepted_receipt_ids and
                                   receipt.order_id == order.id and receipt.line_id == line_id),
                                  default=project_day())
                material["actual_arrival"] = received_on.isoformat()
                material["earliest_arrival"] = received_on.isoformat()
                material["staging"] = 0
            else:
                forecast = update.expected_date.isoformat() if update else committed
                material["earliest_arrival"] = forecast
                if update and forecast > committed:
                    forecast_late.append({"code": "SUPPLIER_FORECAST_AFTER_COMMITMENT",
                                          "material_id": line_id,
                                          "committed_delivery_date": committed,
                                          "forecast_delivery_date": forecast,
                                          "days_late": (date.fromisoformat(forecast) - date.fromisoformat(committed)).days})
                if (update and update.status == "DELIVERED") or forecast < project_day().isoformat():
                    uncertainties.append({"material_id": line_id,
                                          "reason": "Outstanding quantity has no current complete-delivery date"})
        forecast_activities.append(row)
    return forecast_activities, commitments, uncertainties, forecast_late


def selected_lines(award):
    return {row["line_id"]: row for row in award.data["selected"]}


def order_for(db, project, order_id):
    row = db.get(V2Order, uuid(order_id))
    if not row or row.project_id != project.id:
        fail(404, "Order unavailable")
    return row


def line_for(order, line_id):
    row = next((line for line in order.data["lines"] if line["line_id"] == line_id), None)
    if not row:
        fail(404, "Order line unavailable")
    return row


def line_totals(db, order, line_id):
    delivered = db.scalar(select(func.coalesce(func.sum(V2DeliveryUpdate.quantity), 0)).where(
        V2DeliveryUpdate.order_id == order.id, V2DeliveryUpdate.line_id == line_id,
        V2DeliveryUpdate.status == "DELIVERED")) or ZERO
    received = db.scalar(select(func.coalesce(func.sum(V2Receipt.quantity), 0)).where(
        V2Receipt.order_id == order.id, V2Receipt.line_id == line_id)) or ZERO
    inspected = db.execute(select(func.coalesce(func.sum(V2Inspection.accepted), 0),
                                  func.coalesce(func.sum(V2Inspection.rejected), 0))
                           .join(V2Receipt, V2Receipt.id == V2Inspection.receipt_id)
                           .where(V2Receipt.order_id == order.id, V2Receipt.line_id == line_id)).one()
    return {"delivered": Decimal(delivered), "received": Decimal(received),
            "accepted": Decimal(inspected[0]), "rejected": Decimal(inspected[1])}


def order_view(db, row):
    org = db.get(Organization, row.supplier_org_id)
    lines = []
    for line in row.data["lines"]:
        totals = line_totals(db, row, line["line_id"])
        lines.append({**line, **{key: str(value) for key, value in totals.items()},
                      "remaining": str(max(ZERO, Decimal(line["quantity"]) - totals["accepted"]))})
    return {"id": row.id, "status": row.status, "supplier_name": org.name,
            "supplier_org_id": row.supplier_org_id, "total_inr": str(row.total),
            "released_at": serialize(row.released_at), "created_at": serialize(row.created_at),
            "lines": lines, "simulated": True}


@router.get("")
def execution(project_id: str, db=Depends(get_db), actor=Depends(current_actor)):
    project, award = scope(db, actor, project_id)
    plan = plan_for(db, project)
    schedule = schedule_for(db, project)
    orders = list(db.scalars(select(V2Order).where(V2Order.project_id == project.id)
                            .order_by(V2Order.created_at)))
    deliveries = list(db.scalars(select(V2DeliveryUpdate).where(V2DeliveryUpdate.project_id == project.id)
                                 .order_by(V2DeliveryUpdate.created_at)))
    delivery_variances = {}
    for item in award.data["selected"]:
        full_deliveries = [row for row in deliveries if row.line_id == item["line_id"]
                           and row.status == "DELIVERED" and row.actual_date is not None]
        delivered_qty = sum((row.quantity for row in full_deliveries), ZERO)
        delivery_variances[item["line_id"]] = (
            delivery_variance_days(item["delivery_date"], full_deliveries[-1].actual_date)
            if full_deliveries and delivered_qty >= Decimal(item["quantity"]) else None
        )
    receipts = list(db.scalars(select(V2Receipt).where(V2Receipt.project_id == project.id)
                               .order_by(V2Receipt.created_at)))
    inspections = list(db.scalars(select(V2Inspection).where(V2Inspection.project_id == project.id)
                                  .order_by(V2Inspection.created_at)))
    milestones = list(db.scalars(select(V2Milestone).where(V2Milestone.project_id == project.id)
                                 .order_by(V2Milestone.created_at)))
    recorded_progress = list(db.scalars(select(V2ActivityProgress).where(
        V2ActivityProgress.project_id == project.id).order_by(V2ActivityProgress.version)))
    latest_progress = {row.activity_id: row for row in recorded_progress}
    finished = {row.activity_id: row for row in milestones}
    activity_progress = {
        activity["id"]: {"activity_id": activity["id"],
                         "actual_start_date": latest_progress[activity["id"]].actual_start_date
                         if activity["id"] in latest_progress else None,
                         "actual_finish_date": finished[activity["id"]].completed_date
                         if activity["id"] in finished else None,
                         "progress_pct": "100" if activity["id"] in finished else
                         str(latest_progress[activity["id"]].progress_pct)
                         if activity["id"] in latest_progress else "0",
                         "recorded_version": latest_progress[activity["id"]].version
                         if activity["id"] in latest_progress else None,
                         "source_schedule_id": latest_progress[activity["id"]].schedule_id
                         if activity["id"] in latest_progress else None}
        for activity in schedule.data["inputs"]
    } if schedule else {}
    versions = list(db.scalars(select(Schedule).where(Schedule.project_id == project.id)
                               .order_by(Schedule.version)))
    baseline_schedule = next((row for row in versions if row.data.get("plan_id")), None)
    forecast_events = [*deliveries, *receipts, *inspections, *milestones, *recorded_progress]
    forecast_stale = bool(schedule and any(row.created_at > schedule.created_at
                                           for row in forecast_events))
    bid = db.get(V2Bid, award.bid_id)
    return {"project": {"id": project.id, "name": project.name, "status": project.status,
                         "revision": project.revision, "start_date": project.start_date,
                         "target_date": project.target_date, "simulated": True},
            "award": {"id": award.id, "contractor_name": db.get(Organization, award.org_id).name,
                      "amount_inr": str(bid.total),
                      "selected": [{**item, "equipment_name": db.get(V2Equipment, db.get(
                          V2SupplierOffer, item["offer_id"]).equipment_id).name}
                                   for item in award.data["selected"]]},
            "plan": serialize(plan) if plan else None,
            "schedule": serialize(schedule) if schedule else None,
            "baseline_schedule": serialize(baseline_schedule) if baseline_schedule else None,
            "forecast_stale": forecast_stale,
            "schedule_versions": [{"id": row.id, "version": row.version,
                                   "status": row.data.get("status", "APPROVED"),
                                   "created_at": serialize(row.created_at),
                                   "forecast_completion_date": row.data["result"].get("completion_date")}
                                  for row in versions],
            "progress": {"completed_activities": len(milestones),
                         "total_activities": len(schedule.data["inputs"]) if schedule else 0,
                         "actual_start_date": min((row.actual_start_date for row in recorded_progress
                                                   if row.actual_start_date is not None),
                                                  default=None),
                         "forecast_completion_date": schedule.data["result"]["completion_date"] if schedule else None},
            "activity_progress": serialize(activity_progress),
            "orders": [order_view(db, row) for row in orders],
            "deliveries": [serialize(row) for row in deliveries],
            "delivery_variances": delivery_variances,
            "receipts": [serialize(row) for row in receipts],
            "inspections": [serialize(row) for row in inspections],
            "milestones": [serialize(row) for row in milestones]}


@router.post("/plan")
def create_plan(project_id: str, body: PlanCreate, key: str = Header(alias="Idempotency-Key"),
                db=Depends(get_db), actor=Depends(current_actor)):
    project, award = scope(db, actor, project_id)
    contractor(actor, award)

    def handler():
        old = plan_for(db, project)
        if old and old.status == "APPROVED":
            fail(409, "The approved engineering BOQ is frozen")
        bid = db.get(V2Bid, award.bid_id)
        source = db.get(V2Bom, bid.proposal_bom_id)
        source_lines = {line["id"]: line for line in source.data["lines"]}
        selected = selected_lines(award)
        if set(body.line_notes) - set(selected):
            fail(422, "Engineering notes include an unknown material line")
        lines = []
        for line_id, item in selected.items():
            baseline = source_lines[line_id]
            lines.append({**item, "required_by": baseline.get("required_by"),
                          "engineering_note": body.line_notes.get(line_id, "")})
        row = V2ExecutionPlan(project_id=project.id, award_id=award.id,
                              version=(old.version + 1) if old else 1, status="DRAFT",
                              data={"source_bid_id": bid.id, "source_bom_id": source.id,
                                    "notes": body.notes, "lines": lines, "simulated": True},
                              actor_id=actor.user_id)
        db.add(row)
        db.flush()
        emit(db, actor, project, "v2.engineering.submitted", {"plan_id": row.id},
             [project.owner_org_id], f"/marketplace/projects/{project.id}/execution")
        return {"plan_id": row.id, "version": row.version, "status": row.status}

    return command(db, actor, project, "v2.engineering.submit", body.model_dump(mode="json"),
                   key, body.expected_revision, handler)


@router.post("/plan/{plan_id}/approve")
def approve_plan(project_id: str, plan_id: str, body: Revision,
                 key: str = Header(alias="Idempotency-Key"), db=Depends(get_db), actor=Depends(current_actor)):
    project, award = scope(db, actor, project_id)
    buyer(actor, project)

    def handler():
        plan = plan_for(db, project)
        if not plan or plan.id != uuid(plan_id) or plan.status != "DRAFT":
            fail(409, "Only the latest submitted engineering BOQ can be approved")
        if plan.award_id != award.id:
            fail(409, "Engineering BOQ does not match the current award")
        plan.status = "APPROVED"
        plan.approved_by = actor.user_id
        plan.approved_at = datetime.now(timezone.utc)
        emit(db, actor, project, "v2.engineering.approved", {"plan_id": plan.id},
             [award.org_id], f"/marketplace/projects/{project.id}/execution")
        return {"plan_id": plan.id, "status": plan.status}

    return command(db, actor, project, "v2.engineering.approve", body.model_dump(),
                   key, body.expected_revision, handler)


@router.post("/schedule")
def create_schedule(project_id: str, body: ScheduleCreate, key: str = Header(alias="Idempotency-Key"),
                    db=Depends(get_db), actor=Depends(current_actor)):
    project, award = scope(db, actor, project_id)
    contractor(actor, award)

    def handler():
        plan = approved_plan(db, project)
        has_released_order = bool(db.scalar(select(V2Order.id).where(
            V2Order.project_id == project.id, V2Order.released_at.is_not(None))))
        progress_ids = set(db.scalars(select(V2ActivityProgress.activity_id).where(
            V2ActivityProgress.project_id == project.id)))
        milestone_ids = set(db.scalars(select(V2Milestone.activity_id).where(
            V2Milestone.project_id == project.id)))
        if (progress_ids | milestone_ids) - {activity.id for activity in body.activities}:
            fail(409, "Activities with recorded progress or completion must remain in the revised schedule")
        if (has_released_order or progress_ids or milestone_ids) and len(body.reason.strip()) < 5:
            fail(422, "Explain the forecast revision after execution or PO release")
        lines = {row["line_id"]: row for row in plan.data["lines"]}
        material_ids = [line_id for activity in body.activities for line_id in activity.material_line_ids]
        if Counter(material_ids) != Counter(lines.keys()):
            fail(422, "Assign every approved material line to exactly one schedule activity")
        activities = []
        for activity in body.activities:
            materials = []
            for line_id in activity.material_line_ids:
                offer = db.get(V2SupplierOffer, lines[line_id]["offer_id"])
                materials.append({"id": line_id, "lead": offer.lead_days,
                                  "staging": body.staging_days, "safety": body.safety_days,
                                  "approval": body.approval_days,
                                  "earliest_arrival": lines[line_id].get("delivery_date"),
                                  "value_inr": lines[line_id]["line_total_inr"]})
            activities.append({"id": activity.id, "name": activity.name,
                               "duration": activity.duration, "predecessors": activity.predecessors,
                               "materials": materials})
        activities, commitments, uncertainties, forecast_late = live_forecast_inputs(db, project, activities)
        try:
            result = schedule_dag(activities, project.start_date, project_day(), project.target_date,
                                  released_commitments=commitments,
                                  enforce_material_readiness=True,
                                  annual_holding_rate=body.annual_holding_rate)
        except DecisionError as exc:
            fail(422, str(exc))
        result["alerts"].extend(forecast_late)
        result["planning_uncertainties"] = uncertainties
        previous = schedule_for(db, project)
        row = Schedule(project_id=project.id, version=(previous.version + 1) if previous else 1,
                       data={"status": "APPROVED", "source_award_id": award.id,
                             "inputs": activities, "result": result, "plan_id": plan.id,
                             "reason": body.reason.strip(),
                             "assumptions": {"calendar": "CALENDAR_DAYS", "timezone": "Asia/Kolkata",
                                             "staging_days": body.staging_days,
                                             "safety_days": body.safety_days,
                                             "approval_days": body.approval_days,
                                             "annual_holding_rate": str(body.annual_holding_rate),
                                             "supplier_dates": "Confirmed quotations; PO dates are frozen on release"},
                             "simulated": True}, actor_id=actor.user_id)
        db.add(row)
        project.status = "IN_EXECUTION"
        db.flush()
        emit(db, actor, project, "v2.schedule.created", {"schedule_id": row.id,
             "reason": body.reason.strip(), "target_variance": result["target_variance"]},
             [project.owner_org_id], f"/marketplace/projects/{project.id}/execution")
        if previous:
            prior_materials = {item["id"]: item for item in
                               previous.data.get("result", {}).get("material_requirements", [])}
            current_materials = {item["id"]: item for item in result["material_requirements"]}
            for order in db.scalars(select(V2Order).where(V2Order.project_id == project.id,
                                                       V2Order.status.in_(("RELEASED", "IN_DELIVERY")))):
                changed = []
                for item in order.data["lines"]:
                    line_id = item["line_id"]
                    before, after = prior_materials.get(line_id), current_materials.get(line_id)
                    if not before or not after:
                        continue
                    date_fields = ("required_on_site", "planned_delivery_date", "forecast_delivery_date")
                    if any(before.get(field) != after.get(field) for field in date_fields):
                        changed.append({"line_id": line_id,
                                        "required_on_site": after.get("required_on_site"),
                                        "forecast_delivery_date": after.get("forecast_delivery_date")})
                if changed:
                    emit(db, actor, project, "v2.delivery.forecast.changed",
                         {"order_id": order.id, "schedule_id": row.id, "lines": changed,
                          "released_terms_unchanged": True}, [order.supplier_org_id],
                         f"/marketplace/orders/{order.id}")
        return {"schedule_id": row.id, "version": row.version, "result": result}

    return command(db, actor, project, "v2.schedule.create", body.model_dump(mode="json"),
                   key, body.expected_revision, handler)


@router.post("/orders/prepare")
def prepare_orders(project_id: str, body: Revision, key: str = Header(alias="Idempotency-Key"),
                   db=Depends(get_db), actor=Depends(current_actor)):
    project, award = scope(db, actor, project_id)
    contractor(actor, award)

    def handler():
        plan = approved_plan(db, project)
        schedule = schedule_for(db, project)
        if not schedule or schedule.data.get("plan_id") != plan.id:
            fail(409, "Create the current project and material schedule first")
        if db.scalar(select(V2Order.id).where(V2Order.project_id == project.id)):
            fail(409, "Orders have already been prepared")
        requirements = {row["id"]: row for row in schedule.data["result"]["material_requirements"]}
        groups = defaultdict(list)
        for item in plan.data["lines"]:
            groups[item["supplier_org_id"]].append({**item, "planning": requirements[item["line_id"]]})
        ids = []
        for supplier_id, lines in groups.items():
            total = sum((Decimal(line["line_total_inr"]) for line in lines), ZERO)
            row = V2Order(project_id=project.id, plan_id=plan.id, supplier_org_id=supplier_id,
                          status="DRAFT", total=total, data={"lines": lines, "simulated": True},
                          actor_id=actor.user_id)
            db.add(row)
            db.flush()
            ids.append(row.id)
        return {"order_ids": ids, "order_count": len(ids)}

    return command(db, actor, project, "v2.orders.prepare", body.model_dump(),
                   key, body.expected_revision, handler)


@router.post("/orders/{order_id}/release")
def release_order(project_id: str, order_id: str, body: Revision,
                  key: str = Header(alias="Idempotency-Key"), db=Depends(get_db), actor=Depends(current_actor)):
    project, _ = scope(db, actor, project_id)
    buyer(actor, project)

    def handler():
        row = order_for(db, project, order_id)
        if row.status != "DRAFT" or row.released_at:
            fail(409, "Order has already been released")
        # The award reserves these materials. Count other firm awards only; a
        # draft PO must never be added as a second reservation for this project.
        from app.modules.marketplace_v2 import firm_reservations
        offer_ids = sorted({line["offer_id"] for line in row.data["lines"]})
        offers = {offer.id: offer for offer in db.scalars(select(V2SupplierOffer)
                  .where(V2SupplierOffer.id.in_(offer_ids)).order_by(V2SupplierOffer.id).with_for_update())}
        quantities = defaultdict(lambda: ZERO)
        for line in row.data["lines"]:
            quantities[line["offer_id"]] += Decimal(line["quantity"])
        for offer_id, quantity in quantities.items():
            offer = offers[offer_id]
            if not offer.active or not offer.technically_compliant or quantity > (
                    offer.available_quantity - firm_reservations(db, offer.id, excluding_project=project.id)):
                fail(409, "A selected supplier offer no longer has enough available capacity")
        for line in row.data["lines"]:
            response = db.get(V2SupplierResponse, line["response_id"])
            if datetime.fromisoformat(response.data["valid_until"]) <= datetime.now(timezone.utc):
                fail(409, "A selected supplier quotation has expired")
        row.status = "RELEASED"
        row.released_by = actor.user_id
        row.released_at = datetime.now(timezone.utc)
        emit(db, actor, project, "v2.order.released", {"order_id": row.id},
             [row.supplier_org_id], f"/marketplace/orders/{row.id}")
        return {"order_id": row.id, "status": row.status}

    return command(db, actor, project, "v2.order.release", body.model_dump(),
                   key, body.expected_revision, handler)


@router.post("/orders/{order_id}/receipt")
def record_receipt(project_id: str, order_id: str, body: ReceiptCreate,
                   key: str = Header(alias="Idempotency-Key"), db=Depends(get_db), actor=Depends(current_actor)):
    project, award = scope(db, actor, project_id)
    contractor(actor, award)

    def handler():
        row = order_for(db, project, order_id)
        if row.status not in {"RELEASED", "IN_DELIVERY"}:
            fail(409, "A released order is required")
        line = line_for(row, body.line_id)
        totals = line_totals(db, row, body.line_id)
        if body.quantity + totals["received"] > totals["delivered"]:
            fail(409, "Physical receipt exceeds supplier-reported delivery")
        if body.quantity + totals["received"] > Decimal(line["quantity"]) + totals["rejected"]:
            fail(409, "Physical receipt exceeds ordered and replacement quantity")
        receipt = V2Receipt(project_id=project.id, order_id=row.id, line_id=body.line_id,
                            quantity=body.quantity, received_date=body.received_date, actor_id=actor.user_id)
        db.add(receipt)
        db.flush()
        emit(db, actor, project, "v2.receipt.recorded", {"receipt_id": receipt.id, "order_id": row.id},
             [project.owner_org_id, row.supplier_org_id], f"/marketplace/projects/{project.id}/execution")
        return {"receipt_id": receipt.id}

    return command(db, actor, project, "v2.receipt.record", body.model_dump(mode="json"),
                   key, body.expected_revision, handler)


@router.post("/receipts/{receipt_id}/inspect")
def inspect_receipt(project_id: str, receipt_id: str, body: InspectionCreate,
                    key: str = Header(alias="Idempotency-Key"), db=Depends(get_db), actor=Depends(current_actor)):
    project, award = scope(db, actor, project_id)
    contractor(actor, award)

    def handler():
        receipt = db.get(V2Receipt, uuid(receipt_id))
        if not receipt or receipt.project_id != project.id:
            fail(404, "Receipt unavailable")
        if db.scalar(select(V2Inspection.id).where(V2Inspection.receipt_id == receipt.id)):
            fail(409, "Receipt has already been inspected")
        if body.accepted + body.rejected != receipt.quantity:
            fail(422, "Accepted and rejected quantities must equal the received quantity")
        row = order_for(db, project, receipt.order_id)
        line = line_for(row, receipt.line_id)
        totals = line_totals(db, row, receipt.line_id)
        if totals["accepted"] + body.accepted > Decimal(line["quantity"]):
            fail(409, "Accepted quantity exceeds the ordered quantity")
        inspection = V2Inspection(project_id=project.id, receipt_id=receipt.id,
                                  accepted=body.accepted, rejected=body.rejected,
                                  note=body.note, actor_id=actor.user_id)
        db.add(inspection)
        db.flush()
        if all(line_totals(db, row, item["line_id"])["accepted"] >= Decimal(item["quantity"])
               for item in row.data["lines"]):
            row.status = "CLOSED"
        emit(db, actor, project, "v2.receipt.inspected", {"inspection_id": inspection.id,
             "order_id": row.id, "status": row.status}, [project.owner_org_id, row.supplier_org_id],
             f"/marketplace/projects/{project.id}/execution")
        return {"inspection_id": inspection.id, "order_status": row.status}

    return command(db, actor, project, "v2.receipt.inspect", body.model_dump(mode="json"),
                   key, body.expected_revision, handler)


@router.post("/milestones")
def complete_milestone(project_id: str, body: MilestoneCreate,
                       key: str = Header(alias="Idempotency-Key"), db=Depends(get_db), actor=Depends(current_actor)):
    project, award = scope(db, actor, project_id)
    contractor(actor, award)

    def handler():
        schedule = schedule_for(db, project)
        if not schedule or not schedule.data.get("plan_id"):
            fail(409, "An approved engineering execution schedule is required")
        activity = next((row for row in schedule.data["inputs"] if row["id"] == body.activity_id), None)
        if not activity:
            fail(404, "Activity unavailable")
        if body.completed_date > project_day():
            fail(422, "Actual completion cannot be in the future")
        latest_progress = db.scalar(select(V2ActivityProgress).where(
            V2ActivityProgress.project_id == project.id,
            V2ActivityProgress.activity_id == body.activity_id,
        ).order_by(V2ActivityProgress.version.desc()).limit(1))
        if latest_progress and body.completed_date < latest_progress.actual_start_date:
            fail(422, "Actual completion cannot precede recorded start")
        if db.scalar(select(V2Milestone.id).where(V2Milestone.project_id == project.id,
                                                  V2Milestone.activity_id == body.activity_id)):
            fail(409, "Activity is already complete")
        complete = {row for row in db.scalars(select(V2Milestone.activity_id)
                    .where(V2Milestone.project_id == project.id))}
        if any(predecessor not in complete for predecessor in activity["predecessors"]):
            fail(409, "Complete predecessor activities first")
        milestone = V2Milestone(project_id=project.id, activity_id=body.activity_id,
                                completed_date=body.completed_date, note=body.note, actor_id=actor.user_id)
        db.add(milestone)
        db.flush()
        emit(db, actor, project, "v2.milestone.completed", {"activity_id": body.activity_id},
             [project.owner_org_id], f"/marketplace/projects/{project.id}/execution")
        return {"milestone_id": milestone.id}

    return command(db, actor, project, "v2.milestone.complete", body.model_dump(mode="json"),
                   key, body.expected_revision, handler)


@router.post("/activities/{activity_id}/progress")
def record_activity_progress(project_id: str, activity_id: str, body: ActivityProgressCreate,
                             key: str = Header(alias="Idempotency-Key"),
                             db=Depends(get_db), actor=Depends(current_actor)):
    project, award = scope(db, actor, project_id)
    contractor(actor, award)

    def handler():
        schedule = schedule_for(db, project)
        if not schedule or not schedule.data.get("plan_id"):
            fail(409, "An approved engineering execution schedule is required")
        if activity_id not in {item["id"] for item in schedule.data["inputs"]}:
            fail(404, "Activity unavailable")
        if body.actual_start_date > project_day():
            fail(422, "Actual activity start cannot be in the future")
        if body.progress_pct != body.progress_pct.quantize(Decimal("0.01")):
            fail(422, "Activity progress supports at most two decimal places")
        previous = db.scalar(select(V2ActivityProgress).where(
            V2ActivityProgress.project_id == project.id,
            V2ActivityProgress.activity_id == activity_id,
        ).order_by(V2ActivityProgress.version.desc()).limit(1))
        milestone = db.scalar(select(V2Milestone).where(
            V2Milestone.project_id == project.id,
            V2Milestone.activity_id == activity_id,
        ))
        if previous and body.actual_start_date != previous.actual_start_date:
            fail(409, "Recorded actual start cannot be changed by a progress update")
        if previous and body.progress_pct < previous.progress_pct:
            fail(409, "Activity progress cannot decrease")
        if milestone and body.actual_start_date > milestone.completed_date:
            fail(422, "Actual start cannot follow recorded completion")
        if body.progress_pct == 100 and not milestone:
            fail(409, "Record the completed milestone before reporting 100% progress")
        if milestone and body.progress_pct < 100:
            fail(409, "A completed milestone has 100% progress")
        row = V2ActivityProgress(project_id=project.id, schedule_id=schedule.id,
                                 activity_id=activity_id,
                                 version=(previous.version + 1) if previous else 1,
                                 actual_start_date=body.actual_start_date,
                                 progress_pct=body.progress_pct,
                                 note=body.note, actor_id=actor.user_id)
        db.add(row)
        db.flush()
        emit(db, actor, project, "v2.activity.progress.recorded",
             {"activity_id": activity_id, "progress_id": row.id,
              "progress_pct": str(row.progress_pct)}, [project.owner_org_id],
             f"/marketplace/projects/{project.id}/execution")
        return {"progress_id": row.id, "activity_id": activity_id,
                "version": row.version, "progress_pct": str(row.progress_pct)}

    return command(db, actor, project, "v2.activity.progress", body.model_dump(mode="json"),
                   key, body.expected_revision, handler)


@router.post("/complete")
def complete_project(project_id: str, body: Revision,
                     key: str = Header(alias="Idempotency-Key"), db=Depends(get_db), actor=Depends(current_actor)):
    project, _ = scope(db, actor, project_id)
    buyer(actor, project)

    def handler():
        schedule = schedule_for(db, project)
        orders = list(db.scalars(select(V2Order).where(V2Order.project_id == project.id)))
        if project.status != "IN_EXECUTION" or not schedule or not orders:
            fail(409, "Project execution is not ready for completion")
        if any(row.status != "CLOSED" for row in orders):
            fail(409, "All released orders must pass receipt and inspection")
        completed = set(db.scalars(select(V2Milestone.activity_id)
                                   .where(V2Milestone.project_id == project.id)))
        if any(row["id"] not in completed for row in schedule.data["inputs"]):
            fail(409, "All scheduled project milestones must be completed")
        project.status = "COMPLETED"
        emit(db, actor, project, "v2.project.completed", {"project_id": project.id},
             [project.contractor_org_id], f"/marketplace/projects/{project.id}/execution")
        return {"status": project.status}

    return command(db, actor, project, "v2.project.complete", body.model_dump(),
                   key, body.expected_revision, handler)


@router.post("/orders/{order_id}/delivery")
def update_delivery(project_id: str, order_id: str, body: DeliveryCreate,
                    key: str = Header(alias="Idempotency-Key"), db=Depends(get_db), actor=Depends(current_actor)):
    require_role(actor, "supplier")
    project = v2_project_access(db, actor, project_id)

    def handler():
        row = order_for(db, project, order_id)
        if row.supplier_org_id != actor.org_id:
            fail(404, "Order unavailable")
        if row.status not in {"RELEASED", "IN_DELIVERY"}:
            fail(409, "A released active order is required")
        if body.status not in {"ACKNOWLEDGED", "SHIPPED", "DELIVERED", "DELAYED"}:
            fail(422, "Unknown delivery status")
        if body.status == "DELIVERED" and not body.actual_date:
            fail(422, "Actual delivery date is required")
        line = line_for(row, body.line_id)
        totals = line_totals(db, row, body.line_id)
        if body.status == "DELIVERED" and totals["delivered"] + body.quantity > (
                Decimal(line["quantity"]) + totals["rejected"]):
            fail(409, "Delivered quantity exceeds outstanding and replacement quantity")
        update = V2DeliveryUpdate(project_id=project.id, order_id=row.id, line_id=body.line_id,
                                  status=body.status, quantity=body.quantity,
                                  expected_date=body.expected_date, actual_date=body.actual_date,
                                  note=body.note, actor_id=actor.user_id)
        db.add(update)
        row.status = "IN_DELIVERY"
        db.flush()
        emit(db, actor, project, "v2.delivery.updated", {"order_id": row.id,
             "line_id": body.line_id, "status": body.status},
             [project.owner_org_id, project.contractor_org_id],
             f"/marketplace/projects/{project.id}/execution")
        return {"delivery_update_id": update.id, "status": row.status}

    return command(db, actor, project, "v2.delivery.update", body.model_dump(mode="json"),
                   key, body.expected_revision, handler)


@router.get("/supplier-order")
def supplier_order(project_id: str, db=Depends(get_db), actor=Depends(current_actor)):
    require_role(actor, "supplier")
    project = v2_project_access(db, actor, project_id)
    rows = list(db.scalars(select(V2Order).where(V2Order.project_id == project.id,
                V2Order.supplier_org_id == actor.org_id, V2Order.released_at.is_not(None))))
    return [order_view(db, row) for row in rows]


@router.get("/supplier-order/{order_id}")
def supplier_order_detail(project_id: str, order_id: str,
                          db=Depends(get_db), actor=Depends(current_actor)):
    require_role(actor, "supplier")
    project = v2_project_access(db, actor, project_id)
    row = order_for(db, project, order_id)
    if row.supplier_org_id != actor.org_id or not row.released_at:
        fail(404, "Order unavailable")
    return {**order_view(db, row), "project_id": project.id, "project_name": project.name,
            "project_revision": project.revision}


@orders_router.get("/orders")
def supplier_orders(db=Depends(get_db), actor=Depends(current_actor)):
    require_role(actor, "supplier")
    rows = list(db.scalars(select(V2Order).where(V2Order.supplier_org_id == actor.org_id,
                V2Order.released_at.is_not(None)).order_by(V2Order.created_at.desc())))
    return [{**order_view(db, row), "project_id": row.project_id,
             "project_name": db.get(Project, row.project_id).name} for row in rows]


@orders_router.get("/orders/{order_id}")
def supplier_order_by_id(order_id: str, db=Depends(get_db), actor=Depends(current_actor)):
    require_role(actor, "supplier")
    row = db.get(V2Order, uuid(order_id))
    if not row or row.supplier_org_id != actor.org_id or not row.released_at:
        fail(404, "Order unavailable")
    project = v2_project_access(db, actor, row.project_id)
    return {**order_view(db, row), "project_id": project.id, "project_name": project.name,
            "project_revision": project.revision}
