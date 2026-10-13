"""Independent hand-worked expectations; never derive reference answers from the engine."""

from __future__ import annotations

import itertools
import json
import math
from copy import deepcopy
from datetime import date
from decimal import Decimal

import pytest

from app.decision import (
    DecisionError,
    ahp_consistency_acceptable,
    check_portfolio,
    customer_mapping,
    delivery_kpis,
    eligibility,
    factor_rating,
    global_weights,
    local_ahp,
    normalize_tender,
    optimize_portfolio,
    price_accuracy,
    procurement_budget,
    procurement_dates,
    reliability_index,
    replay_matches,
    schedule_dag,
    snapshot_hash,
    topsis,
)


def criterion(identifier, weight, direction="benefit", **extra):
    return {"id": identifier, "weight": weight, "direction": direction, **extra}


def alternative(identifier, values, **extra):
    return {"id": identifier, "values": values, **extra}


def test_eligibility_retains_every_failure_and_excludes_before_ranking():
    organizations = [
        {
            "id": "A",
            "verified": True,
            "regions": ["west"],
            "values": {"experience": 100},
            "capacities": [{"category": "solar", "unit": "MW", "window": "2026", "amount": 5}],
            "certificates": [{"name": "ISO", "valid_until": "2026-12-31"}],
        },
        {
            "id": "B",
            "verified": False,
            "regions": ["east"],
            "values": {"experience": 1000},
            "technical_compliant": False,
            "certificates": [{"name": "ISO", "valid_until": "2026-01-01"}],
        },
    ]
    result = eligibility(
        organizations,
        {
            "region": "west",
            "capacity": {"category": "solar", "unit": "MW", "window": "2026", "amount": 5},
            "certificates": ["ISO"],
        },
        date(2026, 10, 14),
    )
    assert [row["id"] for row in result["eligible"]] == ["A"]
    assert {failure["code"] for failure in result["excluded"][0]["failures"]} == {
        "UNVERIFIED",
        "TECHNICAL_NONCOMPLIANCE",
        "SERVICE_REGION",
        "CAPACITY",
        "MANDATORY_EVIDENCE",
    }
    ranked = factor_rating(result["eligible"], [criterion("experience", 1)])
    assert ranked["rankings"][0]["score"] == 100


def test_eligibility_capacity_requires_same_dimensions_and_current_certificate():
    organization = {
        "id": "A",
        "verified": True,
        "capacities": [{"category": "solar", "unit": "kW", "window": "2026", "amount": 10000}],
        "certificates": [{"name": "ISO", "valid_until": "2026-10-14"}],
    }
    result = eligibility(
        [organization],
        {"capacity": {"category": "solar", "unit": "MW", "window": "2026", "amount": 5}, "certificates": ["ISO"]},
        "2026-10-14",
    )
    assert [r["code"] for r in result["excluded"][0]["failures"]] == ["CAPACITY"]


def test_eligibility_mandatory_warranty_date_and_custom_rules():
    result = eligibility(
        [{"id": "A", "verified": True, "warranty": 2, "delivery_date": 120, "values": {"capacity": 3}}],
        {
            "warranty_min": 5,
            "latest_delivery": 100,
            "mandatory": [{"field": "capacity", "op": "gte", "value": 5}, {"field": "license", "op": "present"}],
        },
        90,
    )
    assert len(result["excluded"][0]["failures"]) == 4


def test_factor_hand_calculation_and_ineligible_denominator():
    result = factor_rating(
        [
            alternative("A", {"experience": 100, "lead": 10}),
            alternative("B", {"experience": 80, "lead": 20}),
            alternative("C", {"experience": 10000, "lead": 1}, eligible=False),
        ],
        [criterion("experience", 0.6), criterion("lead", 0.4, "cost")],
    )
    assert [r["score"] for r in result["rankings"]] == pytest.approx([100, 68], abs=1e-9)
    assert result["rankings"][1]["normalized"] == {"experience": 80, "lead": 50}
    assert result["cohort"] == ["A", "B"]
    assert result["purpose"] == "SHORTLIST_ONLY"


def test_factor_all_zero_missing_history_and_fixed_rubric():
    result = factor_rating(
        [alternative("B", {"x": 0, "history": 80}), alternative("A", {"x": 0})],
        [criterion("x", 0.5), criterion("history", 0.5, rubric=True)],
    )
    rows = {r["id"]: r for r in result["rankings"]}
    assert rows["B"]["score"] == 40
    assert rows["A"]["score"] == 25
    assert rows["A"]["confidence"]["history"] == "unverified"
    assert len(result["warnings"]) == 2


