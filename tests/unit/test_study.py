"""Independent expectations for frozen academic comparisons and honest claims."""

from copy import deepcopy
import math

import pytest

from app.decision import DecisionError
from app.modules.study import study_portfolio, study_schedule, study_tender, study_topsis


def supplier_snapshots(cost_weight=0.6, quality_weight=0.4):
    run = {
        "id": "rank-hand",
        "kind": "TOPSIS",
        "algorithm_version": "procureplan-1",
        "input_hash": "pinned-rank-hash",
        "rfq_id": "package-hand",
        "data": {
            "as_of": "2026-10-14",
            "sources": {"quote_versions": {"A": 1, "B": 2}},
            "inputs": {
                "ahp_run_id": "ahp-hand",
                "criteria": [
                    {"id": "cost", "weight": cost_weight, "direction": "cost"},
                    {"id": "quality", "weight": quality_weight, "direction": "benefit"},
                ],
                "alternatives": [
                    {"id": "A", "values": {"cost": 100, "quality": 80}, "version": 1},
                    {"id": "B", "values": {"cost": 120, "quality": 100}, "version": 2},
                    {"id": "cheap-ineligible", "values": {"cost": 1, "quality": 10000}, "eligible": False},
                ],
            },
            "result": {"cohort": ["A", "B"]},
        },
    }
    ahp = {
        "id": "ahp-hand",
        "kind": "AHP",
        "algorithm_version": "procureplan-1",
        "input_hash": "pinned-ahp-hash",
        "data": {
            "inputs": {
                "group_weights": {"cost": cost_weight, "quality": quality_weight},
                "groups": {
                    "cost": {"criteria": ["cost"], "matrix": [[1]]},
                    "quality": {"criteria": ["quality"], "matrix": [[1]]},
                },
            },
            "result": {},
        },
    }
    return run, ahp


def test_supplier_price_and_multicriteria_can_differ_without_reviving_ineligible_quote():
    run, ahp = supplier_snapshots(0.3, 0.7)
    report = study_topsis(run, ahp)
    assert report["cohort"] == ["A", "B"]
    assert report["baseline"]["rankings"][0]["id"] == "B"
    assert report["price_only"]["rankings"][0]["id"] == "A"
    assert report["price_only"]["comparison"]["winner_changed"]
    assert report["direct_weighted"]["rankings"][0]["id"] == "B"
    assert "cheap-ineligible" not in {row["id"] for row in report["price_only"]["rankings"]}
    assert report["source_ids"]["run_id"] == "rank-hand"
    assert report["source_hash"] == "pinned-rank-hash"
    assert report["source_ids"]["ahp_input_hash"] == "pinned-ahp-hash"
    assert report["award_authority"] is False and report["simulated"] is True
    assert report["usability"]["status"] == "NOT_MEASURED" and report["usability"]["participants"] == 0


def test_direct_additive_hand_formula_and_real_sensitivity_rank_change():
    run, ahp = supplier_snapshots()
    before = deepcopy((run, ahp))
    report = study_topsis(run, ahp)
    assert (run, ahp) == before
    direct = {row["id"]: row for row in report["direct_weighted"]["rankings"]}
    assert direct["A"]["score"] == pytest.approx(
        0.6 * (1 - 100 / math.sqrt(24400)) + 0.4 * (80 / math.sqrt(16400)), abs=1e-9
    )
    assert direct["B"]["score"] == pytest.approx(
        0.6 * (1 - 120 / math.sqrt(24400)) + 0.4 * (100 / math.sqrt(16400)), abs=1e-9
    )
    assert report["baseline"]["rankings"][0]["id"] == "A"
    cost_down_20 = next(
        item
        for item in report["leaf_sensitivity"]
        if item["criterion_id"] == "cost" and item["relative_change"] == -0.2
    )
    assert cost_down_20["result"]["rankings"][0]["id"] == "B"
    assert cost_down_20["comparison"]["winner_changed"]
    assert cost_down_20["weights"] == pytest.approx({"cost": 6 / 11, "quality": 5 / 11}, abs=1e-9)
    for item in report["leaf_sensitivity"]:
        assert sum(item["weights"].values()) == pytest.approx(1, abs=1e-9)
        assert item["result"]["cohort"] == ["A", "B"]
    quality_focused = next(item for item in report["group_scenarios"] if item["focus"] == "quality")
    assert quality_focused["group_weights"] == pytest.approx({"cost": 3 / 7, "quality": 4 / 7}, abs=1e-9)
    assert quality_focused["result"]["rankings"][0]["id"] == "B"
    missing_schedule = next(item for item in report["group_scenarios"] if item["focus"] == "schedule")
    assert not missing_schedule["comparison"]["winner_changed"]
    assert "zero source weight" in missing_schedule["disclosure"]


