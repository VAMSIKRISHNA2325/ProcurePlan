from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID, uuid4
from typing import Literal
import hashlib
import secrets
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, or_, select, update
from argon2.exceptions import VerificationError
from app.core.commands import command, emit, serialize
from app.core.config import settings
from app.core.db import get_db
from app.core.security import (
    awarded_contractor,
    buyer,
    current_actor,
    current_session,
    password_hasher,
    project_access,
    related_projects,
    require_role,
    reviewer,
    token_hash,
    v2_project_access,
)
from app.models import (
    Audit,
    AuthAttempt,
    Bid,
    Boq,
    ConfigTemplate,
    Document,
    Membership,
    Notification,
    Outbox,
    Organization,
    Profile,
    Project,
    PurchaseOrder,
    Quote,
    Receipt,
    Rfq,
    Invitation,
    ResetToken,
    Session,
    User,
)

router = APIRouter(prefix="/api/v1")


class Login(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)
    intended_role: Literal["customer", "contractor", "supplier", "observer", "admin"] | None = None


class PasswordReset(BaseModel):
    token: str = Field(min_length=20, max_length=200)
    password: str = Field(min_length=12, max_length=256)


class Workspace(BaseModel):
    membership_id: str


class ResetRequest(BaseModel):
    email: str = Field(max_length=254)


class ProfileEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    data: dict
    expected_revision: int = Field(ge=1)


class Verify(BaseModel):
    status: str
    reason: str = Field(min_length=5, max_length=2000)
    expected_revision: int = Field(ge=1)


class ReviewerAssignment(BaseModel):
    project_id: str
    org_id: str
    reason: str = Field(min_length=5, max_length=2000)


class TemplateCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: str
    name: str = Field(min_length=3, max_length=160)
    data: dict
    reason: str = Field(min_length=5, max_length=2000)


class AccountCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=3, max_length=254)
    name: str = Field(min_length=2, max_length=160)
    org_name: str = Field(min_length=2, max_length=200)
    roles: list[str] = Field(min_length=1, max_length=4)
    password: str = Field(min_length=12, max_length=256)
    reason: str = Field(min_length=5, max_length=2000)


class Grant(BaseModel):
    user_id: str
    org_id: str
    role: str
    active: bool
    reason: str = Field(min_length=5, max_length=2000)


class ReadAll(BaseModel):
    # A misspelled filter must not silently widen the command to every notification.
    model_config = ConfigDict(extra="forbid")
    project_id: str | None = None


def uuid_text(value, message):
    try:
        return str(UUID(value))
    except (ValueError, TypeError, AttributeError):
        raise HTTPException(422, message)


def rate_limit(db, identity):
    recent = datetime.now(timezone.utc) - timedelta(minutes=15)
    failures = db.scalar(
        select(func.count())
        .select_from(AuthAttempt)
        .where(
            AuthAttempt.identity_hash == identity, AuthAttempt.created_at >= recent, AuthAttempt.succeeded.is_(False)
        )
    )
    if failures >= 10:
        raise HTTPException(429, "Too many attempts; try again later")


@router.post("/auth/login")
def login(body: Login, request: Request, response: Response, db=Depends(get_db)):
    email = body.email.strip().lower()
    identity = token_hash(f"login:{email}:{request.client.host if request.client else 'unknown'}")
    rate_limit(db, identity)
    user = db.scalar(select(User).where(User.email == email))
    valid = False
    try:
        # Dummy hash keeps absent-user verification on the adaptive-hash path.
        valid = password_hasher.verify(user.password_hash if user else DUMMY_HASH, body.password)
    except VerificationError:
        pass
    attempt = AuthAttempt(identity_hash=identity, succeeded=bool(valid and user and user.active))
    db.add(attempt)
    if not valid or not user or not user.active:
        db.commit()
        raise HTTPException(401, "Email or password is incorrect")
    memberships = list(db.scalars(select(Membership).where(Membership.user_id == user.id, Membership.active.is_(True))))
    if not memberships:
        db.commit()
        raise HTTPException(403, "No assigned workspace")
    requested = [member for member in memberships if member.role == body.intended_role]
    if body.intended_role is not None and not requested:
        attempt.succeeded = False
        db.commit()
        raise HTTPException(403, "Unable to sign in to this workspace. Check your selection and account details")
    old = request.cookies.get("pp_session")
    if old:
        previous = db.scalar(select(Session).where(Session.token_hash == token_hash(old)))
        if previous:
            previous.revoked = True
    raw, csrf = secrets.token_urlsafe(48), secrets.token_urlsafe(32)
    session = Session(
        user_id=user.id,
        membership_id=(requested[0].id if body.intended_role is not None
                       else memberships[0].id if len(memberships) == 1 else None),
        token_hash=token_hash(raw),
        csrf_hash=token_hash(csrf),
        expires_at=datetime.now(timezone.utc) + timedelta(hours=settings.session_hours),
    )
    db.add(session)
    db.commit()
    response.set_cookie(
        "pp_session",
        raw,
        max_age=settings.session_hours * 3600,
        httponly=True,
        secure=settings.secure_cookies,
        samesite="strict",
        path="/",
    )
    response.set_cookie(
        "pp_csrf",
        csrf,
        max_age=settings.session_hours * 3600,
        httponly=False,
        secure=settings.secure_cookies,
        samesite="strict",
        path="/",
    )
    return me_payload(db, session, user, csrf)