@pytest.mark.parametrize("value", [0, -1, math.nan, math.inf, None])
def test_factor_invalid_cost(value):
    with pytest.raises(DecisionError):
        factor_rating([alternative("A", {"x": value})], [criterion("x", 1, "cost", mandatory=True)])


def test_factor_ties_use_shared_rank_and_stable_id_presentation():
    result = factor_rating([alternative("B", {"x": 2}), alternative("A", {"x": 2})], [criterion("x", 1)])
    assert [(r["id"], r["rank"], r["tied"]) for r in result["rankings"]] == [("A", 1, True), ("B", 1, True)]


def test_factor_finite_large_values_do_not_overflow_normalization():
    result = factor_rating([alternative("A", {"x": 1e308}), alternative("B", {"x": 5e307})], [criterion("x", 1)])
    assert [r["score"] for r in result["rankings"]] == [100, 50]


def test_tender_independent_technical_commercial_expectations():
    bids = [
        {"id": "A", "quoted_total": "10000000", "technical_score": 80, "compliant": True, "factor_score": 100},
        {"id": "B", "quoted_total": "11000000", "technical_score": 90, "compliant": True, "factor_score": 0},
        {"id": "C", "quoted_total": "1", "technical_score": 65, "compliant": True},
    ]
    result = normalize_tender(bids)
    assert [r["id"] for r in result["rankings"]] == ["B", "A"]
    assert result["rankings"][0]["commercial_score"] == pytest.approx(1000 / 11, abs=1e-9)
    assert result["rankings"][0]["final_score"] == pytest.approx(90.27272727272727, abs=1e-9)
    assert result["rankings"][1]["final_score"] == 86
    assert result["normalization"]["lowest_compliant_evaluated_cost"] == "10000000.00"


def test_tender_scope_adjustment_does_not_cure_lower_specification():
    adjustment = {
        "id": "adjust-1",
        "scope_id": "transformer",
        "amount": "200000",
        "reviewer": "R",
        "reason": "Independent approved reference",
    }
    bid = {
        "id": "A",
        "quoted_total": "10000000",
        "technical_score": 90,
        "compliant": True,
        "adjustments": [adjustment],
        "scope": [{"id": "transformer", "classification": "lower-spec"}],
    }
    result = normalize_tender([bid])
    assert not result["awardable"] and not result["rankings"]
    assert result["excluded"][0]["evaluated_cost"] == "10200000.00"
    assert result["excluded"][0]["adjustments"][0]["amount"] == "200000"
    bid["scope"][0]["equivalent_approved"] = True
    assert normalize_tender([bid])["awardable"]


def test_tender_weighted_rubric_omission_and_decimal_half_up():
    result = normalize_tender(
        [
            {
                "id": "A",
                "quoted_total": "100.005",
                "technical_scores": {"x": 80, "y": 100},
                "compliant": True,
                "scope": [{"id": "SCADA", "classification": "excluded"}],
                "adjustments": [
                    {"scope_id": "SCADA", "amount": "20.005", "reviewer": "R", "reason": "Reference scope"}
                ],
            }
        ],
        {"x": 0.5, "y": 0.5},
    )
    assert result["rankings"][0]["evaluated_cost"] == "120.02"
    assert result["rankings"][0]["technical_score"] == 90


@pytest.mark.parametrize(
    "adjustments",
    [
        [{"id": "x", "amount": 1}],
        [{"scope_id": "x", "amount": 1, "reviewer": "R", "reason": "Evidence"}] * 2,
    ],
)
def test_tender_rejects_missing_evidence_and_double_adjustment(adjustments):
    with pytest.raises(DecisionError):
        normalize_tender(
            [{"id": "A", "quoted_total": 100, "technical_score": 80, "compliant": True, "adjustments": adjustments}]
        )


def test_customer_mapping_renormalizes_five_to_four_and_freezes_approval_version():
    result = customer_mapping(
        {"cost": 30, "quality": 40, "schedule": 20, "risk": 10, "experience": 100}, approved=False, version=3
    )
    assert result["customer_weights"]["experience"] == 0.5
    assert result["supplier_weights"] == pytest.approx({"cost": 0.3, "quality": 0.4, "schedule": 0.2, "risk": 0.1})
    assert not result["approved"] and result["version"] == 3
    with pytest.raises(DecisionError):
        customer_mapping({"experience": 1})


