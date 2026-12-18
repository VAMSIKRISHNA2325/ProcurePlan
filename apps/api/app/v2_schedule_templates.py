"""Versioned simulated ground-mounted solar activity template.

The 15 stages are a planning model, not a certified construction method.  A
selected BOM determines which specialist stages exist and the first stage in
which each material is needed.  The contractor can revise durations after the
engineering BOQ is approved.
"""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP

TEMPLATE_VERSION = "solar-ground-v2.1"
DEFAULT_ANNUAL_HOLDING_RATE = "0.15"
DEFAULT_STAGING_DAYS = 2
DEFAULT_SAFETY_DAYS = 3
DEFAULT_APPROVAL_DAYS = 2

# Weights are simulated calendar-day durations at the category minimum scale.
# Dependencies form a DAG with genuinely parallel civil/electrical work.
STAGES = (
    ("engineering", "Engineering and site assessment", 10, ()),
    ("procurement", "Procurement preparation", 5, ("engineering",)),
    ("site_clearance", "Site clearance", 6, ("engineering",)),
    ("land_prep", "Land preparation", 8, ("site_clearance",)),
    ("civil", "Civil foundation work", 20, ("land_prep", "procurement")),
    ("mounting", "Mounting structure installation", 13, ("civil", "procurement")),
    ("modules", "Solar module installation", 14, ("mounting", "procurement")),
    ("dc", "DC electrical installation", 12, ("modules", "procurement")),
    ("inverter", "Inverter installation", 9, ("civil", "procurement")),
    ("transformer_ac", "Transformer and AC electrical installation", 12, ("inverter", "civil", "procurement")),
    ("earthing", "Earthing and protection installation", 8, ("civil", "procurement")),
    ("monitoring", "Monitoring and SCADA installation", 7, ("transformer_ac", "procurement")),
    ("electrical_testing", "Electrical testing", 7, ("dc", "transformer_ac", "earthing", "monitoring")),
    ("final_inspection", "Final inspection", 4, ("electrical_testing",)),
    ("commissioning", "Commissioning", 5, ("final_inspection",)),
)

GROUP_STAGE = {
    "PV modules": "modules", "Inverters": "inverter", "Mounting": "mounting",
    "DC balance of system": "dc", "AC balance of system": "transformer_ac",
    "Transformers": "transformer_ac", "Grid interface": "transformer_ac",
    "Safety": "earthing", "Monitoring": "monitoring", "Tracker controls": "monitoring",
    "Agrivoltaic": "land_prep", "Maintenance": "commissioning",
}


def material_stage(line: dict) -> str:
    """Use a stable item ID for items whose broad catalog group spans stages."""
    item = line.get("item_id", "")
    if item == "EQ036":
        return "engineering"
    if item == "EQ035":
        return "electrical_testing"
    if item == "EQ042":
        return "site_clearance"
    if item in {"EQ025", "EQ038"}:
        return "site_clearance"
    if item in {"EQ026", "EQ040"}:
        return "land_prep"
    if item == "EQ027":
        return "dc"
    if item == "EQ034":
        return "electrical_testing"
    if item == "EQ041":
        return "final_inspection"
    if line.get("group_name") == "Civil":
        return "civil"
    if line.get("group_name") == "Services":
        return "electrical_testing"
    return GROUP_STAGE.get(line.get("group_name", ""), "commissioning")


def build_solar_activities(selected: list[dict], *, typical_min_days: int,
                           typical_max_days: int | None = None,
                           min_ac_mw: Decimal | str | None = None,
                           max_ac_mw: Decimal | str | None = None,
                           duration_factor: Decimal | str = "1", capacity_ac_mw: Decimal | str = "1",
                           staging_days: int = DEFAULT_STAGING_DAYS,
                           safety_days: int = DEFAULT_SAFETY_DAYS,
                           approval_days: int = DEFAULT_APPROVAL_DAYS) -> list[dict]:
    """Build a deterministic <=15 stage network from catalog annotated lines."""
    assigned: dict[str, list[dict]] = {}
    for line in selected:
        stage = material_stage(line)
        assigned.setdefault(stage, []).append({
            "id": str(line["line_id"]), "lead": int(line["lead_days"]),
            "staging": staging_days, "safety": safety_days, "approval": approval_days,
            "earliest_arrival": line.get("delivery_date"),
            "value_inr": str(line["line_total_inr"]),
        })
    # Baseline critical path is 99 calendar days in the full 15-stage model.
    # Interpolate the catalog's category duration range by project capacity,
    # then apply the awarded contractor's recorded duration factor.
    planning_days = Decimal(typical_min_days)
    if typical_max_days is not None and min_ac_mw is not None and max_ac_mw is not None:
        minimum, maximum = Decimal(str(min_ac_mw)), Decimal(str(max_ac_mw))
        if maximum > minimum:
            position = (Decimal(str(capacity_ac_mw)) - minimum) / (maximum - minimum)
            position = max(Decimal(0), min(Decimal(1), position))
            planning_days += position * Decimal(typical_max_days - typical_min_days)
    factor = Decimal(str(duration_factor)) * planning_days / Decimal(99)
    factor = max(Decimal("0.5"), factor)
    required = {"engineering", "procurement", "site_clearance", "land_prep",
                "electrical_testing", "final_inspection", "commissioning"} | set(assigned)
    # Installation of modules needs a structure, and a structure needs its
    # foundation. Other specialist stages are present only for matching BOM.
    if "modules" in required:
        required.add("mounting")
    if "mounting" in required or "inverter" in required or "transformer_ac" in required:
        required.add("civil")
    activities = []
    for identifier, name, base_days, predecessors in STAGES:
        if identifier not in required:
            continue
        duration = max(1, int((Decimal(base_days) * factor).quantize(Decimal("1"), rounding=ROUND_HALF_UP)))
        activities.append({"id": identifier, "name": name, "duration": duration,
                           "predecessors": [edge for edge in predecessors if edge in required],
                           "materials": assigned.get(identifier, [])})
    return activities
