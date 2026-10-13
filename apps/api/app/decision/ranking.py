"""Eligibility-before-ranking, normalized tender evaluation and explainable TOPSIS."""

from __future__ import annotations

import math
from decimal import Decimal

import numpy as np

from .common import DecisionError, day, json_safe, money, normalized_weights, number, rank_rows, same_days, unique_ids


def eligibility(organizations: list[dict], requirements: dict, as_of) -> dict:
    unique_ids(organizations)
    cutoff = day(as_of)
    results, eligible, excluded = [], [], []
    for organization in organizations:
        failures = []

        def fail(code, field, message):
            failures.append({"code": code, "field": field, "message": message})

        if not organization.get("verified", False):
            fail("UNVERIFIED", "verified", "Organization verification is required")
        if not organization.get("technical_compliant", True):
            fail("TECHNICAL_NONCOMPLIANCE", "technical_compliant", "Mandatory technical specification is not satisfied")
        if requirements.get("region") and requirements["region"] not in organization.get("regions", []):
            fail("SERVICE_REGION", "regions", "Organization does not serve the project region")
        resource = requirements.get("capacity")
        if resource:
            amount = number(resource["amount"], "required capacity", minimum=0)
            matching = [
                c
                for c in organization.get("capacities", [])
                if all(c.get(k) == resource.get(k) for k in ("category", "unit", "window"))
            ]
            if not matching or math.fsum(number(c["amount"], "capacity", minimum=0) for c in matching) < amount:
                fail(
                    "CAPACITY",
                    "capacities",
                    "Verified capacity in the required category, unit and window is insufficient",
                )
        for certificate in requirements.get("certificates", []):
            candidates = [
                c for c in organization.get("certificates", []) if c.get("name") == certificate and c.get("valid", True)
            ]
            valid = False
            for candidate in candidates:
                if candidate.get("valid_until") is not None:
                    expiry, today = same_days(candidate["valid_until"], cutoff)
                    valid = valid or expiry >= today
            if not valid:
                fail("MANDATORY_EVIDENCE", str(certificate), "Mandatory certificate is missing, invalid or expired")
        if requirements.get("warranty_min") is not None:
            value = organization.get("warranty")
            if value is None or number(value, "warranty", minimum=0) < number(
                requirements["warranty_min"], "minimum warranty", minimum=0
            ):
                fail("WARRANTY", "warranty", "Mandatory warranty is not satisfied")
        if requirements.get("latest_delivery") is not None:
            delivery = organization.get("delivery_date")
            if delivery is None:
                fail("DELIVERY_DATE", "delivery_date", "Mandatory delivery evidence is missing")
            else:
                offered, latest = same_days(delivery, requirements["latest_delivery"])
                if offered > latest:
                    fail("DELIVERY_DATE", "delivery_date", "Offered delivery exceeds the mandatory delivery date")
        for rule in requirements.get("mandatory", []):
            field, op = rule["field"], rule.get("op", "present")
            value = organization.get("values", {}).get(field, organization.get(field))
            expected = rule.get("value")
            if op not in {"present", "gte", "lte", "eq", "in"}:
                raise DecisionError("INVALID_RULE", f"Unsupported mandatory operator {op}")
            passed = value is not None
            if passed and op in {"gte", "lte"}:
                actual_numeric, expected_numeric = number(value, field), number(expected, field)
                passed = actual_numeric >= expected_numeric if op == "gte" else actual_numeric <= expected_numeric
            elif passed and op == "eq":
                passed = value == expected
            elif passed and op == "in":
                passed = value in expected
            if not passed:
                fail("MANDATORY_RULE", field, rule.get("label", f"Mandatory {field} requirement is not satisfied"))
        result = {"id": str(organization["id"]), "eligible": not failures, "failures": failures}
        results.append(result)
        if failures:
            excluded.append(result)
        else:
            eligible.append({**organization, "eligible": True})
    return json_safe({"eligible": eligible, "excluded": excluded, "results": results, "as_of": cutoff})


