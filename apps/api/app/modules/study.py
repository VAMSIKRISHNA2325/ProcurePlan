"""Academic comparisons on frozen inputs, without persistence or a system clock.

These calculations have no award authority. Production eligibility, AHP, TOPSIS,
allocation and schedule engines are reused; only the disclosed academic additive
comparator and forward storage heuristic are additional study transformations.
"""

from copy import deepcopy
from datetime import date, timedelta
from decimal import Decimal
import math

from app import decision
from app.decision.common import day, normalized_weights, rank_rows, same_days

STUDY_VERSION = "procureplan-study-1"
DISCLAIMER = "Academic comparisons on frozen inputs do not establish verified project savings, field performance or participant results."
USABILITY = {
    "status": "NOT_MEASURED",
    "participants": 0,
    "disclosure": "Participant observations have not been collected.",
}


def read_snapshot(value, expected_kind=None):
    if not isinstance(value, dict):
        raise decision.DecisionError("INVALID_STUDY_SNAPSHOT", "A frozen study snapshot must be an object")
    source = deepcopy(value)
    contents = source.get("data", source)
    if not isinstance(contents, dict) or not isinstance(contents.get("inputs"), dict):
        raise decision.DecisionError("INVALID_STUDY_SNAPSHOT", "A study snapshot requires frozen inputs")
    algorithm = source.get("algorithm_version", decision.ALGORITHM_VERSION)
    if algorithm != decision.ALGORITHM_VERSION:
        raise decision.DecisionError(
            "UNSUPPORTED_ALGORITHM", "The pinned historical algorithm is not available for this study"
        )
    if expected_kind and source.get("kind", expected_kind) != expected_kind:
        raise decision.DecisionError("WRONG_STUDY_SOURCE", f"This comparison requires a {expected_kind} snapshot")
    return source, contents


def provenance(kind, sources, payload, as_of=None, source_hash=None):
    return {
        "study_version": STUDY_VERSION,
        "algorithm_version": decision.ALGORITHM_VERSION,
        "source_ids": deepcopy(sources),
        "source_hash": source_hash or decision.snapshot_hash(payload, sources),
        "study_input_hash": decision.snapshot_hash(
            {"study": kind, "study_version": STUDY_VERSION, "payload": payload}, sources
        ),
        "as_of": as_of,
        "classification": "SIMULATED_ACADEMIC_COMPARISON",
        "simulated": True,
        "award_authority": False,
        "disclaimer": DISCLAIMER,
        "usability": deepcopy(USABILITY),
    }


def model_sources(source, contents):
    return {
        "run_id": source.get("id"),
        "rfq_id": source.get("rfq_id"),
        "source_versions": deepcopy(contents.get("sources", {})),
        "algorithm_version": source.get("algorithm_version", decision.ALGORITHM_VERSION),
    }


def rank_changes(baseline, alternative):
    baseline_ranks = {row["id"]: row["rank"] for row in baseline}
    alternative_ranks = {row["id"]: row["rank"] for row in alternative}
    changes = [
        {
            "id": identifier,
            "baseline_rank": rank,
            "alternative_rank": alternative_ranks.get(identifier),
            "rank_gain": rank - alternative_ranks[identifier] if identifier in alternative_ranks else None,
        }
        for identifier, rank in sorted(baseline_ranks.items())
        if rank != alternative_ranks.get(identifier)
    ]
    baseline_winners = sorted(row["id"] for row in baseline if row["rank"] == 1)
    alternative_winners = sorted(row["id"] for row in alternative if row["rank"] == 1)
    if baseline_winners != alternative_winners:
        explanation = "The top-ranked set changed on these frozen inputs; this establishes a model difference, not an improvement in field outcomes."
    elif changes:
        explanation = "The top-ranked set is unchanged; lower ranks changed on these frozen inputs."
    else:
        explanation = "No observed rank change on these frozen inputs; the comparison establishes no improvement."
    return {
        "baseline_winners": baseline_winners,
        "alternative_winners": alternative_winners,
        "winner_changed": baseline_winners != alternative_winners,
        "rank_changes": changes,
        "explanation": explanation,
    }


