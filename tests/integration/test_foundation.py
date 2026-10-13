from datetime import datetime, timedelta, timezone
from io import BytesIO
from uuid import uuid4
import pytest
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from app.models import Audit, Membership, Notification, Outbox, Project, Session as LoginSession
from app.core.security import token_hash

pytestmark = pytest.mark.integration


def test_real_postgresql_migration_constraints(database, dataset):
    assert len(inspect(database).get_table_names()) >= 30
    with database.connect() as connection:
        assert "17.11" in connection.scalar(text("SELECT version()"))
        assert connection.scalar(text("SELECT count(*) FROM pg_constraint WHERE contype='f'")) >= 50
        assert (
            connection.scalar(text("SELECT count(*) FROM pg_indexes WHERE indexname='uq_active_contractor_award'")) == 1
        )


def test_sessions_workspace_csrf_revocation(client_factory, dataset):
    client = client_factory(workspace=False)
    me = client.get("/api/v1/auth/me").json()
    assert me["active_membership"] is None and len(me["memberships"]) == 2
    assert client.get("/api/v1/projects").status_code == 403
    assert (
        client.post(
            "/api/v1/auth/workspace", json={"membership_id": dataset["supplier-1"]["membership_id"]}
        ).status_code
        == 403
    )
    assert (
        client.post("/api/v1/auth/workspace", json={"membership_id": dataset["customer"]["membership_id"]}).status_code
        == 200
    )
    token = client.headers.pop("X-CSRF-Token")
    assert client.post("/api/v1/auth/logout").status_code == 403
    client.headers["X-CSRF-Token"] = token
    assert client.post("/api/v1/auth/logout", headers={"Origin": "https://attacker.invalid"}).status_code == 403
    assert client.post("/api/v1/auth/logout").status_code == 200
    assert client.get("/api/v1/auth/me").status_code == 401


def test_role_revocation_takes_effect_immediately(database, client_factory, dataset):
    client = client_factory("supplier-1")
    with Session(database) as db:
        db.get(Membership, dataset["supplier-1"]["membership_id"]).active = False
        db.commit()
    assert client.get("/api/v1/profiles/me").status_code == 403


def test_expired_sessions_are_denied(database, client_factory):
    client = client_factory("supplier-1")
    raw = client.cookies.get("pp_session")
    with Session(database) as db:
        db.scalar(select(LoginSession).where(LoginSession.token_hash == token_hash(raw))).expires_at = datetime.now(
            timezone.utc
        ) - timedelta(seconds=1)
        db.commit()
    assert client.get("/api/v1/auth/me").status_code == 401


def test_cross_organization_project_isolation(client_factory, dataset):
    customer = client_factory()
    rows = customer.get("/api/v1/projects").json()
    assert {p["id"] for p in rows} == {dataset["project"]["id"]}
    assert customer.get(f"/api/v1/projects/{dataset['other-project']['id']}").status_code == 404
    supplier = client_factory("supplier-1")
    assert supplier.get(f"/api/v1/projects/{dataset['project']['id']}").status_code == 404
    assert supplier.get("/api/v1/projects").json() == []


def test_private_evidence_and_malicious_upload(client_factory, dataset):
    owner = client_factory("supplier-1")
    rejected = owner.post(
        "/api/v1/documents",
        data={"resource_kind": "profile"},
        files={"file": ("unsafe.exe", BytesIO(b"MZunsafe"), "application/octet-stream")},
    )
    assert rejected.status_code == 422
    rejected = owner.post(
        "/api/v1/documents",
        data={"resource_kind": "profile"},
        files={"file": ("fake.pdf", BytesIO(b"html content"), "application/pdf")},
    )
    assert rejected.status_code == 422
    rejected = owner.post(
        "/api/v1/documents",
        data={"resource_kind": "profile"},
        files={"file": ("active.pdf", BytesIO(b"%PDF-1.4 /JavaScript bad"), "application/pdf")},
    )
    assert rejected.status_code == 422
    content = b"%PDF-1.4\nSimulated evidence\n%%EOF"
    uploaded = owner.post(
        "/api/v1/documents",
        data={"resource_kind": "profile"},
        files={"file": ("certificate.pdf", BytesIO(content), "application/pdf")},
    )
    assert uploaded.status_code == 200, uploaded.text
    identifier = uploaded.json()["document"]["id"]
    download = owner.get(f"/api/v1/documents/{identifier}/download")
    assert download.content == content and "attachment" in download.headers["content-disposition"]
    competitor = client_factory("supplier-2")
    assert competitor.get(f"/api/v1/documents/{identifier}/download").status_code == 404
    reviewer = client_factory("reviewer")
    assert reviewer.get(f"/api/v1/documents/{identifier}/download").status_code == 200