def test_group_scenarios_preserve_local_ahp_leaf_proportions():
    ahp = {
        "id": "hierarchy",
        "kind": "AHP",
        "data": {
            "inputs": {
                "group_weights": {"cost": 0.3, "quality": 0.4, "schedule": 0.2, "risk": 0.1},
                "groups": {
                    "cost": {"criteria": ["cost"], "matrix": [[1]]},
                    "quality": {"criteria": ["q1", "q2"], "matrix": [[1, 2], [0.5, 1]]},
                    "schedule": {"criteria": ["lead"], "matrix": [[1]]},
                    "risk": {"criteria": ["risk"], "matrix": [[1]]},
                },
            }
        },
    }
    criteria = [
        {"id": "cost", "weight": 0.3, "direction": "cost"},
        {"id": "q1", "weight": 4 / 15, "direction": "benefit"},
        {"id": "q2", "weight": 2 / 15, "direction": "benefit"},
        {"id": "lead", "weight": 0.2, "direction": "cost"},
        {"id": "risk", "weight": 0.1, "direction": "cost"},
    ]
    run = {
        "kind": "TOPSIS",
        "data": {
            "inputs": {
                "ahp_run_id": "hierarchy",
                "criteria": criteria,
                "alternatives": [
                    {"id": "A", "values": {"cost": 100, "q1": 20, "q2": 20, "lead": 10, "risk": 1}},
                    {"id": "B", "values": {"cost": 110, "q1": 80, "q2": 60, "lead": 12, "risk": 2}},
                ],
            },
            "result": {},
        },
    }
    report = study_topsis(run, ahp)
    for scenario in report["group_scenarios"]:
        assert sum(scenario["weights"].values()) == pytest.approx(1, abs=1e-9)
        assert sum(scenario["group_weights"].values()) == pytest.approx(1, abs=1e-9)
        assert scenario["weights"]["q1"] / scenario["weights"]["q2"] == pytest.approx(2, abs=1e-9)
        assert scenario["weights"]["q1"] + scenario["weights"]["q2"] == pytest.approx(
            scenario["group_weights"]["quality"], abs=1e-9
        )
    focused = next(s for s in report["group_scenarios"] if s["focus"] == "quality")
    assert focused["weights"]["q1"] == pytest.approx(8 / 21, abs=1e-9)
    assert focused["weights"]["q2"] == pytest.approx(4 / 21, abs=1e-9)


def test_constant_zero_criterion_is_disclosed_and_exact_money_is_not_lost():
    run, _ = supplier_snapshots()
    run["data"]["inputs"]["criteria"] = [
        {"id": "cost", "weight": 0.5, "direction": "cost"},
        {"id": "risk", "weight": 0.5, "direction": "cost"},
    ]
    run["data"]["inputs"]["alternatives"] = [
        {"id": "A", "values": {"cost": 90071992547409.9, "risk": 0}},
        {"id": "B", "values": {"cost": 90071992547409.9, "risk": 0}},
    ]
    run["data"]["inputs"]["landed_totals"] = {"A": "90071992547409.91", "B": "90071992547409.90"}
    report = study_topsis(run)
    assert all(row["tied"] for row in report["baseline"]["rankings"])
    assert all(row["tied"] for row in report["direct_weighted"]["rankings"])
    assert report["price_only"]["rankings"][0]["id"] == "B"
    assert report["price_only"]["precision"] == "Exact Decimal ordering"
    assert any("zero-norm" in warning for warning in report["direct_weighted"]["warnings"])
    assert report["group_scenarios"] == []


def tender_snapshot():
    return {
        "id": "tender-hand",
        "kind": "TENDER",
        "algorithm_version": "procureplan-1",
        "input_hash": "frozen-tender-hash",
        "data": {
            "as_of": "2026-10-14",
            "sources": {"tender_version": 1},
            "inputs": {
                "bids": [
                    {
                        "id": "A",
                        "quoted_total": "10000000",
                        "technical_score": 80,
                        "compliant": True,
                        "factor_score": 100,
                    },
                    {
                        "id": "B",
                        "quoted_total": "11000000",
                        "technical_score": 90,
                        "compliant": True,
                        "factor_score": 0,
                    },
                    {"id": "cheap-nonqualifying", "quoted_total": "1", "technical_score": 65, "compliant": True},
                ]
            },
            "result": {},
        },
    }