def _criteria(criteria: list[dict]) -> tuple[list[str], list[float]]:
    ids = unique_ids(criteria)
    if any(not isinstance(criterion["id"], str) for criterion in criteria):
        raise DecisionError("INVALID_CRITERION_ID", "Criterion IDs must be strings")
    weights = normalized_weights([criterion["weight"] for criterion in criteria])
    for criterion in criteria:
        if criterion.get("direction") not in {"benefit", "cost"}:
            raise DecisionError("INVALID_DIRECTION", "Each criterion requires cost or benefit direction")
    return ids, weights


def factor_rating(alternatives: list[dict], criteria: list[dict]) -> dict:
    unique_ids(alternatives)
    ids, weights = _criteria(criteria)
    cohort, excluded, warnings = [], [], []
    for alternative in alternatives:
        missing = [
            criterion["id"]
            for criterion in criteria
            if criterion.get("mandatory", False) and alternative.get("values", {}).get(criterion["id"]) is None
        ]
        if not alternative.get("eligible", True) or missing:
            excluded.append(
                {
                    "id": str(alternative["id"]),
                    "failures": alternative.get("failures", [])
                    + [{"code": "MISSING_MANDATORY", "field": criterion} for criterion in missing],
                }
            )
        else:
            cohort.append(alternative)
    if not cohort:
        raise DecisionError("EMPTY_COHORT", "No eligible contractors are available for shortlisting", excluded)
    bounds, values = {}, {}
    for criterion in criteria:
        identifier = criterion["id"]
        observed = []
        for alternative in cohort:
            raw = alternative.get("values", {}).get(identifier)
            if raw is not None:
                value = number(raw, identifier, minimum=0)
                if criterion.get("rubric", False) and value > 100:
                    raise DecisionError("INVALID_RUBRIC", "Fixed rubric scores must lie between zero and 100")
                if not criterion.get("rubric", False) and criterion["direction"] == "cost" and value == 0:
                    raise DecisionError("ZERO_COST", "A zero cost criterion needs an approved alternate rubric")
                observed.append(value)
                values[(str(alternative["id"]), identifier)] = value
        bounds[identifier] = {"min": min(observed) if observed else None, "max": max(observed) if observed else None}
        if observed and max(observed) == 0 and not criterion.get("rubric", False):
            warnings.append(f"{identifier}: all-zero benefit column contributes zero")
    rows = []
    for alternative in cohort:
        normalized, confidence = {}, {}
        identifier = str(alternative["id"])
        for criterion in criteria:
            cid = criterion["id"]
            value = values.get((identifier, cid))
            if value is None:
                normalized[cid], confidence[cid] = 50.0, "unverified"
                warnings.append(f"{identifier}/{cid}: missing optional history uses disclosed neutral rubric score 50")
            elif criterion.get("rubric", False):
                normalized[cid], confidence[cid] = value, "verified"
            elif criterion["direction"] == "benefit":
                normalized[cid] = 100 * (value / bounds[cid]["max"]) if bounds[cid]["max"] else 0.0
                confidence[cid] = "verified"
            else:
                normalized[cid], confidence[cid] = 100 * (bounds[cid]["min"] / value), "verified"
        rows.append(
            {
                "id": identifier,
                "score": math.fsum(weight * normalized[cid] for cid, weight in zip(ids, weights)),
                "normalized": normalized,
                "confidence": confidence,
            }
        )
    return json_safe(
        {
            "rankings": rank_rows(rows, "score"),
            "excluded": excluded,
            "warnings": warnings,
            "cohort": sorted(str(a["id"]) for a in cohort),
            "bounds": bounds,
            "purpose": "SHORTLIST_ONLY",
        }
    )


