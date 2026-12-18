"""Atomic domain commands, immutable evidence, and retry-safe responses."""

from datetime import date, datetime
from decimal import Decimal
import hashlib
import json
from sqlalchemy import inspect, select
from fastapi import HTTPException
from app.models import Audit, Idempotency, Membership, Outbox, Project, Session, User


def serialize(value):
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, dict):
        return {str(k): serialize(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [serialize(v) for v in value]
    if hasattr(value, "__table__"):
        return {c.key: serialize(getattr(value, c.key)) for c in inspect(value).mapper.column_attrs}
    return value


def canonical_hash(value):
    return hashlib.sha256(
        json.dumps(serialize(value), sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()


def emit(db, actor, project, event, payload, recipients=None, destination=None):
    safe = serialize(payload)
    db.add(
        Audit(
            project_id=project.id if project else None,
            actor_id=actor.user_id,
            org_id=actor.org_id,
            action=event,
            data=safe,
        )
    )
    db.add(
        Outbox(
            project_id=project.id if project else None,
            event=event,
            data={
                "recipients": recipients or [],
                "actor_id": actor.user_id,
                "destination": destination or (f"/projects/{project.id}" if project else "/workspace"),
            },
        )
    )


def command(db, actor, project, action, payload, key, expected_revision, handler):
    if not key or len(key) > 100:
        raise HTTPException(422, "A bounded Idempotency-Key is required")
    fingerprint = canonical_hash(
        {"project_id": project.id if project else None, "resource_path": actor.resource_path, "payload": payload}
    )
    # The project lock serializes balance checks and version allocation. Flush new
    # projects first; populate_existing avoids accepting a pre-lock stale object.
    db.flush()
    user = db.scalar(
        select(User).where(User.id == actor.user_id).with_for_update().execution_options(populate_existing=True)
    )
    member = db.scalar(
        select(Membership).where(Membership.id == actor.membership.id).execution_options(populate_existing=True)
    )
    login = (
        db.scalar(select(Session).where(Session.id == actor.session_id).execution_options(populate_existing=True))
        if actor.session_id
        else None
    )
    if (
        not user
        or not user.active
        or not member
        or not member.active
        or (actor.session_id and (not login or login.revoked or login.membership_id != member.id))
    ):
        raise HTTPException(403, "Authority was revoked; sign in again")
    actor.membership = member
    actor.memberships = list(
        db.scalars(
            select(Membership)
            .where(Membership.user_id == actor.user_id, Membership.active.is_(True))
            .execution_options(populate_existing=True)
        )
    )
    if project:
        project = db.scalar(
            select(Project).where(Project.id == project.id).with_for_update().execution_options(populate_existing=True)
        )
        # Authorization is rechecked after the resource lock, independently of
        # the client's revision. A predicted revision cannot restore an award.
        from app.core.security import (
            awarded_contractor, buyer, project_access, require_role, reviewer, v2_project_access,
        )

        if action == "reviewer.assigned":
            require_role(actor, "admin")
        elif action.startswith("v2."):
            v2_project_access(db, actor, project.id)
        else:
            if project.workflow_version == 2:
                raise HTTPException(409, "Use the V2 marketplace workflow for this project")
            project_access(db, actor, project.id)
        if action in {
            "project.edit",
            "project.submit",
            "preference.approve",
            "preferences.version",
            "project.preferences",
            "tender.create",
            "tender.reopen",
            "tender.reject",
            "contractor.award",
            "contractor.cancel",
            "boq.approve",
            "purchase_order.release",
            "portfolio.cancel",
            "project.complete",
        }:
            buyer(actor, project)
        elif action in {"tender.evaluate", "boq.review"}:
            reviewer(db, actor, project)
        elif action in {"portfolio.approve", "shortlist.calculate"}:
            reviewer(db, actor, project) if actor.role == "admin" else buyer(actor, project)
        elif action in {
            "boq.submit",
            "rfq.create",
            "rfq.amend",
            "portfolio.propose",
            "schedule.create",
            "schedule.revise",
            "purchase_order.prepare",
            "purchase_order.close",
            "receipt.record",
            "receipt.inspect",
            "inspection.finalize",
        }:
            awarded_contractor(db, actor, project)
        elif action in {"ahp.calculate", "ahp.approve", "topsis.calculate"}:
            reviewer(db, actor, project) if actor.role == "admin" else awarded_contractor(db, actor, project)
        elif action == "rfq.negotiate" and actor.role != "supplier":
            awarded_contractor(db, actor, project)
        elif action == "purchase_order.amend":
            stage = payload.get("data", {}).get("stage", "propose")
            if stage == "propose":
                awarded_contractor(db, actor, project)
            elif stage == "review":
                reviewer(db, actor, project)
            else:
                buyer(actor, project)
        elif action in {"quote.submit", "purchase_order.acknowledge", "delivery.update"}:
            require_role(actor, "supplier")
    previous = db.scalar(
        select(Idempotency).where(
            Idempotency.actor_id == actor.user_id, Idempotency.action == action, Idempotency.key == key
        )
    )
    if previous:
        if previous.payload_hash != fingerprint:
            raise HTTPException(409, "Idempotency key was used with a different command")
        return previous.response
    if project and project.status in {"CANCELLED", "COMPLETED"}:
        raise HTTPException(409, "Closed project cannot be changed")
    if project and expected_revision is not None and project.revision != expected_revision:
        raise HTTPException(
            409, {"message": "Project changed; reload before continuing", "current_revision": project.revision}
        )
    try:
        response = handler()
        db.flush()
        if project:
            project.revision += 1
        result = serialize(response)
        if not isinstance(result, dict):
            result = {"result": result}
        if project:
            result["project_revision"] = project.revision
        emit(db, actor, project, action, {"input": payload, "result": result})
        db.add(Idempotency(actor_id=actor.user_id, action=action, key=key, payload_hash=fingerprint, response=result))
        db.commit()
        return result
    except Exception:
        db.rollback()
        raise