DUMMY_HASH = password_hasher.hash(secrets.token_urlsafe(32))


def me_payload(db, session, user, csrf):
    memberships = []
    for m, org in db.execute(
        select(Membership, Organization)
        .join(Organization, Organization.id == Membership.org_id)
        .where(Membership.user_id == user.id, Membership.active.is_(True))
    ):
        memberships.append({"id": m.id, "role": m.role, "org_id": m.org_id, "org_name": org.name})
    active = next((m for m in memberships if m["id"] == session.membership_id), None)
    return {
        "user": {"id": user.id, "name": user.name, "email": user.email},
        "memberships": memberships,
        "active_membership": active,
        "csrf_token": csrf,
    }


@router.get("/auth/me")
def me(request: Request, pair=Depends(current_session), db=Depends(get_db)):
    return me_payload(db, *pair, request.cookies.get("pp_csrf", ""))


@router.post("/auth/workspace")
def workspace(body: Workspace, request: Request, pair=Depends(current_session), db=Depends(get_db)):
    session, user = pair
    membership = db.get(Membership, body.membership_id)
    if not membership or not membership.active or membership.user_id != user.id:
        raise HTTPException(403, "Workspace is not assigned to this account")
    session.membership_id = membership.id
    db.commit()
    return me_payload(db, session, user, request.cookies.get("pp_csrf", ""))


@router.post("/auth/logout")
def logout(response: Response, pair=Depends(current_session), db=Depends(get_db)):
    pair[0].revoked = True
    db.commit()
    response.delete_cookie("pp_session", path="/")
    response.delete_cookie("pp_csrf", path="/")
    return {"signed_out": True}


@router.post("/auth/reset-request")
def reset_request(body: ResetRequest, request: Request, db=Depends(get_db)):
    identity = token_hash(f"reset:{body.email.strip().lower()}:{request.client.host if request.client else 'unknown'}")
    rate_limit(db, identity)
    db.add(AuthAttempt(identity_hash=identity, succeeded=False))
    # The operator/mail adapter handles verified requests; the response never
    # discloses existence or a reset token. Local bootstrap supplies the adapter.
    db.commit()
    return {"message": "If the account exists, contact your operator for a reset link."}


@router.post("/auth/reset")
def reset(body: PasswordReset, db=Depends(get_db)):
    token = db.scalar(select(ResetToken).where(ResetToken.token_hash == token_hash(body.token)).with_for_update())
    now = datetime.now(timezone.utc)
    if not token or token.consumed_at or token.expires_at <= now:
        raise HTTPException(422, "Reset link is invalid or expired")
    user = db.get(User, token.user_id)
    user.password_hash = password_hasher.hash(body.password)
    token.consumed_at = now
    for session in db.scalars(select(Session).where(Session.user_id == user.id)):
        session.revoked = True
    db.commit()
    return {"message": "Password reset. Sign in with the new password."}


@router.get("/profiles")
def profiles(actor=Depends(current_actor), db=Depends(get_db)):
    # Profiles are a controlled participant directory; no bids/quotes are joined.
    rows = []
    for profile, org in db.execute(select(Profile, Organization).join(Organization, Organization.id == Profile.org_id)):
        value = serialize(profile)
        value["org_name"] = org.name
        value["simulated"] = org.simulated
        rows.append(value)
    return {"profiles": rows}


@router.get("/profiles/me")
def own_profile(actor=Depends(current_actor), db=Depends(get_db)):
    profile = db.scalar(select(Profile).where(Profile.org_id == actor.org_id, Profile.kind == actor.role))
    return {"profile": serialize(profile) if profile else None}


@router.put("/profiles/me")
def edit_profile(body: ProfileEdit, request: Request, actor=Depends(current_actor), db=Depends(get_db)):
    require_role(actor, "contractor", "supplier")
    # Membership lock covers first profile creation as well as concurrent updates.
    db.scalar(select(Membership).where(Membership.id == actor.membership.id).with_for_update())
    profile = db.scalar(
        select(Profile).where(Profile.org_id == actor.org_id, Profile.kind == actor.role).with_for_update()
    )
    if profile and profile.revision != body.expected_revision:
        raise HTTPException(409, "Profile changed; reload")
    before = serialize(profile) if profile else None
    if profile:
        profile.data = body.data
        profile.status = "UNVERIFIED"
        profile.revision += 1
    else:
        profile = Profile(org_id=actor.org_id, kind=actor.role, data=body.data)
        db.add(profile)
    db.flush()
    emit(db, actor, None, "profile.revised", {"before": before, "after": serialize(profile)})
    db.commit()
    return {"profile": serialize(profile)}


