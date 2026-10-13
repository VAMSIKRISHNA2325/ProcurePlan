"""Authenticated 20-supplier decision timings through actual PostgreSQL commands."""

from copy import deepcopy
from datetime import datetime, timezone
from decimal import Decimal
import json
from pathlib import Path
from time import perf_counter

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.models import DecisionRun, Invitation, Membership, Organization, Profile, Quote, User
from scripts.measure_decisions import runtime_info, seven_criterion_hierarchy, summarize
from tests.integration.test_security_review import ReviewClock, quote_body, review_case as review_case

pytestmark = pytest.mark.integration
ROOT = Path(__file__).resolve().parents[2]


def prepared_twenty_supplier_case(case, database):
    """Controlled setup only; timed successes always execute real API services.

    Original participants submit their revised immutable quotes through the API.
    Eighteen explicitly simulated clones have separate organizations, users,
    memberships, verified academic profiles, invitations and exact quote totals.
    No real invitation, email or commitment is issued.
    """
    for number in [1, 2]:
        payload = quote_body(number)
        payload["data"]["criteria"].update(q3=75 + number, q4=82 + number)
        payload["data"]["change_summary"] = "SIMULATED seven-criterion timing fixture revision"
        case.post(f"supplier-{number}", f"/rfqs/{case.rfq['id']}/quotes", payload, status=201)
    with Session(database) as db:
        template_profile = db.scalar(
            select(Profile).where(Profile.org_id == case.dataset["supplier-1"]["org_id"], Profile.kind == "supplier")
        )
        template_user = db.get(User, case.dataset["supplier-1"]["user_id"])
        template_quote = db.scalar(
            select(Quote)
            .where(Quote.rfq_id == case.rfq["id"], Quote.org_id == template_profile.org_id)
            .order_by(Quote.version.desc())
            .limit(1)
        )
        for number in range(3, 21):
            org = Organization(name=f"SIMULATED performance supplier {number:02}", simulated=True)
            user = User(
                email=f"performance-{number:02}@benchmark.procureplan.local",
                name=org.name,
                password_hash=template_user.password_hash,
                active=True,
            )
            db.add_all([org, user])
            db.flush()
            profile_data = deepcopy(template_profile.data)
            profile_data["evidence_label"] = "SIMULATED performance clone; no field certification or measured history"
            profile_data["confidence"] = "simulated"
            db.add(Profile(org_id=org.id, kind="supplier", status="VERIFIED", data=profile_data, revision=1))
            db.add(Membership(user_id=user.id, org_id=org.id, role="supplier", active=True))
            db.add(
                Invitation(
                    project_id=case.pid,
                    rfq_id=case.rfq["id"],
                    org_id=org.id,
                    kind="supplier",
                    baseline_version=case.rfq["version"],
                )
            )
            quote_data = deepcopy(template_quote.data)
            rate = Decimal("1") + Decimal(number) / Decimal("10")
            total = (rate * Decimal("100")).quantize(Decimal(".01"))
            quote_data["lines"][0]["unit_rate"] = str(rate)
            quote_data["landed_components"] = {"modules": str(total)}
            quote_data["criteria"] = {
                "q1": 80 + number % 10,
                "q2": 90 - number % 8,
                "q3": 75 + (2 * number) % 10,
                "q4": 82 + number % 7,
                "risk": number % 5,
            }
            quote_data["lead_days"] = 10 + number % 5
            quote_data["terms"] = "SIMULATED timing fixture; no real commitment"
            quote_data["change_summary"] = "Controlled performance fixture clone with separate legal actor"
            db.add(
                Quote(
                    project_id=case.pid,
                    rfq_id=case.rfq["id"],
                    org_id=org.id,
                    version=1,
                    baseline_version=case.rfq["version"],
                    data=quote_data,
                    total=total,
                    status="SUBMITTED",
                    actor_id=user.id,
                )
            )
        db.commit()
        current = list(db.scalars(select(Quote).where(Quote.rfq_id == case.rfq["id"])))
        newest = {}
        for quote in current:
            if quote.org_id not in newest or quote.version > newest[quote.org_id].version:
                newest[quote.org_id] = quote
        assert len(newest) == 20
        assert len(list(db.scalars(select(Invitation).where(Invitation.rfq_id == case.rfq["id"])))) == 20
        return {
            "quote_ids": sorted(quote.id for quote in newest.values()),
            "quote_versions": {quote.id: quote.version for quote in newest.values()},
            "supplier_profile_rows": db.scalar(
                select(func.count()).select_from(Profile).where(Profile.kind == "supplier")
            ),
            "postgresql_version": db.scalar(text("SELECT version()")),
        }


