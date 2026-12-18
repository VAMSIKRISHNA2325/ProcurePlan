from dataclasses import dataclass
from uuid import UUID
from datetime import datetime, timezone
import hashlib
import secrets
from fastapi import Depends, HTTPException, Request
from sqlalchemy import or_, select
from argon2 import PasswordHasher
from app.core.db import get_db
from app.models import (
    Award, Invitation, Membership, Project, PurchaseOrder, Session, User,
    V2Invitation, V2Order, V2SupplierRequest,
)

password_hasher = PasswordHasher()


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


@dataclass
class Actor:
    user: User
    membership: Membership
    memberships: list[Membership]
    session_id: str | None = None
    resource_path: str = ""

    @property
    def user_id(self):
        return self.user.id

    @property
    def org_id(self):
        return self.membership.org_id

    @property
    def role(self):
        return self.membership.role


def current_session(request: Request, db=Depends(get_db)):
    raw = request.cookies.get("pp_session", "")
    session = (
        db.scalar(select(Session).where(Session.token_hash == token_hash(raw), Session.revoked.is_(False)))
        if raw
        else None
    )
    user = db.get(User, session.user_id) if session else None
    if not session or session.expires_at <= datetime.now(timezone.utc) or not user or not user.active:
        raise HTTPException(401, "Sign in to continue")
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        csrf = request.headers.get("X-CSRF-Token", "")
        if not csrf or not secrets.compare_digest(token_hash(csrf), session.csrf_hash):
            raise HTTPException(403, "CSRF verification failed")
    return session, user


def current_actor(request: Request, pair=Depends(current_session), db=Depends(get_db)):
    session, user = pair
    memberships = list(db.scalars(select(Membership).where(Membership.user_id == user.id, Membership.active.is_(True))))
    membership = next((m for m in memberships if m.id == session.membership_id), None)
    if not membership:
        raise HTTPException(403, "Choose an assigned workspace")
    if membership.role == "observer" and not (
        request.method == "GET" and request.url.path.startswith("/api/v1/v2/platform/")
    ):
        raise HTTPException(403, "Platform monitoring access only")
    return Actor(user, membership, memberships, session.id, request.url.path)


def require_role(actor, *roles):
    if actor.role not in roles:
        raise HTTPException(403, "This workspace cannot perform this action")


def buyer(actor, project):
    require_role(actor, "customer")
    if project.owner_org_id != actor.org_id:
        raise HTTPException(403, "Buyer authority is required")
    if project.contractor_org_id and any(
        m.org_id == project.contractor_org_id and m.role == "contractor" for m in actor.memberships
    ):
        raise HTTPException(403, "Independent buyer approval is required")


def reviewer(db, actor, project):
    require_role(actor, "admin")
    if project.reviewer_org_id != actor.org_id:
        raise HTTPException(403, "Assigned technical reviewer is required")
    if project.contractor_org_id and any(
        m.org_id == project.contractor_org_id and m.role == "contractor" for m in actor.memberships
    ):
        raise HTTPException(403, "Independent technical review is required")


def awarded_contractor(db, actor, project):
    require_role(actor, "contractor")
    if project.contractor_org_id != actor.org_id:
        raise HTTPException(403, "Awarded contractor relationship is required")
    if not db.scalar(
        select(Award.id).where(
            Award.project_id == project.id,
            Award.org_id == actor.org_id,
            Award.kind == "contractor",
            Award.active.is_(True),
        )
    ):
        raise HTTPException(403, "No active contractor award")


def project_access(db, actor, project_id, write=False):
    try:
        UUID(project_id)
    except (ValueError, TypeError):
        raise HTTPException(404, "Project unavailable")
    project = db.get(Project, project_id)
    if not project or project.workflow_version == 2:
        raise HTTPException(404, "Project unavailable")
    allowed = (
        (actor.role == "customer" and actor.org_id == project.owner_org_id)
        or (actor.role == "admin" and actor.org_id == project.reviewer_org_id)
        or (
            actor.role == "contractor"
            and (
                actor.org_id == project.contractor_org_id
                or db.scalar(
                    select(Invitation.id).where(
                        Invitation.project_id == project.id,
                        Invitation.org_id == actor.org_id,
                        Invitation.kind == "contractor",
                    )
                )
            )
        )
        or (
            actor.role == "supplier"
            and (
                db.scalar(
                    select(Invitation.id).where(
                        Invitation.project_id == project.id,
                        Invitation.org_id == actor.org_id,
                        Invitation.kind == "supplier",
                    )
                )
                or db.scalar(
                    select(PurchaseOrder.id).where(
                        PurchaseOrder.project_id == project.id,
                        PurchaseOrder.supplier_org_id == actor.org_id,
                        PurchaseOrder.released_at.is_not(None),
                    )
                )
            )
        )
    )
    if not allowed:
        # Non-enumerating response for resources outside a relationship.
        raise HTTPException(404, "Project unavailable")
    if write and project.status in {"CANCELLED", "COMPLETED"}:
        raise HTTPException(409, "Closed project cannot be changed")
    return project


def v2_project_access(db, actor, project_id, write=False):
    """V2 relationships are separate from legacy tender/PO authorization."""
    try:
        UUID(project_id)
    except (ValueError, TypeError):
        raise HTTPException(404, "Project unavailable")
    project = db.get(Project, project_id)
    if not project or project.workflow_version != 2:
        raise HTTPException(404, "Project unavailable")
    allowed = (
        (actor.role == "customer" and project.owner_org_id == actor.org_id)
        or (
            actor.role == "contractor"
            and db.scalar(
                select(V2Invitation.id).where(
                    V2Invitation.project_id == project.id, V2Invitation.org_id == actor.org_id
                )
            )
        )
        or (
            actor.role == "supplier"
            and (
                db.scalar(select(V2SupplierRequest.id).where(
                    V2SupplierRequest.project_id == project.id,
                    V2SupplierRequest.supplier_org_id == actor.org_id,
                )) or db.scalar(select(V2Order.id).where(
                    V2Order.project_id == project.id,
                    V2Order.supplier_org_id == actor.org_id,
                    V2Order.released_at.is_not(None),
                ))
            )
        )
    )
    if not allowed:
        raise HTTPException(404, "Project unavailable")
    if write and project.status in {"CANCELLED", "COMPLETED"}:
        raise HTTPException(409, "Closed project cannot be changed")
    return project


def related_projects(db, actor):
    if actor.role == "customer":
        return select(Project).where(Project.owner_org_id == actor.org_id, Project.workflow_version == 1)
    if actor.role == "admin":
        return select(Project).where(Project.reviewer_org_id == actor.org_id, Project.workflow_version == 1)
    invited = select(Invitation.project_id).where(Invitation.org_id == actor.org_id, Invitation.kind == actor.role)
    if actor.role == "contractor":
        return select(Project).where(Project.workflow_version == 1,
                                     or_(Project.contractor_org_id == actor.org_id, Project.id.in_(invited)))
    ordered = select(PurchaseOrder.project_id).where(
        PurchaseOrder.supplier_org_id == actor.org_id, PurchaseOrder.released_at.is_not(None)
    )
    return select(Project).where(Project.workflow_version == 1,
                                 or_(Project.id.in_(invited), Project.id.in_(ordered)))
