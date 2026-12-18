"""Private PostgreSQL notifications and date-based procurement alerts.

Each durable job uses a savepoint. Failed delivery rolls back its notifications,
while its retry/backoff state commits alongside successful independent jobs.
No email or external commercial commitment is issued by this worker.
"""

from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import time
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.core.db import SessionLocal
from app.models import (
    Award,
    Invitation,
    Membership,
    Notification,
    Outbox,
    Project,
    PurchaseOrder,
    Receipt,
    Rfq,
    Tender,
    User,
)

MAX_FAILURES = 8
BASE_BACKOFF_SECONDS = 30
MAX_BACKOFF_SECONDS = 3600
BATCH_SIZE = 50
PROJECT_ZONE = ZoneInfo("Asia/Kolkata")
TITLE_BY_EVENT = {
    "v2.tender.invited": "Contractor RFQ available",
    "v2.tender.changed": "Contractor RFQ baseline revised",
    "v2.supplier.requested": "Grouped supplier request available",
    "v2.supplier.responded": "Supplier response received",
    "v2.bid.submitted": "Contractor bid received",
    "v2.bid.message": "Bid clarification updated",
    "v2.supplier.message": "Supplier negotiation updated",
    "v2.contractor.selected": "Contractor selection recorded",
    "tender.invitation.reminder": "Tender invitation available",
    "rfq.invitation.reminder": "Supplier RFQ invitation available",
    "tender.deadline.due": "Tender response deadline approaching",
    "rfq.deadline.due": "Supplier RFQ response deadline approaching",
    "tender.deadline.passed": "Tender response deadline passed",
    "rfq.deadline.passed": "Supplier RFQ response deadline passed",
    "purchase_order.initiation.due": "Purchase order initiation due today",
    "purchase_order.initiation.overdue": "Purchase order initiation overdue",
    "purchase_order.release.due": "Purchase order release due today",
    "purchase_order.release.overdue": "Purchase order release overdue",
    "purchase_order.receipt.due": "Purchase order receipt due today",
    "purchase_order.receipt.overdue": "Purchase order receipt overdue",
    "project.submit": "Project brief submitted for qualification",
    "project.created": "Project brief created",
    "tender.invitation": "Tender invitation available",
    "rfq.invitation": "Supplier RFQ invitation available",
    "boq.submitted": "Engineering BOQ awaiting review",
    "boq.reviewed": "Engineering BOQ review completed",
    "boq.customer_decision": "Customer engineering BOQ decision recorded",
    "contractor.awarded": "Contractor award recorded",
    "portfolio.proposed": "Supplier portfolio awaiting approval",
    "supplier.awarded": "Supplier award recorded",
    "purchase_order.released": "Purchase order released",
    "purchase_order.acknowledged": "Purchase order acknowledged",
    "purchase_order.amended": "Purchase order amendment approved",
    "delivery.updated": "Supplier delivery progress updated",
    "receipt.recorded": "Physical receipt recorded",
    "inspection.finalized": "Receipt inspection finalized",
    "schedule.changed": "Project procurement forecast changed",
    "quote.submitted": "Supplier quotation received",
    "quote.revised": "Supplier quotation revision received",
    "rfq.negotiation": "Private RFQ negotiation updated",
}


def logical_clock(as_of=None):
    cutoff = as_of or datetime.now(timezone.utc)
    if not isinstance(cutoff, datetime) or cutoff.tzinfo is None or cutoff.utcoffset() is None:
        raise ValueError("Worker as_of must be a timezone-aware datetime")
    return cutoff.astimezone(timezone.utc)


def backoff_seconds(attempts):
    return min(MAX_BACKOFF_SECONDS, BASE_BACKOFF_SECONDS * 2 ** max(0, min(attempts, MAX_FAILURES) - 1))