@router.post("/profiles/{profile_id}/verify")
def verify_profile(profile_id: str, body: Verify, actor=Depends(current_actor), db=Depends(get_db)):
    require_role(actor, "admin")
    if body.status not in {"VERIFIED", "REJECTED", "UNVERIFIED"}:
        raise HTTPException(422, "Invalid verification status")
    profile = db.scalar(select(Profile).where(Profile.id == profile_id).with_for_update())
    if not profile:
        raise HTTPException(404, "Profile unavailable")
    if profile.org_id == actor.org_id or any(
        m.org_id == profile.org_id and m.role in {"supplier", "contractor"} for m in actor.memberships
    ):
        raise HTTPException(403, "Independent verifier required")
    if profile.revision != body.expected_revision:
        raise HTTPException(409, "Profile changed; reload")
    before = profile.status
    profile.status = body.status
    profile.revision += 1
    emit(
        db,
        actor,
        None,
        "profile.verified",
        {"profile_id": profile.id, "before": before, "after": body.status, "reason": body.reason},
        recipients=[profile.org_id],
    )
    db.commit()
    return {"profile": serialize(profile)}


@router.post("/admin/reviewer")
def assign_reviewer(body: ReviewerAssignment, request: Request, actor=Depends(current_actor), db=Depends(get_db)):
    require_role(actor, "admin")
    project = db.get(Project, body.project_id)
    if not project:
        raise HTTPException(404, "Project unavailable")
    if not db.scalar(
        select(Membership.id).where(
            Membership.org_id == body.org_id, Membership.role == "admin", Membership.active.is_(True)
        )
    ):
        raise HTTPException(422, "Reviewer organization has no active reviewer")

    def execute():
        old = project.reviewer_org_id
        project.reviewer_org_id = body.org_id
        return {"before": old, "reviewer_org_id": body.org_id, "reason": body.reason}

    return command(
        db,
        actor,
        project,
        "reviewer.assigned",
        body.model_dump(),
        request.headers.get("Idempotency-Key"),
        None,
        execute,
    )


@router.get("/admin/reviewer-queue")
def reviewer_queue(actor=Depends(current_actor), db=Depends(get_db)):
    require_role(actor, "admin")
    # Assignment triage exposes identity only, never bids, quotes or budgets.
    return [
        {"id": p.id, "name": p.name, "status": p.status, "reviewer_org_id": p.reviewer_org_id}
        for p in db.scalars(select(Project).where(Project.reviewer_org_id.is_(None)).order_by(Project.created_at))
    ]


@router.get("/admin/reviewer-organizations")
def reviewer_organizations(actor=Depends(current_actor), db=Depends(get_db)):
    require_role(actor, "admin")
    # Exactly the organizations POST /admin/reviewer accepts: an active admin membership. Names only.
    rows = db.execute(
        select(Organization.id, Organization.name).where(
            Organization.id.in_(
                select(Membership.org_id).where(Membership.role == "admin", Membership.active.is_(True))
            )
        )
    )
    return sorted(
        ({"org_id": org_id, "org_name": name} for org_id, name in rows),
        key=lambda row: (row["org_name"].casefold(), row["org_name"], row["org_id"]),
    )


@router.get("/admin/health")
def operational_health(actor=Depends(current_actor), db=Depends(get_db)):
    require_role(actor, "admin")
    return {
        "database": "ready",
        "pending_outbox": db.scalar(select(func.count()).select_from(Outbox).where(Outbox.processed_at.is_(None))),
        "dead_letter_outbox": db.scalar(
            select(func.count()).select_from(Outbox).where(Outbox.processed_at.is_(None), Outbox.attempts >= 8)
        ),
    }


@router.get("/admin/audit")
def admin_audit(actor=Depends(current_actor), db=Depends(get_db)):
    require_role(actor, "admin")
    # correlate(None): the outer query also joins Project, which must not capture this subquery's FROM.
    assigned = select(Project.id).where(Project.reviewer_org_id == actor.org_id).correlate(None)
    rows = db.execute(
        select(Audit, User.name, Organization.name, Project.name)
        .join(User, User.id == Audit.actor_id)
        .join(Organization, Organization.id == Audit.org_id)
        .outerjoin(Project, Project.id == Audit.project_id)
        .where((Audit.project_id.in_(assigned)) | (Audit.project_id.is_(None)))
        .order_by(Audit.created_at.desc())
        .limit(300)
    )
    # Names are display labels for the same rows; project names only come from projects assigned to this reviewer.
    return {
        "events": [
            {**serialize(a), "actor_name": actor_name, "org_name": org_name, "project_name": project_name}
            for a, actor_name, org_name, project_name in rows
        ]
    }


