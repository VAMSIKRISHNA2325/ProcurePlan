"""A workspace selection can select existing authority, never create or expand it."""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.main import app
from app.models import Membership, Organization, Session as LoginSession, User

PASSWORD = "Only-For-Disposable-Tests123!"


def sign_in(account, role):
    client = TestClient(app, headers={"Origin": "http://localhost:3000"})
    response = client.post("/api/v1/auth/login", json={"email": account["email"],
                           "password": PASSWORD, "intended_role": role})
    return client, response


@pytest.mark.parametrize("account,role", [
    ("customer", "customer"), ("contractor-1", "contractor"),
    ("supplier-1", "supplier"), ("reviewer", "admin"),
])
def test_existing_role_selects_only_assigned_membership(dataset, account, role):
    client, reply = sign_in(dataset[account], role)
    try:
        assert reply.status_code == 200, reply.text
        assert reply.json()["active_membership"]["role"] == role
        assert client.get("/api/v1/auth/me").json()["active_membership"]["role"] == role
        client.headers["X-CSRF-Token"] = reply.json()["csrf_token"]
        assert client.post("/api/v1/auth/logout").status_code == 200
        assert client.get("/api/v1/auth/me").status_code == 401
    finally:
        client.close()


def test_wrong_role_does_not_create_session_or_grant_workspace(dataset, database):
    with Session(database) as db:
        before = db.scalar(select(func.count(LoginSession.id)))
    client, response = sign_in(dataset["customer"], "observer")
    try:
        assert response.status_code == 403
        assert "pp_session" not in client.cookies
        assert client.get("/api/v1/auth/me").status_code == 401
        with Session(database) as db:
            assert db.scalar(select(func.count(LoginSession.id))) == before
    finally:
        client.close()


def test_multiple_memberships_selects_the_requested_existing_role(dataset, database):
    with Session(database) as db, db.begin():
        added = Membership(user_id=dataset["customer"]["user_id"],
                           org_id=dataset["supplier-1"]["org_id"], role="supplier", active=True)
        db.add(added)
    for role in ("supplier", "customer"):
        client, response = sign_in(dataset["customer"], role)
        try:
            assert response.status_code == 200, response.text
            assert response.json()["active_membership"]["role"] == role
        finally:
            client.close()


def test_monitoring_admin_membership_keeps_monitoring_scope(dataset, database):
    with Session(database) as db, db.begin():
        template = db.get(User, dataset["customer"]["user_id"])
        user = User(email=f"monitor-{uuid4().hex}@example.test", name="Simulated platform monitor",
                    password_hash=template.password_hash, active=True)
        org = Organization(name="Simulated monitoring organization", simulated=True)
        db.add_all([user, org])
        db.flush()
        db.add(Membership(user_id=user.id, org_id=org.id, role="observer", active=True))
        account = {"email": user.email}
    client, response = sign_in(account, "observer")
    try:
        assert response.status_code == 200, response.text
        assert response.json()["active_membership"]["role"] == "observer"
        assert client.get("/api/v1/v2/platform/traffic").status_code == 200
        assert client.get("/api/v1/v2/projects").status_code == 403
    finally:
        client.close()
