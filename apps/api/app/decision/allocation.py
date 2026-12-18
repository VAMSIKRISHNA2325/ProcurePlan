"""Bounded OR-Tools portfolio allocation and the same manual feasibility rules."""

from __future__ import annotations

import math
from decimal import Decimal

from ortools import __version__ as ORTOOLS_VERSION
from ortools.linear_solver import pywraplp

from .common import DecisionError, decimal, json_safe, money, number, unique_ids


def _prepare(offers: list[dict], budget, max_suppliers, coordination_cost=0, capacities=None, reservations=None):
    unique_ids(offers)
    if not offers:
        raise DecisionError("EMPTY_PACKAGES", "Allocation requires at least one procurement package")
    if not isinstance(max_suppliers, int) or isinstance(max_suppliers, bool) or max_suppliers < 1:
        raise DecisionError("INVALID_SUPPLIER_LIMIT", "Supplier limit must be a positive integer")
    rows, dimensions = [], {}
    for offer in offers:
        if not offer.get("package_id") or not offer.get("supplier_id"):
            raise DecisionError("INVALID_OFFER", "Offers require package and supplier IDs")
        score = number(offer["score"], "offer closeness", minimum=0)
        if score > 1:
            raise DecisionError("INVALID_SCORE", "Portfolio closeness scores must lie between zero and one")
        key = offer.get("capacity_key")
        dimension = tuple(str(offer.get(k) or "") for k in ("supplier_id", "category", "unit", "window"))
        if key is None and all(dimension):
            key = "|".join(dimension)
        if key is not None:
            key = str(key)
            if key in dimensions and dimensions[key] != dimension:
                raise DecisionError(
                    "INCOMPARABLE_CAPACITY", "A shared capacity key cannot mix suppliers, categories, units or windows"
                )
            dimensions[key] = dimension
        quantity = decimal(offer.get("quantity", 0), "package quantity")
        if capacities is not None and quantity > 0 and (key is None or key not in capacities):
            raise DecisionError(
                "MISSING_CAPACITY", "A dimensioned capacity resource is required for each constrained quantity"
            )
        rows.append(
            {
                **offer,
                "id": str(offer["id"]),
                "package_id": str(offer["package_id"]),
                "supplier_id": str(offer["supplier_id"]),
                "score": score,
                "cost": money(offer["cost"], "landed offer cost"),
                "quantity": quantity,
                "capacity_key": key,
                "eligible": all(offer.get(flag, True) for flag in ("eligible", "current", "comparable", "unexpired")),
            }
        )
    rows.sort(key=lambda row: (row["package_id"], row["supplier_id"], row["id"]))
    capacity_values = {str(k): decimal(v, "capacity") for k, v in (capacities or {}).items()}
    reserved_values = {str(k): decimal(v, "reserved capacity") for k, v in (reservations or {}).items()}
    if set(reserved_values) - set(capacity_values):
        raise DecisionError(
            "UNKNOWN_CAPACITY_RESERVATION", "Every reserved capacity key must reference a capacity resource"
        )
    return (
        rows,
        money(budget, "available procurement budget"),
        max_suppliers,
        money(coordination_cost, "coordination charge"),
        capacity_values,
        reserved_values,
    )


def check_portfolio(
    selection: dict,
    offers: list[dict],
    budget,
    max_suppliers: int,
    coordination_cost=0,
    capacities: dict | None = None,
    reservations: dict | None = None,
    gamma=0,
) -> dict:
    rows, budget, limit, coordination, capacities, reservations = _prepare(
        offers, budget, max_suppliers, coordination_cost, capacities, reservations
    )
    penalty = number(gamma, "supplier score penalty", minimum=0)
    packages = sorted({row["package_id"] for row in rows})
    by_id = {row["id"]: row for row in rows}
    selection = {str(k): str(v) for k, v in selection.items()}
    violations, selected = [], []
    for package in packages:
        offer_id = selection.get(package)
        if offer_id not in by_id or by_id[offer_id]["package_id"] != package:
            violations.append(
                {
                    "code": "PACKAGE_ASSIGNMENT",
                    "package_id": package,
                    "message": "Exactly one offer from this package must be selected",
                }
            )
        else:
            selected.append(by_id[offer_id])
    for package in set(selection) - set(packages):
        violations.append({"code": "UNKNOWN_PACKAGE", "package_id": package})
    for row in selected:
        if not row["eligible"]:
            violations.append({"code": "INELIGIBLE_OFFER", "offer_id": row["id"]})
    suppliers = sorted({row["supplier_id"] for row in selected})
    if len(suppliers) > limit:
        violations.append({"code": "SUPPLIER_LIMIT", "actual": len(suppliers), "limit": limit})
    purchase = sum((row["cost"] for row in selected), Decimal("0.00"))
    coordination_total = coordination * max(0, len(suppliers) - 1)
    effective = purchase + coordination_total
    if effective > budget:
        violations.append({"code": "BUDGET", "actual": str(effective), "limit": str(budget)})
    usage = {}
    for row in selected:
        if row["capacity_key"] is not None:
            key = row["capacity_key"]
            usage[key] = usage.get(key, Decimal(0)) + row["quantity"]
    for key, quantity in usage.items():
        if key in capacities and quantity + reservations.get(key, Decimal(0)) > capacities[key]:
            violations.append(
                {
                    "code": "CAPACITY",
                    "capacity_key": key,
                    "selected": str(quantity),
                    "reserved": str(reservations.get(key, Decimal(0))),
                    "limit": str(capacities[key]),
                }
            )
    score = math.fsum(row["score"] for row in selected)
    return json_safe(
        {
            "feasible": not violations,
            "status": "FEASIBLE" if not violations else "INFEASIBLE",
            "selection": selection,
            "selected": selected,
            "suppliers": suppliers,
            "supplier_count": len(suppliers),
            "purchase_cost": purchase,
            "coordination_cost": coordination_total,
            "effective_cost": effective,
            "available_budget": budget,
            "capacity_usage": usage,
            "score": score,
            "objective": score - penalty * len(suppliers),
            "gamma": penalty,
            "violations": violations,
        }
    )