def recipient_users(db, event):
    payload = event.data
    if not isinstance(payload, dict):
        raise ValueError("Outbox payload must be an object")
    org_ids = payload.get("recipients", [])
    if not isinstance(org_ids, list) or any(not isinstance(value, str) for value in org_ids):
        raise ValueError("Outbox recipients must be organization IDs")
    for org_id in org_ids:
        UUID(org_id)
    users = set()
    if org_ids:
        users.update(
            db.scalars(
                select(Membership.user_id)
                .join(User, User.id == Membership.user_id)
                .where(Membership.org_id.in_(org_ids), Membership.active.is_(True), User.active.is_(True))
            )
        )
    elif event.event == "project.submit" and event.project_id:
        project = db.get(Project, event.project_id)
        orgs = (
            [project.owner_org_id] + ([project.reviewer_org_id] if project.reviewer_org_id else []) if project else []
        )
        users.update(
            db.scalars(
                select(Membership.user_id)
                .join(User, User.id == Membership.user_id)
                .where(Membership.org_id.in_(orgs), Membership.active.is_(True), User.active.is_(True))
            )
        )
    # Private RFQ events never acquire a broad project audience as a fallback.
    actor_id = payload.get("actor_id")
    if actor_id:
        if not isinstance(actor_id, str):
            raise ValueError("Outbox actor ID must be a UUID")
        UUID(actor_id)
        if db.scalar(select(User.id).where(User.id == actor_id, User.active.is_(True))):
            users.add(actor_id)
    return users


def deliver_notifications(db, event, as_of):
    users = recipient_users(db, event)
    destination = event.data.get("destination", "/workspace")
    if (
        not isinstance(destination, str)
        or len(destination) > 240
        or not destination.startswith("/")
        or destination.startswith("//")
    ):
        raise ValueError("Outbox destination must be a local application path")
    title = TITLE_BY_EVENT.get(event.event, "ProcurePlan update")
    for user_id in sorted(users):
        db.execute(
            insert(Notification)
            .values(
                user_id=user_id, project_id=event.project_id, outbox_id=event.id, title=title, destination=destination
            )
            .on_conflict_do_nothing(index_elements=["outbox_id", "user_id"])
        )


def drain_once(as_of=None):
    cutoff = logical_clock(as_of)
    processed = 0
    with SessionLocal() as db:
        pending = list(
            db.scalars(
                select(Outbox)
                .where(Outbox.processed_at.is_(None), Outbox.available_at <= cutoff, Outbox.attempts < MAX_FAILURES)
                .order_by(Outbox.created_at, Outbox.id)
                .with_for_update(skip_locked=True)
                .limit(BATCH_SIZE)
            )
        )
        for event in pending:
            previous_attempts = event.attempts
            try:
                with db.begin_nested():
                    deliver_notifications(db, event, cutoff)
                    event.attempts = previous_attempts + 1
                    event.processed_at = cutoff
                    db.flush()
                processed += 1
            except Exception:
                event.attempts = previous_attempts + 1
                event.available_at = cutoff + timedelta(seconds=backoff_seconds(event.attempts))
                db.flush()
                print(f"Outbox delivery failed; attempt {event.attempts}/{MAX_FAILURES}", flush=True)
        db.commit()
    return processed


def queue_alert(db, project, resource_id, event, day, org_ids, cutoff):
    key = f"{event}:{resource_id}:{day.isoformat()}"
    result = db.execute(
        insert(Outbox)
        .values(
            project_id=project.id,
            event=event,
            dedupe_key=key,
            data={
                "recipients": sorted({org_id for org_id in org_ids if org_id}),
                "destination": f"/projects/{project.id}",
                "scheduled_for": day.isoformat(),
                "resource_id": resource_id,
            },
            available_at=cutoff,
            attempts=0,
        )
        .on_conflict_do_nothing(index_elements=["dedupe_key"])
        .returning(Outbox.id)
    )
    return int(result.scalar_one_or_none() is not None)


def calendar_date(value):
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, str):
        return date.fromisoformat(value)
    raise ValueError("Procurement commitment date must use YYYY-MM-DD")


