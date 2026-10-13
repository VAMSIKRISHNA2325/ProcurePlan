"""Real PostgreSQL, authenticated API acceptance journey for the academic case.

The source scenarios retain IDs AS-01 through AS-15 in docs/source/PRD_TEXT.txt.
AS-05 uses A=90/B=80, making A the best compliant technical offer; the separate
unit reference fixture uses A=80/B=90. Both preserve the 70:30 award formula.
These tests are implementation checks, not evidence until executed successfully.
"""

from __future__ import annotations

import itertools
import math
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    Audit,
    Award,
    Bid,
    Boq,
    DecisionRun,
    Inspection,
    Note,
    Notification,
    Outbox,
    PurchaseOrder,
    Quote,
    Receipt,
)

pytestmark = pytest.mark.integration

PACKAGES = ("modules", "inverters", "structures", "transformer", "cables", "switchgear", "scada", "civil")
WINNERS = (1, 2, 3, 4, 5, 6, 1, 2)
BUNDLED = (1, 2, 3, 4, 3, 4, 1, 2)
TOLERANCE = 1e-9


class AcademicClock(datetime):
    instant = datetime(2026, 10, 14, 6, tzinfo=timezone.utc)

    @classmethod
    def now(cls, tz=None):
        return cls.instant.astimezone(tz) if tz is not None else cls.instant.replace(tzinfo=None)

    @classmethod
    def set(cls, value):
        cls.instant = datetime.fromisoformat(value)


def request(client, method, path, body=None, *, status=200, key=None):
    response = client.request(method, "/api/v1" + path, json=body, headers={"Idempotency-Key": key or str(uuid4())})
    assert response.status_code == status, (
        f"{method} {path}: expected {status}, got {response.status_code}: {response.text}"
    )
    assert response.headers.get("Cache-Control") == "private, no-store"
    return response


class Journey:
    def __init__(self, clients):
        self.clients, self.project_id, self.revision = clients, None, None

    def read(self, role, path):
        return request(self.clients[role], "GET", path).json()

    def post(self, role, path, body=None, *, status=200, key=None, project_revision=True):
        payload = dict(body or {})
        if project_revision:
            payload.setdefault("expected_revision", self.revision)
        response = request(self.clients[role], "POST", path, payload, status=status, key=key)
        result = response.json()
        if status < 300 and isinstance(result, dict) and "project_revision" in result:
            self.revision = result["project_revision"]
        return result


def ahp_body(inconsistent=False):
    quality_matrix = (
        [[1, 5, 9], [1 / 5, 1, 7], [1 / 9, 1 / 7, 1]] if inconsistent else [[1, 2, 4], [0.5, 1, 2], [0.25, 0.5, 1]]
    )
    return {
        "groups": [
            {"id": "cost", "criterion_ids": ["cost"], "matrix": [[1]]},
            {"id": "quality", "criterion_ids": ["q1", "q2", "q3"], "matrix": quality_matrix},
            {"id": "schedule", "criterion_ids": ["lead"], "matrix": [[1]]},
            {"id": "risk", "criterion_ids": ["risk"], "matrix": [[1]]},
        ],
        "criteria": [
            {"id": "cost", "group": "cost", "direction": "cost"},
            *[{"id": identifier, "group": "quality", "direction": "benefit"} for identifier in ("q1", "q2", "q3")],
            {"id": "lead", "group": "schedule", "direction": "cost"},
            {"id": "risk", "group": "risk", "direction": "benefit"},
        ],
    }


def engineering_lines(version):
    return [
        {
            "id": category,
            "description": "Simulated " + category,
            "category": category,
            "quantity": "90" if version == 1 and category == "modules" else "100",
            "unit": "unit",
            "specification": "Simulated approved technical basis "
            + category
            + (" revision 2" if version == 2 and category == "transformer" else ""),
            "activity_id": "install-transformer" if category == "transformer" else "install-early",
            "dependencies": ["structures"] if category == "modules" else [],
            "mandatory": True,
            "responsibility": "contractor",
            "staging_days": 2,
            "safety_days": 3,
            "approval_days": 4,
        }
        for category in PACKAGES
    ]


def schedule_body(shift=0):
    return {
        "activities": [
            {
                "id": "milestone",
                "name": "Site readiness milestone",
                "duration": 10,
                "earliest_start": (date(2027, 3, 1) + timedelta(days=shift)).isoformat(),
            },
            {"id": "install-early", "name": "Early installation", "duration": 10, "predecessors": ["milestone"]},
            {
                "id": "install-transformer",
                "name": "Transformer installation",
                "duration": 5,
                "predecessors": ["install-early"],
            },
        ],
        "links": [
            {
                "line_id": category,
                "activity_id": "install-transformer" if category == "transformer" else "install-early",
                "staging_days": 2,
                "lead_days": 120 if category == "transformer" else 10,
                "safety_days": 3,
                "approval_days": 4,
            }
            for category in PACKAGES
        ],
        "change_summary": f"Simulated dependency forecast; readiness shifted {shift} calendar days",
    }


