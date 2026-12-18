from uuid import uuid4
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from app.core.config import settings
from app.core.db import engine
from app.core.db import SessionLocal
from app.core.security import token_hash
from app.models import Audit, Membership, Session as LoginSession
from sqlalchemy import select
from app.modules.identity import router as identity_router
from app.modules.workflow import router as workflow_router
from app.modules.marketplace_v2 import router as marketplace_v2_router
from app.modules.platform_v2 import router as platform_v2_router
from app.modules.execution_v2 import router as execution_v2_router, orders_router as v2_orders_router
from app.modules.exports_v2 import router as exports_v2_router

app = FastAPI(title="ProcurePlan Solar", version="0.1.0", docs_url="/api/v1/docs", openapi_url="/api/v1/openapi.json")
app.include_router(identity_router)
app.include_router(workflow_router)
app.include_router(marketplace_v2_router)
app.include_router(platform_v2_router)
app.include_router(execution_v2_router)
app.include_router(v2_orders_router)
app.include_router(exports_v2_router)


@app.middleware("http")
async def boundary(request: Request, call_next):
    request_id = str(uuid4())
    request.state.request_id = request_id
    if request.url.path.startswith("/api/v1") and request.method not in {"GET", "HEAD", "OPTIONS"}:
        if settings.maintenance:
            return JSONResponse(
                {"detail": "Maintenance checkpoint; retry later", "request_id": request_id}, status_code=503
            )
        if request.headers.get("Origin") != settings.app_origin:
            return JSONResponse({"detail": "Origin verification failed", "request_id": request_id}, status_code=403)
    response = await call_next(request)
    if response.status_code in {403, 404} and request.cookies.get("pp_session"):
        # Denial evidence has no request body, query, cookie or commercial data.
        # A separate transaction records refused reads; it never commits an
        # unfinished domain command from the request's session.
        with SessionLocal() as audit_db:
            login = audit_db.scalar(
                select(LoginSession).where(
                    LoginSession.token_hash == token_hash(request.cookies["pp_session"]),
                    LoginSession.revoked.is_(False),
                )
            )
            member = audit_db.get(Membership, login.membership_id) if login and login.membership_id else None
            if member and member.active:
                audit_db.add(
                    Audit(
                        actor_id=login.user_id,
                        org_id=member.org_id,
                        project_id=None,
                        action="access.denied",
                        data={"path": request.url.path, "status": response.status_code},
                    )
                )
                audit_db.commit()
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["Cache-Control"] = "private, no-store"
    return response


@app.exception_handler(IntegrityError)
async def integrity_error(request, exc):
    return JSONResponse(
        {
            "detail": "Conflicting state or invalid relationship; reload and retry",
            "request_id": request.state.request_id,
        },
        status_code=409,
    )


@app.exception_handler(SQLAlchemyError)
async def database_error(request, exc):
    return JSONResponse(
        {"detail": "Database operation unavailable", "request_id": request.state.request_id}, status_code=503
    )


@app.get("/api/v1/health")
def health():
    return {"status": "ok", "version": "0.1.0"}


@app.get("/api/v1/ready")
def ready():
    with engine.connect() as connection:
        connection.execute(text("SELECT 1 FROM alembic_version"))
    return {"status": "ready", "database": "postgresql"}