def price_ranking(prices):
    values = []
    for identifier, value in prices.items():
        try:
            cost = Decimal(str(value))
        except Exception:
            raise decision.DecisionError(
                "INVALID_STUDY_PRICE", "Frozen landed totals must be finite positive decimal values"
            ) from None
        if not cost.is_finite() or cost <= 0:
            raise decision.DecisionError(
                "INVALID_STUDY_PRICE", "Frozen landed totals must be finite positive decimal values"
            )
        values.append({"id": identifier, "price": str(cost), "price_preference": -cost})
    return [
        {key: value for key, value in row.items() if key != "price_preference"}
        for row in rank_rows(values, "price_preference")
    ]


def hierarchy_inputs(ahp_snapshot, inputs):
    if ahp_snapshot is None:
        return None
    source, frozen = read_snapshot(ahp_snapshot, "AHP")
    if source.get("id") and inputs.get("ahp_run_id") and source["id"] != inputs["ahp_run_id"]:
        raise decision.DecisionError(
            "AHP_SOURCE_MISMATCH", "The supplied AHP is not the hierarchy pinned by this TOPSIS run"
        )
    ahp_inputs = frozen["inputs"]
    result = decision.global_weights(ahp_inputs["group_weights"], ahp_inputs["groups"])
    if not result["acceptable"]:
        raise decision.DecisionError("INCONSISTENT_AHP", "A supplier study cannot use an inconsistent source hierarchy")
    criteria = inputs["criteria"]
    if set(result["weights"]) != {criterion["id"] for criterion in criteria} or any(
        abs(result["weights"][c["id"]] - float(c["weight"])) > 1e-9 for c in criteria
    ):
        raise decision.DecisionError(
            "AHP_SOURCE_MISMATCH", "TOPSIS weights differ from the pinned customer-constrained AHP hierarchy"
        )
    groups = ahp_inputs["groups"]
    if isinstance(groups, list):
        groups = {group["id"]: {"criteria": group["criterion_ids"], "matrix": group["matrix"]} for group in groups}
    criterion_groups = {
        identifier: group for group, definition in groups.items() for identifier in definition["criteria"]
    }
    return {
        "source": source,
        "frozen": frozen,
        "inputs": ahp_inputs,
        "criterion_groups": criterion_groups,
        "group_weights": result["group_weights"],
    }


