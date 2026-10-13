"""Controlled amendments, cancellation and identity abuse regressions."""

from copy import deepcopy
from datetime import datetime, timedelta, timezone
import secrets
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import token_hash
from app.models import Audit, Award, Project, PurchaseOrder, ResetToken
from tests.integration import test_security_review as review
from tests.integration import test_workflow as workflow

review_case = review.review_case
receipt_scenario = workflow.receipt_scenario
pytestmark = pytest.mark.integration


def test_cancel_unreleased_awards_releases_reservation_once(review_case, database):
    case = review_case
    approved = case.post(
        "customer", f"/portfolios/{case.portfolio['id']}/approve", {"reason": "Approve simulated feasible commitments"}
    )
    assert approved["status"] == "APPROVED"
    body = {"reason": "Buyer cancels before any commercial release", "expected_revision": case.revision}
    key = str(uuid4())
    canceled = case.post("customer", f"/portfolios/{case.portfolio['id']}/cancel", body, key=key)
    assert canceled["status"] == "CANCELLED"
    assert case.post("customer", f"/portfolios/{case.portfolio['id']}/cancel", body, key=key) == canceled
    with Session(database) as db:
        assert db.get(Project, case.pid).reserved == 0
        assert not db.scalar(
            select(Award.id).where(Award.project_id == case.pid, Award.kind == "supplier", Award.active.is_(True))
        )
        assert (
            len(list(db.scalars(select(Audit).where(Audit.project_id == case.pid, Audit.action == "portfolio.cancel"))))
            == 1
        )


def test_po_amendment_requires_independent_review_and_preserves_commitment(receipt_scenario, client_factory, database):
    contractor, customer, reviewer = client_factory("contractor-1"), client_factory(), client_factory("reviewer")
    pid, poid = receipt_scenario["project_id"], receipt_scenario["po_id"]
    with Session(database) as db:
        original = deepcopy(db.get(PurchaseOrder, poid).data)
        reserved = db.get(Project, pid).reserved
    path = f"/api/v1/purchase-orders/{poid}/amend"

    def amend(client, payload, expected=200):
        response = workflow.post(
            client,
            path,
            {
                "expected_revision": workflow.revision(client, pid),
                "reason": "Audited controlled simulated amendment",
                "data": payload,
            },
        )
        assert response.status_code == expected, response.text
        return response.json()

    amend(contractor, {"changes": {"total": "1"}}, 422)
    proposal = amend(
        contractor,
        {"changes": {"terms": "New simulated terms approved by buyer", "line_dates": {"modules": "2027-07-01"}}},
    )
    amend(customer, {"stage": "approve", "proposal_id": proposal["id"]}, 409)
    amend(contractor, {"stage": "review", "proposal_id": proposal["id"]}, 403)
    amend(reviewer, {"stage": "review", "proposal_id": proposal["id"]})
    successor = amend(customer, {"stage": "approve", "proposal_id": proposal["id"]})
    assert successor["status"] == "RELEASED" and successor["id"] != poid
    with Session(database) as db:
        old = db.get(PurchaseOrder, poid)
        assert old.data == original and old.status == "SUPERSEDED"
        assert db.get(Project, pid).reserved == reserved
        assert db.get(PurchaseOrder, successor["id"]).total == old.total


def test_password_reset_single_use_expiry_revokes_existing_sessions(client_factory, database, dataset):
    client = client_factory()
    raw = secrets.token_urlsafe(48)
    with Session(database) as db:
        db.add(
            ResetToken(
                user_id=dataset["customer"]["user_id"],
                token_hash=token_hash(raw),
                expires_at=datetime.now(timezone.utc) + timedelta(minutes=10),
            )
        )
        db.commit()
    payload = {"token": raw, "password": "A-New-Disposable-Password123!"}
    assert client.post("/api/v1/auth/reset", json=payload).status_code == 200
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.post("/api/v1/auth/reset", json=payload).status_code == 422
    assert (
        client.post(
            "/api/v1/auth/login", json={"email": dataset["customer"]["email"], "password": payload["password"]}
        ).status_code
        == 200
    )
    expired = secrets.token_urlsafe(48)
    with Session(database) as db:
        db.add(
            ResetToken(
                user_id=dataset["customer"]["user_id"],
                token_hash=token_hash(expired),
                expires_at=datetime.now(timezone.utc) - timedelta(seconds=1),
            )
        )
        db.commit()
    assert client.post("/api/v1/auth/reset", json={**payload, "token": expired}).status_code == 422