@router.get("/admin/templates")
def templates(actor=Depends(current_actor), db=Depends(get_db)):
    require_role(actor, "admin")
    return {
        "templates": [
            serialize(row)
            for row in db.scalars(select(ConfigTemplate).order_by(ConfigTemplate.kind, ConfigTemplate.version.desc()))
        ]
    }


@router.get("/templates")
def approved_templates(actor=Depends(current_actor), db=Depends(get_db)):
    templates = {}
    for row in db.scalars(select(ConfigTemplate).order_by(ConfigTemplate.version.desc())):
        if row.kind not in templates:
            templates[row.kind] = {
                "id": row.id,
                "kind": row.kind,
                "name": row.name,
                "version": row.version,
                "data": row.data,
            }
    return {"templates": list(templates.values())}


@router.post("/admin/templates")
def save_template(body: TemplateCreate, request: Request, actor=Depends(current_actor), db=Depends(get_db)):
    require_role(actor, "admin")
    if body.kind not in {"tender", "supplier", "project"}:
        raise HTTPException(422, "Unsupported template kind")
    value = body.data
    if body.kind == "tender":
        weights = value.get("technical_weights", {})
        import math

        if (
            not weights
            or any(not isinstance(v, (int, float)) or not math.isfinite(v) or v < 0 for v in weights.values())
            or abs(sum(weights.values()) - 1) > 1e-9
        ):
            raise HTTPException(422, "Technical weights must be finite, nonnegative and sum to one")
        if (
            not 0 <= value.get("technical_threshold", -1) <= 100
            or not 0 <= value.get("technical_ratio", -1) <= 1
            or abs(value.get("technical_ratio", 0) + value.get("commercial_ratio", 0) - 1) > 1e-9
        ):
            raise HTTPException(422, "Invalid technical threshold or commercial ratio")
    if body.kind == "supplier":
        from app.modules.schemas import Criterion
        from pydantic import ValidationError

        try:
            criteria = [Criterion.model_validate(c) for c in value.get("criteria", [])]
        except ValidationError:
            raise HTTPException(422, "Invalid supplier criterion definition")
        if (
            not 4 <= len(criteria) <= 7
            or len({c.id for c in criteria}) != len(criteria)
            or {c.group for c in criteria} != {"cost", "quality", "schedule", "risk"}
        ):
            raise HTTPException(422, "Supplier template needs four groups and 4–7 unique criteria")
    if "qualification_rules" in value:
        rules = value["qualification_rules"]
        if not isinstance(rules, dict) or set(rules) - {"certificates", "mandatory"}:
            raise HTTPException(422, "Qualification rules support certificates and mandatory comparisons")
        if not isinstance(rules.get("certificates", []), list) or any(
            not isinstance(c, str) or not c for c in rules.get("certificates", [])
        ):
            raise HTTPException(422, "Required certificates must be named")
        if not isinstance(rules.get("mandatory", []), list) or any(
            not isinstance(r, dict)
            or not isinstance(r.get("field"), str)
            or r.get("op") not in {"gte", "lte", "eq", "in"}
            or "value" not in r
            or not r.get("label")
            for r in rules.get("mandatory", [])
        ):
            raise HTTPException(422, "Mandatory comparisons need field, supported operator, value and label")
    if "scope" in value:
        scope = value["scope"]
        if (
            not isinstance(scope, list)
            or not scope
            or any(
                not isinstance(line, dict)
                or not line.get("id")
                or not line.get("description")
                or not isinstance(line.get("mandatory"), bool)
                for line in scope
            )
            or len({line["id"] for line in scope}) != len(scope)
        ):
            raise HTTPException(422, "Scope lines require unique IDs, descriptions and mandatory flags")
    # Lock a stable organization row so simultaneous first template versions do
    # not race. The uniqueness constraint is still the final integrity guard.
    db.scalar(select(Organization).where(Organization.id == actor.org_id).with_for_update())

    def execute():
        prior = db.scalar(
            select(ConfigTemplate)
            .where(ConfigTemplate.kind == body.kind)
            .order_by(ConfigTemplate.version.desc())
            .limit(1)
        )
        row = ConfigTemplate(
            kind=body.kind,
            name=body.name,
            version=prior.version + 1 if prior else 1,
            data=value,
            reason=body.reason,
            actor_id=actor.user_id,
        )
        db.add(row)
        db.flush()
        emit(
            db,
            actor,
            None,
            "template.versioned",
            {"before": serialize(prior) if prior else None, "after": serialize(row)},
        )
        return {"template": serialize(row)}

    return command(
        db, actor, None, "template.create", body.model_dump(), request.headers.get("Idempotency-Key"), None, execute
    )