def study_topsis(run_snapshot: dict, ahp_snapshot: dict | None = None):
    source, frozen = read_snapshot(run_snapshot, "TOPSIS")
    inputs = frozen["inputs"]
    alternatives, criteria = inputs["alternatives"], inputs["criteria"]
    baseline = decision.topsis(alternatives, criteria)
    cohort = baseline["cohort"]
    recorded_cohort = frozen.get("result", {}).get("cohort")
    if recorded_cohort is not None and set(recorded_cohort) != set(cohort):
        raise decision.DecisionError(
            "SNAPSHOT_COHORT_MISMATCH", "Frozen eligibility and the recorded ranking cohort disagree"
        )
    eligible = {row["id"]: row for row in alternatives if row["id"] in cohort}
    sources = model_sources(source, frozen)
    sources["ahp_run_id"] = inputs.get("ahp_run_id")
    hierarchy = hierarchy_inputs(ahp_snapshot, inputs)
    if hierarchy:
        sources["ahp_input_hash"] = hierarchy["source"].get("input_hash")
    result = provenance(
        "supplier",
        sources,
        {"run": frozen, "ahp": hierarchy["frozen"] if hierarchy else None},
        frozen.get("as_of"),
        source.get("input_hash"),
    )
    authoritative_totals = inputs.get("landed_totals")
    cost_id = next(
        (c["id"] for c in criteria if c["id"] in {"cost", "landed_cost", "price"} and c["direction"] == "cost"), None
    )
    if authoritative_totals is not None:
        if not isinstance(authoritative_totals, dict) or not set(cohort) <= authoritative_totals.keys():
            raise decision.DecisionError(
                "MISSING_STUDY_PRICE", "Frozen authoritative totals must cover every eligible alternative"
            )
        price_only = {
            "available": True,
            "rankings": price_ranking({identifier: authoritative_totals[identifier] for identifier in cohort}),
            "price_source": "Frozen authoritative decimal landed totals",
            "precision": "Exact Decimal ordering",
        }
    elif cost_id:
        price_only = {
            "available": True,
            "rankings": price_ranking({identifier: eligible[identifier]["values"][cost_id] for identifier in cohort}),
            "price_source": f"Frozen authoritative decision criterion {cost_id}",
            "precision": "Decision-matrix numeric precision; cent distinctions lost by original float serialization cannot be reconstructed",
        }
    else:
        price_only = {
            "available": False,
            "rankings": [],
            "reason": "This snapshot has no frozen authoritative landed-total cost field",
        }
    direct_rows = []
    warnings = []
    for column, criterion in enumerate(criteria):
        observed = [row[column] for row in baseline["raw_matrix"]]
        if max(observed) == min(observed):
            warnings.append(
                f"{criterion['id']}: constant column does not discriminate; its contribution is the same for every alternative"
            )
        if max(observed) == 0:
            warnings.append(
                f"{criterion['id']}: zero-norm column uses r=0; a cost's constant weight offset creates no preference"
            )
    for identifier, normalized in zip(cohort, baseline["normalized_matrix"]):
        contributions = {
            criterion["id"]: float(criterion["weight"]) * (value if criterion["direction"] == "benefit" else 1 - value)
            for criterion, value in zip(criteria, normalized)
        }
        direct_rows.append(
            {"id": identifier, "score": math.fsum(contributions.values()), "contributions": contributions}
        )
    direct = {
        "formula": "r=x/sqrt(sum(x^2)); benefit contribution=w*r; cost contribution=w*(1-r); score=sum(contributions)",
        "rankings": rank_rows(direct_rows, "score"),
        "warnings": warnings,
        "comparison_only": True,
    }
    sensitivities = []
    for column, criterion in enumerate(criteria):
        for perturbation in [-0.2, -0.1, 0.1, 0.2]:
            weights = [
                float(c["weight"]) * (1 + perturbation if index == column else 1) for index, c in enumerate(criteria)
            ]
            weights = normalized_weights(weights, normalize=True)
            varied_criteria = [{**c, "weight": weight} for c, weight in zip(criteria, weights)]
            varied = decision.topsis(alternatives, varied_criteria)
            item = {
                "criterion_id": criterion["id"],
                "relative_change": perturbation,
                "weights": {c["id"]: c["weight"] for c in varied_criteria},
                "result": varied,
                "comparison": rank_changes(baseline["rankings"], varied["rankings"]),
                "policy": "Academic counterfactual; leaf perturbations renormalize and can change group totals, without altering approved customer priorities",
            }
            if hierarchy:
                item["group_totals"] = {
                    group: math.fsum(
                        c["weight"] for c in varied_criteria if hierarchy["criterion_groups"][c["id"]] == group
                    )
                    for group in hierarchy["group_weights"]
                }
            sensitivities.append(item)
    group_scenarios = []
    if hierarchy:
        for focus in ["cost", "quality", "schedule"]:
            source_groups = hierarchy["group_weights"]
            group_ids = list(source_groups)
            scenario_weights = normalized_weights(
                [source_groups[group] * (2 if group == focus else 1) for group in group_ids], normalize=True
            )
            scenario_groups = dict(zip(group_ids, scenario_weights))
            mapped = decision.global_weights(scenario_groups, hierarchy["inputs"]["groups"])
            varied_criteria = [{**c, "weight": mapped["weights"][c["id"]]} for c in criteria]
            varied = decision.topsis(alternatives, varied_criteria)
            group_scenarios.append(
                {
                    "focus": focus,
                    "group_multiplier": 2,
                    "group_weights": scenario_groups,
                    "weights": mapped["weights"],
                    "result": varied,
                    "comparison": rank_changes(baseline["rankings"], varied["rankings"]),
                    "policy": "Academic counterfactual; local AHP proportions preserved. Approved customer priorities remain unchanged.",
                    "disclosure": "The focused group has zero source weight; multiplying preserves zero."
                    if not source_groups.get(focus)
                    else "Positive focused group multiplied by two and all groups renormalized.",
                }
            )
    else:
        warnings.append("Group-focused scenarios unavailable without the pinned AHP hierarchy snapshot")
    result.update(
        cohort=cohort,
        excluded=deepcopy(frozen.get("result", {}).get("eligibility", {}).get("excluded", [])) + baseline["excluded"],
        baseline=baseline,
        price_only=price_only,
        direct_weighted=direct,
        leaf_sensitivity=sensitivities,
        group_scenarios=group_scenarios,
        warnings=warnings,
        eligibility_policy="Every comparison uses the same frozen eligible, current, comparable and unexpired cohort",
    )
    if price_only["available"]:
        result["price_only"]["comparison"] = rank_changes(baseline["rankings"], price_only["rankings"])
    result["direct_weighted"]["comparison"] = rank_changes(baseline["rankings"], direct["rankings"])
    return decision.json_safe(result)