def normalize_tender(
    bids: list[dict],
    technical_weights: dict | None = None,
    technical_threshold: float = 70,
    technical_share: float = 0.7,
) -> dict:
    unique_ids(bids)
    threshold = number(technical_threshold, "technical threshold", minimum=0)
    share = number(technical_share, "technical share", minimum=0)
    if threshold > 100 or share > 1:
        raise DecisionError("INVALID_TENDER_CONFIG", "Technical threshold must be at most 100 and share at most one")
    rubric_ids = list(technical_weights or {})
    weights = normalized_weights([technical_weights[k] for k in rubric_ids]) if technical_weights is not None else []
    qualified, excluded = [], []
    for bid in bids:
        failures = []
        if technical_weights is not None:
            scores = [number(bid.get("technical_scores", {}).get(k), k, minimum=0) for k in rubric_ids]
            if any(score > 100 for score in scores):
                raise DecisionError("INVALID_RUBRIC", "Technical rubric scores must be at most 100")
            technical = math.fsum(w * value for w, value in zip(weights, scores))
        else:
            technical = number(bid.get("technical_score"), "technical score", minimum=0)
            if technical > 100:
                raise DecisionError("INVALID_RUBRIC", "Technical score must be at most 100")
        if not bid.get("compliant", False):
            failures.append("Technical reviewer has not confirmed compliance")
        if technical < threshold:
            failures.append(f"Technical score is below {threshold:g}")
        adjustments = bid.get("adjustments", [])
        adjustment_keys = [str(a.get("scope_id", a.get("id", ""))) for a in adjustments]
        if any(not k for k in adjustment_keys) or len(set(adjustment_keys)) != len(adjustment_keys):
            raise DecisionError("DUPLICATE_ADJUSTMENT", "Each evidenced missing scope adjustment must be charged once")
        adjustment_total = Decimal("0.00")
        for adjustment in adjustments:
            if not adjustment.get("reviewer") or not adjustment.get("reason"):
                raise DecisionError(
                    "UNEVIDENCED_ADJUSTMENT", "Each tender adjustment needs reviewer evidence and rationale"
                )
            adjustment_total += money(adjustment["amount"], "scope adjustment")
        for scope in bid.get("scope", []):
            classification = scope.get("classification")
            if classification not in {
                "included",
                "excluded",
                "alternative",
                "lower-spec",
                "lower_spec",
                "not-applicable",
            }:
                raise DecisionError("INVALID_SCOPE_CLASSIFICATION", "Scope must be explicitly classified")
            if classification in {"lower-spec", "lower_spec", "alternative"} and not (
                scope.get("remedied") or scope.get("equivalent_approved")
            ):
                failures.append(f"Scope {scope['id']} remains technically noncompliant")
            if (
                classification == "excluded"
                and scope.get("mandatory", True)
                and str(scope["id"]) not in adjustment_keys
            ):
                failures.append(f"Mandatory omitted scope {scope['id']} lacks a reviewer-supported adjustment")
        quoted = money(bid["quoted_total"], "quoted comparable cost", positive=True)
        evaluated = quoted + adjustment_total
        if evaluated <= 0:
            raise DecisionError("NONPOSITIVE_COST", "Evaluated bid cost must be positive")
        row = {
            "id": str(bid["id"]),
            "technical_score": technical,
            "quoted_total": str(quoted),
            "evaluated_cost": str(evaluated),
            "adjustment_total": str(adjustment_total),
            "adjustments": json_safe(adjustments),
        }
        if failures:
            excluded.append({**row, "failures": failures})
        else:
            qualified.append(row)
    if not qualified:
        return {
            "rankings": [],
            "excluded": excluded,
            "warnings": ["No technically compliant bid qualifies; revise or retender"],
            "normalization": {"lowest_compliant_evaluated_cost": None},
            "awardable": False,
        }
    lowest = min(Decimal(row["evaluated_cost"]) for row in qualified)
    for row in qualified:
        row["commercial_score"] = float(Decimal(100) * lowest / Decimal(row["evaluated_cost"]))
        row["final_score"] = share * row["technical_score"] + (1 - share) * row["commercial_score"]
    return {
        "rankings": rank_rows(qualified, "final_score"),
        "excluded": excluded,
        "warnings": [],
        "awardable": True,
        "normalization": {
            "lowest_compliant_evaluated_cost": str(lowest),
            "technical_threshold": threshold,
            "technical_share": share,
            "commercial_share": 1 - share,
        },
    }