def test_twenty_supplier_ahp_and_topsis_api_timings(review_case, database, record_property):
    case = review_case
    source_dataset = prepared_twenty_supplier_case(case, database)
    hierarchy = seven_criterion_hierarchy()
    rfq_path = f"/rfqs/{case.rfq['id']}"

    def cycle():
        started = perf_counter()
        ahp = case.post("contractor-1", rfq_path + "/ahp", hierarchy)
        calculation_seconds = perf_counter() - started
        assert ahp["data"]["result"]["acceptable"]
        assert len(ahp["data"]["result"]["weights"]) == 7
        started = perf_counter()
        approved = case.post("contractor-1", f"/runs/{ahp['id']}/approve")
        approval_seconds = perf_counter() - started
        assert approved["status"] == "APPROVED"
        started = perf_counter()
        ranked = case.rank(ahp["id"])
        ranking_seconds = perf_counter() - started
        assert len(ranked["data"]["result"]["rankings"]) == 20
        assert set(ranked["data"]["result"]["cohort"]) == set(source_dataset["quote_ids"])
        assert not ranked["data"]["result"]["eligibility"]["excluded"]
        return calculation_seconds, approval_seconds, ranking_seconds, ahp, ranked

    cycle()  # Explicitly excluded warmup; all SQL/setup/login is also excluded.
    ahp_times, approval_times, topsis_times, run_sources = [], [], [], []
    for _ in range(10):
        calculated, approved, ranked, ahp, ranking = cycle()
        ahp_times.append(calculated)
        approval_times.append(approved)
        topsis_times.append(ranked)
        run_sources.append(
            {
                "ahp_run_id": ahp["id"],
                "ahp_input_hash": ahp["input_hash"],
                "topsis_run_id": ranking["id"],
                "topsis_input_hash": ranking["input_hash"],
            }
        )
    with Session(database) as db:
        persisted = list(
            db.scalars(select(DecisionRun).where(DecisionRun.id.in_([r["topsis_run_id"] for r in run_sources])))
        )
        assert len(persisted) == 10
        assert all(len(run.data["result"]["cohort"]) == 20 for run in persisted)
    ahp_summary, approval_summary, topsis_summary = (
        summarize(ahp_times),
        summarize(approval_times),
        summarize(topsis_times),
    )
    combined_summary = summarize([a + b for a, b in zip(ahp_times, approval_times)])
    report = {
        "evidence_version": 1,
        "requirement_id": "NFR-04",
        "classification": "SIMULATED_POSTGRESQL_API_MEASUREMENT",
        "measured_at_utc": datetime.now(timezone.utc).isoformat(),
        "runtime": runtime_info(),
        "dataset": {
            "suppliers": 20,
            "eligible_suppliers": 20,
            "criteria": 7,
            "packages": 1,
            "boq_lines": 1,
            "simulated": True,
            "project_id": case.pid,
            "rfq_id": case.rfq["id"],
            "logical_as_of": ReviewClock.now(timezone.utc).isoformat(),
            **source_dataset,
        },
        "protocol": {
            "measured_cycles": 10,
            "warmup_cycles_excluded": 1,
            "transport": "Authenticated FastAPI TestClient ASGI requests with real PostgreSQL",
            "included": [
                "Request middleware, session, CSRF, role and relationship checks",
                "Version validation and locked command transaction",
                "Eligibility/source snapshot queries, calculations and hashes",
                "Audit/outbox/idempotency writes, PostgreSQL commit and JSON response parsing",
            ],
            "excluded": [
                "Fixture cloning, seeded workflow setup and login",
                "Warmup cycle",
                "TCP, reverse proxy and browser/network latency",
            ],
            "scope": "Local academic API calculation evidence; not a load, production-hosting or participant study",
            "conditions": "Background processes and CPU utilization were not isolated or measured.",
        },
        "ahp_calculation": ahp_summary,
        "ahp_approval": approval_summary,
        "ahp_calculation_plus_approval": combined_summary,
        "topsis": topsis_summary,
        "immutable_run_sources": run_sources,
        "gate": {
            "threshold_seconds": 3,
            "ahp_p95_within_threshold": combined_summary["p95_seconds"] <= 3,
            "topsis_p95_within_threshold": topsis_summary["p95_seconds"] <= 3,
            "all_measured_cycles_within_threshold": max(
                combined_summary["maximum_seconds"], topsis_summary["maximum_seconds"]
            )
            <= 3,
        },
        "disclaimer": "Simulated academic fixtures; no real procurement, measured field performance or project savings are established.",
    }
    destination = ROOT / "trackers" / "evidence" / "calculation-metrics.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    record_property(
        "NFR-04",
        f"20 suppliers / 7 criteria / 10 warm cycles; AHP+approval p95={combined_summary['p95_seconds']:.6f}s; TOPSIS p95={topsis_summary['p95_seconds']:.6f}s",
    )
    assert report["gate"]["all_measured_cycles_within_threshold"], json.dumps(report["gate"])