def study_tender(run_snapshot, shortlist_snapshot=None):
    source, frozen = read_snapshot(run_snapshot, "TENDER")
    inputs = frozen["inputs"]
    tender_inputs = {
        key: inputs[key]
        for key in ["bids", "technical_weights", "technical_threshold", "technical_share"]
        if key in inputs
    }
    baseline = decision.normalize_tender(**tender_inputs)
    price_only = price_ranking({row["id"]: row["evaluated_cost"] for row in baseline["rankings"]})
    sources = model_sources(source, frozen)
    shortlist = None
    if shortlist_snapshot is not None:
        shortlist_source, shortlist_data = read_snapshot(shortlist_snapshot, "SHORTLIST")
        qualification = decision.eligibility(
            shortlist_data["inputs"]["organizations"], shortlist_data["inputs"]["requirements"], shortlist_data["as_of"]
        )
        shortlist = {
            "result": decision.factor_rating(qualification["eligible"], shortlist_data["inputs"]["criteria"]),
            "eligibility": qualification,
            "purpose": "SHORTLIST_ONLY",
            "used_in_final_award_score": False,
        }
        sources["shortlist_run_id"] = shortlist_source.get("id")
        sources["shortlist_input_hash"] = shortlist_source.get("input_hash")
    result = provenance(
        "contractor",
        sources,
        {"tender": frozen, "shortlist": deepcopy(shortlist_snapshot)},
        frozen.get("as_of"),
        source.get("input_hash"),
    )
    result.update(
        cohort=sorted(row["id"] for row in baseline["rankings"]),
        excluded=baseline["excluded"],
        technical_commercial=baseline,
        lowest_compliant_evaluated_price={"rankings": price_only},
        comparison=rank_changes(baseline["rankings"], price_only),
        shortlist_context=shortlist,
        policy="Factor Rating provides contractor shortlist context only and never enters the tender award score. Money cannot cure technical noncompliance.",
    )
    return decision.json_safe(result)


def study_portfolio(offers: list, constraints: dict):
    if not isinstance(constraints, dict):
        raise decision.DecisionError("INVALID_STUDY_CONSTRAINTS", "Portfolio study constraints must be an object")
    offers, constraints = deepcopy(offers), deepcopy(constraints)
    maximum = constraints.get("max_suppliers", constraints.get("supplier_limit"))
    if maximum is None or "budget" not in constraints:
        raise decision.DecisionError(
            "MISSING_STUDY_CONSTRAINTS", "Frozen budget and supplier-count constraints are required"
        )
    kwargs = {
        "budget": constraints["budget"],
        "max_suppliers": maximum,
        "coordination_cost": constraints.get(
            "coordination_cost", constraints.get("coordination_per_additional_supplier", 0)
        ),
        "capacities": constraints.get("capacities"),
        "reservations": constraints.get("reservations"),
        "time_limit_seconds": constraints.get("time_limit_seconds", 10),
    }
    gamma = constraints.get("gamma", 0)
    baseline = decision.optimize_portfolio(offers, gamma=gamma, **kwargs)
    nonzero_gamma = gamma if float(gamma) > 0 else 0.1
    sensitivities = [
        {
            "gamma": value,
            "result": decision.optimize_portfolio(offers, gamma=value, **kwargs),
            "policy": "Dimensionless per-supplier score penalty; coordination cost is a separate monetary constraint",
        }
        for value in [0, nonzero_gamma]
    ]
    for item in sensitivities:
        item["selection_changed"] = item["result"].get("selection") != baseline.get("selection")
    sources = {
        "portfolio_id": constraints.get("portfolio_id"),
        "source_versions": constraints.get("sources", {}),
        "offer_ids": sorted(str(offer["id"]) for offer in offers),
        "run_ids": sorted({offer["run_id"] for offer in offers if offer.get("run_id")}),
        "quote_versions": {offer["id"]: offer.get("quote_version", offer.get("version")) for offer in offers},
    }
    result = provenance(
        "portfolio",
        sources,
        {"offers": offers, "constraints": constraints},
        constraints.get("as_of"),
        constraints.get("input_hash"),
    )
    result.update(
        constrained=baseline,
        per_package_rank_one=baseline.get("alternatives", {}).get("per_package_rank_one"),
        lowest_feasible_cost=baseline.get("alternatives", {}).get("lowest_feasible_cost"),
        gamma_sensitivity=sensitivities,
        eligibility_policy="Frozen technical, date, comparability and current-version eligibility plus all capacity reservations remain enforced in every scenario",
        constraints=constraints,
    )
    if baseline["feasible"]:
        independent = result["per_package_rank_one"]
        result["comparison"] = {
            "selection_changed": independent["selection"] != baseline["selection"],
            "rank_one_feasible": independent["feasible"],
            "modeled_cost_difference": str(
                Decimal(baseline["effective_cost"]) - Decimal(independent["effective_cost"])
            ),
            "score_difference": baseline["score"] - independent["score"],
            "interpretation": "A model tradeoff on frozen offers and constraints; no verified financial saving is established.",
        }
    return decision.json_safe(result)


