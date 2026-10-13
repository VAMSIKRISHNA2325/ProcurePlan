"""Evidence-based delivery cohorts, price accuracy and illustrative reliability."""

from __future__ import annotations

import math
from decimal import Decimal, InvalidOperation

from .common import (
    DecisionError,
    day,
    decimal,
    json_safe,
    normalized_weights,
    number,
    same_days,
    snapshot_hash,
    unique_ids,
)

RELIABILITY_WEIGHTS = {"otd": 0.35, "qar": 0.30, "price_accuracy": 0.15, "service": 0.10, "rating": 0.10}


def price_accuracy(quoted, final) -> dict:
    try:
        quoted_value = Decimal(str(quoted))
    except (InvalidOperation, ValueError, TypeError):
        raise DecisionError("INVALID_DECIMAL", "Quoted price must be a finite decimal") from None
    if not quoted_value.is_finite():
        raise DecisionError("INVALID_DECIMAL", "Quoted price must be a finite decimal")
    final_value = decimal(final, "final price")
    if quoted_value <= 0:
        return {
            "raw": None,
            "bounded": None,
            "available": False,
            "disclosure": "Nonpositive quoted cost has no price accuracy denominator",
        }
    raw = Decimal(100) * (1 - abs(final_value - quoted_value) / quoted_value)
    bounded = max(Decimal(0), min(Decimal(100), raw))
    return {
        "raw": number(raw, "raw price accuracy"),
        "bounded": float(bounded),
        "available": True,
        "disclosure": "Raw price accuracy is preserved; reliability input is bounded to 0–100",
    }


def reliability_index(components: dict, weights: dict | None = None) -> dict:
    weights = weights or RELIABILITY_WEIGHTS
    identifiers = list(weights)
    normalized = dict(zip(identifiers, normalized_weights([weights[k] for k in identifiers])))
    missing, bounded, raw = [], {}, {}
    for identifier in identifiers:
        value = components.get(identifier)
        if isinstance(value, dict):
            value = value.get("raw")
        if value is None:
            missing.append(identifier)
        else:
            raw[identifier] = number(value, identifier)
            bounded[identifier] = max(0.0, min(100.0, raw[identifier]))
    complete = not missing
    return {
        "value": math.fsum(normalized[k] * bounded[k] for k in identifiers) if complete else None,
        "complete": complete,
        "missing": missing,
        "weights": normalized,
        "raw_components": raw,
        "bounded_components": bounded,
        "illustrative": True,
        "disclosure": "PRD illustrative reliability weights require study validation; components are bounded to 0–100",
    }