def test_ahp_geometric_mean_weights_and_independent_eigenvalue():
    result = local_ahp([[1, 2, 4], [0.5, 1, 2], [0.25, 0.5, 1]])
    assert result["weights"] == pytest.approx([4 / 7, 2 / 7, 1 / 7], abs=1e-9)
    assert result["lambda_max"] == pytest.approx(3, abs=1e-9)
    assert result["ci"] == pytest.approx(0, abs=1e-9)
    assert result["cr"] == pytest.approx(0, abs=1e-9)
    assert result["acceptable"]


def test_ahp_inconsistent_reference_and_no_display_rounding_approval():
    result = local_ahp([[1, 5, 9], [1 / 5, 1, 7], [1 / 9, 1 / 7, 1]])
    r = 35 / 9
    independently_derived_eigenvalue = 1 + r ** (1 / 3) + (1 / r) ** (1 / 3)
    assert result["lambda_max"] == pytest.approx(independently_derived_eigenvalue, abs=1e-9)
    assert result["cr"] == pytest.approx(0.17971427575388504, abs=1e-9)
    assert not result["acceptable"]
    assert ahp_consistency_acceptable(0.10)
    assert round(0.1000001, 2) == 0.10 and not ahp_consistency_acceptable(0.1000001)


@pytest.mark.parametrize("matrix,expected", [([[1]], [1]), ([[1, 3], [1 / 3, 1]], [0.75, 0.25])])
def test_ahp_trivial_consistency_not_applicable(matrix, expected):
    result = local_ahp(matrix)
    assert result["weights"] == pytest.approx(expected, abs=1e-9)
    assert result["cr"] is None and result["consistency"] == "N/A" and result["acceptable"]


@pytest.mark.parametrize(
    "matrix",
    [
        [],
        [[1, 2]],
        [[1, None], [0.5, 1]],
        [[1, 0], [0, 1]],
        [[1, -2], [-0.5, 1]],
        [[1, 2], [0.3, 1]],
        [[2]],
        [[1, 1.5], [2 / 3, 1]],
        [[1, math.inf], [0, 1]],
        [[1] * 8] * 8,
    ],
)
def test_ahp_invalid_comparisons(matrix):
    with pytest.raises(DecisionError):
        local_ahp(matrix)


def six_criterion_groups(quality_matrix):
    return {
        "cost": {"criteria": ["price"], "matrix": [[1]]},
        "quality": {"criteria": ["q1", "q2", "q3"], "matrix": quality_matrix},
        "schedule": {"criteria": ["lead"], "matrix": [[1]]},
        "risk": {"criteria": ["risk"], "matrix": [[1]]},
    }


def test_global_ahp_preserves_customer_group_totals_and_six_leaf_inconsistency():
    strategic = {"cost": 0.3, "quality": 0.4, "schedule": 0.2, "risk": 0.1}
    result = global_weights(strategic, six_criterion_groups([[1, 2, 4], [0.5, 1, 2], [0.25, 0.5, 1]]))
    assert [result["weights"][k] for k in ("q1", "q2", "q3")] == pytest.approx(
        [0.4 * 4 / 7, 0.4 * 2 / 7, 0.4 / 7], abs=1e-9
    )
    assert sum(result["weights"].values()) == pytest.approx(1, abs=1e-9)
    assert sum(result["weights"][k] for k in ("q1", "q2", "q3")) == pytest.approx(0.4, abs=1e-9)
    bad = global_weights(strategic, six_criterion_groups([[1, 5, 9], [1 / 5, 1, 7], [1 / 9, 1 / 7, 1]]))
    assert len(bad["weights"]) == 6 and not bad["acceptable"]


def test_global_ahp_list_input_and_group_mismatch():
    result = global_weights({"cost": 1}, [{"id": "cost", "criterion_ids": ["price"], "matrix": [[1]]}])
    assert result["weights"] == {"price": 1}
    with pytest.raises(DecisionError):
        global_weights({"cost": 0.5, "risk": 0.5}, {"cost": {"criteria": ["price"], "matrix": [[1]]}})