def quotation(category, supplier, winner, bundle, *, revision=False, capacity_failure=False):
    if capacity_failure:
        total, quality, lead, capacity = Decimal("1000.00"), 100, 1, "50"
    elif supplier == winner:
        total, quality, lead, capacity = (
            Decimal("9500.00" if revision else "10000.00"),
            100,
            120 if category == "transformer" else 10,
            "100",
        )
    elif supplier == bundle:
        total, quality, lead, capacity = Decimal("12000.00"), 80, 125 if category == "transformer" else 15, "100"
    else:
        total, quality, lead, capacity = Decimal("20000.00"), 50, 140 if category == "transformer" else 30, "100"
    return {
        "total": str(total),
        "data": {
            "lines": [
                {
                    "line_id": category,
                    "quantity": "100",
                    "unit": "unit",
                    "unit_rate": str(total / 100),
                    "tax": "0",
                    "freight": "0",
                    "discount": "0",
                }
            ],
            # Conflicting supplier claims prove that landed cost and lead are server-derived.
            "criteria": {"cost": 1, "lead": 9999, "q1": quality, "q2": quality, "q3": quality, "risk": quality},
            "lead_days": lead,
            "warranty_months": 24,
            "capacity": capacity,
            "valid_until": "2027-06-30",
            "compliant": True,
            "terms": "SIMULATED academic terms; no real commitment",
            "change_summary": "Negotiated simulated revision" if revision else "Initial simulated offer",
            "documents": [],
        },
    }


def enumerate_portfolio(offers, budget, supplier_limit):
    """Independent Cartesian enumeration; no decision-engine or solver calls."""
    packages = sorted({o["package_id"] for o in offers})
    options = [[o for o in offers if o["package_id"] == package and o["eligible"]] for package in packages]
    best = None
    for choice in itertools.product(*options):
        suppliers = {offer["supplier_id"] for offer in choice}
        if len(suppliers) > supplier_limit:
            continue
        cost = sum((Decimal(offer["cost"]) for offer in choice), Decimal("0"))
        if cost > budget:
            continue
        score = math.fsum(offer["score"] for offer in choice)
        tie = (cost, len(suppliers), tuple((offer["supplier_id"], offer["id"]) for offer in choice))
        if best is None or score > best[0] + TOLERANCE or (abs(score - best[0]) <= TOLERANCE and tie < best[1]):
            best = (score, tie, {offer["package_id"]: offer["id"] for offer in choice})
    return best