def test_tender_price_comparison_never_double_counts_factor_or_resurrects_noncompliance():
    source = tender_snapshot()
    report = study_tender(source)
    assert report["cohort"] == ["A", "B"]
    assert report["technical_commercial"]["rankings"][0]["id"] == "B"
    assert report["technical_commercial"]["rankings"][0]["final_score"] == pytest.approx(90.27272727272727, abs=1e-9)
    assert report["lowest_compliant_evaluated_price"]["rankings"][0]["id"] == "A"
    assert report["comparison"]["winner_changed"]
    source["data"]["inputs"]["bids"][0]["factor_score"] = 0
    source["data"]["inputs"]["bids"][1]["factor_score"] = 1000000
    assert study_tender(source)["technical_commercial"] == report["technical_commercial"]
    assert report["award_authority"] is False and "never enters" in report["policy"]


def test_unchanged_tender_result_is_explicit_and_shortlist_remains_context():
    source = tender_snapshot()
    source["data"]["inputs"]["bids"][0]["technical_score"] = 95
    shortlist = {
        "id": "shortlist-hand",
        "kind": "SHORTLIST",
        "data": {
            "as_of": "2026-10-14",
            "inputs": {
                "organizations": [
                    {"id": "A-org", "verified": True, "values": {"experience": 100}},
                    {"id": "B-org", "verified": True, "values": {"experience": 80}},
                ],
                "requirements": {},
                "criteria": [{"id": "experience", "weight": 1, "direction": "benefit"}],
            },
            "result": {},
        },
    }
    report = study_tender(source, shortlist)
    assert not report["comparison"]["winner_changed"]
    assert "No observed rank change" in report["comparison"]["explanation"]
    assert report["shortlist_context"]["purpose"] == "SHORTLIST_ONLY"
    assert report["shortlist_context"]["used_in_final_award_score"] is False
    assert report["shortlist_context"]["result"]["rankings"][0]["score"] == 100


def allocation_offers():
    return [
        {"id": "P1-A", "package_id": "P1", "supplier_id": "A", "score": 0.9, "cost": 100},
        {"id": "P1-B", "package_id": "P1", "supplier_id": "B", "score": 0.8, "cost": 90},
        {"id": "P2-A", "package_id": "P2", "supplier_id": "A", "score": 0.7, "cost": 100},
        {"id": "P2-B", "package_id": "P2", "supplier_id": "B", "score": 0.95, "cost": 120},
        {
            "id": "P1-cheap-expired",
            "package_id": "P1",
            "supplier_id": "expired",
            "score": 1,
            "cost": 1,
            "unexpired": False,
        },
    ]


def test_portfolio_compares_independent_winners_with_feasible_limit_and_lowest_cost():
    offers = allocation_offers()
    saved = deepcopy(offers)
    report = study_portfolio(
        offers, {"budget": 210, "max_suppliers": 1, "as_of": "2026-10-14", "portfolio_id": "P-hand"}
    )
    assert offers == saved
    assert report["per_package_rank_one"]["selection"] == {"P1": "P1-A", "P2": "P2-B"}
    assert report["per_package_rank_one"]["effective_cost"] == "220.00"
    assert not report["per_package_rank_one"]["feasible"]
    assert report["constrained"]["selection"] == {"P1": "P1-B", "P2": "P2-B"}
    assert report["constrained"]["effective_cost"] == "210.00"
    assert report["lowest_feasible_cost"]["selection"] == {"P1": "P1-A", "P2": "P2-A"}
    assert report["lowest_feasible_cost"]["effective_cost"] == "200.00"
    assert report["comparison"]["modeled_cost_difference"] == "-10.00"
    assert report["award_authority"] is False and report["usability"]["status"] == "NOT_MEASURED"
    assert all(
        "P1-cheap-expired" not in scenario["result"].get("selection", {}).values()
        for scenario in report["gamma_sensitivity"]
    )