@router.post("/admin/accounts")
def create_account(body: AccountCreate, request: Request, actor=Depends(current_actor), db=Depends(get_db)):
    require_role(actor, "admin")
    if set(body.roles) - {"customer", "contractor", "supplier", "admin"} or len(set(body.roles)) != len(body.roles):
        raise HTTPException(422, "Assign valid unique roles")
    email = body.email.strip().lower()
    if "@" not in email or db.scalar(select(User.id).where(User.email == email)):
        raise HTTPException(409, "Account is unavailable or already exists")
    # Password is intentionally excluded from immutable audit/idempotency data.
    public_body = body.model_dump(exclude={"password"})

    def execute():
        organization = Organization(name=body.org_name, simulated=settings.environment != "production")
        user = User(email=email, name=body.name, password_hash=password_hasher.hash(body.password))
        db.add_all([organization, user])
        db.flush()
        memberships = []
        for role in body.roles:
            membership = Membership(user_id=user.id, org_id=organization.id, role=role)
            db.add(membership)
            db.flush()
            memberships.append({"id": membership.id, "role": role, "org_id": organization.id})
        return {"user": {"id": user.id, "email": user.email, "name": user.name}, "memberships": memberships}

    return command(
        db, actor, None, "account.created", public_body, request.headers.get("Idempotency-Key"), None, execute
    )


@router.post("/admin/memberships")
def grant_membership(body: Grant, request: Request, actor=Depends(current_actor), db=Depends(get_db)):
    require_role(actor, "admin")
    if body.role not in {"customer", "contractor", "supplier", "admin"}:
        raise HTTPException(422, "Invalid role")
    user = db.get(User, body.user_id)
    if not user or not db.get(Organization, body.org_id):
        raise HTTPException(404, "Account or organization unavailable")
    db.scalar(select(User).where(User.id == user.id).with_for_update())

    def execute():
        membership = db.scalar(select(Membership).filter_by(user_id=user.id, org_id=body.org_id, role=body.role))
        before = serialize(membership) if membership else None
        if not membership:
            membership = Membership(user_id=user.id, org_id=body.org_id, role=body.role, active=body.active)
            db.add(membership)
        else:
            membership.active = body.active
        for session in db.scalars(select(Session).where(Session.user_id == user.id)):
            session.revoked = True
        db.flush()
        return {"before": before, "membership": serialize(membership), "reason": body.reason}

    return command(
        db, actor, None, "membership.changed", body.model_dump(), request.headers.get("Idempotency-Key"), None, execute
    )


@router.get("/notifications")
def notifications(
    unread_only: bool = False,
    offset: int = Query(default=0, ge=0, le=1000000),
    actor=Depends(current_actor),
    db=Depends(get_db),
):
    conditions = [Notification.user_id == actor.user_id]
    if unread_only:
        conditions.append(Notification.read_at.is_(None))
    rows = list(
        db.scalars(
            select(Notification)
            .where(*conditions)
            .order_by(Notification.created_at.desc(), Notification.id.desc())
            .offset(offset)
            .limit(100)
        )
    )
    unread = db.scalar(
        select(func.count())
        .select_from(Notification)
        .where(Notification.user_id == actor.user_id, Notification.read_at.is_(None))
    )
    total = db.scalar(select(func.count()).select_from(Notification).where(*conditions))
    # Additive labels: the originating event, and a project name only while the user can still read that project.
    events = (
        dict(db.execute(select(Outbox.id, Outbox.event).where(Outbox.id.in_({n.outbox_id for n in rows}))).all())
        if rows
        else {}
    )
    project_ids = {n.project_id for n in rows if n.project_id}
    readable = (
        dict(
            db.execute(
                related_projects(db, actor)
                .where(Project.id.in_(project_ids))
                .with_only_columns(Project.id, Project.name)
            ).all()
        )
        if project_ids
        else {}
    )
    for project_id in project_ids - set(readable):
        try:
            related = v2_project_access(db, actor, project_id)
            readable[project_id] = related.name
        except HTTPException:
            pass
    return {
        "notifications": [
            {**serialize(n), "event": events.get(n.outbox_id), "project_name": readable.get(n.project_id)} for n in rows
        ],
        "unread": unread,
        "total": total,
        "offset": offset,
        "has_more": offset + len(rows) < total,
    }


@router.post("/notifications/read-all")
def mark_all_read(body: ReadAll | None = None, actor=Depends(current_actor), db=Depends(get_db)):
    # Same scope as GET /notifications (the signed-in user's rows); like the single read it needs no idempotency key
    # and writes no audit row, and repeating it is harmless because already-read rows are never selected.
    conditions = [Notification.user_id == actor.user_id, Notification.read_at.is_(None)]
    if body is not None and body.project_id is not None:
        conditions.append(Notification.project_id == uuid_text(body.project_id, "Invalid project ID"))
    updated = db.execute(update(Notification).where(*conditions).values(read_at=datetime.now(timezone.utc))).rowcount
    db.commit()
    unread = db.scalar(
        select(func.count())
        .select_from(Notification)
        .where(Notification.user_id == actor.user_id, Notification.read_at.is_(None))
    )
    return {"updated": updated, "unread": unread}