def optimize_portfolio(
    offers: list[dict],
    budget,
    max_suppliers: int,
    gamma=0,
    coordination_cost=0,
    capacities: dict | None = None,
    reservations: dict | None = None,
    time_limit_seconds=10,
) -> dict:
    rows, available, limit, coordination, capacity, reserved = _prepare(
        offers, budget, max_suppliers, coordination_cost, capacities, reservations
    )
    penalty = number(gamma, "supplier score penalty", minimum=0)
    seconds = number(time_limit_seconds, "solver time limit", minimum=0)
    if seconds <= 0 or seconds > 120:
        raise DecisionError(
            "INVALID_TIME_LIMIT", "Allocation time limit must be greater than zero and at most 120 seconds"
        )
    packages = sorted({row["package_id"] for row in rows})
    suppliers = sorted({row["supplier_id"] for row in rows})
    if len(rows) > 1000 or len(packages) > 100:
        raise DecisionError("ALLOCATION_TOO_LARGE", "Academic allocation supports at most 100 packages and 1000 offers")
    # A single current eligible quote per package leaves exactly one possible
    # allocation. Check it with the independent exact feasibility rules; a MIP
    # solver cannot improve a unique assignment, and short per-stage time limits
    # must not turn this proof into a false time-out.
    unique = {}
    for package in packages:
        choices = [row for row in rows if row["package_id"] == package and row["eligible"]]
        if len(choices) != 1:
            break
        unique[package] = choices[0]["id"]
    if len(unique) == len(packages):
        checked = check_portfolio(unique, offers, available, limit, coordination,
                                  capacities, reservations, penalty)
        checked["status"] = "OPTIMAL" if checked["feasible"] else "INFEASIBLE"
        return {**checked,
                "solver": {"engine": "exact_unique_assignment", "ortools_version": ORTOOLS_VERSION,
                           "time_limit_seconds": seconds, "proof": "one eligible quote per package"},
                "constraints": json_safe({"budget": available, "supplier_limit": limit,
                                          "capacities": capacity, "reservations": reserved,
                                          "coordination_per_additional_supplier": coordination,
                                          "gamma": penalty, "packages": packages,
                                          "eligible_offer_ids": list(unique.values())}),
                "alternatives": {"per_package_rank_one": checked,
                                 "lowest_feasible_cost": checked if checked["feasible"] else None}}
    # Separate bounded stages make secondary objectives explicit without mixing money and scores.
    stage_ms = max(1, int(seconds * 1000 / (len(packages) + 4)))

    def build():
        solver = pywraplp.Solver.CreateSolver("SCIP")
        if solver is None:
            solver = pywraplp.Solver.CreateSolver("CBC")
        if solver is None:
            raise DecisionError("SOLVER_UNAVAILABLE", "The installed OR-Tools build has no supported MIP solver")
        solver.SetTimeLimit(stage_ms)
        solver.SetNumThreads(1)
        if "SCIP" in solver.SolverVersion():
            solver.SetSolverSpecificParametersAsString("numerics/feastol = 1e-10\nrandomization/randomseedshift = 0")
        x = {row["id"]: solver.BoolVar(f"offer_{index}") for index, row in enumerate(rows)}
        y = {supplier: solver.BoolVar(f"supplier_{index}") for index, supplier in enumerate(suppliers)}
        for package in packages:
            solver.Add(sum(x[row["id"]] for row in rows if row["package_id"] == package) == 1)
        for row in rows:
            solver.Add(x[row["id"]] <= int(row["eligible"]))
            solver.Add(x[row["id"]] <= y[row["supplier_id"]])
        for supplier in suppliers:
            solver.Add(y[supplier] <= sum(x[row["id"]] for row in rows if row["supplier_id"] == supplier))
        count = sum(y.values())
        solver.Add(count <= limit)
        cents = sum(int(row["cost"] * 100) * x[row["id"]] for row in rows) + int(coordination * 100) * (count - 1)
        solver.Add(cents <= int(available * 100))
        for key in {row["capacity_key"] for row in rows if row["capacity_key"] in capacity}:
            solver.Add(
                sum(float(row["quantity"]) * x[row["id"]] for row in rows if row["capacity_key"] == key)
                <= float(capacity[key] - reserved.get(key, Decimal(0)))
            )
        score = sum(row["score"] * x[row["id"]] for row in rows) - penalty * count
        return solver, x, count, cents, score

    def extract(x):
        return {row["package_id"]: row["id"] for row in rows if x[row["id"]].solution_value() > 0.5}

    def check(selection):
        return check_portfolio(selection, offers, available, limit, coordination, capacities, reservations, penalty)

    rank_one = {}
    for package in packages:
        candidates = [row for row in rows if row["package_id"] == package and row["eligible"]]
        if candidates:
            rank_one[package] = min(
                candidates, key=lambda row: (-row["score"], row["cost"], row["supplier_id"], row["id"])
            )["id"]
    alternatives = {"per_package_rank_one": check(rank_one)}
    solver, x, count, cents, score = build()
    solver.Maximize(score)
    status = solver.Solve()
    evidence = {
        "engine": solver.SolverVersion(),
        "ortools_version": ORTOOLS_VERSION,
        "time_limit_seconds": seconds,
        "stage_time_limit_ms": stage_ms,
        "primary_status": status,
        "stages": [{"objective": "maximize_score", "status": status}],
        "objective_order": ["maximize_score", "minimize_effective_cost", "minimize_supplier_count", "stable_ids"],
        "score_tolerance": 1e-10,
    }
    constraints = json_safe(
        {
            "budget": available,
            "supplier_limit": limit,
            "capacities": capacity,
            "reservations": reserved,
            "coordination_per_additional_supplier": coordination,
            "gamma": penalty,
            "packages": packages,
            "eligible_offer_ids": [row["id"] for row in rows if row["eligible"]],
        }
    )
    if status not in (pywraplp.Solver.OPTIMAL, pywraplp.Solver.FEASIBLE):
        if status not in (pywraplp.Solver.INFEASIBLE, pywraplp.Solver.NOT_SOLVED):
            raise DecisionError("SOLVER_FAILURE", "Solver reported an abnormal or invalid model outcome", evidence)
        failures = [
            {"code": "NO_ELIGIBLE_OFFER", "package_id": package}
            for package in packages
            if not any(row["eligible"] and row["package_id"] == package for row in rows)
        ]
        return {
            "status": "INFEASIBLE" if status == pywraplp.Solver.INFEASIBLE else "TIME_LIMIT",
            "feasible": False,
            "selection": {},
            "selected": [],
            "violations": failures
            or [
                {
                    "code": "CONSTRAINT_CONFLICT",
                    "message": "No solution was proven feasible under all recorded constraints",
                }
            ],
            "solver": evidence,
            "constraints": constraints,
            "alternatives": alternatives,
        }
    result = check(extract(x))
    if not result["feasible"]:
        raise DecisionError(
            "SOLVER_FEASIBILITY",
            "Solver result failed exact independent manual feasibility checks",
            result["violations"],
        )
    all_optimal = status == pywraplp.Solver.OPTIMAL
    if all_optimal:
        primary = result["objective"]
        solver.Add(score >= primary - 1e-10)
        stages = [("minimize_effective_cost", cents), ("minimize_supplier_count", count)]
        for package in packages:
            stable = sorted(
                [row for row in rows if row["package_id"] == package], key=lambda row: (row["supplier_id"], row["id"])
            )
            stages.append((f"stable_ids:{package}", sum(index * x[row["id"]] for index, row in enumerate(stable))))
        for name, expression in stages:
            solver.Minimize(expression)
            secondary_status = solver.Solve()
            evidence["stages"].append({"objective": name, "status": secondary_status})
            if secondary_status not in (pywraplp.Solver.OPTIMAL, pywraplp.Solver.FEASIBLE):
                all_optimal = False
                break
            candidate = check(extract(x))
            if not candidate["feasible"] or candidate["objective"] < primary - 1e-9:
                raise DecisionError(
                    "SOLVER_FEASIBILITY", "Secondary solution failed recorded constraints", candidate["violations"]
                )
            result = candidate
            if secondary_status != pywraplp.Solver.OPTIMAL:
                all_optimal = False
                break
            optimal_value = round(solver.Objective().Value())
            solver.Add(expression == optimal_value)
    cheapest_solver, cheapest_x, _, cheapest_cost, _ = build()
    cheapest_solver.Minimize(cheapest_cost)
    cheapest_status = cheapest_solver.Solve()
    if cheapest_status in (pywraplp.Solver.OPTIMAL, pywraplp.Solver.FEASIBLE):
        alternative = check(extract(cheapest_x))
        alternative["status"] = "OPTIMAL" if cheapest_status == pywraplp.Solver.OPTIMAL else "FEASIBLE_NOT_PROVEN"
        alternatives["lowest_feasible_cost"] = alternative
    result["status"] = "OPTIMAL" if all_optimal else "FEASIBLE_NOT_PROVEN"
    return {**result, "solver": evidence, "constraints": constraints, "alternatives": alternatives}