def topsis(alternatives: list[dict], criteria: list[dict]) -> dict:
    unique_ids(alternatives)
    ids, weights = _criteria(criteria)
    cohort, excluded = [], []
    for alternative in alternatives:
        failures = [key for key in ("eligible", "current", "comparable", "unexpired") if not alternative.get(key, True)]
        if failures:
            excluded.append({"id": str(alternative["id"]), "failures": failures})
        else:
            cohort.append(alternative)
    cohort.sort(key=lambda alternative: str(alternative["id"]))
    if not cohort:
        raise DecisionError("EMPTY_COHORT", "No current eligible comparable unexpired quotes are available", excluded)
    x = np.array([[number(a.get("values", {}).get(k), f"{a['id']}/{k}", minimum=0) for k in ids] for a in cohort])
    maxima = np.max(x, axis=0)
    scaled = np.divide(x, maxima, out=np.zeros_like(x), where=maxima > 0)
    norms_scaled = np.sqrt(np.sum(scaled * scaled, axis=0))
    normalized = np.divide(scaled, norms_scaled, out=np.zeros_like(x), where=norms_scaled > 0)
    weighted = normalized * np.array(weights)
    cost = np.array([criterion["direction"] == "cost" for criterion in criteria])
    positive = np.where(cost, weighted.min(axis=0), weighted.max(axis=0))
    negative = np.where(cost, weighted.max(axis=0), weighted.min(axis=0))
    positive_parts, negative_parts = (weighted - positive) ** 2, (weighted - negative) ** 2
    plus, minus = np.sqrt(positive_parts.sum(axis=1)), np.sqrt(negative_parts.sum(axis=1))
    denominator = plus + minus
    closeness = np.divide(minus, denominator, out=np.full(len(cohort), 0.5), where=denominator > 0)
    warnings = [
        f"{identifier}: zero-norm column adds no distance" for identifier, maximum in zip(ids, maxima) if maximum == 0
    ]
    if len(cohort) == 1:
        warnings.append("Sole eligible offer; ranking does not demonstrate superiority")
    if len(cohort) > 1 and np.all(denominator == 0):
        warnings.append("Identical weighted alternatives share closeness 0.5; an explicit selection is required")
    rows = rank_rows(
        [{"id": str(a["id"]), "closeness": float(score)} for a, score in zip(cohort, closeness)], "closeness"
    )
    if len(rows) > 1 and rows[0]["tied"]:
        warnings.append("Top alternatives share a tied rank; stable IDs only determine presentation")
    return {
        "rankings": rows,
        "cohort": [str(a["id"]) for a in cohort],
        "versions": {str(a["id"]): a.get("version") for a in cohort},
        "criteria": ids,
        "weights": weights,
        "directions": [c["direction"] for c in criteria],
        "raw_matrix": x.tolist(),
        "normalized_matrix": normalized.tolist(),
        "weighted_matrix": weighted.tolist(),
        "normalization": {"column_scale": maxima.tolist(), "scaled_norm": norms_scaled.tolist()},
        "positive_ideal": positive.tolist(),
        "negative_ideal": negative.tolist(),
        "distances": [
            {
                "id": str(a["id"]),
                "positive": float(p),
                "negative": float(m),
                "positive_by_criterion": pp.tolist(),
                "negative_by_criterion": mp.tolist(),
            }
            for a, p, m, pp, mp in zip(cohort, plus, minus, positive_parts, negative_parts)
        ],
        "distance_component_policy": "Per-criterion values are squared weighted differences; their sum gives squared Euclidean distance",
        "excluded": excluded,
        "warnings": warnings,
        "requires_choice": len(cohort) == 1 or rows[0]["tied"],
    }