@router.post("/notifications/{notification_id}/read")
def mark_read(notification_id: str, actor=Depends(current_actor), db=Depends(get_db)):
    row = db.get(Notification, notification_id)
    if not row or row.user_id != actor.user_id:
        raise HTTPException(404, "Notification unavailable")
    row.read_at = row.read_at or datetime.now(timezone.utc)
    db.commit()
    return {"notification": serialize(row)}


def document_access(db, actor, row, uploading=False):
    if row.resource_kind == "profile":
        if row.resource_id:
            profile = db.get(Profile, row.resource_id)
            if not profile or profile.org_id != row.org_id:
                raise HTTPException(404, "Document unavailable")
        if row.org_id == actor.org_id or (not uploading and actor.role == "admin"):
            return
        raise HTTPException(404, "Document unavailable")
    if not row.project_id:
        raise HTTPException(404, "Document unavailable")
    project = project_access(db, actor, row.project_id, write=uploading)
    model = {
        "bid": Bid,
        "quote": Quote,
        "boq": Boq,
        "receipt": Receipt,
        "purchase_order": PurchaseOrder,
        "rfq": Rfq,
    }.get(row.resource_kind)
    resource = db.get(model, row.resource_id) if model and row.resource_id else None
    if model and (not resource or resource.project_id != project.id):
        raise HTTPException(404, "Document unavailable")
    if row.resource_kind == "project":
        if row.resource_id not in {None, project.id}:
            raise HTTPException(404, "Document unavailable")
    elif row.resource_kind in {"bid", "quote"}:
        own = actor.org_id == resource.org_id and row.org_id == resource.org_id
        if own and actor.role == ("contractor" if row.resource_kind == "bid" else "supplier"):
            return
        if uploading:
            raise HTTPException(403, "Own commercial submission required")
        if row.resource_kind == "bid" and actor.role == "customer":
            buyer(actor, project)
            return
        if row.resource_kind == "quote" and actor.role == "contractor":
            awarded_contractor(db, actor, project)
            return
        if actor.role == "admin":
            reviewer(db, actor, project)
            return
        raise HTTPException(404, "Document unavailable")
    elif row.resource_kind == "rfq" and actor.role == "supplier":
        invited = db.scalar(
            select(Invitation.id).where(Invitation.rfq_id == resource.id, Invitation.org_id == actor.org_id)
        )
        if invited and row.org_id == actor.org_id:
            return
        raise HTTPException(404, "Document unavailable")
    elif row.resource_kind == "purchase_order" and actor.role == "supplier":
        if (
            resource.supplier_org_id == actor.org_id
            and resource.released_at
            and row.org_id in {actor.org_id, project.owner_org_id, project.contractor_org_id}
        ):
            return
        raise HTTPException(404, "Document unavailable")
    elif row.resource_kind == "receipt" and actor.role == "supplier" and not uploading:
        po = db.get(PurchaseOrder, resource.po_id)
        if po and po.supplier_org_id == actor.org_id and po.released_at:
            return
        raise HTTPException(404, "Document unavailable")
    elif row.resource_kind not in {"boq", "project", "receipt", "purchase_order", "rfq"}:
        raise HTTPException(404, "Document unavailable")
    if actor.role == "contractor":
        awarded_contractor(db, actor, project)
    elif actor.role == "customer":
        if row.resource_kind == "rfq" and row.org_id != actor.org_id:
            raise HTTPException(404, "Document unavailable")
        buyer(actor, project)
    elif actor.role == "admin":
        reviewer(db, actor, project)
    else:
        raise HTTPException(404, "Document unavailable")


EVIDENCE_TYPES = {
    ".pdf": ("application/pdf", b"%PDF-"),
    ".png": ("image/png", b"\x89PNG\r\n\x1a\n"),
    ".jpg": ("image/jpeg", b"\xff\xd8\xff"),
    ".jpeg": ("image/jpeg", b"\xff\xd8\xff"),
}


@router.get("/documents/policy")
def document_policy(actor=Depends(current_actor)):
    return {
        "max_upload_bytes": settings.max_upload_bytes,
        "allowed_types": [{"extension": suffix, "mime": value[0]} for suffix, value in EVIDENCE_TYPES.items()],
    }


