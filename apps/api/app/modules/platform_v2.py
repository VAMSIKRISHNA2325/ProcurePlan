"""Monitoring-only administrator and participant self-service endpoints."""

from datetime import datetime, timedelta, timezone
import re

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select

from app.core.commands import command
from app.core.db import get_db
from app.core.security import current_actor, require_role
from app.models import (Audit, AuthAttempt, Membership, Organization, Profile, Project, Session, User,
                        V2Feedback, V2SupplierOffer)

router = APIRouter(prefix="/api/v1/v2", tags=["V2 platform"])


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class FeedbackCreate(Strict):
    category: str
    subject: str = Field(min_length=3, max_length=160)
    message: str = Field(min_length=8, max_length=3000)


class ProfileEdit(Strict):
    full_name: str = Field(min_length=2, max_length=160)
    email: str = Field(min_length=3, max_length=254)
    contact_name: str = Field(min_length=2, max_length=160)
    phone: str = Field(default="", max_length=30)
    address: str = Field(default="", max_length=300)
    website: str = Field(default="", max_length=200)
    expected_revision: int = Field(ge=1)

    @field_validator("email")
    @classmethod
    def valid_email(cls, value: str):
        normalized = value.strip().lower()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", normalized):
            raise ValueError("Enter a valid email address")
        return normalized


def own_profile(db, actor):
    return db.scalar(select(Profile).where(Profile.org_id == actor.org_id, Profile.kind == actor.role))


@router.get("/profile")
def profile(db=Depends(get_db), actor=Depends(current_actor)):
    require_role(actor, "customer", "contractor", "supplier")
    row = own_profile(db, actor)
    org = db.get(Organization, actor.org_id)
    data = row.data if row else {}
    return {"name": actor.user.name, "email": actor.user.email, "organization": org.name,
            "role": actor.role, "status": row.status if row else "UNVERIFIED",
            "revision": row.revision if row else 1, "contact_name": data.get("contact_name") or actor.user.name,
            "phone": data.get("phone") or "", "address": data.get("address") or "",
            "website": data.get("website") or "", "home_region": data.get("home_region"),
            "regions": data.get("regions", []), "capacity_mw": data.get("capacity_mw"),
            "committed_mw": data.get("committed_mw"),
            "catalog_items": (db.scalar(select(func.count()).select_from(V2SupplierOffer).where(
                V2SupplierOffer.org_id == actor.org_id, V2SupplierOffer.active.is_(True))) or 0)
                if actor.role == "supplier" else None,
            "simulated": org.simulated}


@router.patch("/profile")
def edit_profile(body: ProfileEdit, key: str = Header(alias="Idempotency-Key"),
                 db=Depends(get_db), actor=Depends(current_actor)):
    require_role(actor, "customer", "contractor", "supplier")

    def handler():
        row = db.scalar(select(Profile).where(Profile.org_id == actor.org_id,
                                               Profile.kind == actor.role).with_for_update())
        if not row or row.revision != body.expected_revision:
            raise HTTPException(409, "Profile changed; reload before editing")
        existing = db.scalar(select(User.id).where(User.email == body.email, User.id != actor.user_id))
        if existing:
            raise HTTPException(409, "Email is already assigned to another account")
        actor.user.name = body.full_name.strip()
        actor.user.email = body.email
        row.data = {**row.data, "contact_name": body.contact_name.strip(), "phone": body.phone.strip(),
                    "address": body.address.strip(), "website": body.website.strip()}
        row.revision += 1
        return {"revision": row.revision}

    return command(db, actor, None, "v2.profile.contact.edit", body.model_dump(), key, None, handler)


@router.post("/feedback")
def submit_feedback(body: FeedbackCreate, key: str = Header(alias="Idempotency-Key"),
                    db=Depends(get_db), actor=Depends(current_actor)):
    require_role(actor, "customer", "contractor", "supplier")
    if body.category not in {"FEEDBACK", "SUGGESTION", "ISSUE"}:
        raise HTTPException(422, "Choose feedback, suggestion, or issue")

    def handler():
        row = V2Feedback(org_id=actor.org_id, user_id=actor.user_id, category=body.category,
                         subject=body.subject.strip(), message=body.message.strip())
        db.add(row)
        db.flush()
        return {"feedback_id": row.id, "submitted_at": row.created_at}

    return command(db, actor, None, "v2.feedback.submit", body.model_dump(), key, None, handler)


@router.get("/platform/traffic")
def traffic(db=Depends(get_db), actor=Depends(current_actor)):
    require_role(actor, "observer")
    now = datetime.now(timezone.utc)
    since = now - timedelta(days=7)
    roles = {role: db.scalar(select(func.count()).select_from(Membership).where(
        Membership.role == role, Membership.active.is_(True))) or 0
             for role in ("customer", "contractor", "supplier", "observer")}
    active = db.scalar(select(func.count(func.distinct(Session.user_id))).where(
        Session.revoked.is_(False), Session.expires_at > now)) or 0
    logins = db.scalar(select(func.count()).select_from(AuthAttempt).where(
        AuthAttempt.succeeded.is_(True), AuthAttempt.created_at >= since)) or 0
    actions = db.execute(select(Audit.action, func.count()).where(Audit.created_at >= since)
                         .group_by(Audit.action).order_by(func.count().desc()).limit(12)).all()
    status = db.execute(select(Project.status, func.count()).where(Project.workflow_version == 2)
                        .group_by(Project.status)).all()
    return {"as_of": now, "period_days": 7, "accounts_by_role": roles,
            "active_users": active, "successful_logins": logins,
            "projects_by_status": {name: count for name, count in status},
            "action_counts": [{"action": name, "count": count} for name, count in actions]}


@router.get("/platform/feedback")
def list_feedback(category: str = Query("FEEDBACK"), q: str = Query("", max_length=100),
                  page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=100),
                  db=Depends(get_db), actor=Depends(current_actor)):
    require_role(actor, "observer")
    if category not in {"FEEDBACK", "SUGGESTION", "ISSUE"}:
        raise HTTPException(422, "Unknown category")
    where = [V2Feedback.category == category]
    if q.strip():
        term = f"%{q.strip()}%"
        where.append(V2Feedback.subject.ilike(term))
    total = db.scalar(select(func.count()).select_from(V2Feedback).where(*where)) or 0
    rows = db.execute(select(V2Feedback, User.name).join(User, User.id == V2Feedback.user_id)
                      .where(*where).order_by(V2Feedback.created_at.desc())
                      .offset((page - 1) * size).limit(size)).all()
    return {"total": total, "page": page, "size": size,
            "rows": [{"id": row.id, "category": row.category, "subject": row.subject,
                      "message": row.message, "submitted_by": name,
                      "submitted_at": row.created_at} for row, name in rows]}
