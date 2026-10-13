"""Customer-constrained local AHP with independently calculated eigen consistency."""

from __future__ import annotations

import numpy as np

from .common import DecisionError, TOLERANCE, json_safe, normalized_weights, number

RI = {1: 0, 2: 0, 3: 0.58, 4: 0.90, 5: 1.12, 6: 1.24, 7: 1.32}
CUSTOMER_GROUPS = ("cost", "quality", "schedule", "risk", "experience")


def customer_mapping(priorities: dict, approved: bool = True, version: int = 1) -> dict:
    if set(priorities) - set(CUSTOMER_GROUPS):
        raise DecisionError("UNKNOWN_GROUP", "Customer priorities contain an unknown strategic group")
    customer = dict(
        zip(CUSTOMER_GROUPS, normalized_weights([priorities.get(k, 0) for k in CUSTOMER_GROUPS], normalize=True))
    )
    supplier_total = sum(customer[k] for k in CUSTOMER_GROUPS[:-1])
    if supplier_total <= 0:
        raise DecisionError("EXPERIENCE_ONLY", "Experience-only priorities cannot define supplier preferences")
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        raise DecisionError("INVALID_VERSION", "Mapping version must be a positive integer")
    return {
        "customer_weights": customer,
        "supplier_weights": {k: customer[k] / supplier_total for k in CUSTOMER_GROUPS[:-1]},
        "omitted_group": "experience",
        "approved": bool(approved),
        "version": version,
        "disclosure": "Supplier priorities omit experience and renormalize the remaining four customer groups.",
    }


def ahp_consistency_acceptable(cr: float | None) -> bool:
    return cr is None or number(cr, "CR", minimum=0) <= 0.10


def local_ahp(matrix: list[list]) -> dict:
    try:
        a = np.asarray(matrix, dtype=np.float64)
    except (TypeError, ValueError):
        raise DecisionError("INVALID_MATRIX", "AHP comparisons must form a complete square numeric matrix") from None
    if a.ndim != 2 or a.shape[0] != a.shape[1] or a.shape[0] not in RI:
        raise DecisionError("INVALID_MATRIX", "AHP requires one to seven local criteria and a complete square matrix")
    n = a.shape[0]
    if not np.isfinite(a).all() or (a <= 0).any():
        raise DecisionError("INVALID_COMPARISON", "AHP comparisons must be finite and positive")
    if not np.allclose(np.diag(a), 1, atol=TOLERANCE, rtol=0):
        raise DecisionError("INVALID_DIAGONAL", "AHP diagonal comparisons must equal one")
    if not np.allclose(a * a.T, 1, atol=TOLERANCE, rtol=0):
        raise DecisionError("NONRECIPROCAL", "AHP comparisons must be reciprocal")
    scale = np.array(list(range(1, 10)) + [1 / i for i in range(2, 10)])
    if (np.min(np.abs(a[:, :, None] - scale), axis=2) > TOLERANCE).any():
        raise DecisionError("INVALID_SAATY_SCALE", "AHP comparisons must use Saaty's 1–9 scale or reciprocals")
    gm = np.exp(np.mean(np.log(a), axis=1))
    weights = gm / np.sum(gm)
    eigenvalues = np.linalg.eigvals(a)
    dominant = eigenvalues[np.argmax(eigenvalues.real)]
    if abs(dominant.imag) > TOLERANCE:
        raise DecisionError("INVALID_EIGENVALUE", "AHP dominant eigenvalue is unexpectedly complex")
    lambda_max = float(dominant.real)
    ci = max(0.0, (lambda_max - n) / (n - 1)) if n > 2 else None
    cr = ci / RI[n] if n > 2 else None
    acceptable = ahp_consistency_acceptable(cr)
    return {
        "matrix": a.tolist(),
        "geometric_means": gm.tolist(),
        "weights": weights.tolist(),
        "lambda_max": lambda_max,
        "ci": ci,
        "cr": cr,
        "ri": RI[n],
        "acceptable": acceptable,
        "consistency": "N/A" if n <= 2 else ("ACCEPTABLE" if acceptable else "REVISE"),
    }


def global_weights(group_weights: dict, groups: dict | list[dict]) -> dict:
    if set(group_weights) - set(CUSTOMER_GROUPS[:-1]):
        raise DecisionError("UNKNOWN_GROUP", "Supplier AHP permits cost, quality, schedule and risk strategic groups")
    if isinstance(groups, list):
        if len({str(g.get("id")) for g in groups}) != len(groups):
            raise DecisionError("DUPLICATE_GROUP", "AHP group IDs must be unique")
        groups = {
            str(g["id"]): {"criteria": g.get("criterion_ids", g.get("criteria", [])), "matrix": g["matrix"]}
            for g in groups
        }
    if set(group_weights) != set(groups):
        raise DecisionError("GROUP_MISMATCH", "Local AHP must preserve every customer supplier strategic group")
    names = list(group_weights)
    strategic = dict(zip(names, normalized_weights([group_weights[k] for k in names])))
    weights, diagnostics = {}, {}
    for group in names:
        definition = groups[group]
        ids = definition.get("criteria", definition.get("criterion_ids", []))
        if (
            not ids
            or any(not isinstance(identifier, str) or not identifier for identifier in ids)
            or len(set(ids)) != len(ids)
            or any(identifier in weights for identifier in ids)
        ):
            raise DecisionError("DUPLICATE_CRITERION", "Leaf criterion IDs must be present and globally unique")
        result = local_ahp(definition["matrix"])
        if len(ids) != len(result["weights"]):
            raise DecisionError("CRITERIA_MATRIX_MISMATCH", "Each leaf criterion needs one matrix row")
        diagnostics[group] = {**result, "criterion_ids": ids, "group_weight": strategic[group]}
        weights.update({identifier: strategic[group] * local for identifier, local in zip(ids, result["weights"])})
    return json_safe(
        {
            "weights": weights,
            "groups": diagnostics,
            "group_weights": strategic,
            "acceptable": all(result["acceptable"] for result in diagnostics.values()),
        }
    )
