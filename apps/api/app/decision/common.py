"""Shared pure validators and reproducible decision evidence."""

from __future__ import annotations

import hashlib
import json
import math
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any

ALGORITHM_VERSION = "procureplan-1"
TOLERANCE = 1e-9


class DecisionError(ValueError):
    def __init__(self, code: str, message: str, details: Any = None):
        super().__init__(message)
        self.code, self.message, self.details = code, message, details


def number(value: Any, field: str, *, minimum: float | None = None) -> float:
    try:
        result = float(value)
    except (ValueError, TypeError, OverflowError):
        raise DecisionError("INVALID_NUMBER", f"{field} must be a finite number") from None
    if not math.isfinite(result) or (minimum is not None and result < minimum):
        raise DecisionError("INVALID_NUMBER", f"{field} must be finite and at least {minimum}")
    return result


def decimal(value: Any, field: str, *, positive: bool = False) -> Decimal:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        raise DecisionError("INVALID_DECIMAL", f"{field} must be a finite decimal") from None
    if not result.is_finite() or result < 0 or (positive and result <= 0):
        raise DecisionError("INVALID_DECIMAL", f"{field} must be {'positive' if positive else 'nonnegative'}")
    return result


def money(value: Any, field: str, *, positive: bool = False) -> Decimal:
    try:
        return decimal(value, field, positive=positive).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except InvalidOperation:
        raise DecisionError("INVALID_DECIMAL", f"{field} exceeds supported monetary precision") from None


def procurement_budget(project_budget, fee=0, works=0, contingency=0, other_commitments=0) -> dict:
    """Final commitments replace provisional materials, which are not a deduction."""
    amounts = {
        key: money(value, key)
        for key, value in (
            ("project_budget", project_budget),
            ("fee", fee),
            ("works", works),
            ("contingency", contingency),
            ("other_commitments", other_commitments),
        )
    }
    remaining = amounts["project_budget"] - sum((amounts[k] for k in amounts if k != "project_budget"), Decimal("0.00"))
    return json_safe(
        {
            **amounts,
            "available_procurement_budget": remaining,
            "overcommitted": remaining < 0,
            "disclosure": "Provisional materials are replaced by final commitments and are not counted twice",
        }
    )


def normalized_weights(weights: list[Any], *, normalize: bool = False) -> list[float]:
    values = [number(w, "weight", minimum=0) for w in weights]
    total = math.fsum(values)
    if not values or total <= 0 or not math.isfinite(total):
        raise DecisionError("INVALID_WEIGHTS", "Weights must have a positive finite total")
    if not normalize and abs(total - 1) > TOLERANCE:
        raise DecisionError("INVALID_WEIGHTS", "Weights must sum to one")
    return [w / total for w in values]


def unique_ids(items: list[dict], field: str = "id") -> list[str]:
    ids = [str(item.get(field, "")) for item in items]
    if any(not identifier for identifier in ids) or len(set(ids)) != len(ids):
        raise DecisionError("INVALID_IDS", f"Every {field} must be present and unique")
    return ids


def json_safe(value: Any) -> Any:
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(k): json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(v) for v in value]
    if isinstance(value, float) and not math.isfinite(value):
        raise DecisionError("NONFINITE_RESULT", "A calculation produced a nonfinite result")
    return value


def snapshot_hash(payload: Any, source_ids: Any = None, algorithm: str = ALGORITHM_VERSION) -> str:
    canonical = json.dumps(
        json_safe({"algorithm": algorithm, "source_ids": source_ids or [], "inputs": payload}),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def replay_matches(expected: Any, actual: Any, tolerance: float = TOLERANCE) -> bool:
    """Decimal strings stay exact; only actual float evidence uses tolerance."""
    if isinstance(expected, dict) and isinstance(actual, dict):
        return expected.keys() == actual.keys() and all(
            replay_matches(expected[k], actual[k], tolerance) for k in expected
        )
    if isinstance(expected, (list, tuple)) and isinstance(actual, (list, tuple)):
        return len(expected) == len(actual) and all(replay_matches(x, y, tolerance) for x, y in zip(expected, actual))
    if isinstance(expected, float) or isinstance(actual, float):
        if isinstance(expected, bool) or isinstance(actual, bool):
            return expected == actual
        try:
            return (
                math.isfinite(float(expected))
                and math.isfinite(float(actual))
                and abs(float(expected) - float(actual)) <= tolerance
            )
        except (ValueError, TypeError):
            return False
    return expected == actual


def rank_rows(rows: list[dict], score_key: str) -> list[dict]:
    """Competition ranks share ties; stable IDs order their presentation only."""
    rows = sorted(rows, key=lambda row: (-row[score_key], str(row["id"])))
    groups: list[list[dict]] = []
    for row in rows:
        if not groups or abs(row[score_key] - groups[-1][0][score_key]) > TOLERANCE:
            groups.append([])
        groups[-1].append(row)
    rank = 1
    result = []
    for group in groups:
        for row in sorted(group, key=lambda value: str(value["id"])):
            result.append({**row, "rank": rank, "tied": len(group) > 1})
        rank += len(group)
    return result


def day(value: Any) -> date | int:
    if isinstance(value, datetime):
        raise DecisionError("INVALID_DATE", "Schedule dates must be dates, not timestamps")
    if isinstance(value, date) or (isinstance(value, int) and not isinstance(value, bool)):
        return value
    try:
        return date.fromisoformat(str(value))
    except (TypeError, ValueError):
        raise DecisionError("INVALID_DATE", "Expected an ISO date or integer calendar-day offset") from None


def same_days(*values: Any) -> list[date | int]:
    result = [day(value) for value in values]
    if len({type(value) for value in result}) != 1:
        raise DecisionError("MIXED_DATES", "Calendar dates and integer offsets cannot be mixed")
    return result