def schedule_once(as_of):
    cutoff = logical_clock(as_of)
    day = cutoff.astimezone(PROJECT_ZONE).date()
    generated = 0
    with SessionLocal() as db:
        projects = {
            p.id: p for p in db.scalars(select(Project).where(Project.status.not_in(["COMPLETED", "CANCELLED"])))
        }
        for model, kind, invitation_kind, parent_field in [
            (Tender, "tender", "contractor", "tender_id"),
            (Rfq, "rfq", "supplier", "rfq_id"),
        ]:
            for baseline in db.scalars(select(model).where(model.status == "OPEN", model.project_id.in_(projects))):
                # An RFQ retains its OPEN immutable baseline for downstream source
                # checks after award; its response window no longer needs alerts.
                if db.scalar(
                    select(Award.id).where(
                        Award.resource_id == baseline.id,
                        Award.active.is_(True),
                        Award.kind == ("supplier" if kind == "rfq" else "contractor"),
                    )
                ):
                    continue
                project = projects[baseline.project_id]
                invitations = list(
                    db.scalars(
                        select(Invitation).where(
                            getattr(Invitation, parent_field) == baseline.id, Invitation.kind == invitation_kind
                        )
                    )
                )
                invited_orgs = [i.org_id for i in invitations]
                if baseline.deadline > cutoff:
                    for invitation in invitations:
                        invitation_day = invitation.created_at.astimezone(PROJECT_ZONE).date()
                        generated += queue_alert(
                            db,
                            project,
                            invitation.id,
                            f"{kind}.invitation.reminder",
                            invitation_day,
                            [invitation.org_id],
                            cutoff,
                        )
                if baseline.deadline <= cutoff:
                    event = f"{kind}.deadline.passed"
                elif baseline.deadline - cutoff <= timedelta(hours=24):
                    event = f"{kind}.deadline.due"
                else:
                    continue
                owner = project.owner_org_id if kind == "tender" else project.contractor_org_id
                generated += queue_alert(db, project, baseline.id, event, day, invited_orgs + [owner], cutoff)
        for po in db.scalars(
            select(PurchaseOrder).where(
                PurchaseOrder.project_id.in_(projects), PurchaseOrder.status.not_in(["CANCELLED", "SUPERSEDED"])
            )
        ):
            project = projects[po.project_id]
            planning_orgs = [project.owner_org_id, project.contractor_org_id]
            if po.released_at is None and po.status == "DRAFT":
                for phase, date_key in [("initiation", "latest_initiation"), ("release", "latest_release")]:
                    dates = [
                        calendar_date(line["procurement_dates"][date_key])
                        for line in po.data.get("lines", [])
                        if line.get("procurement_dates", {}).get(date_key)
                    ]
                    if dates and min(dates) <= day:
                        event = f"purchase_order.{phase}.{'overdue' if min(dates) < day else 'due'}"
                        generated += queue_alert(db, project, po.id, event, day, planning_orgs, cutoff)
            elif po.released_at is not None:
                received = defaultdict(Decimal)
                for receipt in db.scalars(select(Receipt).where(Receipt.po_id == po.id, Receipt.received_date <= day)):
                    if not receipt.data.get("replacement_for"):
                        received[str(receipt.data.get("tranche_id", receipt.line_id))] += receipt.quantity
                for tranche in po.data.get("tranches", []):
                    due = calendar_date(tranche["due_date"])
                    if due <= day and received[str(tranche["id"])] < Decimal(str(tranche["quantity"])):
                        event = f"purchase_order.receipt.{'overdue' if due < day else 'due'}"
                        generated += queue_alert(
                            db,
                            project,
                            f"{po.id}:{tranche['id']}",
                            event,
                            day,
                            planning_orgs + [po.supplier_org_id],
                            cutoff,
                        )
        db.commit()
    return generated


if __name__ == "__main__":
    while True:
        try:
            schedule_once(datetime.now(timezone.utc))
            drain_once()
        except Exception:
            print("Notification worker batch failed; retrying", flush=True)
        time.sleep(2)
