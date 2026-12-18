"""Pure, versioned calculations for the simulated V2 marketplace.

These functions accept explicit records and never read a database or the clock.
Catalog indications and planning quantities are not engineering certification or
binding supplier quotes. The source CSV rankings are test oracles, never inputs.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_CEILING
import math
from typing import Any


ALGORITHM_VERSION = "procureplan-v2.1"
WEIGHT_KEYS = ("cost", "quality", "schedule", "risk")
BOM_BASES = {
    "ac_mw",
    "site_acres",
    "module_count",
    "inverter_count",
    "transformer_count",
    "mount_count",
    "perimeter_m",
    "project",
}


class V2CalculationError(ValueError):
    def __init__(self, code: str, message: str, details: Any = None):
        super().__init__(message)
        self.code = code
        self.details = details


def finite_decimal(value: Any, label: str, *, positive: bool = False) -> Decimal:
    if isinstance(value, bool):
        raise V2CalculationError("INVALID_NUMBER", f"{label} must be a finite number")
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise V2CalculationError("INVALID_NUMBER", f"{label} must be a finite number") from exc
    if not result.is_finite() or (result <= 0 if positive else result < 0):
        boundary = "positive" if positive else "nonnegative"
        raise V2CalculationError("INVALID_NUMBER", f"{label} must be a finite {boundary} number")
    return result


def boolean(value: Any, label: str) -> bool:
    if value is True or value == "True":
        return True
    if value is False or value == "False":
        return False
    raise V2CalculationError("INVALID_BOOLEAN", f"{label} must be True or False")


def ceiling(value: Decimal) -> int:
    # The independent fixture uses ceil(x - 1e-9) to avoid float square-root noise.
    return int((value - Decimal("0.000000001")).to_integral_value(rounding=ROUND_CEILING))


def weights_from_percent(values: dict) -> dict[str, float]:
    if set(values) != set(WEIGHT_KEYS):
        raise V2CalculationError("INVALID_WEIGHTS", "Cost, quality, schedule and risk weights are required")
    parsed = {key: finite_decimal(values[key], f"{key} weight") for key in WEIGHT_KEYS}
    if sum(parsed.values()) != Decimal(100):
        raise V2CalculationError("INVALID_WEIGHTS", "The four preference weights must sum to 100")
    return {key: float(parsed[key] / 100) for key in WEIGHT_KEYS}


def generate_bom(
    category: dict,
    rules: list[dict],
    equipment: dict[str, dict],
    *,
    ac_mw: Any,
    dc_ac_ratio: Any,
    site_acres: Any,
    include_water: bool = False,
    include_rental: bool = False,
) -> dict:
    ac = finite_decimal(ac_mw, "AC capacity", positive=True)
    ratio = finite_decimal(dc_ac_ratio, "DC/AC ratio", positive=True)
    acres = finite_decimal(site_acres, "Site area", positive=True)
    lower = finite_decimal(category["min_ac_mw"], "Category minimum", positive=True)
    upper = finite_decimal(category["max_ac_mw"], "Category maximum", positive=True)
    if not lower <= ac <= upper:
        raise V2CalculationError("CATEGORY_CAPACITY", "AC capacity is outside the selected category range")
    if ratio > Decimal("2"):
        raise V2CalculationError("INVALID_RATIO", "DC/AC ratio exceeds the supported planning range")
    module_count = ceiling(ac * ratio * Decimal(1_000_000) / Decimal(550))
    inverter_count = ceiling(ac * Decimal(1000) / finite_decimal(category["inverter_kw"], "Inverter kW", positive=True))
    transformer_count = ceiling(
        ac / (Decimal("0.98") * finite_decimal(category["transformer_mva"], "Transformer MVA", positive=True))
    )
    mount_divisor = 60 if category["mount_type"] == "TRACKER" else 20
    mount_count = ceiling(Decimal(module_count) / Decimal(mount_divisor))
    perimeter = Decimal(4) * (acres * Decimal("4046.8564224")).sqrt()
    bases = {
        "ac_mw": ac,
        "site_acres": acres,
        "module_count": Decimal(module_count),
        "inverter_count": Decimal(inverter_count),
        "transformer_count": Decimal(transformer_count),
        "mount_count": Decimal(mount_count),
        "perimeter_m": perimeter,
        "project": Decimal(1),
    }
    lines = []
    seen = set()
    for rule in rules:
        if rule["category_id"] != category["category_id"]:
            continue
        sku = rule["item_id"]
        if sku in seen:
            raise V2CalculationError("DUPLICATE_RULE", "A category contains the same equipment rule twice")
        seen.add(sku)
        if rule["quantity_basis"] not in BOM_BASES or rule["rounding"] != "CEIL":
            raise V2CalculationError("UNSUPPORTED_RULE", "The category contains an unsupported planning rule")
        if sku not in equipment:
            raise V2CalculationError("MISSING_CATALOG", f"No equipment catalog record exists for {sku}")
        include = boolean(rule["default_include"], "default_include")
        if boolean(rule["optional"], "optional"):
            include = (sku == "EQ040" and include_water) or (sku == "EQ042" and include_rental)
        if not include:
            continue
        multiplier = finite_decimal(rule["multiplier"], "Rule multiplier", positive=True)
        quantity = max(1, ceiling(bases[rule["quantity_basis"]] * multiplier))
        item = equipment[sku]
        rate = finite_decimal(item["indicative_base_landed_inr"], "Indicative unit rate")
        lines.append(
            {
                "id": sku,
                "item_id": sku,
                "group_name": item["group_name"],
                "item_name": item["item_name"],
                "specification": item["specification"],
                "unit": item["unit"],
                "quantity": str(quantity),
                "estimated_unit_inr": str(rate),
                "estimated_line_total_inr": str(rate * quantity),
                "required": True,
                "simulated": True,
            }
        )
    if not lines:
        raise V2CalculationError("EMPTY_BOM", "The selected category has no included catalog rules")
    total = sum((Decimal(line["estimated_line_total_inr"]) for line in lines), Decimal(0))
    return {
        "algorithm_version": ALGORITHM_VERSION,
        "category_id": category["category_id"],
        "dc_mw": str(ac * ratio),
        "lines": lines,
        "estimated_total_inr": str(total),
        "simulated": True,
    }


def _normalize(rows: list[dict], weights: dict[str, float], directions: dict[str, str]) -> list[dict]:
    if not rows:
        return []
    bounds = {
        key: (min(row["criteria"][key] for row in rows), max(row["criteria"][key] for row in rows))
        for key in WEIGHT_KEYS
    }
    result = []
    for row in rows:
        normalized = {}
        for key in WEIGHT_KEYS:
            minimum, maximum = bounds[key]
            value = row["criteria"][key]
            if maximum == minimum:
                normalized[key] = 1.0
            elif directions[key] == "benefit":
                normalized[key] = (value - minimum) / (maximum - minimum)
            else:
                normalized[key] = (maximum - value) / (maximum - minimum)
        score = math.fsum(weights[key] * normalized[key] for key in WEIGHT_KEYS)
        result.append({**row, "normalized": normalized, "score": score})
    result.sort(key=lambda row: (-round(row["score"], 12), row["external_id"]))
    for rank, row in enumerate(result, 1):
        row["rank"] = rank
    return result


def rank_contractors(candidates: list[dict], project: dict, weight_percent: dict) -> dict:
    weights = weights_from_percent(weight_percent)
    ac = finite_decimal(project["ac_mw"], "Project AC capacity", positive=True)
    days = finite_decimal(project["target_duration_days"], "Project duration", positive=True)
    category_id = project["category_id"]
    region = project["region"]
    eligible, excluded = [], []
    for row in candidates:
        reasons = []
        external_id = str(row["contractor_id"])
        if row.get("verification_status", "").lower() != "verified" or not row.get("active", True):
            reasons.append("Profile is not active and verified")
        capability = row.get("category_id") == category_id and all(
            row.get(key) not in (None, "")
            for key in ("min_project_ac_mw", "max_project_ac_mw", "duration_factor", "category_cost_index",
                        "category_expertise_100", "similar_project_count", "feedback_score_100")
        )
        if not capability:
            reasons.append("Category is not supported")
        if not boolean(row.get("serviceable", False), "serviceable") or row.get("region") != region:
            reasons.append("Region is not serviceable")
        if capability and not finite_decimal(
            row["min_project_ac_mw"], "Minimum project capacity"
        ) <= ac <= finite_decimal(row["max_project_ac_mw"], "Maximum project capacity"):
            reasons.append("Project capacity is outside contractor capability")
        available = (
            finite_decimal(row["capacity_mw"], "Contractor capacity")
            - finite_decimal(row["committed_mw"], "Existing commitment")
            - finite_decimal(row.get("firm_reserved_mw", 0), "Firm reservations")
        )
        if available < ac:
            reasons.append("Available contractor capacity is insufficient")
        schedule = float(
            finite_decimal(row["duration_factor"], "Duration factor", positive=True)
            * finite_decimal(row["typical_min_days"], "Typical minimum days", positive=True)
        ) if capability else 0.0
        if capability and schedule > float(days):
            reasons.append("Indicative schedule cannot meet the target")
        required = ("feedback_score_100", "category_expertise_100", "quality_score_100", "base_cost_index",
                    "category_cost_index", "risk_score_1_to_5", "similar_project_count")
        if any(row.get(key) in (None, "") for key in required):
            reasons.append("Required current capability or history evidence is missing")
        if reasons:
            excluded.append({"external_id": external_id, "reasons": reasons})
            continue
        quality = math.fsum(
            float(finite_decimal(row[key], key)) for key in
            ("quality_score_100", "category_expertise_100", "feedback_score_100")
        ) / 3
        criteria = {
            "cost": float(
                finite_decimal(row["base_cost_index"], "Base cost index", positive=True)
                * finite_decimal(row["category_cost_index"], "Category cost index", positive=True)
            ),
            "quality": quality,
            "schedule": schedule,
            "risk": float(finite_decimal(row["risk_score_1_to_5"], "Risk score", positive=True)),
        }
        eligible.append(
            {
                "external_id": external_id,
                "org_id": row.get("org_id"),
                "name": row.get("company_name"),
                "contact_name": row.get("contact_name"),
                "available_capacity_mw": str(available),
                "category_expertise_100": row["category_expertise_100"],
                "similar_project_count": row["similar_project_count"],
                "feedback_score_100": row["feedback_score_100"],
                "on_time_pct": row.get("on_time_pct"),
                "criteria": criteria,
            }
        )
    ranked = _normalize(
        eligible, weights, {"cost": "cost", "quality": "benefit", "schedule": "cost", "risk": "cost"}
    )
    return {
        "algorithm_version": ALGORITHM_VERSION,
        "purpose": "CONTRACTOR_SHORTLIST_ONLY",
        "rankings": ranked,
        "top_five": ranked[:5],
        "excluded": excluded,
        "weights": weights,
        "eligible_count": len(ranked),
    }


def rank_suppliers(offers: list[dict], quantity: Any, weight_percent: dict) -> dict:
    weights = weights_from_percent(weight_percent)
    requested = finite_decimal(quantity, "Requested quantity", positive=True)
    if not offers:
        return {"algorithm_version": ALGORITHM_VERSION, "rankings": [], "top_five": [], "weights": weights}
    seen = set()
    rows = []
    for offer in offers:
        supplier_id = str(offer["supplier_id"])
        if supplier_id in seen:
            raise V2CalculationError("DUPLICATE_SUPPLIER", "A supplier may enter a line ranking only once")
        seen.add(supplier_id)
        if offer.get("eligible") is False:
            continue
        unit_price = finite_decimal(offer["unit_price"], "Landed unit price", positive=True)
        quality = finite_decimal(offer["quality"], "Quality score")
        lead = finite_decimal(offer["lead_days"], "Lead days")
        risk = finite_decimal(offer["risk"], "Risk score")
        if quality > 100 or risk > 5:
            raise V2CalculationError("INVALID_CRITERION", "Quality or risk is outside the supported scale")
        rows.append(
            {
                "external_id": supplier_id,
                "org_id": offer.get("org_id"),
                "offer_id": offer.get("offer_id"),
                "model": offer.get("model"),
                "specification": offer.get("specification"),
                "available_quantity": offer.get("available_quantity"),
                "criteria": {
                    "cost": float(unit_price * requested),
                    "quality": float(quality),
                    "schedule": float(lead),
                    "risk": float(risk),
                },
            }
        )
    if not rows:
        return {"algorithm_version": ALGORITHM_VERSION, "rankings": [], "top_five": [], "weights": weights}
    norms = {
        key: math.sqrt(math.fsum(row["criteria"][key] ** 2 for row in rows)) for key in WEIGHT_KEYS
    }
    for row in rows:
        row["weighted"] = {
            key: weights[key] * row["criteria"][key] / norms[key] if norms[key] else 0.0 for key in WEIGHT_KEYS
        }
    ideal, anti_ideal = {}, {}
    for key in WEIGHT_KEYS:
        values = [row["weighted"][key] for row in rows]
        ideal[key] = max(values) if key == "quality" else min(values)
        anti_ideal[key] = min(values) if key == "quality" else max(values)
    for row in rows:
        positive = math.sqrt(math.fsum((row["weighted"][k] - ideal[k]) ** 2 for k in WEIGHT_KEYS))
        negative = math.sqrt(math.fsum((row["weighted"][k] - anti_ideal[k]) ** 2 for k in WEIGHT_KEYS))
        row["distance_positive"] = positive
        row["distance_negative"] = negative
        row["score"] = negative / (positive + negative) if positive + negative else 0.5
    rows.sort(key=lambda row: (-round(row["score"], 12), row["external_id"]))
    for rank, row in enumerate(rows, 1):
        row["rank"] = rank
    return {
        "algorithm_version": ALGORITHM_VERSION,
        "rankings": rows,
        "top_five": rows[:5],
        "weights": weights,
        "norms": norms,
        "ideal": ideal,
        "anti_ideal": anti_ideal,
    }


def rank_bids(bids: list[dict], weight_percent: dict) -> dict:
    weights = weights_from_percent(weight_percent)
    eligible, excluded = [], []
    for bid in bids:
        if bid.get("failures"):
            excluded.append({"external_id": bid["contractor_id"], "reasons": bid["failures"]})
            continue
        selected_quality = [float(finite_decimal(x, "Selected quality")) for x in bid["selected_quality"]]
        selected_risk = [float(finite_decimal(x, "Selected risk")) for x in bid["selected_risk"]]
        if not selected_quality or not selected_risk:
            excluded.append({"external_id": bid["contractor_id"], "reasons": ["Selected offer evidence is missing"]})
            continue
        contractor_quality = float(finite_decimal(bid["contractor_quality"], "Contractor quality"))
        contractor_risk = float(finite_decimal(bid["contractor_risk"], "Contractor risk"))
        eligible.append(
            {
                "external_id": bid["contractor_id"],
                "bid_id": bid["bid_id"],
                "criteria": {
                    "cost": float(finite_decimal(bid["total"], "Bid total", positive=True)),
                    "quality": (contractor_quality + math.fsum(selected_quality) / len(selected_quality)) / 2,
                    "schedule": float(finite_decimal(bid["duration_days"], "Promised duration", positive=True)),
                    "risk": (contractor_risk + math.fsum(selected_risk) / len(selected_risk)) / 2,
                },
            }
        )
    ranked = _normalize(
        eligible, weights, {"cost": "cost", "quality": "benefit", "schedule": "cost", "risk": "cost"}
    )
    return {"algorithm_version": ALGORITHM_VERSION, "rankings": ranked, "excluded": excluded, "weights": weights}


def group_supplier_pairs(pairs: list[dict]) -> dict[str, list[dict]]:
    """One supplier group per contractor batch; preserve every unique line-offer pair."""
    grouped: dict[str, list[dict]] = {}
    seen = set()
    for pair in pairs:
        supplier = str(pair["supplier_id"])
        line = str(pair["line_id"])
        offer = str(pair["offer_id"])
        key = (line, offer)
        if key in seen:
            raise V2CalculationError("DUPLICATE_PAIR", "A supplier match may be requested only once per batch")
        seen.add(key)
        grouped.setdefault(supplier, []).append(pair)
    return {supplier: sorted(rows, key=lambda row: (str(row["line_id"]), str(row["offer_id"])))
            for supplier, rows in sorted(grouped.items())}