def test_calculation_outputs_do_not_share_mutable_source_snapshots():
    groups = [{"id": "cost", "criterion_ids": ["price"], "matrix": [[1]]}]
    original = deepcopy(groups)
    result = global_weights({"cost": 1}, groups)
    result["groups"]["cost"]["criterion_ids"].append("injected")
    result["groups"]["cost"]["matrix"][0][0] = 2
    assert groups == original
    failures = [{"code": "CAPACITY"}]
    alternatives = [alternative("A", {"x": 1}), alternative("B", {}, eligible=False, failures=failures)]
    factor = factor_rating(alternatives, [criterion("x", 1)])
    factor["excluded"][0]["failures"][0]["code"] = "injected"
    assert failures == [{"code": "CAPACITY"}]


def test_topsis_hand_worked_cost_reference_complete_intermediates_and_versions():
    result = topsis(
        [
            alternative("B", {"price": 200, "lead": 20}, version=2),
            alternative("A", {"price": 100, "lead": 10}, version=1),
            alternative("C", {"price": 1, "lead": 1}, eligible=False),
        ],
        [criterion("price", 0.5, "cost"), criterion("lead", 0.5, "cost")],
    )
    assert [r["closeness"] for r in result["rankings"]] == [1, 0]
    expected_normalized = [[1 / math.sqrt(5), 1 / math.sqrt(5)], [2 / math.sqrt(5), 2 / math.sqrt(5)]]
    for actual, expected in zip(result["normalized_matrix"], expected_normalized):
        assert actual == pytest.approx(expected, abs=1e-9)
    assert result["positive_ideal"] == pytest.approx([1 / (2 * math.sqrt(5))] * 2, abs=1e-9)
    assert result["negative_ideal"] == pytest.approx([1 / math.sqrt(5)] * 2, abs=1e-9)
    assert result["distances"][0]["positive"] == 0
    assert result["distances"][0]["negative"] == pytest.approx(math.sqrt(0.1), abs=1e-9)
    assert result["versions"] == {"A": 1, "B": 2}
    assert result["cohort"] == ["A", "B"]


def test_topsis_benefit_reversal_insertion_order_and_zero_column():
    alternatives = [alternative("A", {"x": 100, "z": 0}), alternative("B", {"x": 200, "z": 0})]
    criteria = [criterion("x", 0.5), criterion("z", 0.5)]
    result = topsis(alternatives, criteria)
    assert result["rankings"][0]["id"] == "B"
    assert result == topsis(list(reversed(alternatives)), criteria)
    assert result["weighted_matrix"][0][1] == 0 and result["warnings"]


def test_topsis_mixed_cost_benefit_tradeoff_has_independent_analytic_expectation():
    result = topsis(
        [
            alternative("A", {"price": 100, "quality": 70}),
            alternative("B", {"price": 120, "quality": 90}),
            alternative("C", {"price": 110, "quality": 80}),
        ],
        [criterion("price", 0.5, "cost"), criterion("quality", 0.5, "benefit")],
    )
    price_norm, quality_norm = math.sqrt(36500), math.sqrt(19400)
    expected_a = quality_norm / (quality_norm + price_norm)
    scores = {r["id"]: r["closeness"] for r in result["rankings"]}
    assert scores == pytest.approx({"A": expected_a, "B": 1 - expected_a, "C": 0.5}, abs=1e-9)
    assert [r["id"] for r in result["rankings"]] == ["B", "C", "A"]


def test_topsis_large_finite_values_remain_json_safe():
    result = topsis([alternative("A", {"x": 1e308}), alternative("B", {"x": 5e307})], [criterion("x", 1)])
    assert [r["closeness"] for r in result["rankings"]] == [1, 0]
    json.dumps(result, allow_nan=False)


@pytest.mark.parametrize("flag", ["eligible", "current", "comparable", "unexpired"])
def test_topsis_excludes_nonawardable_quote_versions(flag):
    result = topsis([alternative("A", {"x": 10}), alternative("B", {"x": 100}, **{flag: False})], [criterion("x", 1)])
    assert result["cohort"] == ["A"]
    assert result["rankings"][0]["closeness"] == 0.5 and result["requires_choice"]


def test_topsis_identical_alternatives_share_half_and_require_choice():
    result = topsis([alternative("B", {"x": 2}), alternative("A", {"x": 2})], [criterion("x", 1)])
    assert [(r["id"], r["closeness"], r["rank"]) for r in result["rankings"]] == [("A", 0.5, 1), ("B", 0.5, 1)]
    assert result["requires_choice"]
    with pytest.raises(DecisionError):
        topsis([], [criterion("x", 1)])