def target_label(kind, resource, rfq=None, supplier=None):
    """Plain-language name of a record a file is attached to; `rfq` is a quote's request, `supplier` an order's."""
    if kind == "project":
        return f"Project: {resource.name}"
    if kind == "bid":
        return f"Your contractor proposal - version {resource.version}"
    if kind == "boq":
        return f"Engineering plan - version {resource.version}"
    if kind == "rfq":
        return f"Supplier request: {resource.package} - version {resource.version}"
    if kind == "quote":
        return f"Your offer: {rfq.package} - version {resource.version}"
    if kind == "purchase_order":
        return f"Purchase order: {supplier.name} - {resource.created_at:%d %b %Y %H:%M} UTC"
    return f"Delivery receipt: {resource.line_id} - {resource.received_date:%d %b %Y}"


ATTACHMENT_MODELS = {
    "project": Project,
    "bid": Bid,
    "boq": Boq,
    "rfq": Rfq,
    "quote": Quote,
    "purchase_order": PurchaseOrder,
    "receipt": Receipt,
}
GENERIC_LABELS = {
    "profile": "Company profile",
    "project": "Project",
    "bid": "Your contractor proposal",
    "boq": "Engineering plan",
    "rfq": "Supplier request",
    "quote": "Your offer",
    "purchase_order": "Purchase order",
    "receipt": "Delivery receipt",
}


@router.get("/documents")
def list_documents(
    project_id: str | None = None,
    resource_kind: str | None = None,
    resource_id: str | None = None,
    actor=Depends(current_actor),
    db=Depends(get_db),
):
    """Files the active organization uploaded, newest first. Never another organization's, never storage details."""
    conditions = [Document.org_id == actor.org_id]
    if project_id is not None:
        conditions.append(Document.project_id == uuid_text(project_id, "Invalid project ID"))
    if resource_id is not None:
        conditions.append(Document.resource_id == uuid_text(resource_id, "Invalid evidence resource ID"))
    if resource_kind is not None:
        if resource_kind not in GENERIC_LABELS:
            raise HTTPException(422, "Unsupported evidence resource")
        conditions.append(Document.resource_kind == resource_kind)
    # Project files stay listed only while this workspace can still read the project, as download requires.
    readable = related_projects(db, actor).with_only_columns(Project.id)
    rows = list(
        db.scalars(
            select(Document)
            .where(*conditions, or_(Document.project_id.is_(None), Document.project_id.in_(readable)))
            .order_by(Document.created_at.desc(), Document.id.desc())
            .limit(200)
        )
    )
    wanted = {kind: set() for kind in ATTACHMENT_MODELS}
    for row in rows:
        if row.resource_kind == "project":
            wanted["project"].add(row.resource_id or row.project_id)
        elif row.resource_kind in wanted and row.resource_id:
            wanted[row.resource_kind].add(row.resource_id)
    records = {
        kind: {r.id: r for r in db.scalars(select(model).where(model.id.in_(ids)))} if ids else {}
        for (kind, model), ids in zip(ATTACHMENT_MODELS.items(), wanted.values())
    }
    quote_rfqs = {q.rfq_id for q in records["quote"].values()}
    requests = {r.id: r for r in db.scalars(select(Rfq).where(Rfq.id.in_(quote_rfqs)))} if quote_rfqs else {}
    supplier_ids = {po.supplier_org_id for po in records["purchase_order"].values()}
    suppliers = (
        {o.id: o for o in db.scalars(select(Organization).where(Organization.id.in_(supplier_ids)))}
        if supplier_ids
        else {}
    )

    def label(row):
        if row.resource_kind == "profile":
            return GENERIC_LABELS["profile"]
        key = (row.resource_id or row.project_id) if row.resource_kind == "project" else row.resource_id
        resource = records.get(row.resource_kind, {}).get(key)
        # A record outside the document's own project is never named; the generic label is used instead.
        if resource is None or (row.resource_kind == "project" and resource.id != row.project_id):
            return GENERIC_LABELS.get(row.resource_kind, "Attached file")
        if row.resource_kind != "project" and resource.project_id != row.project_id:
            return GENERIC_LABELS[row.resource_kind]
        rfq = requests.get(getattr(resource, "rfq_id", None))
        supplier = suppliers.get(getattr(resource, "supplier_org_id", None))
        if (row.resource_kind == "quote" and rfq is None) or (
            row.resource_kind == "purchase_order" and supplier is None
        ):
            return GENERIC_LABELS[row.resource_kind]
        return target_label(row.resource_kind, resource, rfq, supplier)

    return {
        "documents": [
            {
                "id": row.id,
                "filename": row.filename,
                "size": row.size,
                "content_type": row.mime,
                "resource_kind": row.resource_kind,
                "resource_id": row.resource_id,
                "resource_label": label(row),
                "project_id": row.project_id,
                "created_at": serialize(row.created_at),
            }
            for row in rows
        ]
    }