def test_postgresql_academic_acceptance_journey(dataset, client_factory, database, monkeypatch, record_property):
    from app.modules import workflow

    AcademicClock.set("2026-10-14T06:00:00+00:00")
    monkeypatch.setattr(workflow, "datetime", AcademicClock)
    monkeypatch.setattr(workflow, "today", lambda: AcademicClock.now(ZoneInfo("Asia/Kolkata")).date())
    clients = {
        slug: client_factory(slug)
        for slug in [
            "customer",
            "reviewer",
            *[f"contractor-{n}" for n in range(1, 6)],
            *[f"supplier-{n}" for n in range(1, 7)],
        ]
    }
    journey = Journey(clients)
    assert database.dialect.name == "postgresql", "Integration evidence requires PostgreSQL"
    record_property("case_label", "SIMULATED academic procurement; no real invitations or commitments")
    record_property("acceptance_ids", ",".join(f"AS-{number:02d}" for number in range(1, 16)))

    # AS-01: Customer creates a 5 MW project, sets priorities and submits the brief.
    project = journey.post(
        "customer",
        "/projects",
        {
            "name": "SIMULATED acceptance journey 5 MW",
            "capacity_dc": "5",
            "capacity_ac": "4",
            "location": "Jalandhar, Punjab",
            "region": "Punjab",
            "budget": "15000000.00",
            "start_date": "2026-11-01",
            "target_date": "2027-08-01",
            "priorities": {"cost": 24, "quality": 32, "schedule": 16, "risk": 8, "experience": 20},
            "guardrails": {
                "max_suppliers": 4,
                "contingency": "500000.00",
                "coordination_cost": "0",
                "min_quality": "80",
                "gamma": 0,
            },
        },
        status=201,
        project_revision=False,
    )
    journey.project_id = project["id"]
    prefix = f"/projects/{journey.project_id}"
    journey.post(
        "reviewer",
        "/admin/reviewer",
        {
            "project_id": project["id"],
            "org_id": dataset["reviewer"]["org_id"],
            "reason": "Assign independent academic technical reviewer",
        },
        project_revision=False,
    )
    submitted = journey.post("customer", prefix + "/submit")
    assert submitted["status"] == "CONTRACTOR_PREQUALIFICATION", "AS-01"
    preferences = journey.read("customer", prefix)["preferences"]
    assert preferences["version"] == 1 and preferences["approved"]
    assert sum(preferences["data"]["mapping"]["customer_weights"].values()) == pytest.approx(1, abs=TOLERANCE)
    assert preferences["data"]["mapping"]["supplier_weights"] == pytest.approx(
        {"cost": 0.3, "quality": 0.4, "schedule": 0.2, "risk": 0.1}
    )

    # AS-02: Five contractors; capacity and region failures precede Factor Rating.
    shortlist = journey.post("customer", prefix + "/shortlist/run")
    factor = shortlist["data"]["result"]
    assert len(factor["rankings"]) == 3 and len(factor["excluded"]) == 2, "AS-02"
    assert [row["id"] for row in factor["rankings"]] == [dataset[f"contractor-{n}"]["org_id"] for n in (1, 2, 3)]
    assert [row["score"] for row in factor["rankings"]] == pytest.approx([93.6, 90.22, 86.84], abs=TOLERANCE)
    excluded = {row["id"]: row for row in factor["excluded"]}
    assert any(f["field"] == "capacity_mw" for f in excluded[dataset["contractor-4"]["org_id"]]["failures"])
    assert any(f["code"] == "SERVICE_REGION" for f in excluded[dataset["contractor-5"]["org_id"]]["failures"])
    assert all(row["reasons"] for row in excluded.values())

    # AS-03: Three invited contractors receive identical baseline and deadline.
    tender_body = {
        "org_ids": [row["id"] for row in factor["rankings"]],
        "deadline": "2026-10-15T06:00:00+00:00",
        "reason": "Invite the three independently eligible shortlisted organizations",
    }
    journey.post(
        "customer", prefix + "/tenders", {**tender_body, "org_ids": [dataset["contractor-4"]["org_id"]]}, status=422
    )
    tender = journey.post("customer", prefix + "/tenders", tender_body, status=201)
    tender_id = tender["id"]
    baselines = [journey.read(f"contractor-{n}", f"/tenders/{tender_id}") for n in (1, 2, 3)]
    assert all(t["data"] == baselines[0]["data"] and t["deadline"] == baselines[0]["deadline"] for t in baselines), (
        "AS-03"
    )
    request(clients["contractor-4"], "GET", f"/tenders/{tender_id}", status=404)

    # AS-04: B excludes SCADA; C proposes a lower transformer rating.
    bids, bid_payloads = {}, {}
    for number, total in ((1, "10000000.00"), (2, "11000000.00"), (3, "8000000.00")):
        scope = [
            {
                "line_id": line["id"],
                "status": "excluded"
                if number == 2 and line["id"] == "scada"
                else ("lower-spec" if number == 3 and line["id"] == "transformer" else "included"),
            }
            for line in tender["data"]["scope"]
        ]
        payload = {
            "total": total,
            "materials": str(Decimal(total) - Decimal("2000000")),
            "fee": "1000000.00",
            "works": "1000000.00",
            "data": {
                "scope": scope,
                "preliminary_boq": [
                    {"id": "bid-only", "quantity": "1", "specification": "Preliminary comparison estimate"}
                ],
                "technical_proposal": "SIMULATED academic proposal",
                "schedule": [],
            },
        }
        bids[number] = journey.post(f"contractor-{number}", f"/tenders/{tender_id}/bids", payload, status=201)
        bid_payloads[number] = deepcopy(bids[number]["data"])
    assert len(journey.read("contractor-2", f"/tenders/{tender_id}/bids")) == 1
    evaluations = [
        {
            "bid_id": bids[number]["id"],
            "technical_scores": {criterion_id: score for criterion_id in tender["data"]["technical_weights"]},
            "compliant": True,
            "adjustments": [
                {
                    "id": "SCADA-common-reference",
                    "scope_id": "scada",
                    "amount": "200000.00",
                    "reason": "Independent common-scope SCADA amount and procurement responsibility evidenced",
                }
            ]
            if number == 2
            else [],
            "reason": "Independent simulated technical review; lower specification remains noncompliant",
        }
        for number, score in ((1, 90), (2, 80), (3, 95))
    ]
    journey.post("reviewer", f"/tenders/{tender_id}/evaluate", {"evaluations": evaluations}, status=409)
    AcademicClock.set("2026-10-16T06:00:00+00:00")
    tender_run = journey.post("reviewer", f"/tenders/{tender_id}/evaluate", {"evaluations": evaluations})
    tender_result = tender_run["data"]["result"]
    ranking = {row["id"]: row for row in tender_result["rankings"]}
    assert ranking[bids[2]["id"]]["evaluated_cost"] == "11200000.00", "AS-04"
    assert tender_result["excluded"][0]["id"] == bids[3]["id"]
    assert any("transformer" in message for message in tender_result["excluded"][0]["failures"])
    assert (
        next(b for b in tender_run["data"]["inputs"]["bids"] if b["id"] == bids[2]["id"])["adjustments"][0]["reviewer"]
        == dataset["reviewer"]["user_id"]
    )

    # AS-05: Combined 70:30 score exposes both technical and commercial dimensions.
    assert [r["id"] for r in tender_result["rankings"]] == [bids[1]["id"], bids[2]["id"]], "AS-05"
    assert ranking[bids[1]["id"]]["final_score"] == pytest.approx(93, abs=TOLERANCE)
    expected_b_commercial = 100 * 10000000 / 11200000
    assert ranking[bids[2]["id"]]["commercial_score"] == pytest.approx(expected_b_commercial, abs=TOLERANCE)
    assert ranking[bids[2]["id"]]["final_score"] == pytest.approx(0.7 * 80 + 0.3 * expected_b_commercial, abs=TOLERANCE)
    assert tender_result["normalization"]["lowest_compliant_evaluated_cost"] == "10000000.00"

    # AS-06: Award the second-ranked contractor; require/store the reason.
    award_body = {
        "bid_id": bids[2]["id"],
        "run_id": tender_run["id"],
        "reason": "Customer explicitly selects second-ranked B for the disclosed programme fit",
    }
    journey.post("customer", prefix + "/contractor-award", {**award_body, "reason": ""}, status=422)
    journey.post("customer", prefix + "/contractor-award", {**award_body, "bid_id": bids[3]["id"]}, status=422)
    contractor_award = journey.post("customer", prefix + "/contractor-award", award_body)
    assert contractor_award["data"]["non_top"] and contractor_award["data"]["reason"] == award_body["reason"], "AS-06"
    assert contractor_award["approver_id"] == dataset["customer"]["user_id"]
    tender_history = deepcopy(tender_run["data"])

    # AS-07: Independent engineering BOQ Version 2, diff, reviewer then customer.
    boq_v1 = journey.post(
        "contractor-2",
        prefix + "/boqs",
        {"lines": engineering_lines(1), "change_summary": "Initial independent engineering baseline"},
        status=201,
    )
    boq_v1_snapshot = deepcopy(boq_v1["data"])
    rfq_initial = {
        "boq_id": boq_v1["id"],
        "package": "Academic modules",
        "line_ids": ["modules"],
        "org_ids": [dataset[f"supplier-{n}"]["org_id"] for n in (1, 2, 3)],
        "deadline": "2026-10-25T06:00:00+00:00",
        "warranty": 12,
    }
    journey.post("contractor-2", prefix + "/rfqs", rfq_initial, status=409)
    boq_v2 = journey.post(
        "contractor-2",
        prefix + "/boqs",
        {
            "lines": engineering_lines(2),
            "change_summary": "Modules quantity and transformer specification revised with engineering rationale",
        },
        status=201,
    )
    diff = journey.read("customer", f"/boqs/{boq_v2['id']}/diff")
    assert (
        diff["previous_version"] == 1
        and diff["version"] == 2
        and {line["line_id"] for line in diff["changed"]} == {"modules", "transformer"}
    ), "AS-07"
    assert boq_v2["data"]["independent_engineering"] and boq_v2["data"]["supersedes"] == boq_v1["id"]
    approval = {
        "decision": "approve",
        "reason": "Independent simulated engineering review and documented customer approval",
    }
    journey.post("customer", f"/boqs/{boq_v2['id']}/approve", approval, status=409)
    reviewed = journey.post("reviewer", f"/boqs/{boq_v2['id']}/review", approval)
    assert reviewed["status"] == "REVIEWED"
    approved_boq = journey.post("customer", f"/boqs/{boq_v2['id']}/approve", approval)
    assert approved_boq["status"] == "APPROVED"
    original_schedule = journey.post("contractor-2", prefix + "/schedule", schedule_body(), status=201)
    assert not original_schedule["data"]["unmapped_lines"]

    rfqs, quotations, ahp_runs, rank_runs = {}, {}, {}, {}
    cheap_failed_quote = None
    for index, category in enumerate(PACKAGES):
        winner, bundle = WINNERS[index], BUNDLED[index]
        invited = sorted({1, 2, 3, 4, winner, *([6] if category == "modules" else [])})
        rfq = journey.post(
            "contractor-2",
            prefix + "/rfqs",
            {
                "boq_id": boq_v2["id"],
                "package": "Academic " + category,
                "line_ids": [category],
                "org_ids": [dataset[f"supplier-{n}"]["org_id"] for n in invited],
                "deadline": "2026-10-25T06:00:00+00:00",
                "warranty": 12,
            },
            status=201,
        )
        rfqs[category] = rfq
        assert 3 <= len(invited) <= 5
        for supplier in invited:
            quote = journey.post(
                f"supplier-{supplier}",
                f"/rfqs/{rfq['id']}/quotes",
                quotation(category, supplier, winner, bundle, capacity_failure=category == "modules" and supplier == 6),
                status=201,
            )
            quotations[(category, supplier)] = quote
            if category == "modules" and supplier == 6:
                cheap_failed_quote = quote

        # AS-09: CR 0.18 blocks approval before a corrected six-leaf hierarchy.
        if category == "modules":
            inconsistent = journey.post("contractor-2", f"/rfqs/{rfq['id']}/ahp", ahp_body(True))
            diagnostic = inconsistent["data"]["result"]["groups"]["quality"]
            assert (
                diagnostic["cr"] == pytest.approx(0.17971427575388504, abs=TOLERANCE) and not diagnostic["acceptable"]
            ), "AS-09"
            assert inconsistent["status"] == "INCONSISTENT"
            journey.post("contractor-2", f"/runs/{inconsistent['id']}/approve", status=422)
            journey.post("contractor-2", f"/rfqs/{rfq['id']}/rank", {"ahp_run_id": inconsistent["id"]}, status=409)
        ahp = journey.post("contractor-2", f"/rfqs/{rfq['id']}/ahp", ahp_body())
        leaf_weights = ahp["data"]["result"]["weights"]
        assert [leaf_weights[k] for k in ("q1", "q2", "q3")] == pytest.approx(
            [0.4 * 4 / 7, 0.4 * 2 / 7, 0.4 / 7], abs=TOLERANCE
        )
        assert sum(leaf_weights.values()) == pytest.approx(1, abs=TOLERANCE)
        ahp = journey.post("contractor-2", f"/runs/{ahp['id']}/approve")
        ahp_runs[category] = ahp
        ranked = journey.post("contractor-2", f"/rfqs/{rfq['id']}/rank", {"ahp_run_id": ahp["id"]})
        rank_runs[category] = ranked
        results = ranked["data"]["result"]
        assert results["rankings"][0]["id"] == quotations[(category, winner)]["id"]
        assert results["rankings"][0]["closeness"] == pytest.approx(1, abs=TOLERANCE)
        for quote_id, values in zip(results["cohort"], results["raw_matrix"]):
            matching_quote = next(q for q in quotations.values() if q["id"] == quote_id)
            assert values[results["criteria"].index("cost")] == float(matching_quote["total"])
            assert values[results["criteria"].index("lead")] == matching_quote["data"]["lead_days"]
        assert results["positive_ideal"] and results["negative_ideal"] and results["distances"]

    # AS-08: The cheapest offer fails quoted capacity and cannot enter TOPSIS.
    module_result = rank_runs["modules"]["data"]["result"]
    assert Decimal(cheap_failed_quote["total"]) < min(
        Decimal(q["total"]) for (category, n), q in quotations.items() if category == "modules" and n != 6
    )
    assert cheap_failed_quote["id"] not in module_result["cohort"], "AS-08"
    failed = next(row for row in module_result["eligibility"]["excluded"] if row["id"] == cheap_failed_quote["id"])
    assert any(failure.get("field") == "quote_capacity" for failure in failed["failures"])

    # AS-11: Six rank-one vendors become a feasible four-vendor portfolio.
    initial_run_ids = [rank_runs[category]["id"] for category in PACKAGES]
    impact_reason = "Four-supplier guardrail requires disclosed alternatives for cables and switchgear; preserve technical eligibility"
    proposed_old = journey.post(
        "contractor-2", prefix + "/portfolios", {"run_ids": initial_run_ids, "reason": impact_reason}, status=201
    )
    initial_result = proposed_old["data"]["result"]
    rank_one = initial_result["alternatives"]["per_package_rank_one"]
    assert rank_one["supplier_count"] == 6 and not rank_one["feasible"], "AS-11"
    assert initial_result["supplier_count"] == 4 and initial_result["feasible"]
    oracle = enumerate_portfolio(proposed_old["data"]["offers"], Decimal("12500000"), 4)
    assert oracle and initial_result["selection"] == oracle[2]
    assert Decimal(initial_result["effective_cost"]) == Decimal("84000.00")
    assert set(initial_result["suppliers"]) == {dataset[f"supplier-{n}"]["org_id"] for n in (1, 2, 3, 4)}
    bad_manual = journey.post(
        "contractor-2",
        prefix + "/portfolios",
        {
            "run_ids": initial_run_ids,
            "selections": rank_one["selection"],
            "reason": "Deliberately invalid six-supplier manual allocation",
        },
        status=422,
    )
    assert "constraints" in str(bad_manual).lower()

    # AS-10: Negotiated quote revision invalidates old ranking/allocation, preserving history.
    old_quote = deepcopy(quotations[("modules", 1)])
    old_rank_data = deepcopy(rank_runs["modules"]["data"])
    first_rfq = rfqs["modules"]["id"]
    journey.post(
        "contractor-2",
        f"/rfqs/{first_rfq}/negotiations",
        {
            "org_id": dataset["supplier-1"]["org_id"],
            "message": "Please improve the simulated landed cost without changing common technical scope",
        },
    )
    assert journey.read("supplier-1", f"/rfqs/{first_rfq}")["negotiations"]
    assert not journey.read("supplier-2", f"/rfqs/{first_rfq}")["negotiations"]
    revised_quote = journey.post(
        "supplier-1", f"/rfqs/{first_rfq}/quotes", quotation("modules", 1, 1, 1, revision=True), status=201
    )
    quotations[("modules", 1)] = revised_quote
    assert revised_quote["version"] == 2 and revised_quote["id"] != old_quote["id"], "AS-10"
    assert journey.read("contractor-2", f"/runs/{rank_runs['modules']['id']}")["status"] == "STALE"
    assert journey.read("contractor-2", f"/runs/{ahp_runs['modules']['id']}")["status"] == "APPROVED"
    journey.post(
        "customer",
        f"/portfolios/{proposed_old['id']}/approve",
        {"reason": "Must reject the stale pre-negotiation proposal"},
        status=409,
    )
    journey.post(
        "contractor-2", prefix + "/portfolios", {"run_ids": initial_run_ids, "reason": impact_reason}, status=409
    )
    reranked = journey.post("contractor-2", f"/rfqs/{first_rfq}/rank", {"ahp_run_id": ahp_runs["modules"]["id"]})
    rank_runs["modules"] = reranked
    assert (
        revised_quote["id"] in reranked["data"]["result"]["cohort"]
        and old_quote["id"] not in reranked["data"]["result"]["cohort"]
    )
    assert journey.read("supplier-1", f"/quotes/{old_quote['id']}")["data"] == old_quote["data"]
    replay = request(clients["contractor-2"], "POST", f"/runs/{initial_run_ids[0]}/replay").json()
    assert replay["input_hash_matches"] and replay["result_matches"]

    current_run_ids = [rank_runs[category]["id"] for category in PACKAGES]
    portfolio = journey.post(
        "contractor-2", prefix + "/portfolios", {"run_ids": current_run_ids, "reason": impact_reason}, status=201
    )
    oracle = enumerate_portfolio(portfolio["data"]["offers"], Decimal("12500000"), 4)
    assert portfolio["data"]["result"]["selection"] == oracle[2]
    assert Decimal(portfolio["total"]) == Decimal("83500.00")
    approved_portfolio = journey.post(
        "customer",
        f"/portfolios/{portfolio['id']}/approve",
        {"reason": "Customer approves the current feasible four-supplier allocation with disclosed impacts"},
    )
    assert approved_portfolio["status"] == "APPROVED"
    budget_after_approval = journey.read("customer", prefix)["project"]
    assert Decimal(budget_after_approval["reserved"]) == Decimal("83500.00")
    assert Decimal(budget_after_approval["budget"]) - Decimal(budget_after_approval["fee"]) - Decimal(
        budget_after_approval["works"]
    ) - Decimal(budget_after_approval["contingency"]) == Decimal("12500000.00")

    # AS-12: Chosen transformer lead makes its PO date earlier than earlier installations.
    prepared = journey.post("contractor-2", prefix + "/purchase-orders", {"portfolio_id": portfolio["id"]}, status=201)
    orders = prepared["purchase_orders"]
    assert len(orders) == 4
    all_lines = {line["line_id"]: line for po in orders for line in po["data"]["lines"]}
    transformer, modules = all_lines["transformer"], all_lines["modules"]
    assert transformer["required_on_site"] > modules["required_on_site"]
    assert transformer["procurement_dates"]["latest_release"] < modules["procurement_dates"]["latest_release"], "AS-12"
    assert transformer["procurement_dates"]["latest_po_date"] == transformer["procurement_dates"]["latest_initiation"]
    assert transformer["procurement_dates"]["latest_release"] == "2026-11-16"
    assert transformer["procurement_dates"]["latest_initiation"] == "2026-11-12"
    assert all(line["boq_id"] == boq_v2["id"] and line["award_id"] and line["quote_id"] for line in all_lines.values())
    released_snapshots = {}
    for po in orders:
        release_key, release_body = str(uuid4()), {"expected_revision": journey.revision}
        journey.post("contractor-2", f"/purchase-orders/{po['id']}/release", release_body, status=403)
        released = journey.post("customer", f"/purchase-orders/{po['id']}/release", release_body, key=release_key)
        replayed_release = journey.post(
            "customer", f"/purchase-orders/{po['id']}/release", release_body, key=release_key
        )
        assert replayed_release == released
        assert released["status"] == "RELEASED" and released["approver_id"] == dataset["customer"]["user_id"]
        released_snapshots[po["id"]] = deepcopy(released["data"])
    assert Decimal(journey.read("customer", prefix)["project"]["reserved"]) == Decimal("83500.00")

    # AS-13: Shift predecessor by ten days; forecasts move and released terms stay frozen.
    shifted = journey.post("contractor-2", prefix + "/schedule", schedule_body(10), status=201)
    assert shifted["version"] == 2
    original_dates = {m["id"]: m for m in original_schedule["data"]["result"]["material_requirements"]}
    shifted_dates = {m["id"]: m for m in shifted["data"]["result"]["material_requirements"]}
    for category in PACKAGES:
        assert date.fromisoformat(shifted_dates[category]["required_on_site"]) - date.fromisoformat(
            original_dates[category]["required_on_site"]
        ) == timedelta(days=10), "AS-13"
        assert shifted_dates[category]["slack"] - original_dates[category]["slack"] == 10
    assert len(shifted["data"]["result"]["released_commitments"]) == 8
    for po in orders:
        assert journey.read("customer", f"/purchase-orders/{po['id']}")["data"] == released_snapshots[po["id"]]
    from app.worker import drain_once

    for _ in range(20):
        if drain_once() == 0:
            break
    else:
        pytest.fail("Notification worker failed to drain bounded academic outbox")
    with Session(database) as db:
        changed_event = db.scalar(
            select(Audit)
            .where(Audit.project_id == project["id"], Audit.action == "schedule.changed")
            .order_by(Audit.created_at.desc())
        )
        assert changed_event.data["schedule_id"] == shifted["id"]
        changed_outboxes = list(
            db.scalars(select(Outbox.id).where(Outbox.project_id == project["id"], Outbox.event == "schedule.changed"))
        )
        notified_users = set(
            db.scalars(select(Notification.user_id).where(Notification.outbox_id.in_(changed_outboxes)))
        )
        assert {
            dataset["customer"]["user_id"],
            *[dataset[f"supplier-{n}"]["user_id"] for n in (1, 2, 3, 4)],
        } <= notified_users
    assert any(
        note["title"] == "Project procurement forecast changed"
        for note in journey.read("customer", "/notifications")["notifications"]
    )

    # AS-14: Supplier progress, physical receipt and finalized inspection are separate.
    AcademicClock.set("2027-03-10T06:00:00+00:00")
    modules_order = next(po for po in orders if any(line["line_id"] == "modules" for line in po["data"]["lines"]))
    po_id = modules_order["id"]
    assert modules_order["supplier_org_id"] == dataset["supplier-1"]["org_id"]
    journey.post("supplier-1", f"/purchase-orders/{po_id}/acknowledge")
    journey.post(
        "supplier-1",
        f"/purchase-orders/{po_id}/deliveries",
        {
            "line_id": "modules",
            "status": "DELIVERED",
            "data": {
                "message": "Supplier reports partial simulated delivery; independent receipt still required",
                "expected_arrival": "2027-03-10",
            },
        },
    )
    supplier_metrics = journey.read("supplier-1", prefix + "/performance")["suppliers"][0]
    assert Decimal(supplier_metrics["kpis"]["received"]) == 0
    receipt_key = str(uuid4())
    receipt_body = {
        "line_id": "modules",
        "quantity": "60",
        "received_date": "2027-03-10",
        "expected_revision": journey.revision,
    }
    receipt = journey.post("contractor-2", f"/purchase-orders/{po_id}/receipts", receipt_body, key=receipt_key)
    assert journey.post("contractor-2", f"/purchase-orders/{po_id}/receipts", receipt_body, key=receipt_key) == receipt
    pending = journey.read("supplier-1", prefix + "/performance")["suppliers"][0]["kpis"]
    assert Decimal(pending["received"]) == 60 and Decimal(pending["pending"]) == 60 and pending["qar"] is None
    journey.post(
        "contractor-2",
        f"/purchase-orders/{po_id}/receipts",
        {"line_id": "modules", "quantity": "41", "received_date": "2027-03-10"},
        status=422,
    )
    journey.post(
        "contractor-2",
        f"/receipts/{receipt['id']}/inspect",
        {"accepted": "50", "rejected": "9", "reason": "Unreconciled inspection must be rejected"},
        status=422,
    )
    inspection = journey.post(
        "contractor-2",
        f"/receipts/{receipt['id']}/inspect",
        {
            "accepted": "50",
            "rejected": "10",
            "reason": "Independent finalized inspection found ten defective simulated units",
        },
    )
    performance = journey.read("supplier-1", prefix + "/performance")["suppliers"][0]
    kpis = performance["kpis"]
    assert (
        Decimal(kpis["received"]) == 60
        and Decimal(kpis["accepted"]) == 50
        and Decimal(kpis["rejected"]) == 10
        and Decimal(kpis["pending"]) == 0
    ), "AS-14"
    assert kpis["qar"] == pytest.approx(100 * 50 / 60, abs=TOLERANCE) and kpis["otd"] == 0
    assert Decimal(kpis["replacement_obligation"]) == 10
    assert Decimal(modules["quantity"]) - Decimal(receipt["quantity"]) == 40
    assert kpis["samples"]["receipts"] == 1 and kpis["samples"]["finalized_receipts"] == 1
    assert performance["reliability"]["value"] == pytest.approx(56, abs=TOLERANCE)
    assert journey.read("customer", f"/purchase-orders/{po_id}")["data"] == released_snapshots[po_id]

    # AS-15: Supplier competitor URL returns access denied and durable audit evidence.
    denied_path = f"/quotes/{revised_quote['id']}"
    denied = request(clients["supplier-2"], "GET", denied_path, status=403)
    assert "own quotation" in denied.json()["detail"], "AS-15"
    own_quotes = journey.read("supplier-2", f"/rfqs/{first_rfq}/quotes")
    assert own_quotes and all(q["org_id"] == dataset["supplier-2"]["org_id"] for q in own_quotes)

    # Read-only database checks prove immutable snapshots and nonduplicated history.
    with Session(database) as db:
        for number in (1, 2, 3):
            assert db.get(Bid, bids[number]["id"]).data == bid_payloads[number]
        assert db.get(Boq, boq_v1["id"]).data == boq_v1_snapshot
        assert db.get(DecisionRun, tender_run["id"]).data == tender_history
        assert db.get(DecisionRun, initial_run_ids[0]).data == old_rank_data
        assert db.get(Quote, old_quote["id"]).data == old_quote["data"]
        assert db.get(Quote, revised_quote["id"]).version == 2
        assert (
            db.scalar(
                select(func.count())
                .select_from(Award)
                .where(Award.project_id == project["id"], Award.active.is_(True), Award.kind == "contractor")
            )
            == 1
        )
        assert (
            db.scalar(
                select(func.count())
                .select_from(Award)
                .where(Award.project_id == project["id"], Award.active.is_(True), Award.kind == "supplier")
            )
            == 8
        )
        assert (
            db.scalar(select(func.count()).select_from(PurchaseOrder).where(PurchaseOrder.project_id == project["id"]))
            == 4
        )
        assert db.scalar(select(func.count()).select_from(Receipt).where(Receipt.project_id == project["id"])) == 1
        assert (
            db.scalar(select(func.count()).select_from(Inspection).where(Inspection.project_id == project["id"])) == 1
        )
        assert (
            db.scalar(
                select(func.count())
                .select_from(Audit)
                .where(Audit.project_id == project["id"], Audit.action == "purchase_order.released")
            )
            == 4
        )
        performance_snapshot = db.scalar(
            select(Note).where(Note.project_id == project["id"], Note.kind == "PERFORMANCE_SNAPSHOT")
        )
        assert (
            performance_snapshot.resource_id == inspection["id"] and performance_snapshot.data["as_of"] == "2027-03-10"
        )
        assert performance_snapshot.data["sample_count"] == 1 and performance_snapshot.data["confidence"] == "simulated"
        denied_events = list(
            db.scalars(
                select(Audit).where(Audit.actor_id == dataset["supplier-2"]["user_id"], Audit.action == "access.denied")
            )
        )
        assert any(
            event.data.get("path") == "/api/v1" + denied_path and event.data.get("status") == 403
            for event in denied_events
        ), "AS-15 requires durable denied-access evidence"
    assert journey.read("customer", prefix)["project"]["status"] == "IN_EXECUTION"

    metrics = journey.read("customer", prefix + "/reports/operations")["content"]
    assert metrics["tender_response_rate"]["percent"] == 100
    assert metrics["qualification_rate"]["percent"] == 60
    assert metrics["technical_qualification_rate"]["percent"] == pytest.approx(200 / 3)
    assert metrics["active_supplier_count"] == 4
    assert metrics["override_rate"]["numerator"] >= 1

    # Studies run on frozen inputs and stay confidential; archived exports remain exact.
    study_report = journey.read("contractor-2", prefix + "/reports/study")
    kinds = {r["kind"] for r in study_report["content"]}
    assert kinds == {"CONTRACTOR_COMPARISON", "SUPPLIER_SENSITIVITY", "ALLOCATION_COMPARISON", "SCHEDULING_COMPARISON"}
    assert all(r["data"]["award_authority"] is False for r in study_report["content"])
    assert all(r["data"]["usability"]["status"] == "NOT_MEASURED" for r in study_report["content"])
    request(clients["supplier-1"], "GET", prefix + "/reports/study", status=403)
    request(clients["customer"], "GET", prefix + "/reports/study", status=403)
    exported = request(clients["contractor-2"], "GET", prefix + "/reports/study.csv")
    frozen_id = exported.headers["X-Report-Snapshot-ID"]
    frozen_study = exported.content
    assert request(clients["contractor-2"], "GET", f"/exports/{frozen_id}").content == frozen_study

    # Completion is a further gate: accepted replacements never count as original delivery.
    journey.post(
        "customer",
        prefix + "/complete",
        {"reason": "Unfinished quantity must prevent premature completion"},
        status=422,
    )
    for po in orders:
        for line in po["data"]["lines"]:
            quantity = Decimal(line["quantity"]) - (Decimal("60") if line["line_id"] == "modules" else 0)
            remainder = journey.post(
                "contractor-2",
                f"/purchase-orders/{po['id']}/receipts",
                {"line_id": line["line_id"], "quantity": str(quantity), "received_date": "2027-03-10"},
            )
            journey.post(
                "contractor-2",
                f"/receipts/{remainder['id']}/inspect",
                {
                    "accepted": str(quantity),
                    "rejected": "0",
                    "reason": "Final simulated delivery inspected and accepted",
                },
            )
        if po["id"] == po_id:
            replacement = journey.post(
                "contractor-2",
                f"/purchase-orders/{po_id}/receipts",
                {
                    "line_id": "modules",
                    "quantity": "10",
                    "received_date": "2027-03-10",
                    "replacement_for": receipt["id"],
                },
            )
            journey.post(
                "contractor-2",
                f"/receipts/{replacement['id']}/inspect",
                {
                    "accepted": "10",
                    "rejected": "0",
                    "reason": "Separate replacement obligation physically received and accepted",
                },
            )
        journey.post(
            "contractor-2",
            f"/purchase-orders/{po['id']}/close",
            {"reason": "All original and replacement quantities reconciled"},
        )
    # A changed approved baseline cannot be marked complete using old closed quantities.
    increased_lines = deepcopy(boq_v2["data"]["lines"])
    increased_lines[0]["quantity"] = "150"
    changed_boq = journey.post(
        "contractor-2",
        prefix + "/boqs",
        {
            "lines": increased_lines,
            "change_summary": "SIMULATED post-delivery engineering increase requires new procurement",
        },
        status=201,
    )
    journey.post(
        "reviewer",
        f"/boqs/{changed_boq['id']}/review",
        {"decision": "approve", "reason": "Reviewed changed simulated engineering quantities"},
    )
    journey.post(
        "customer",
        f"/boqs/{changed_boq['id']}/approve",
        {"decision": "approve", "reason": "Customer approves revised scope; delivery still must reconcile"},
    )
    journey.post(
        "customer",
        prefix + "/complete",
        {"reason": "Old delivered units cannot satisfy increased approved scope"},
        status=422,
    )
    reconciled_boq = journey.post(
        "contractor-2",
        prefix + "/boqs",
        {
            "lines": boq_v2["data"]["lines"],
            "change_summary": "SIMULATED customer scope revision restores reconciled delivered baseline",
        },
        status=201,
    )
    journey.post(
        "reviewer",
        f"/boqs/{reconciled_boq['id']}/review",
        {"decision": "approve", "reason": "Independent review confirms final delivered engineering scope"},
    )
    journey.post(
        "customer",
        f"/boqs/{reconciled_boq['id']}/approve",
        {"decision": "approve", "reason": "Customer accepts the final reconciled engineering baseline"},
    )
    completed = journey.post(
        "customer", prefix + "/complete", {"reason": "Customer confirms all approved scope received and inspected"}
    )
    assert completed["status"] == "COMPLETED"
    assert Decimal(journey.read("customer", prefix)["project"]["reserved"]) == Decimal("83500.00")
    with Session(database) as db:
        assert db.get(Note, performance_snapshot.id).data["sample_count"] == 1
