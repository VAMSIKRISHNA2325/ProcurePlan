"""PostgreSQL risk checks independent of the complete acceptance demonstration."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Award,
    Bid,
    Boq,
    DecisionRun,
    Inspection,
    Portfolio,
    Profile,
    Project,
    PurchaseOrder,
    Receipt,
    Rfq,
    Tender,
)

pytestmark = pytest.mark.integration


def post(client, url, body, key=None):
    return client.post(url, json=body, headers={"Idempotency-Key": key or str(uuid4())})


def revision(client, project_id):
    response = client.get(f"/api/v1/projects/{project_id}")
    assert response.status_code == 200, response.text
    return response.json()["project"]["revision"]


def test_project_creation_retry_does_not_create_another_project(database, client_factory):
    client = client_factory()
    body = {
        "name": "Retry-safe simulated project",
        "capacity_dc": "5",
        "capacity_ac": "4",
        "location": "Jalandhar",
        "region": "Punjab",
        "budget": "10000000.00",
        "start_date": "2026-11-01",
        "target_date": "2027-08-01",
        "priorities": {"cost": 30, "quality": 30, "schedule": 20, "risk": 10, "experience": 10},
        "guardrails": {"max_suppliers": 4},
    }
    key = str(uuid4())
    first = post(client, "/api/v1/projects", body, key)
    assert first.status_code == 201, first.text
    retried = post(client, "/api/v1/projects", body, key)
    assert retried.status_code == 201 and retried.json() == first.json()
    changed = post(client, "/api/v1/projects", {**body, "budget": "11000000.00"}, key)
    assert changed.status_code == 409
    with Session(database) as db:
        assert len(list(db.scalars(select(Project).where(Project.name == body["name"])))) == 1


def test_draft_validation_and_customer_isolation(client_factory, dataset):
    owner, other = client_factory(), client_factory("other-customer")
    pid = dataset["project"]["id"]
    invalid = post(
        owner,
        f"/api/v1/projects/{pid}/preferences",
        {
            "expected_revision": 1,
            "reason": "Experience-only case must fail",
            "priorities": {"cost": 0, "quality": 0, "schedule": 0, "risk": 0, "experience": 100},
            "guardrails": {"max_suppliers": 4},
        },
    )
    assert invalid.status_code == 422
    assert revision(owner, pid) == 1
    assert post(other, f"/api/v1/projects/{pid}/submit", {"expected_revision": 1}).status_code == 404
    assert owner.patch(f"/api/v1/projects/{pid}", json={"budget": "100.001", "expected_revision": 1}).status_code == 422
    assert revision(owner, pid) == 1


@pytest.fixture
def receipt_scenario(database, dataset):
    """A labeled execution fixture isolates receipt/inspection policy from ranking.

    Acceptance tests exercise how these records are actually awarded and released.
    This fixture intentionally creates a pre-existing released commitment.
    """
    now = datetime.now(timezone.utc)
    due_date = (now - timedelta(days=1)).astimezone(ZoneInfo("Asia/Kolkata")).date()
    with Session(database, expire_on_commit=False) as db:
        project = db.get(Project, dataset["project"]["id"])
        project.contractor_org_id = dataset["contractor-1"]["org_id"]
        project.status = "PO_RELEASED"
        project.reserved = Decimal("10000")
        tender = Tender(
            project_id=project.id,
            version=1,
            deadline=now - timedelta(days=5),
            status="AWARDED",
            data={"fixture": "isolated receipt test"},
        )
        db.add(tender)
        db.flush()
        run = DecisionRun(
            project_id=project.id,
            kind="TENDER",
            data={"fixture": "isolated receipt test"},
            input_hash="0" * 64,
            algorithm_version="procureplan-1",
            status="APPROVED",
            actor_id=dataset["reviewer"]["user_id"],
        )
        db.add(run)
        db.flush()
        bid = Bid(
            project_id=project.id,
            tender_id=tender.id,
            org_id=project.contractor_org_id,
            version=1,
            data={"fixture": "isolated receipt test"},
            total=10000,
            materials=10000,
            fee=0,
            works=0,
            actor_id=dataset["contractor-1"]["user_id"],
        )
        db.add(bid)
        db.flush()
        db.add(
            Award(
                project_id=project.id,
                kind="contractor",
                resource_id=tender.id,
                org_id=project.contractor_org_id,
                bid_id=bid.id,
                run_id=run.id,
                active=True,
                data={"fixture": "isolated receipt test"},
                actor_id=dataset["customer"]["user_id"],
            )
        )
        portfolio = Portfolio(
            project_id=project.id,
            run_ids=[],
            data={"result": {"selected": [], "coordination_cost": "0"}},
            total=10000,
            status="APPROVED",
            actor_id=dataset["contractor-1"]["user_id"],
            approver_id=dataset["customer"]["user_id"],
        )
        db.add(portfolio)
        db.flush()
        po = PurchaseOrder(
            project_id=project.id,
            supplier_org_id=dataset["supplier-1"]["org_id"],
            portfolio_id=portfolio.id,
            status="RELEASED",
            total=10000,
            actor_id=dataset["contractor-1"]["user_id"],
            approver_id=dataset["customer"]["user_id"],
            released_at=now - timedelta(days=3),
            data={
                "fixture": "SIMULATED isolated receipt test",
                "lines": [
                    {
                        "line_id": "modules",
                        "quantity": "100",
                        "total": "10000",
                        "promised_arrival": due_date.isoformat(),
                        "required_on_site": due_date.isoformat(),
                    }
                ],
                "tranches": [{"id": "modules", "quantity": "100", "due_date": due_date.isoformat()}],
            },
        )
        db.add(po)
        db.commit()
        return {"project_id": project.id, "po_id": po.id, "line_id": "modules"}


def test_receipt_replay_defects_replacements_and_kpi_denominators(database, client_factory, receipt_scenario):
    actor = client_factory("contractor-1")
    pid, po_id = receipt_scenario["project_id"], receipt_scenario["po_id"]
    key = str(uuid4())
    received_date = datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat()
    body = {
        "line_id": "modules",
        "quantity": "60",
        "received_date": received_date,
        "expected_revision": revision(actor, pid),
    }
    first = post(actor, f"/api/v1/purchase-orders/{po_id}/receipts", body, key)
    assert first.status_code == 200, first.text
    receipt_id = first.json()["id"]
    duplicate = post(actor, f"/api/v1/purchase-orders/{po_id}/receipts", body, key)
    assert duplicate.status_code == 200 and duplicate.json() == first.json()
    with Session(database) as db:
        assert len(list(db.scalars(select(Receipt).where(Receipt.po_id == po_id)))) == 1
    overflow = post(
        actor,
        f"/api/v1/purchase-orders/{po_id}/receipts",
        {**body, "quantity": "41", "expected_revision": revision(actor, pid)},
    )
    assert overflow.status_code == 422
    incomplete = post(
        actor,
        f"/api/v1/receipts/{receipt_id}/inspect",
        {"accepted": "50", "rejected": "9", "reason": "Incomplete cohort", "expected_revision": revision(actor, pid)},
    )
    assert incomplete.status_code == 422
    inspected = post(
        actor,
        f"/api/v1/receipts/{receipt_id}/inspect",
        {"accepted": "50", "rejected": "10", "reason": "Ten damaged units", "expected_revision": revision(actor, pid)},
    )
    assert inspected.status_code == 200, inspected.text
    again = post(
        actor,
        f"/api/v1/receipts/{receipt_id}/inspect",
        {
            "accepted": "50",
            "rejected": "10",
            "reason": "A second final inspection",
            "expected_revision": revision(actor, pid),
        },
    )
    assert again.status_code == 409
    metrics = actor.get(f"/api/v1/projects/{pid}/performance").json()["suppliers"][0]["kpis"]
    assert metrics["received"] == "60.0000"
    assert Decimal(metrics["original_outstanding"]) == 40
    assert Decimal(metrics["replacement_obligation"]) == 10
    assert metrics["qar"] == pytest.approx(100 * 50 / 60, abs=1e-9)
    assert metrics["otd"] == 0
    replacement_overflow = post(
        actor,
        f"/api/v1/purchase-orders/{po_id}/receipts",
        {**body, "quantity": "11", "replacement_for": receipt_id, "expected_revision": revision(actor, pid)},
    )
    assert replacement_overflow.status_code == 422
    replacement = post(
        actor,
        f"/api/v1/purchase-orders/{po_id}/receipts",
        {**body, "quantity": "10", "replacement_for": receipt_id, "expected_revision": revision(actor, pid)},
    )
    assert replacement.status_code == 200, replacement.text
    updated = actor.get(f"/api/v1/projects/{pid}/performance").json()["suppliers"][0]["kpis"]
    assert Decimal(updated["original_outstanding"]) == 40
    assert Decimal(updated["replacement_obligation"]) == 10
    assert Decimal(updated["pending"]) == 10
    with Session(database) as db:
        assert len(list(db.scalars(select(Inspection)))) == 1


def test_supplier_receipt_permission_and_project_commercial_projection(client_factory, receipt_scenario):
    supplier, competitor = client_factory("supplier-1"), client_factory("supplier-2")
    pid, po_id = receipt_scenario["project_id"], receipt_scenario["po_id"]
    project = supplier.get(f"/api/v1/projects/{pid}")
    assert project.status_code == 200, project.text
    projected = project.json()["project"]
    assert not {"budget", "fee", "works", "reserved", "contingency", "owner_org_id"} & set(projected)
    assert (
        post(
            supplier,
            f"/api/v1/purchase-orders/{po_id}/receipts",
            {
                "line_id": "modules",
                "quantity": "1",
                "received_date": datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat(),
                "expected_revision": projected["revision"],
            },
        ).status_code
        == 403
    )
    assert competitor.get(f"/api/v1/purchase-orders/{po_id}").status_code in {403, 404}


def test_inconsistent_ahp_and_superseded_baseline_cannot_be_approved(
    database, client_factory, dataset, receipt_scenario
):
    pid = receipt_scenario["project_id"]
    with Session(database, expire_on_commit=False) as db:
        line = {
            "id": "modules",
            "description": "Simulated modules",
            "category": "modules",
            "quantity": "100",
            "unit": "unit",
            "specification": "Reviewed simulated module specification",
            "activity_id": "install",
        }
        boq = Boq(
            project_id=pid,
            version=1,
            status="APPROVED",
            actor_id=dataset["contractor-1"]["user_id"],
            reviewer_id=dataset["reviewer"]["user_id"],
            approver_id=dataset["customer"]["user_id"],
            data={"lines": [line], "warnings": [], "change_summary": "Isolated AHP risk fixture"},
        )
        db.add(boq)
        db.flush()
        rfq = Rfq(
            project_id=pid,
            boq_id=boq.id,
            package="modules",
            version=1,
            status="OPEN",
            deadline=datetime.now(timezone.utc) + timedelta(days=1),
            data={
                "lines": [line],
                "warranty_months": 12,
                "capacity_window": "default",
                "required_on_site": {},
                "terms": "Simulated fixture",
            },
        )
        db.add(rfq)
        db.commit()
        rfq_id = rfq.id
    actor = client_factory("contractor-1")
    criteria = [
        {"id": "cost", "group": "cost", "direction": "cost"},
        *[{"id": f"q{i}", "group": "quality", "direction": "benefit"} for i in range(3)],
        {"id": "lead", "group": "schedule", "direction": "cost"},
        {"id": "risk", "group": "risk", "direction": "cost"},
    ]
    matrix = [[1, 5, 9], [1 / 5, 1, 7], [1 / 9, 1 / 7, 1]]
    groups = [
        {"id": "cost", "criterion_ids": ["cost"], "matrix": [[1]]},
        {"id": "quality", "criterion_ids": ["q0", "q1", "q2"], "matrix": matrix},
        {"id": "schedule", "criterion_ids": ["lead"], "matrix": [[1]]},
        {"id": "risk", "criterion_ids": ["risk"], "matrix": [[1]]},
    ]
    calculated = post(
        actor,
        f"/api/v1/rfqs/{rfq_id}/ahp",
        {"groups": groups, "criteria": criteria, "expected_revision": revision(actor, pid)},
    )
    assert calculated.status_code == 200, calculated.text
    failed_run = calculated.json()
    assert failed_run["data"]["result"]["groups"]["quality"]["cr"] == pytest.approx(0.17971427575388504, abs=1e-9)
    assert (
        post(actor, f"/api/v1/runs/{failed_run['id']}/approve", {"expected_revision": revision(actor, pid)}).status_code
        == 422
    )
    groups[1] = {**groups[1], "matrix": [[1, 2, 4], [0.5, 1, 2], [0.25, 0.5, 1]]}
    consistent = post(
        actor,
        f"/api/v1/rfqs/{rfq_id}/ahp",
        {"groups": groups, "criteria": criteria, "expected_revision": revision(actor, pid)},
    )
    assert consistent.status_code == 200, consistent.text
    run_id = consistent.json()["id"]
    assert post(actor, f"/api/v1/runs/{run_id}/approve", {"expected_revision": revision(actor, pid)}).status_code == 200
    amended = post(
        actor,
        f"/api/v1/rfqs/{rfq_id}/amend",
        {
            "deadline": (datetime.now(timezone.utc) + timedelta(days=2)).isoformat(),
            "data": {"warranty_months": 24},
            "reason": "Stronger reviewed warranty requirement",
            "expected_revision": revision(actor, pid),
        },
    )
    assert amended.status_code == 200, amended.text
    assert amended.json()["id"] != rfq_id and amended.json()["version"] == 2
    assert post(actor, f"/api/v1/runs/{run_id}/approve", {"expected_revision": revision(actor, pid)}).status_code == 409
    with Session(database) as db:
        assert db.get(Rfq, rfq_id).data["warranty_months"] == 12
        assert db.get(Rfq, rfq_id).status == "SUPERSEDED"
        assert db.get(DecisionRun, run_id).status == "STALE"


def test_shared_capacity_is_reserved_transactionally_across_projects(database, client_factory, dataset):
    """Two independently feasible 100-unit awards compete for 150 verified units."""
    now = datetime.now(timezone.utc)
    project_ids = [dataset["project"]["id"], dataset["other-project"]["id"]]
    boq_ids = {}
    with Session(database, expire_on_commit=False) as db:
        profile = db.scalar(
            select(Profile).where(Profile.org_id == dataset["supplier-1"]["org_id"], Profile.kind == "supplier")
        )
        profile.data = {
            **profile.data,
            "capacities": [
                {**resource, "amount": "150" if resource["category"] == "modules" else resource["amount"]}
                for resource in profile.data["capacities"]
            ],
        }
        profile.revision += 1
        for pid in project_ids:
            project = db.get(Project, pid)
            project.contractor_org_id = dataset["contractor-1"]["org_id"]
            project.status = "BOQ_APPROVED"
            tender = Tender(
                project_id=pid,
                version=1,
                deadline=now - timedelta(days=1),
                status="AWARDED",
                data={"fixture": "isolated shared-capacity test"},
            )
            db.add(tender)
            db.flush()
            run = DecisionRun(
                project_id=pid,
                kind="TENDER",
                data={"fixture": "isolated shared-capacity test"},
                input_hash="0" * 64,
                status="APPROVED",
                actor_id=dataset["reviewer"]["user_id"],
            )
            db.add(run)
            db.flush()
            bid = Bid(
                project_id=pid,
                tender_id=tender.id,
                org_id=project.contractor_org_id,
                version=1,
                data={"fixture": "isolated shared-capacity test"},
                total=10000,
                materials=10000,
                fee=0,
                works=0,
                actor_id=dataset["contractor-1"]["user_id"],
            )
            db.add(bid)
            db.flush()
            db.add(
                Award(
                    project_id=pid,
                    kind="contractor",
                    resource_id=tender.id,
                    org_id=project.contractor_org_id,
                    bid_id=bid.id,
                    run_id=run.id,
                    active=True,
                    data={"fixture": "isolated shared-capacity test"},
                    actor_id=dataset["reviewer"]["user_id"],
                )
            )
            boq = Boq(
                project_id=pid,
                version=1,
                status="APPROVED",
                actor_id=dataset["contractor-1"]["user_id"],
                reviewer_id=dataset["reviewer"]["user_id"],
                approver_id=dataset["customer" if pid == project_ids[0] else "other-customer"]["user_id"],
                data={
                    "lines": [
                        {
                            "id": "modules",
                            "description": "Simulated modules",
                            "category": "modules",
                            "quantity": "100",
                            "unit": "unit",
                            "specification": "Verified simulated standard",
                            "activity_id": "install",
                        }
                    ],
                    "warnings": [],
                    "change_summary": "Independent capacity fixture",
                },
            )
            db.add(boq)
            db.flush()
            boq_ids[pid] = boq.id
        db.commit()
    contractor, supplier = client_factory("contractor-1"), client_factory("supplier-1")
    buyers = [client_factory("customer"), client_factory("other-customer")]
    groups = [
        {"id": group, "criterion_ids": [criterion], "matrix": [[1]]}
        for group, criterion in [("cost", "cost"), ("quality", "quality"), ("schedule", "lead"), ("risk", "risk")]
    ]
    criteria = [
        {"id": criterion, "group": group, "direction": direction}
        for group, criterion, direction in [
            ("cost", "cost", "cost"),
            ("quality", "quality", "benefit"),
            ("schedule", "lead", "cost"),
            ("risk", "risk", "cost"),
        ]
    ]
    portfolio_ids = []
    for pid in project_ids:
        created = post(
            contractor,
            f"/api/v1/projects/{pid}/rfqs",
            {
                "boq_id": boq_ids[pid],
                "package": "modules",
                "line_ids": ["modules"],
                "org_ids": [dataset["supplier-1"]["org_id"]],
                "deadline": (now + timedelta(days=1)).isoformat(),
                "warranty": 12,
                "expected_revision": revision(contractor, pid),
            },
        )
        assert created.status_code == 201, created.text
        rfq_id = created.json()["id"]
        quoted = post(
            supplier,
            f"/api/v1/rfqs/{rfq_id}/quotes",
            {
                "total": "100.00",
                "expected_revision": revision(supplier, pid),
                "data": {
                    "lines": [{"line_id": "modules", "quantity": "100", "unit": "unit", "unit_rate": "1"}],
                    "criteria": {"quality": 90, "risk": 1},
                    "lead_days": 10,
                    "warranty_months": 12,
                    "capacity": "100",
                    "valid_until": (now + timedelta(days=365)).date().isoformat(),
                    "compliant": True,
                    "terms": "Simulated capacity test",
                    "change_summary": "Initial independent offer",
                },
            },
        )
        assert quoted.status_code == 201, quoted.text
        ahp = post(
            contractor,
            f"/api/v1/rfqs/{rfq_id}/ahp",
            {"groups": groups, "criteria": criteria, "expected_revision": revision(contractor, pid)},
        )
        assert ahp.status_code == 200, ahp.text
        approved = post(
            contractor, f"/api/v1/runs/{ahp.json()['id']}/approve", {"expected_revision": revision(contractor, pid)}
        )
        assert approved.status_code == 200, approved.text
        ranked = post(
            contractor,
            f"/api/v1/rfqs/{rfq_id}/rank",
            {"ahp_run_id": ahp.json()["id"], "expected_revision": revision(contractor, pid)},
        )
        assert ranked.status_code == 200, ranked.text
        portfolio = post(
            contractor,
            f"/api/v1/projects/{pid}/portfolios",
            {
                "run_ids": [ranked.json()["id"]],
                "reason": "Only eligible offer; independent capacity race",
                "expected_revision": revision(contractor, pid),
            },
        )
        assert portfolio.status_code == 201, portfolio.text
        portfolio_ids.append(portfolio.json()["id"])
    bodies = [
        {
            "reason": "Customer approves the isolated simulated capacity case",
            "expected_revision": revision(buyers[i], pid),
        }
        for i, pid in enumerate(project_ids)
    ]
    with ThreadPoolExecutor(max_workers=2) as executor:
        pending = [
            executor.submit(post, buyers[i], f"/api/v1/portfolios/{portfolio_ids[i]}/approve", bodies[i])
            for i in range(2)
        ]
        replies = [future.result(timeout=30) for future in pending]
    assert sorted(reply.status_code for reply in replies) == [200, 409], [reply.text for reply in replies]
    with Session(database) as db:
        approved = list(db.scalars(select(Portfolio).where(Portfolio.status == "APPROVED")))
        assert len(approved) == 1
        assert sum(Decimal(item["quantity"]) for item in approved[0].data["result"]["selected"]) == 100
        assert sum(db.get(Project, pid).reserved for pid in project_ids) == Decimal("100.00")
        assert len(list(db.scalars(select(Award).where(Award.kind == "supplier", Award.active.is_(True))))) == 1