def test_profile_verification_role_and_audit(database, client_factory, dataset):
    supplier, reviewer = client_factory("supplier-1"), client_factory("reviewer")
    profile = supplier.get("/api/v1/profiles/me").json()["profile"]
    assert (
        supplier.post(
            f"/api/v1/profiles/{profile['id']}/verify",
            json={"status": "VERIFIED", "reason": "independent evidence", "expected_revision": 1},
        ).status_code
        == 403
    )
    result = reviewer.post(
        f"/api/v1/profiles/{profile['id']}/verify",
        json={"status": "REJECTED", "reason": "Expired evidence needs revision", "expected_revision": 1},
    )
    assert result.status_code == 200
    assert result.json()["profile"]["status"] == "REJECTED"
    with Session(database) as db:
        assert db.scalar(select(Audit).where(Audit.action == "profile.verified")).data["before"] == "VERIFIED"


def test_immutable_audit_and_transactional_outbox(database, client_factory, dataset):
    customer = client_factory()
    pid = dataset["project"]["id"]
    response = customer.post(f"/api/v1/projects/{pid}/submit", json={"expected_revision": 1})
    assert response.status_code == 200, response.text
    with database.connect() as connection:
        assert connection.scalar(text("SELECT count(*) FROM audit_logs WHERE action='project.submit'")) == 1
        assert connection.scalar(text("SELECT count(*) FROM outbox WHERE event='project.submit'")) == 1
    with pytest.raises(DBAPIError, match="immutable"):
        with database.begin() as connection:
            connection.execute(text("UPDATE audit_logs SET action='tampered'"))
    from app.worker import drain_once

    drain_once()
    before = 0
    with Session(database) as db:
        before = len(list(db.scalars(select(Notification))))
        assert before >= 2
        for event in db.scalars(select(Outbox)):
            event.processed_at = None
        db.commit()
    drain_once()
    with Session(database) as db:
        assert len(list(db.scalars(select(Notification)))) == before


def test_optimistic_revision_idempotent_retry_and_payload_binding(database, client_factory, dataset):
    customer = client_factory()
    pid = dataset["project"]["id"]
    key = str(uuid4())
    response = customer.post(
        f"/api/v1/projects/{pid}/submit", json={"expected_revision": 1}, headers={"Idempotency-Key": key}
    )
    assert response.status_code == 200, response.text
    again = customer.post(
        f"/api/v1/projects/{pid}/submit", json={"expected_revision": 1}, headers={"Idempotency-Key": key}
    )
    assert again.json() == response.json()
    assert (
        customer.post(
            f"/api/v1/projects/{pid}/submit", json={"expected_revision": 2}, headers={"Idempotency-Key": key}
        ).status_code
        == 409
    )
    assert (
        customer.patch(
            f"/api/v1/projects/{pid}",
            json={"expected_revision": 1, "name": "Another title"},
            headers={"Idempotency-Key": str(uuid4())},
        ).status_code
        == 409
    )
    with Session(database) as db:
        assert db.get(Project, pid).revision == 2
        assert len(list(db.scalars(select(Audit).where(Audit.action == "project.submit")))) == 1