def delivery_kpis(tranches: list[dict], receipts: list[dict], as_of) -> dict:
    unique_ids(tranches)
    cutoff = day(as_of)
    commitments = {str(t["id"]): t for t in tranches}
    quantities = {
        identifier: decimal(t["quantity"], "planned tranche quantity", positive=True)
        for identifier, t in commitments.items()
    }
    due_dates = {identifier: same_days(cutoff, t["due_date"])[1] for identifier, t in commitments.items()}
    original = {identifier: Decimal(0) for identifier in commitments}
    on_time = {identifier: Decimal(0) for identifier in commitments}
    seen, evidence = {}, []
    receipt_by_id = {str(r.get("id")): r for r in receipts}
    replacement_received = {}
    received = accepted = rejected = pending = finalized_received = replacement_accepted = Decimal(0)
    for receipt in receipts:
        if not receipt.get("id"):
            raise DecisionError("INVALID_RECEIPT_ID", "Receipt evidence requires a stable ID")
        identifier, content_hash = str(receipt["id"]), snapshot_hash(receipt)
        if identifier in seen:
            if seen[identifier] != content_hash:
                raise DecisionError("RECEIPT_ID_CONFLICT", "Duplicate receipt ID contains conflicting evidence")
            continue
        seen[identifier] = content_hash
        tranche = str(receipt["tranche_id"])
        if tranche not in commitments:
            raise DecisionError("UNKNOWN_TRANCHE", "Receipt must reference a planned delivery tranche")
        receipt_date = same_days(cutoff, receipt["received_date"])[1]
        if receipt_date > cutoff:
            continue
        quantity = decimal(receipt["quantity"], "received quantity", positive=True)
        a = decimal(receipt.get("accepted", 0), "accepted quantity")
        r = decimal(receipt.get("rejected", 0), "rejected quantity")
        if a + r > quantity:
            raise DecisionError("INSPECTION_OVERFLOW", "Accepted plus rejected quantities exceed physical receipt")
        is_finalized = bool(receipt.get("inspection_finalized", False))
        if is_finalized and a + r != quantity:
            raise DecisionError("INCOMPLETE_INSPECTION", "A finalized inspection must reconcile its entire receipt")
        received += quantity
        accepted += a
        rejected += r
        pending += quantity - a - r
        if is_finalized:
            finalized_received += quantity
        if receipt.get("replacement_for"):
            source_id = str(receipt["replacement_for"])
            source = receipt_by_id.get(source_id)
            if not source or source_id == identifier or str(source["tranche_id"]) != tranche:
                raise DecisionError(
                    "INVALID_REPLACEMENT_SOURCE",
                    "Replacement receipts must reference another rejected receipt in the same tranche",
                )
            source_date = same_days(cutoff, source["received_date"])[1]
            if source_date > receipt_date or not source.get("inspection_finalized", False):
                raise DecisionError(
                    "INVALID_REPLACEMENT_SOURCE",
                    "Replacement source must precede replacement and have finalized inspection",
                )
            replacement_received[source_id] = replacement_received.get(source_id, Decimal(0)) + quantity
            if replacement_received[source_id] > decimal(
                source.get("rejected", 0), "replacement source rejected quantity"
            ):
                raise DecisionError(
                    "REPLACEMENT_OVER_RECEIPT",
                    "Replacement receipts exceed their separate rejected-quantity obligation",
                )
            replacement_accepted += a
        else:
            original[tranche] += quantity
            if receipt_date <= due_dates[tranche]:
                on_time[tranche] += quantity
            if original[tranche] > quantities[tranche]:
                raise DecisionError("OVER_RECEIPT", "Original receipt quantity exceeds the planned tranche")
        evidence.append(receipt)
    due = [identifier for identifier in commitments if due_dates[identifier] <= cutoff]
    completed = sum(on_time[identifier] >= quantities[identifier] for identifier in due)
    total_due_quantity = sum((quantities[identifier] for identifier in due), Decimal(0))
    on_time_quantity = sum((min(on_time[identifier], quantities[identifier]) for identifier in due), Decimal(0))
    # QAR includes accepted quantities only from finalized receipt cohorts.
    finalized_accepted = sum(
        (decimal(r.get("accepted", 0), "accepted quantity") for r in evidence if r.get("inspection_finalized", False)),
        Decimal(0),
    )
    result = {
        "as_of": cutoff,
        "received": received,
        "accepted": accepted,
        "rejected": rejected,
        "pending": pending,
        "original_outstanding": sum((quantities[k] - original[k] for k in commitments), Decimal(0)),
        "replacement_obligation": max(Decimal(0), rejected - replacement_accepted),
        "otd": 100 * completed / len(due) if due else None,
        "quantity_otd": float(100 * on_time_quantity / total_due_quantity) if total_due_quantity else None,
        "qar": float(100 * finalized_accepted / finalized_received) if finalized_received else None,
        "samples": {
            "due_tranches": len(due),
            "on_time_tranches": completed,
            "receipts": len(evidence),
            "finalized_receipts": sum(bool(r.get("inspection_finalized", False)) for r in evidence),
        },
        "finalized_received": finalized_received,
        "finalized_accepted": finalized_accepted,
        "evidence_ids": sorted(str(r["id"]) for r in evidence),
    }
    return json_safe(result)
