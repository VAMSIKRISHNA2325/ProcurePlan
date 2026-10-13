"""Calendar-day FS networks and procurement forecasts; commitments stay frozen."""

from __future__ import annotations

from datetime import date, timedelta

from .common import DecisionError, day, json_safe, number, same_days, unique_ids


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


def schedule_dag(
    activities: list[dict], project_start, as_of, target_completion=None, released_commitments: list[dict] | None = None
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
        earliest = start
        if activity.get("earliest_start") is not None:
            earliest = max(earliest, same_days(project_start, activity["earliest_start"])[1])
        for predecessor, lag in incoming[identifier]:
            earliest = max(earliest, _add(computed[predecessor]["early_finish"], lag))
        finish = _add(earliest, _duration(activity.get("duration", 0), "activity duration"))
        row = {"id": identifier, "early_start": earliest, "early_finish": finish, "materials": []}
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
            row["materials"].append(linked)
            if linked["slack"] < 0:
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
    return json_safe(
        {
            "activities": rows,
            "material_requirements": [materials[k] for k in sorted(materials)],
            "completion_date": completion,
            "target_completion": target,
            "target_variance": _difference(completion, target) if target is not None else None,
            "as_of": cutoff,
            "alerts": alerts,
            "released_commitments": frozen,
        }
    )