@pytest.mark.parametrize("value", [-1, math.nan, math.inf, None])
def test_topsis_rejects_negative_nonfinite_and_missing_criteria(value):
    with pytest.raises(DecisionError):
        topsis([alternative("A", {"x": value})], [criterion("x", 1)])


def offers_fixture():
    return [
        {
            "id": "P1A",
            "package_id": "P1",
            "supplier_id": "A",
            "score": 0.9,
            "cost": 100,
            "quantity": 1,
            "capacity_key": "A",
        },
        {
            "id": "P1B",
            "package_id": "P1",
            "supplier_id": "B",
            "score": 0.8,
            "cost": 90,
            "quantity": 1,
            "capacity_key": "B",
        },
        {
            "id": "P2A",
            "package_id": "P2",
            "supplier_id": "A",
            "score": 0.7,
            "cost": 100,
            "quantity": 1,
            "capacity_key": "A",
        },
        {
            "id": "P2B",
            "package_id": "P2",
            "supplier_id": "B",
            "score": 0.95,
            "cost": 120,
            "quantity": 1,
            "capacity_key": "B",
        },
    ]


def independent_enumeration(offers, budget, supplier_limit, capacity=None, reserved=None, coordination=0, gamma=0):
    """Small oracle implements reference arithmetic directly, without engine helpers."""
    packages = sorted({o["package_id"] for o in offers})
    feasible = []
    for choice in itertools.product(
        *[[o for o in offers if o["package_id"] == p and o.get("eligible", True)] for p in packages]
    ):
        suppliers = {o["supplier_id"] for o in choice}
        cost = sum(Decimal(str(o["cost"])) for o in choice) + Decimal(str(coordination)) * (len(suppliers) - 1)
        if len(suppliers) > supplier_limit or cost > Decimal(str(budget)):
            continue
        if any(
            sum(Decimal(str(o.get("quantity", 0))) for o in choice if o.get("capacity_key") == k)
            + Decimal(str((reserved or {}).get(k, 0)))
            > Decimal(str(v))
            for k, v in (capacity or {}).items()
        ):
            continue
        objective = sum(o["score"] for o in choice) - gamma * len(suppliers)
        feasible.append((objective, cost, len(suppliers), tuple((o["supplier_id"], o["id"]) for o in choice), choice))
    if not feasible:
        return None
    winner = min(feasible, key=lambda r: (-r[0], r[1], r[2], r[3]))
    return {o["package_id"]: o["id"] for o in winner[-1]}


@pytest.mark.parametrize(
    "budget,limit,expected,score,cost",
    [
        (220, 2, {"P1": "P1A", "P2": "P2B"}, 1.85, "220.00"),
        (210, 1, {"P1": "P1B", "P2": "P2B"}, 1.75, "210.00"),
        (205, 1, {"P1": "P1A", "P2": "P2A"}, 1.6, "200.00"),
        (190, 1, None, None, None),
    ],
)
def test_portfolio_solver_matches_four_combination_reference(budget, limit, expected, score, cost):
    offers = offers_fixture()
    assert independent_enumeration(offers, budget, limit) == expected
    result = optimize_portfolio(offers, budget, limit)
    assert result["feasible"] == (expected is not None)
    if expected:
        assert result["selection"] == expected and result["status"] == "OPTIMAL"
        assert result["score"] == pytest.approx(score, abs=1e-9)
        assert result["effective_cost"] == cost
        assert result["solver"]["ortools_version"]
    else:
        assert result["status"] == "INFEASIBLE"


def test_portfolio_shared_capacity_and_existing_reservations():
    offers = offers_fixture()
    capacity = {"A": 2, "B": 2}
    reserved = {"B": 1}
    result = optimize_portfolio(offers, 210, 1, capacities=capacity, reservations=reserved)
    assert result["selection"] == {"P1": "P1A", "P2": "P2A"}
    assert result["selection"] == independent_enumeration(offers, 210, 1, capacity, reserved)
    invalid = check_portfolio({"P1": "P1B", "P2": "P2B"}, offers, 210, 1, capacities=capacity, reservations=reserved)
    assert not invalid["feasible"] and invalid["violations"][0]["code"] == "CAPACITY"