def test_portfolio_capacity_and_gamma_are_retained_in_every_counterfactual():
    offers = [offer for offer in allocation_offers() if offer["id"] != "P1-cheap-expired"]
    for offer in offers:
        offer.update(
            quantity=1,
            category="modules",
            unit="unit",
            window="academic",
            capacity_key=f"{offer['supplier_id']}|modules|unit|academic",
        )
    capacities = {"A|modules|unit|academic": 2, "B|modules|unit|academic": 1}
    report = study_portfolio(offers, {"budget": 210, "max_suppliers": 1, "capacities": capacities})
    assert report["constrained"]["selection"] == {"P1": "P1-A", "P2": "P2-A"}
    assert all(item["result"]["selection"] == {"P1": "P1-A", "P2": "P2-A"} for item in report["gamma_sensitivity"])
    gamma_report = study_portfolio(allocation_offers(), {"budget": 220, "max_suppliers": 2, "gamma": 0.2})
    by_gamma = {item["gamma"]: item for item in gamma_report["gamma_sensitivity"]}
    assert by_gamma[0]["result"]["selection"] == {"P1": "P1-A", "P2": "P2-B"}
    assert by_gamma[0.2]["result"]["selection"] == {"P1": "P1-B", "P2": "P2-B"}
    assert by_gamma[0]["selection_changed"]


def schedule_snapshot(as_of=60):
    return {
        "id": "schedule-hand",
        "version": 2,
        "data": {
            "boq_id": "engineering-2",
            "inputs": {
                "activities": [
                    {
                        "id": "install",
                        "duration": 0,
                        "earliest_start": 100,
                        "materials": [{"id": "transformer", "staging": 2, "lead": 30, "safety": 3, "approval": 4}],
                    }
                ],
                "project_start": 0,
                "as_of": as_of,
                "target_completion": 100,
                "released_commitments": [{"po_id": "frozen-po", "material_id": "transformer", "promised_arrival": 99}],
            },
            "result": {},
        },
    }


def test_schedule_storage_heuristic_has_hand_worked_dates_and_preserves_commitments():
    source = schedule_snapshot()
    saved = deepcopy(source)
    report = study_schedule(source)
    row = report["comparisons"][0]
    assert source == saved
    assert row["required_on_site"] == 98
    assert row["backward_dates"]["latest_release"] == 65
    assert row["backward_dates"]["latest_po_date"] == 61
    assert row["immediate_ordering"] == {
        "initiation": 60,
        "release": 64,
        "arrival": 94,
        "storage_calendar_days": 4,
        "late_calendar_days": 0,
    }
    assert row["backward_ordering"] == {
        "initiation": 61,
        "release": 65,
        "arrival": 95,
        "storage_calendar_days": 3,
        "late_calendar_days": 0,
        "safe_initiation_window_available": True,
    }
    assert row["modeled_storage_days_difference"] == 1
    assert report["storage_heuristic"]["money"] == "NOT_MODELED"
    assert report["schedule"]["released_commitments"] == source["data"]["inputs"]["released_commitments"]


def test_missed_order_window_does_not_pretend_to_order_in_the_past():
    report = study_schedule(schedule_snapshot(70))
    row = report["comparisons"][0]
    assert row["backward_dates"]["latest_initiation"] == 61
    assert row["backward_ordering"]["initiation"] == 70
    assert row["backward_ordering"]["arrival"] == 104
    assert row["backward_ordering"]["late_calendar_days"] == 6
    assert not row["backward_ordering"]["safe_initiation_window_available"]
    assert row["modeled_storage_days_difference"] == 0


def test_twenty_supplier_snapshots_keep_the_same_cohort_through_all_scenarios():
    run, ahp = supplier_snapshots()
    alternatives = [
        {"id": f"supplier-{index:02}", "values": {"cost": 100 + index, "quality": 80 + index}} for index in range(20)
    ]
    run["data"]["inputs"]["alternatives"] = alternatives
    run["data"]["result"] = {}
    report = study_topsis(run, ahp)
    assert len(report["cohort"]) == 20
    assert len(report["leaf_sensitivity"]) == 8
    for item in report["leaf_sensitivity"] + report["group_scenarios"]:
        assert item["result"]["cohort"] == report["cohort"]
    assert study_topsis(run, ahp)["study_input_hash"] == report["study_input_hash"]


def test_wrong_or_unavailable_historical_sources_fail_explicitly():
    run, ahp = supplier_snapshots()
    run["algorithm_version"] = "unknown-historical-version"
    with pytest.raises(DecisionError, match="historical algorithm"):
        study_topsis(run, ahp)
    run["algorithm_version"] = "procureplan-1"
    ahp["id"] = "different-ahp"
    with pytest.raises(DecisionError, match="not the hierarchy pinned"):
        study_topsis(run, ahp)
    run["data"]["result"]["cohort"] = ["A", "B", "cheap-ineligible"]
    with pytest.raises(DecisionError, match="cohort disagree"):
        study_topsis(run)