def test_login_rate_limit_and_reset_request_do_not_disclose_accounts(client_factory, dataset):
    client = client_factory()
    replies = [
        client.post("/api/v1/auth/login", json={"email": dataset["supplier-1"]["email"], "password": "incorrect"})
        for _ in range(11)
    ]
    assert all(r.status_code == 401 for r in replies[:10]) and replies[-1].status_code == 429
    present = client.post("/api/v1/auth/reset-request", json={"email": dataset["customer"]["email"]})
    absent = client.post("/api/v1/auth/reset-request", json={"email": "absent@demo.procureplan.local"})
    assert present.status_code == absent.status_code == 200 and present.json() == absent.json()


def test_required_rfq_evidence_excludes_missing_documents(review_case):
    case = review_case
    amended = case.post(
        "contractor-1",
        f"/rfqs/{case.rfq['id']}/amend",
        {
            "deadline": "2026-11-01T06:00:00+00:00",
            "reason": "Require common simulated certificate evidence",
            "data": {"documents": ["compliance.pdf"]},
        },
    )
    attached = case.clients["supplier-1"].post(
        "/api/v1/documents",
        data={"project_id": case.pid, "resource_kind": "rfq", "resource_id": amended["id"]},
        files={"file": ("compliance.pdf", b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n%%EOF", "application/pdf")},
    )
    assert attached.status_code == 200, attached.text
    for n in (1, 2):
        body = review.quote_body(n)
        if n == 1:
            body["data"]["documents"] = [attached.json()["document"]["id"]]
        case.post(f"supplier-{n}", f"/rfqs/{amended['id']}/quotes", body, status=201)
    ahp = case.post("contractor-1", f"/rfqs/{amended['id']}/ahp", review.hierarchy())
    case.post("contractor-1", f"/runs/{ahp['id']}/approve")
    ranked = case.post("contractor-1", f"/rfqs/{amended['id']}/rank", {"ahp_run_id": ahp["id"]})
    assert len(ranked["data"]["result"]["rankings"]) == 1
    assert any(
        failure["code"] == "MISSING_DOCUMENT"
        for excluded in ranked["data"]["result"]["eligibility"]["excluded"]
        for failure in excluded["failures"]
    )


def test_custom_brief_freezes_scope_and_validates_unique_lines(client_factory):
    client = client_factory()
    body = {
        "name": "SIMULATED custom solar brief",
        "project_type": "custom",
        "reference_scope": [{"id": "site-works", "description": "Custom site preparation scope", "mandatory": True}],
        "capacity_dc": "1",
        "capacity_ac": "1",
        "location": "Punjab site",
        "region": "Punjab",
        "budget": "10000",
        "start_date": "2026-11-01",
        "target_date": "2027-04-01",
        "priorities": {"cost": 1, "quality": 1, "schedule": 1, "risk": 1, "experience": 1},
    }
    invalid = workflow.post(client, "/api/v1/projects", {**body, "reference_scope": body["reference_scope"] * 2})
    assert invalid.status_code == 422
    response = workflow.post(client, "/api/v1/projects", body)
    assert response.status_code == 201, response.text
    detail = client.get(f"/api/v1/projects/{response.json()['id']}").json()
    assert detail["preferences"]["data"]["project_type"] == "custom"
    assert detail["preferences"]["data"]["reference_scope"] == body["reference_scope"]