def test_portfolio_manual_guardrails_coordination_and_score_penalty_are_distinct():
    selection = {"P1": "P1B", "P2": "P2A"}
    result = check_portfolio(selection, offers_fixture(), 190, 1, coordination_cost=5, gamma=0.1)
    assert result["purchase_cost"] == "190.00" and result["coordination_cost"] == "5.00"
    assert result["effective_cost"] == "195.00"
    assert result["objective"] == pytest.approx(1.3, abs=1e-9)
    assert {v["code"] for v in result["violations"]} == {"SUPPLIER_LIMIT", "BUDGET"}


def test_portfolio_gamma_sensitivity_and_stable_tie_objectives():
    offers = offers_fixture()
    for gamma in (0, 0.2):
        result = optimize_portfolio(offers, 220, 2, gamma=gamma)
        assert result["selection"] == independent_enumeration(offers, 220, 2, gamma=gamma)
    tied = [{**o, "score": 0.5, "cost": 100} for o in offers]
    expected = {"P1": "P1A", "P2": "P2A"}
    assert optimize_portfolio(tied, 250, 2)["selection"] == expected
    assert optimize_portfolio(list(reversed(tied)), 250, 2)["selection"] == expected
    cheaper = [{**o, "score": 0.5} for o in offers]
    result = optimize_portfolio(cheaper, 250, 2)
    assert result["selection"] == {"P1": "P1B", "P2": "P2A"}


def test_eight_packages_six_initial_winners_have_feasible_four_supplier_alternative():
    initial = ["A", "B", "C", "D", "E", "F", "A", "B"]
    consolidated = ["A", "B", "C", "D", "C", "D", "A", "B"]
    offers = []
    for index, (winner, bundle) in enumerate(zip(initial, consolidated), 1):
        package = f"P{index}"
        offers.append(
            {"id": f"{package}{winner}", "package_id": package, "supplier_id": winner, "score": 0.9, "cost": 100}
        )
        if bundle != winner:
            offers.append(
                {"id": f"{package}{bundle}", "package_id": package, "supplier_id": bundle, "score": 0.85, "cost": 100}
            )
    result = optimize_portfolio(offers, 800, 4)
    assert result["selection"] == independent_enumeration(offers, 800, 4)
    assert result["supplier_count"] == 4 and result["score"] == pytest.approx(7.1, abs=1e-9)
    assert result["alternatives"]["per_package_rank_one"]["supplier_count"] == 6
    assert not result["alternatives"]["per_package_rank_one"]["feasible"]


def test_portfolio_ineligible_missing_assignment_and_capacity_dimension_errors():
    offers = offers_fixture()
    offers[0]["eligible"] = False
    invalid = check_portfolio({"P1": "P1A"}, offers, 500, 2)
    assert {v["code"] for v in invalid["violations"]} == {"INELIGIBLE_OFFER", "PACKAGE_ASSIGNMENT"}
    offers[0]["unit"], offers[2]["unit"] = "MW", "kW"
    with pytest.raises(DecisionError):
        optimize_portfolio(offers, 500, 2, capacities={"A": 100, "B": 100})


def test_solver_feasible_but_unproven_status_never_claims_optimal(monkeypatch):
    from app.decision import allocation

    real_create = allocation.pywraplp.Solver.CreateSolver

    class FeasibleOnly:
        def __init__(self, solver):
            self.solver = solver

        def __getattr__(self, name):
            return getattr(self.solver, name)

        def Solve(self):
            assert self.solver.Solve() == allocation.pywraplp.Solver.OPTIMAL
            return allocation.pywraplp.Solver.FEASIBLE

    monkeypatch.setattr(allocation.pywraplp.Solver, "CreateSolver", lambda engine: FeasibleOnly(real_create(engine)))
    result = optimize_portfolio(offers_fixture(), 220, 2)
    assert result["feasible"] and result["status"] == "FEASIBLE_NOT_PROVEN"
    assert len(result["solver"]["stages"]) == 1


def test_procurement_budget_excludes_provisional_material_double_counting():
    result = procurement_budget(1000, fee=100, works=200, contingency=50, other_commitments=150)
    assert result["available_procurement_budget"] == "500.00"
    assert not result["overcommitted"]
    assert procurement_budget(100, fee=101)["overcommitted"]


