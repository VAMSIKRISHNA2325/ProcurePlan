"""Calendar-day FS networks and procurement forecasts; commitments stay frozen."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP

from .common import DecisionError, day, decimal, json_safe, number, same_days, unique_ids


def _duration(value, field: str) -> int:
    if isinstance(value, bool):
        raise DecisionError("INVALID_DURATION", f"{field} must be a whole nonnegative calendar-day duration")
    result = number(value, field, minimum=0)
    if not result.is_integer():
        raise DecisionError("INVALID_DURATION", f"{field} must be a whole nonnegative calendar-day duration")
    return int(result)


def _add(value: date | int, days: int) -> date | int:
    try:
        return value + (timedelta(days=days) if isinstance(value, date) else days)
    except OverflowError:
        raise DecisionError(
            "DATE_OUT_OF_RANGE", "A schedule calculation exceeds the supported calendar date range"
        ) from None


def _difference(a: date | int, b: date | int) -> int:
    delta = a - b
    return delta.days if isinstance(delta, timedelta) else delta


def procurement_dates(early_start, staging=0, lead=0, safety=0, approval=0, as_of=None) -> dict:
    if as_of is None:
        raise DecisionError("AS_OF_REQUIRED", "Procurement slack requires an explicit reporting date")
    start, cutoff = same_days(early_start, as_of)
    staging, lead, safety, approval = [
        _duration(value, field)
        for value, field in ((staging, "staging"), (lead, "lead"), (safety, "safety"), (approval, "approval"))
    ]
    required = _add(start, -staging)
    release = _add(required, -lead - safety)
    initiation = _add(release, -approval)
    slack = _difference(initiation, cutoff)
    return json_safe(
        {
            "required_on_site": required,
            "latest_release": release,
            "latest_initiation": initiation,
            "latest_po_date": initiation,
            "slack": slack,
            "as_of": cutoff,
            "status": "OVERDUE" if slack < 0 else ("DUE_TODAY" if slack == 0 else "TIME_REMAINS"),
        }
    )


def estimated_holding_cost(value_inr, annual_rate, arrival, planned_consumption) -> dict:
    """Estimate storage between planned arrival and use; never infer actual consumption."""
    value = decimal(value_inr, "inventory value")
    rate = decimal(annual_rate, "annual holding rate")
    if rate > 1:
        raise DecisionError("INVALID_HOLDING_RATE", "Annual holding rate must be between zero and one")
    arrival_day, use_day = same_days(arrival, planned_consumption)
    holding_days = max(0, _difference(use_day, arrival_day))
    amount = (value * rate * Decimal(holding_days) / Decimal(365)).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    return {"holding_days": holding_days, "estimated_holding_cost_inr": str(amount),
            "actual_holding_cost_inr": None}


def delivery_variance_days(promised, actual) -> int:
    """Positive values mean a completed delivery was late against frozen terms."""
    promised_day, actual_day = same_days(promised, actual)
    return _difference(actual_day, promised_day)


def schedule_dag(
    activities: list[dict], project_start, as_of, target_completion=None, released_commitments: list[dict] | None = None,
    *, enforce_material_readiness: bool = False, annual_holding_rate: str | Decimal = "0.15",
) -> dict:
    unique_ids(activities)
    start, cutoff = same_days(project_start, as_of)
    target = None
    if target_completion is not None:
        target = same_days(project_start, target_completion)[1]
    projects = {str(a["project_id"]) for a in activities if a.get("project_id") is not None}
    if len(projects) > 1:
        raise DecisionError("CROSS_PROJECT_DEPENDENCY", "A schedule may contain activities from only one project")
    by_id = {str(activity["id"]): activity for activity in activities}
    incoming = {identifier: [] for identifier in by_id}
    outgoing = {identifier: [] for identifier in by_id}
    for identifier, activity in by_id.items():
        seen = set()
        for dependency in activity.get("predecessors", []):
            if isinstance(dependency, dict):
                predecessor = str(dependency.get("id", dependency.get("predecessor_id", "")))
                lag = _duration(dependency.get("lag", 0), "dependency lag")
                if dependency.get("type", "FS") != "FS":
                    raise DecisionError("UNSUPPORTED_DEPENDENCY", "Only finish-to-start dependencies are supported")
                if (
                    dependency.get("project_id") is not None
                    and projects
                    and str(dependency["project_id"]) not in projects
                ):
                    raise DecisionError("CROSS_PROJECT_DEPENDENCY", "Dependencies cannot cross projects")
            else:
                predecessor, lag = str(dependency), 0
            if predecessor not in by_id:
                raise DecisionError(
                    "MISSING_DEPENDENCY", f"Activity {identifier} has missing predecessor {predecessor}"
                )
            if predecessor in seen:
                raise DecisionError("DUPLICATE_DEPENDENCY", f"Activity {identifier} repeats predecessor {predecessor}")
            seen.add(predecessor)
            incoming[identifier].append((predecessor, lag))
            outgoing[predecessor].append(identifier)
    indegrees = {identifier: len(edges) for identifier, edges in incoming.items()}
    ready = sorted(identifier for identifier, degree in indegrees.items() if degree == 0)
    rows, computed, alerts, materials = [], {}, [], {}
    while ready:
        identifier = ready.pop(0)
        activity = by_id[identifier]
        earliest = max(start, cutoff) if enforce_material_readiness else start
        if activity.get("earliest_start") is not None:
            earliest = max(earliest, same_days(project_start, activity["earliest_start"])[1])
        for predecessor, lag in incoming[identifier]:
            earliest = max(earliest, _add(computed[predecessor]["early_finish"], lag))
        dependency_ready = earliest
        readiness_drivers = []
        candidate_dates = {}
        completed_on = (same_days(project_start, activity["completed_on"])[1]
                        if activity.get("completed_on") is not None else None)
        if enforce_material_readiness and completed_on is None:
            for material in activity.get("materials", []):
                staging = _duration(material.get("staging", 0), "staging")
                lead = _duration(material.get("lead", 0), "lead")
                safety = _duration(material.get("safety", 0), "safety")
                approval = _duration(material.get("approval", 0), "approval")
                first_arrival = cutoff if material.get("released") else _add(cutoff, approval + lead + safety)
                if material.get("earliest_arrival") is not None:
                    first_arrival = max(first_arrival, same_days(project_start, material["earliest_arrival"])[1])
                ready_on = _add(first_arrival, staging)
                baseline = procurement_dates(dependency_ready, staging, lead, safety, approval, cutoff)
                candidate_dates[str(material.get("id", ""))] = {
                    "unconstrained_latest_po_date": baseline["latest_po_date"],
                    "readiness_shift_days": max(0, _difference(ready_on, dependency_ready)),
                }
                if baseline["slack"] < 0 and not material.get("released"):
                    alerts.append({"code": "ORDER_DATE_PAST", "material_id": str(material.get("id", "")),
                                   "activity_id": identifier, "unconstrained_latest_po_date": baseline["latest_po_date"],
                                   "days_past": -baseline["slack"]})
                if ready_on > dependency_ready:
                    readiness_drivers.append({"material_id": str(material.get("id", "")),
                                              "ready_on": ready_on, "lead_days": lead})
                    alerts.append({"code": "MATERIAL_READINESS_SHIFT", "material_id": str(material.get("id", "")),
                                   "activity_id": identifier,
                                   "days_shifted": _difference(ready_on, dependency_ready)})
                earliest = max(earliest, ready_on)
        remaining_days = _duration(activity.get("remaining_duration", activity.get("duration", 0)),
                                   "remaining activity duration")
        if completed_on is not None:
            earliest = (same_days(project_start, activity["actual_start"])[1]
                        if activity.get("actual_start") is not None else completed_on)
            if earliest > completed_on:
                raise DecisionError("INVALID_ACTUAL_DATES", "Actual activity start follows completion")
            finish = completed_on
            remaining_days = 0
        else:
            finish = _add(earliest, remaining_days)
        row = {"id": identifier, "early_start": earliest, "early_finish": finish, "materials": [],
               "remaining_duration_days": remaining_days,
               "material_readiness_limited": earliest > dependency_ready,
               "readiness_drivers": readiness_drivers}
        for material in activity.get("materials", []):
            if not material.get("id"):
                raise DecisionError("INVALID_MATERIAL_ID", "Material links require a stable material ID")
            dates = procurement_dates(
                earliest,
                material.get("staging", 0),
                material.get("lead", 0),
                material.get("safety", 0),
                material.get("approval", 0),
                cutoff,
            )
            linked = {"id": str(material["id"]), "activity_id": identifier, **dates}
            if enforce_material_readiness:
                planned_arrival = (material.get("actual_arrival") if material.get("accepted_full")
                                   else dates["required_on_site"])
                linked.update({"material_need_date": earliest, "planned_delivery_date": planned_arrival,
                               "planned_order_date": material.get("released_on") or dates["latest_po_date"],
                               "supplier_lead_days": _duration(material.get("lead", 0), "lead"),
                               "quoted_delivery_date": material.get("earliest_arrival"),
                               "committed_delivery_date": material.get("committed_arrival"),
                               "forecast_delivery_date": material.get("earliest_arrival") if material.get("released") else None,
                               **candidate_dates.get(linked["id"], {})})
                if material.get("value_inr") is not None:
                    linked.update(estimated_holding_cost(material["value_inr"], annual_holding_rate,
                                                         planned_arrival, earliest))
            row["materials"].append(linked)
            if linked["slack"] < 0 and not material.get("released"):
                alerts.append(
                    {
                        "code": "PROCUREMENT_OVERDUE",
                        "material_id": linked["id"],
                        "activity_id": identifier,
                        "slack": linked["slack"],
                    }
                )
            previous = materials.get(linked["id"])
            if previous is None or day(linked["required_on_site"]) < day(previous["required_on_site"]):
                materials[linked["id"]] = linked
        rows.append(row)
        computed[identifier] = row
        for successor in outgoing[identifier]:
            indegrees[successor] -= 1
            if indegrees[successor] == 0:
                ready.append(successor)
                ready.sort()
    if len(rows) != len(activities):
        raise DecisionError("SCHEDULE_CYCLE", "Activity dependency graph contains a cycle")
    completion = max((row["early_finish"] for row in rows), default=start)
    # The backward pass exposes total float and the actual critical path.  A
    # material can be due before an activity starts even when that activity
    # itself has float; procurement dates remain tied to its early start.
    late = {}
    for row in reversed(rows):
        identifier = row["id"]
        late_finish = min(
            (_add(late[successor]["late_start"], -lag)
             for successor in outgoing[identifier]
             for predecessor, lag in incoming[successor] if predecessor == identifier),
            default=completion,
        )
        late_start = _add(late_finish, -row["remaining_duration_days"])
        late[identifier] = {"id": identifier, "late_finish": late_finish, "late_start": late_start,
                            "total_float_days": _difference(late_start, row["early_start"]),
                            "critical": late_start == row["early_start"]}
    target_late = {}
    if target is not None:
        for row in reversed(rows):
            identifier = row["id"]
            latest_finish = min(
                (_add(target_late[successor]["latest_start"], -lag)
                 for successor in outgoing[identifier]
                 for predecessor, lag in incoming[successor] if predecessor == identifier),
                default=target,
            )
            latest_start = _add(latest_finish, -row["remaining_duration_days"])
            target_late[identifier] = {"id": identifier, "latest_start": latest_start,
                                      "latest_finish": latest_finish,
                                      "target_float_days": _difference(latest_start, row["early_start"])}
    frozen = released_commitments or []
    for commitment in frozen:
        material_id = str(commitment.get("material_id", commitment.get("id", "")))
        if material_id in materials and commitment.get("promised_arrival") is not None:
            promised, required = same_days(commitment["promised_arrival"], materials[material_id]["required_on_site"])
            if promised > required:
                alerts.append(
                    {
                        "code": "COMMITTED_ARRIVAL_AFTER_REQUIREMENT",
                        "material_id": material_id,
                        "days_late": _difference(promised, required),
                    }
                )
    variance = _difference(completion, target) if target is not None else None
    causes = []
    if variance is not None and variance > 0:
        for row in rows:
            if late[row["id"]]["critical"]:
                causes.append({"activity_id": row["id"], "kind": "MATERIAL_READINESS" if row["material_readiness_limited"] else "ACTIVITY_PATH",
                               "material_ids": [driver["material_id"] for driver in row["readiness_drivers"]
                                                if driver["ready_on"] == row["early_start"]]})
        alerts.append({"code": "TARGET_INFEASIBLE", "days_late": variance,
                       "activity_ids": [cause["activity_id"] for cause in causes]})
    estimated_holding_total = sum(
        (Decimal(row.get("estimated_holding_cost_inr", "0")) for row in materials.values()),
        Decimal("0.00"),
    )
    return json_safe(
        {
            "activities": rows,
            "critical_path": [late[row["id"]] for row in rows],
            "material_requirements": [materials[k] for k in sorted(materials)],
            "estimated_holding_cost_total_inr": estimated_holding_total,
            "completion_date": completion,
            "target_completion": target,
            "target_variance": variance,
            "target_backward": [target_late[row["id"]] for row in rows] if target is not None else [],
            "target_feasible": variance <= 0 if variance is not None else None,
            "available_buffer_days": max(0, -variance) if variance is not None else None,
            "expected_delay_days": max(0, variance) if variance is not None else None,
            "forecast_completion_date": completion,
            "delay_causes": causes,
            "as_of": cutoff,
            "alerts": alerts,
            "released_commitments": frozen,
        }
    )
