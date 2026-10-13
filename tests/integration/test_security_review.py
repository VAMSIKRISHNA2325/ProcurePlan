"""PostgreSQL regressions for the six independent security review findings.

Every calculation and approval runs through authenticated API commands. One
labeled foreign BOQ row isolates document parent validation; it is deliberately
unapproved and is never used as workflow/decision evidence. Race instrumentation
only pauses command entry and then executes the real transaction implementation.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timezone
from io import BytesIO
from threading import Event
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Award, Boq, DecisionRun, Document, Portfolio, Project

pytestmark = pytest.mark.integration


class ReviewClock(datetime):
    instant = datetime(2026, 10, 14, 6, tzinfo=timezone.utc)

    @classmethod
    def now(cls, tz=None):
        return cls.instant.astimezone(tz) if tz is not None else cls.instant.replace(tzinfo=None)


def checked(response, status=200):
    assert response.status_code == status, f"Expected {status}; got {response.status_code}: {response.text}"
    return response.json()


def hierarchy(quality_ratio=1):
    return {
        "groups": [
            {"id": "cost", "criterion_ids": ["cost"], "matrix": [[1]]},
            {"id": "quality", "criterion_ids": ["q1", "q2"], "matrix": [[1, quality_ratio], [1 / quality_ratio, 1]]},
            {"id": "schedule", "criterion_ids": ["lead"], "matrix": [[1]]},
            {"id": "risk", "criterion_ids": ["risk"], "matrix": [[1]]},
        ],
        "criteria": [
            {"id": "cost", "group": "cost", "direction": "cost"},
            {"id": "q1", "group": "quality", "direction": "benefit"},
            {"id": "q2", "group": "quality", "direction": "benefit"},
            {"id": "lead", "group": "schedule", "direction": "cost"},
            {"id": "risk", "group": "risk", "direction": "cost"},
        ],
    }


def quote_body(supplier):
    return {
        "total": "100.00" if supplier == 1 else "120.00",
        "data": {
            "lines": [
                {"line_id": "modules", "quantity": "100", "unit": "unit", "unit_rate": "1" if supplier == 1 else "1.2"}
            ],
            "criteria": {"q1": 90 if supplier == 1 else 80, "q2": 70 if supplier == 1 else 80, "risk": supplier},
            "lead_days": 10 if supplier == 1 else 12,
            "warranty_months": 24,
            "capacity": "100",
            "valid_until": "2027-06-30",
            "compliant": True,
            "terms": "SIMULATED security regression; no real commitment",
            "change_summary": "Initial simulated security offer",
            "documents": [],
        },
    }


class ReviewCase:
    def __init__(self, clients, dataset):
        self.clients, self.dataset, self.pid, self.revision = clients, dataset, dataset["project"]["id"], 1

    def get(self, role, path):
        return checked(self.clients[role].get("/api/v1" + path))

    def post(self, role, path, body=None, *, status=200, key=None, project_revision=True):
        payload = dict(body or {})
        if project_revision:
            payload.setdefault("expected_revision", self.revision)
        result = checked(
            self.clients[role].post("/api/v1" + path, json=payload, headers={"Idempotency-Key": key or str(uuid4())}),
            status,
        )
        if status < 300 and isinstance(result, dict) and "project_revision" in result:
            self.revision = result["project_revision"]
        return result

    def rank(self, ahp_id):
        return self.post("contractor-1", f"/rfqs/{self.rfq['id']}/rank", {"ahp_run_id": ahp_id})

    def propose(self, rank_id, **extra):
        return self.post(
            "contractor-1",
            f"/projects/{self.pid}/portfolios",
            {
                "run_ids": [rank_id],
                "reason": "Documented simulated procurement security regression",
                **extra,
            },
            status=201,
        )


@pytest.fixture
def review_case(dataset, client_factory, monkeypatch):
    """Actual API journey stops at a feasible, unapproved two-supplier proposal."""
    from app.modules import workflow

    ReviewClock.instant = datetime(2026, 10, 14, 6, tzinfo=timezone.utc)
    monkeypatch.setattr(workflow, "datetime", ReviewClock)
    monkeypatch.setattr(workflow, "today", lambda: ReviewClock.now(ZoneInfo("Asia/Kolkata")).date())
    clients = {
        slug: client_factory(slug)
        for slug in ("customer", "reviewer", "contractor-1", "contractor-2", "supplier-1", "supplier-2", "supplier-3")
    }
    case = ReviewCase(clients, dataset)
    root = f"/projects/{case.pid}"
    case.post("customer", root + "/submit")
    case.post("customer", root + "/shortlist/run")
    case.tender = case.post(
        "customer",
        root + "/tenders",
        {
            "org_ids": [dataset[f"contractor-{n}"]["org_id"] for n in (1, 2)],
            "deadline": "2026-10-15T06:00:00+00:00",
            "reason": "Invite two eligible contractors for a simulated security regression",
        },
        status=201,
    )
    bids = {}
    for n in (1, 2):
        bids[n] = case.post(
            f"contractor-{n}",
            f"/tenders/{case.tender['id']}/bids",
            {
                "total": "10000.00" if n == 1 else "12000.00",
                "materials": "10000.00" if n == 1 else "12000.00",
                "fee": "0",
                "works": "0",
                "data": {
                    "scope": [{"line_id": line["id"], "status": "included"} for line in case.tender["data"]["scope"]]
                },
            },
            status=201,
        )
    ReviewClock.instant = datetime(2026, 10, 16, 6, tzinfo=timezone.utc)
    evaluations = [
        {
            "bid_id": bids[n]["id"],
            "technical_scores": {k: 90 if n == 1 else 80 for k in case.tender["data"]["technical_weights"]},
            "compliant": True,
            "adjustments": [],
            "reason": "Independent simulated technical assessment",
        }
        for n in (1, 2)
    ]
    case.tender_run = case.post("reviewer", f"/tenders/{case.tender['id']}/evaluate", {"evaluations": evaluations})
    case.post(
        "customer",
        root + "/contractor-award",
        {
            "bid_id": bids[1]["id"],
            "run_id": case.tender_run["id"],
            "reason": "Customer selects the independently best-value compliant offer",
        },
    )
    case.line = {
        "id": "modules",
        "description": "Simulated modules",
        "category": "modules",
        "quantity": "100",
        "unit": "unit",
        "specification": "Reviewed simulated common specification",
        "activity_id": "install",
        "mandatory": True,
    }
    case.boq = case.post(
        "contractor-1",
        root + "/boqs",
        {"lines": [case.line], "change_summary": "Independent simulated engineering baseline"},
        status=201,
    )
    approval = {"decision": "approve", "reason": "Independent reviewed simulated engineering approval"}
    case.post("reviewer", f"/boqs/{case.boq['id']}/review", approval)
    case.post("customer", f"/boqs/{case.boq['id']}/approve", approval)
    case.post(
        "contractor-1",
        root + "/schedule",
        {
            "activities": [
                {"id": "install", "name": "Simulated installation", "duration": 1, "earliest_start": "2027-03-01"}
            ],
            "links": [{"line_id": "modules", "activity_id": "install", "lead_days": 10}],
            "change_summary": "Simulated schedule for security source checks",
        },
        status=201,
    )
    case.rfq = case.post(
        "contractor-1",
        root + "/rfqs",
        {
            "boq_id": case.boq["id"],
            "package": "Security modules",
            "line_ids": ["modules"],
            "org_ids": [dataset[f"supplier-{n}"]["org_id"] for n in (1, 2)],
            "deadline": "2026-10-25T06:00:00+00:00",
            "warranty": 12,
        },
        status=201,
    )
    case.quotes = {
        n: case.post(f"supplier-{n}", f"/rfqs/{case.rfq['id']}/quotes", quote_body(n), status=201) for n in (1, 2)
    }
    case.ahp = case.post("contractor-1", f"/rfqs/{case.rfq['id']}/ahp", hierarchy())
    case.post("contractor-1", f"/runs/{case.ahp['id']}/approve")
    case.ranking = case.rank(case.ahp["id"])
    case.portfolio = case.propose(case.ranking["id"])
    assert case.portfolio["data"]["result"]["feasible"]
    assert case.portfolio["data"]["result"]["selected"][0]["supplier_id"] == dataset["supplier-1"]["org_id"]
    return case


def test_losing_contractor_summary_omits_competitor_awards_and_financials(review_case):
    case = review_case
    case.post(
        "customer",
        f"/portfolios/{case.portfolio['id']}/approve",
        {"reason": "Independent customer approval of current simulated supplier allocation"},
    )
    losing = case.get("contractor-2", f"/projects/{case.pid}")
    assert not losing["awards"] and losing["preferences"] is None
    assert not {"budget", "fee", "works", "contingency", "reserved"} & losing["project"].keys()
    customer = case.get("customer", f"/projects/{case.pid}")
    winner = case.get("contractor-1", f"/projects/{case.pid}")
    assert len(customer["awards"]) == 2 and len(winner["awards"]) == 2
    assert customer["preferences"] and "budget" in customer["project"]
    # Historical invitation/own bid access is still legitimate.
    own_bids = case.get("contractor-2", f"/tenders/{case.tender['id']}/bids")
    assert own_bids and all(bid["org_id"] == case.dataset["contractor-2"]["org_id"] for bid in own_bids)


def upload(client, pid, kind, resource_id):
    return client.post(
        "/api/v1/documents",
        data={"project_id": pid, "resource_kind": kind, "resource_id": resource_id},
        files={
            "file": ("private-evidence.pdf", BytesIO(b"%PDF-1.7\nSIMULATED private evidence\n%%EOF"), "application/pdf")
        },
        headers={"Idempotency-Key": str(uuid4())},
    )


def test_typed_document_policies_deny_losing_bidder_and_foreign_resource_spoof(review_case, database):
    case = review_case
    client = case.clients
    engineering = checked(upload(client["customer"], case.pid, "boq", case.boq["id"]))["document"]
    assert client["contractor-1"].get(f"/api/v1/documents/{engineering['id']}/download").status_code == 200
    assert client["reviewer"].get(f"/api/v1/documents/{engineering['id']}/download").status_code == 200
    assert client["contractor-2"].get(f"/api/v1/documents/{engineering['id']}/download").status_code in {403, 404}
    with Session(database, expire_on_commit=False) as db:
        foreign = Boq(
            project_id=case.dataset["other-project"]["id"],
            version=1,
            status="SUBMITTED",
            actor_id=case.dataset["contractor-1"]["user_id"],
            data={"lines": [case.line], "change_summary": "SIMULATED foreign parent isolation fixture; unapproved"},
        )
        db.add(foreign)
        db.commit()
        foreign_id = foreign.id
        before = db.scalar(select(func.count()).select_from(Document))
    spoof = upload(client["customer"], case.pid, "boq", foreign_id)
    assert spoof.status_code in {403, 404}, spoof.text
    with Session(database) as db:
        assert db.scalar(select(func.count()).select_from(Document)) == before

    case.post(
        "customer",
        f"/portfolios/{case.portfolio['id']}/approve",
        {"reason": "Customer approves current simulated allocation for document access checks"},
    )
    prepared = case.post(
        "contractor-1", f"/projects/{case.pid}/purchase-orders", {"portfolio_id": case.portfolio["id"]}, status=201
    )
    po = prepared["purchase_orders"][0]
    purchase = checked(upload(client["customer"], case.pid, "purchase_order", po["id"]))["document"]
    download = f"/api/v1/documents/{purchase['id']}/download"
    assert client["supplier-1"].get(download).status_code in {403, 404}
    case.post("customer", f"/purchase-orders/{po['id']}/release")
    assert client["supplier-1"].get(download).status_code == 200
    assert client["supplier-2"].get(download).status_code in {403, 404}
    assert client["contractor-2"].get(download).status_code in {403, 404}


def test_supplier_member_cannot_review_own_selected_commercial_quote(review_case, client_factory, database):
    case = review_case
    grant = case.post(
        "reviewer",
        "/admin/memberships",
        {
            "user_id": case.dataset["reviewer"]["user_id"],
            "org_id": case.dataset["supplier-1"]["org_id"],
            "role": "supplier",
            "active": True,
            "reason": "Explicit simulated dual membership to test independent conflict review",
        },
        project_revision=False,
    )
    reviewer = client_factory("reviewer")  # Grant revokes prior sessions.
    case.clients["reviewer"] = reviewer
    checked(reviewer.post("/api/v1/auth/workspace", json={"membership_id": grant["membership"]["id"]}))
    case.clients["reviewer-supplier"] = reviewer
    revised = case.post(
        "reviewer-supplier",
        f"/rfqs/{case.rfq['id']}/quotes",
        {
            **quote_body(1),
            "data": {
                **quote_body(1)["data"],
                "change_summary": "Simulated quote submitted by the reviewer in supplier workspace",
            },
        },
        status=201,
    )
    assert revised["actor_id"] == case.dataset["reviewer"]["user_id"]
    reranked = case.rank(case.ahp["id"])
    disclosed = case.propose(reranked["id"], disclosures={"reviewer_supplier_membership": True})
    assert disclosed["data"]["requires_review"]
    checked(reviewer.post("/api/v1/auth/workspace", json={"membership_id": case.dataset["reviewer"]["membership_id"]}))
    assert case.get("reviewer", "/auth/me")["active_membership"]["role"] == "admin"
    case.post(
        "reviewer",
        f"/portfolios/{disclosed['id']}/approve",
        {"reason": "Own supplier submission cannot receive independent conflict review"},
        status=403,
    )
    case.post(
        "customer",
        f"/portfolios/{disclosed['id']}/approve",
        {"reason": "Customer cannot bypass the unresolved independent conflict review"},
        status=409,
    )
    with Session(database) as db:
        assert db.get(Portfolio, disclosed["id"]).status == "PROPOSED"
        assert db.get(Project, case.pid).reserved == 0


def test_new_ahp_version_blocks_old_recommendations_but_preserves_replay(review_case, database):
    case = review_case
    frozen = deepcopy(case.ranking["data"])
    changed = case.post("contractor-1", f"/rfqs/{case.rfq['id']}/ahp", hierarchy(3))
    assert changed["id"] != case.ahp["id"]
    assert changed["data"]["result"]["weights"]["q1"] == pytest.approx(0.3, abs=1e-9)
    assert changed["data"]["result"]["weights"]["q2"] == pytest.approx(0.1, abs=1e-9)
    case.post("contractor-1", f"/runs/{changed['id']}/approve")
    case.post("contractor-1", f"/rfqs/{case.rfq['id']}/rank", {"ahp_run_id": case.ahp["id"]}, status=409)
    case.post(
        "customer",
        f"/portfolios/{case.portfolio['id']}/approve",
        {"reason": "Old criteria/judgment proposal must be rejected"},
        status=409,
    )
    replay = checked(case.clients["contractor-1"].post(f"/api/v1/runs/{case.ranking['id']}/replay"))
    assert replay["input_hash_matches"] and replay["result_matches"]
    with Session(database) as db:
        assert db.get(DecisionRun, case.ranking["id"]).data == frozen
        assert db.get(DecisionRun, case.ranking["id"]).status == "STALE"
        assert db.get(Portfolio, case.portfolio["id"]).status == "STALE"
    replacement = case.propose(case.rank(changed["id"])["id"])
    case.post(
        "customer",
        f"/portfolios/{replacement['id']}/approve",
        {"reason": "Customer approves current consistent supplier hierarchy and fresh ranking"},
    )


def paused_boq_command(monkeypatch):
    from app.modules import workflow

    arrived, proceed = Event(), Event()
    original = workflow.command

    def paused(db, actor, project, action, payload, key, expected_revision, handler):
        if action == "boq.submit":
            arrived.set()
            assert proceed.wait(10), "Timed out waiting for the competing authorization change"
        return original(db, actor, project, action, payload, key, expected_revision, handler)

    monkeypatch.setattr(workflow, "command", paused)
    return arrived, proceed


def test_predicted_revision_cannot_restore_cancelled_contractor_authority(review_case, database, monkeypatch):
    case = review_case
    arrived, proceed = paused_boq_command(monkeypatch)
    request_revision = case.revision + 1
    with Session(database) as db:
        count_before = db.scalar(select(func.count()).select_from(Boq).where(Boq.project_id == case.pid))
    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(
            case.clients["contractor-1"].post,
            f"/api/v1/projects/{case.pid}/boqs",
            json={
                "lines": [case.line],
                "change_summary": "Predicted revision must not restore a cancelled award",
                "expected_revision": request_revision,
            },
            headers={"Idempotency-Key": str(uuid4())},
        )
        try:
            assert arrived.wait(5), "BOQ command did not reach the post-preflight pause"
            cancelled = case.post(
                "customer",
                f"/projects/{case.pid}/cancel-award",
                {"reason": "Customer cancels the uncommitted contractor award during the paused request"},
            )
            assert cancelled["project_revision"] == request_revision and cancelled["contractor_org_id"] is None
        finally:
            proceed.set()
        response = future.result(timeout=15)
    assert response.status_code == 403, response.text
    with Session(database) as db:
        assert db.scalar(select(func.count()).select_from(Boq).where(Boq.project_id == case.pid)) == count_before
        assert not db.scalar(
            select(Award.id).where(Award.project_id == case.pid, Award.kind == "contractor", Award.active.is_(True))
        )


def test_membership_revocation_during_preflight_blocks_the_real_command(review_case, database, monkeypatch):
    case = review_case
    arrived, proceed = paused_boq_command(monkeypatch)
    with Session(database) as db:
        count_before = db.scalar(select(func.count()).select_from(Boq).where(Boq.project_id == case.pid))
    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(
            case.clients["contractor-1"].post,
            f"/api/v1/projects/{case.pid}/boqs",
            json={
                "lines": [case.line],
                "change_summary": "Revoked membership must not survive earlier request preflight",
                "expected_revision": case.revision,
            },
            headers={"Idempotency-Key": str(uuid4())},
        )
        try:
            assert arrived.wait(5), "BOQ command did not reach the post-preflight pause"
            case.post(
                "reviewer",
                "/admin/memberships",
                {
                    "user_id": case.dataset["contractor-1"]["user_id"],
                    "org_id": case.dataset["contractor-1"]["org_id"],
                    "role": "contractor",
                    "active": False,
                    "reason": "Explicit simulated revocation while the request is paused before transaction locking",
                },
                project_revision=False,
            )
        finally:
            proceed.set()
        response = future.result(timeout=15)
    assert response.status_code == 403, response.text
    with Session(database) as db:
        assert db.scalar(select(func.count()).select_from(Boq).where(Boq.project_id == case.pid)) == count_before


@pytest.mark.parametrize("supplier,relevant", [(3, False), (1, True)])
def test_freshness_tracks_participating_profiles_without_global_invalidation(review_case, supplier, relevant, database):
    case = review_case
    frozen_source = case.ranking["data"]["sources"]
    participants = {case.dataset[f"supplier-{n}"]["org_id"] for n in (1, 2)}
    assert set(frozen_source["profiles"]) == participants
    assert set(frozen_source["performance_snapshots"]) == participants
    assert set(case.tender_run["data"]["sources"]["profiles"]) == {
        case.dataset[f"contractor-{n}"]["org_id"] for n in (1, 2)
    }
    client = case.clients[f"supplier-{supplier}"]
    profile = checked(client.get("/api/v1/profiles/me"))["profile"]
    updated = checked(
        client.put(
            "/api/v1/profiles/me",
            json={
                "expected_revision": profile["revision"],
                "data": {
                    **profile["data"],
                    "service_score": 81,
                    "evidence_label": "SIMULATED profile revision for relevant-source regression",
                },
            },
        )
    )
    assert updated["profile"]["revision"] == profile["revision"] + 1 and updated["profile"]["status"] == "UNVERIFIED"
    case.post(
        "customer",
        f"/portfolios/{case.portfolio['id']}/approve",
        {"reason": "Relevant edits must block; unrelated profile edits must preserve this recommendation"},
        status=409 if relevant else 200,
    )
    with Session(database) as db:
        assert db.get(Portfolio, case.portfolio["id"]).status in ({"PROPOSED", "STALE"} if relevant else {"APPROVED"})
        assert (db.get(Project, case.pid).reserved > 0) is (not relevant)