@pytest.mark.parametrize("as_of,slack", [(60, 1), (61, 0), (62, -1)])
def test_procurement_dates_integer_reference(as_of, slack):
    result = procurement_dates(100, 2, 30, 3, 4, as_of)
    assert result["required_on_site"] == 98 and result["latest_release"] == 65
    assert result["latest_initiation"] == 61 and result["latest_po_date"] == 61 and result["slack"] == slack


def test_schedule_dag_successor_shift_keeps_frozen_commitment_and_target_independent():
    activities = [
        {"id": "A", "duration": 10, "earliest_start": 90},
        {
            "id": "B",
            "duration": 5,
            "predecessors": ["A"],
            "materials": [{"id": "transformer", "staging": 2, "lead": 30, "safety": 3, "approval": 4}],
        },
        {"id": "C", "duration": 2},
    ]
    commitment = {"id": "PO1", "material_id": "transformer", "promised_arrival": 98, "released_date": 65}
    baseline = schedule_dag(activities, 0, 60, target_completion=110, released_commitments=[commitment])
    target_change = schedule_dag(activities, 0, 60, target_completion=90, released_commitments=[commitment])
    assert baseline["activities"] == target_change["activities"]
    activities[0]["earliest_start"] = 100
    changed = schedule_dag(activities, 0, 60, released_commitments=[commitment])
    old, new = {r["id"]: r for r in baseline["activities"]}, {r["id"]: r for r in changed["activities"]}
    assert new["B"]["early_start"] - old["B"]["early_start"] == 10
    assert new["B"]["materials"][0]["latest_initiation"] == 71
    assert new["C"] == old["C"]
    assert changed["released_commitments"] == [commitment]


def test_schedule_calendar_dates_lag_and_earliest_multi_activity_requirement():
    result = schedule_dag(
        [
            {"id": "A", "project_id": "P", "duration": 3, "materials": [{"id": "M", "lead": 5}]},
            {
                "id": "B",
                "project_id": "P",
                "duration": 2,
                "predecessors": [{"id": "A", "lag": 2}],
                "materials": [{"id": "M", "lead": 5}],
            },
        ],
        "2026-10-14",
        "2026-10-14",
        "2026-10-20",
    )
    assert result["activities"][1]["early_start"] == "2026-10-19"
    assert result["completion_date"] == "2026-10-21" and result["target_variance"] == 1
    assert result["material_requirements"][0]["required_on_site"] == "2026-10-14"


@pytest.mark.parametrize(
    "activities",
    [
        [{"id": "A", "duration": -1}],
        [{"id": "A", "duration": 0.5}],
        [{"id": "A", "predecessors": ["missing"]}],
        [{"id": "A", "predecessors": ["B"]}, {"id": "B", "predecessors": ["A"]}],
        [{"id": "A", "project_id": "P1"}, {"id": "B", "project_id": "P2", "predecessors": ["A"]}],
        [{"id": "A"}, {"id": "B", "predecessors": [{"id": "A", "lag": -1}]}],
    ],
)
def test_schedule_rejects_invalid_networks(activities):
    with pytest.raises(DecisionError):
        schedule_dag(activities, 0, 0)


def receipt_fixture():
    return {
        "id": "R1",
        "tranche_id": "T1",
        "quantity": 60,
        "received_date": 11,
        "accepted": 50,
        "rejected": 10,
        "inspection_finalized": True,
    }


def test_receipt_kpi_independent_reference_and_duplicate_evidence():
    receipt = receipt_fixture()
    result = delivery_kpis([{"id": "T1", "quantity": 100, "due_date": 10}], [receipt, dict(receipt)], 11)
    assert (
        result["received"] == "60"
        and result["accepted"] == "50"
        and result["rejected"] == "10"
        and result["pending"] == "0"
    )
    assert result["original_outstanding"] == "40" and result["replacement_obligation"] == "10"
    assert result["qar"] == pytest.approx(100 * 50 / 60, abs=1e-9)
    assert result["otd"] == 0 and result["samples"]["due_tranches"] == 1 and result["samples"]["receipts"] == 1