@router.get("/projects/{project_id}/document-targets")
def document_targets(project_id: str, actor=Depends(current_actor), db=Depends(get_db)):
    project = project_access(db, actor, project_id)
    candidates = [("project", project, f"Project: {project.name}")]
    for kind, model in [
        ("bid", Bid),
        ("boq", Boq),
        ("rfq", Rfq),
        ("quote", Quote),
        ("purchase_order", PurchaseOrder),
        ("receipt", Receipt),
    ]:
        query = select(model).where(model.project_id == project.id).order_by(model.created_at)
        if kind in {"bid", "quote"}:
            query = query.where(model.org_id == actor.org_id)
        for resource in db.scalars(query):
            rfq = db.get(Rfq, resource.rfq_id) if kind == "quote" else None
            supplier = db.get(Organization, resource.supplier_org_id) if kind == "purchase_order" else None
            candidates.append((kind, resource, target_label(kind, resource, rfq, supplier)))
    targets = []
    for kind, resource, name in candidates:
        attachment = Document(
            project_id=project.id, org_id=actor.org_id, resource_kind=kind, resource_id=resource.id
        )
        try:
            document_access(db, actor, attachment, uploading=True)
        except HTTPException as error:
            if error.status_code not in {403, 404}:
                raise
            continue
        targets.append({"resource_kind": kind, "resource_id": resource.id, "label": name})
    message = None
    if not targets:
        if actor.role == "contractor":
            message = "Create your contractor proposal first, then attach its supporting files here. Company certificates can be added from your profile."
        elif actor.role == "supplier":
            message = "Create your supplier offer first, then attach its supporting files here. Company certificates can be added from your profile."
        else:
            message = "No records are available for attachments in this project."
    return {"targets": targets, "message": message}


@router.post("/documents")
async def upload_document(
    file: UploadFile = File(...),
    resource_kind: str = Form(...),
    project_id: str | None = Form(None),
    resource_id: str | None = Form(None),
    actor=Depends(current_actor),
    db=Depends(get_db),
):
    require_role(actor, "customer", "contractor", "supplier", "admin")
    if resource_kind not in {"profile", "project", "bid", "quote", "boq", "receipt", "purchase_order", "rfq"}:
        raise HTTPException(422, "Unsupported evidence resource")
    if project_id:
        project = project_access(db, actor, project_id, write=True)
    else:
        project = None
        if resource_kind != "profile":
            raise HTTPException(422, "Project relationship required")
    if resource_id:
        from uuid import UUID

        try:
            UUID(resource_id)
        except ValueError:
            raise HTTPException(422, "Invalid evidence resource ID")
    filename = Path(file.filename or "").name
    suffix = Path(filename).suffix.lower()
    if suffix not in EVIDENCE_TYPES or not filename or len(filename) > 240:
        raise HTTPException(422, "Upload a PDF, PNG or JPEG evidence file")
    contents = await file.read(settings.max_upload_bytes + 1)
    mime, signature = EVIDENCE_TYPES[suffix]
    if len(contents) > settings.max_upload_bytes:
        limit = settings.max_upload_bytes / (1024 * 1024)
        raise HTTPException(413, f"This file is too large. Maximum file size: {limit:g} MB.")
    if not contents.startswith(signature) or file.content_type != mime:
        raise HTTPException(422, "The file contents do not match a valid PDF, PNG or JPEG. Choose the original file.")
    # Active PDF actions are not accepted by the academic evidence adapter.
    if suffix == ".pdf" and any(
        marker in contents for marker in (b"/JavaScript", b"/JS", b"/OpenAction", b"/Launch", b"/EmbeddedFile")
    ):
        raise HTTPException(422, "Active PDF content is not allowed")
    key = str(uuid4()) + suffix
    root = settings.upload_dir.resolve()
    root.mkdir(parents=True, exist_ok=True)
    target = root / key
    row = Document(
        project_id=project_id,
        org_id=actor.org_id,
        resource_kind=resource_kind,
        resource_id=resource_id,
        filename=filename,
        storage_key=key,
        mime=mime,
        size=len(contents),
        sha256=hashlib.sha256(contents).hexdigest(),
        actor_id=actor.user_id,
    )
    document_access(db, actor, row, uploading=True)
    try:
        target.write_bytes(contents)
        db.add(row)
        db.flush()
        emit(db, actor, project, "document.uploaded", {"document_id": row.id, "sha256": row.sha256, "size": row.size})
        db.commit()
    except Exception:
        db.rollback()
        target.unlink(missing_ok=True)
        raise
    return {"document": serialize(row)}


@router.get("/documents/{document_id}/download")
def download(document_id: str, actor=Depends(current_actor), db=Depends(get_db)):
    row = db.get(Document, document_id)
    if not row:
        raise HTTPException(404, "Document unavailable")
    document_access(db, actor, row)
    path = settings.upload_dir.resolve() / row.storage_key
    if not path.is_file():
        raise HTTPException(404, "Evidence bytes unavailable")
    return FileResponse(
        path,
        media_type=row.mime,
        filename=row.filename,
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"},
    )