def add_days(value, amount):
    return value + (timedelta(days=amount) if isinstance(value, date) else amount)


def difference_days(a, b):
    difference = a - b
    return difference.days if isinstance(difference, timedelta) else difference


def study_schedule(snapshot):
    source, frozen = read_snapshot(snapshot)
    inputs = frozen["inputs"]
    allowed = ["activities", "project_start", "as_of", "target_completion", "released_commitments"]
    baseline = decision.schedule_dag(**{key: inputs[key] for key in allowed if key in inputs})
    as_of = day(inputs["as_of"])
    activities = {activity["id"]: activity for activity in inputs["activities"]}
    rows = []
    for requirement in baseline["material_requirements"]:
        definition = next(
            material
            for material in activities[requirement["activity_id"]].get("materials", [])
            if str(material["id"]) == requirement["id"]
        )
        required, initiation = same_days(requirement["required_on_site"], requirement["latest_initiation"])
        approval, lead = int(definition.get("approval", 0)), int(definition.get("lead", 0))
        immediate_release = add_days(as_of, approval)
        immediate_arrival = add_days(immediate_release, lead)
        backward_initiation = max(as_of, initiation)
        backward_release = add_days(backward_initiation, approval)
        backward_arrival = add_days(backward_release, lead)
        immediate_storage = max(0, difference_days(required, immediate_arrival))
        backward_storage = max(0, difference_days(required, backward_arrival))
        rows.append(
            {
                "material_id": requirement["id"],
                "activity_id": requirement["activity_id"],
                "required_on_site": required,
                "date_inputs": definition,
                "backward_dates": requirement,
                "immediate_ordering": {
                    "initiation": as_of,
                    "release": immediate_release,
                    "arrival": immediate_arrival,
                    "storage_calendar_days": immediate_storage,
                    "late_calendar_days": max(0, difference_days(immediate_arrival, required)),
                },
                "backward_ordering": {
                    "initiation": backward_initiation,
                    "release": backward_release,
                    "arrival": backward_arrival,
                    "storage_calendar_days": backward_storage,
                    "late_calendar_days": max(0, difference_days(backward_arrival, required)),
                    "safe_initiation_window_available": requirement["slack"] >= 0,
                },
                "modeled_storage_days_difference": immediate_storage - backward_storage,
            }
        )
    sources = {
        "schedule_id": source.get("id"),
        "schedule_version": source.get("version"),
        "boq_id": frozen.get("boq_id"),
        "released_commitment_ids": [
            commitment.get("po_id", commitment.get("id")) for commitment in inputs.get("released_commitments", [])
        ],
    }
    result = provenance("schedule", sources, inputs, inputs["as_of"], source.get("input_hash"))
    result.update(
        schedule=baseline,
        comparisons=rows,
        storage_heuristic={
            "immediate_summed_material_calendar_days": sum(
                row["immediate_ordering"]["storage_calendar_days"] for row in rows
            ),
            "backward_summed_material_calendar_days": sum(
                row["backward_ordering"]["storage_calendar_days"] for row in rows
            ),
            "money": "NOT_MODELED",
            "disclosure": "Unweighted calendar-day heuristic across material lines. Quantity, warehouse capacity, financing and storage prices are not modeled.",
        },
        commitment_policy="Frozen released PO commitments are retained as evidence and are never amended by this comparison",
    )
    return decision.json_safe(result)