def test_kpi_cohorts_include_overdue_undelivered_and_finalized_only():
    tranches = [
        {"id": "T1", "quantity": 100, "due_date": 10},
        {"id": "T2", "quantity": 100, "due_date": 10},
        {"id": "T3", "quantity": 50, "due_date": 20},
    ]
    receipts = [
        {
            "id": "R1",
            "tranche_id": "T1",
            "quantity": 40,
            "received_date": 9,
            "accepted": 40,
            "inspection_finalized": True,
        },
        {"id": "R2", "tranche_id": "T1", "quantity": 60, "received_date": 10},
    ]
    result = delivery_kpis(tranches, receipts, 11)
    assert result["otd"] == 50 and result["quantity_otd"] == 50 and result["qar"] == 100
    assert result["pending"] == "60" and result["finalized_received"] == "40"
    assert result["original_outstanding"] == "150"
    empty = delivery_kpis([], [], 0)
    assert empty["otd"] is None and empty["qar"] is None and empty["quantity_otd"] is None


def test_replacement_receipt_separate_from_unreceived_original_quantity():
    replacement = {
        "id": "R2",
        "tranche_id": "T1",
        "quantity": 10,
        "received_date": 12,
        "accepted": 10,
        "rejected": 0,
        "inspection_finalized": True,
        "replacement_for": "R1",
    }
    result = delivery_kpis([{"id": "T1", "quantity": 100, "due_date": 10}], [receipt_fixture(), replacement], 12)
    assert (
        result["received"] == "70"
        and result["original_outstanding"] == "40"
        and result["replacement_obligation"] == "0"
    )
    assert result["otd"] == 0


def test_replacement_receipt_cannot_exceed_or_invent_rejected_obligation():
    original = receipt_fixture()
    replacement = {
        "id": "R2",
        "tranche_id": "T1",
        "quantity": 11,
        "received_date": 12,
        "accepted": 11,
        "inspection_finalized": True,
        "replacement_for": "R1",
    }
    with pytest.raises(DecisionError):
        delivery_kpis([{"id": "T1", "quantity": 100, "due_date": 10}], [original, replacement], 12)
    replacement["replacement_for"] = "missing"
    with pytest.raises(DecisionError):
        delivery_kpis([{"id": "T1", "quantity": 100, "due_date": 10}], [original, replacement], 12)


@pytest.mark.parametrize(
    "receipt",
    [
        {**receipt_fixture(), "quantity": 110},
        {**receipt_fixture(), "accepted": 70},
        {**receipt_fixture(), "accepted": 40},
    ],
)
def test_receipt_overreceipt_and_inspection_reconciliation_rejected(receipt):
    with pytest.raises(DecisionError):
        delivery_kpis([{"id": "T1", "quantity": 100, "due_date": 10}], [receipt], 11)


def test_future_receipts_and_conflicting_duplicate_evidence():
    result = delivery_kpis([{"id": "T1", "quantity": 100, "due_date": 10}], [receipt_fixture()], 10)
    assert result["received"] == "0" and result["otd"] == 0
    with pytest.raises(DecisionError):
        delivery_kpis(
            [{"id": "T1", "quantity": 100, "due_date": 10}],
            [receipt_fixture(), {**receipt_fixture(), "received_date": 12}],
            13,
        )


def test_price_accuracy_keeps_raw_negative_and_bounded_reliability_component():
    assert price_accuracy(100, 110)["raw"] == 90
    assert not price_accuracy(0, 110)["available"]
    assert not price_accuracy(-1, 110)["available"]
    result = price_accuracy(100, 250)
    assert result["raw"] == -50 and result["bounded"] == 0
    reliability = reliability_index({"otd": 100, "qar": 100, "price_accuracy": result, "service": 100, "rating": 100})
    assert reliability["value"] == 85 and reliability["raw_components"]["price_accuracy"] == -50
    incomplete = reliability_index({"otd": 100})
    assert not incomplete["complete"] and incomplete["value"] is None and len(incomplete["missing"]) == 4


def test_canonical_source_hash_and_tolerant_replay_keep_money_exact():
    assert snapshot_hash({"a": 1, "b": 2}, ["q1"]) == snapshot_hash({"b": 2, "a": 1}, ["q1"])
    assert snapshot_hash({"a": 1}, ["q1"]) != snapshot_hash({"a": 1}, ["q2"])
    assert snapshot_hash({"a": 1}, ["q1"]) != snapshot_hash({"a": 1}, ["q1"], algorithm="procureplan-2")
    assert replay_matches({"score": 0.5, "cost": "100.00"}, {"score": 0.5 + 1e-10, "cost": "100.00"})
    assert not replay_matches({"cost": "100.00"}, {"cost": "100.01"})
    json.dumps(procurement_dates(date(2026, 10, 14), as_of=date(2026, 10, 14)), allow_nan=False)
