"""A single current quote per mandatory line has an exact feasible assignment."""

from app.decision.allocation import optimize_portfolio


def test_unique_quote_allocation_is_proven_and_respects_budget():
    quotes = [
        {"id": "q1", "package_id": "panels", "supplier_id": "s1", "score": 0.9,
         "cost": "60.00", "quantity": "2"},
        {"id": "q2", "package_id": "inverter", "supplier_id": "s2", "score": 0.8,
         "cost": "40.00", "quantity": "1"},
    ]
    feasible = optimize_portfolio(quotes, "100.00", 2, time_limit_seconds=0.001)
    assert feasible["status"] == "OPTIMAL"
    assert feasible["selection"] == {"inverter": "q2", "panels": "q1"}
    assert feasible["effective_cost"] == "100.00"
    assert feasible["solver"]["proof"] == "one eligible quote per package"

    over_budget = optimize_portfolio(quotes, "99.99", 2, time_limit_seconds=0.001)
    assert over_budget["status"] == "INFEASIBLE"
    assert any(item["code"] == "BUDGET" for item in over_budget["violations"])
