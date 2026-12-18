"""Validate and idempotently import the simulated V2 directory/catalog.

The CSVs are canonical. Sample briefs and expected results are checked but are
not imported as transactions. Never use this command on a production database.
"""

from __future__ import annotations

import argparse
import csv
from decimal import Decimal, InvalidOperation
import hashlib
import json
import os
from pathlib import Path
import sys
from urllib.parse import urlsplit
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import select

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps/api"))
from app.core.config import settings  # noqa: E402
from app.core.db import SessionLocal  # noqa: E402
from app.core.security import password_hasher  # noqa: E402
from app.models import (  # noqa: E402
    Membership,
    Organization,
    Profile,
    User,
    V2BomRule,
    V2Category,
    V2ContractorCapability,
    V2Equipment,
    V2SupplierOffer,
)
from app.v2_calculations import BOM_BASES, generate_bom, weights_from_percent  # noqa: E402

DEFAULT_PACK = ROOT / "fixtures" / "v2_demo"
UNITS = {"each", "set", "m", "m2", "pair", "lot"}
ROLES = {"customer", "contractor", "supplier", "observer"}


class PackError(ValueError):
    pass


def stable_id(kind: str, external_key: str) -> str:
    return str(uuid5(NAMESPACE_URL, f"procureplan-solar-v2/{kind}/{external_key}"))


def fail(message: str) -> None:
    raise PackError(message)


def number(value, label, *, positive=False, maximum=None) -> Decimal:
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        fail(f"{label} must be a finite decimal")
    if not parsed.is_finite() or (parsed <= 0 if positive else parsed < 0):
        fail(f"{label} must be {'positive' if positive else 'nonnegative'}")
    if maximum is not None and parsed > Decimal(str(maximum)):
        fail(f"{label} exceeds its allowed maximum")
    return parsed


def flag(value, label) -> bool:
    if value == "True":
        return True
    if value == "False":
        return False
    fail(f"{label} must be the explicit True or False string")


def unique(rows, field, table):
    values = [row[field] for row in rows]
    if any(not value.strip() for value in values) or len(values) != len(set(values)):
        fail(f"{table}.{field} contains a blank or duplicate stable key")
    return set(values)


def load_pack(pack: Path) -> dict[str, list[dict]]:
    base = pack.resolve()
    if not base.is_dir():
        fail("V2 demo data directory is missing; restore fixtures/v2_demo or pass --pack PATH")
    manifest = json.loads((base / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("schema_version") != "procureplan-demo-v2.1" or manifest.get("simulated") is not True:
        fail("Unsupported or non-simulated V2 manifest")
    tables = {}
    for name, meta in manifest["tables"].items():
        path = (base / meta["file"]).resolve()
        if not path.is_relative_to(base) or not path.is_file():
            fail(f"{name}: manifest file path is missing or outside the demo data directory")
        if hashlib.sha256(path.read_bytes()).hexdigest() != meta["sha256"]:
            fail(f"{name}: SHA-256 differs from the supplied manifest")
        with path.open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            if reader.fieldnames != meta["columns"]:
                fail(f"{name}: CSV columns differ from the supplied manifest")
            rows = list(reader)
        if len(rows) != meta["rows"] or any(None in row for row in rows):
            fail(f"{name}: CSV row count or shape differs from the supplied manifest")
        tables[name] = rows
    validate_pack(tables)
    return tables


def validate_pack(data: dict[str, list[dict]]) -> None:
    categories = {r["category_id"]: r for r in data["categories"]}
    equipment = {r["item_id"]: r for r in data["equipment"]}
    customers = {r["customer_id"]: r for r in data["customers"]}
    contractors = {r["contractor_id"]: r for r in data["contractors"]}
    suppliers = {r["supplier_id"]: r for r in data["suppliers"]}
    unique(data["categories"], "category_id", "categories")
    unique(data["equipment"], "item_id", "equipment")
    unique(data["customers"], "customer_id", "customers")
    unique(data["contractors"], "contractor_id", "contractors")
    unique(data["suppliers"], "supplier_id", "suppliers")
    unique(data["demo_credentials"], "user_id", "demo_credentials")
    unique(data["demo_credentials"], "org_id", "demo_credentials")
    emails = [row["email"].strip().casefold() for row in data["demo_credentials"]]
    if len(set(emails)) != len(emails) or any(not email.endswith("@example.test") for email in emails):
        fail("Demo credential emails must be unique synthetic example.test addresses")
    counts = {role: sum(row["role"] == role for row in data["demo_credentials"]) for role in ROLES}
    if counts != {"customer": 10, "contractor": 25, "supplier": 48, "observer": 1}:
        fail("Demo credential role counts differ from the supplied 84-account inventory")
    expected_orgs = {**{k: v["org_id"] for k, v in customers.items()},
                     **{k: v["org_id"] for k, v in contractors.items()},
                     **{k: v["org_id"] for k, v in suppliers.items()}}
    for row in data["demo_credentials"]:
        if row["role"] not in ROLES or not flag(row["simulated"], "demo_credentials.simulated"):
            fail("All demo credentials must have a supported simulated role")
        if row["role"] != "observer" and expected_orgs.get(row["user_id"]) != row["org_id"]:
            fail("A credential does not match its directory organization")
        if len(row["demo_password"]) < 12:
            fail("A private demo password is too short")
    for row in data["categories"]:
        if not flag(row["simulated"], "categories.simulated"):
            fail("Category is not simulated")
        low = number(row["min_ac_mw"], "Category min AC", positive=True)
        high = number(row["max_ac_mw"], "Category max AC", positive=True)
        if high < low:
            fail("Category capacity range is inverted")
        for field in ("default_dc_ac_ratio", "planning_acres_per_mw_ac", "inverter_kw", "transformer_mva"):
            number(row[field], f"Category {field}", positive=True)
        if int(row["typical_min_days"]) <= 0 or int(row["typical_max_days"]) < int(row["typical_min_days"]):
            fail("Category duration range is invalid")
        if row["mount_type"] not in {"FIXED", "TRACKER", "ELEVATED"}:
            fail("Unsupported category mounting type")
    for row in data["equipment"]:
        if row["unit"] not in UNITS or not row["specification"].strip():
            fail("Catalog equipment has an invalid unit or missing specification")
        number(row["indicative_base_landed_inr"], "Equipment indicative price")
        if not flag(row["simulated"], "equipment.simulated"):
            fail("Equipment is not simulated")
    rule_keys = set()
    for row in data["bom_rules"]:
        key = (row["category_id"], row["item_id"])
        if key in rule_keys or key[0] not in categories or key[1] not in equipment:
            fail("BOM rule has a duplicate or invalid category/equipment reference")
        rule_keys.add(key)
        if row["quantity_basis"] not in BOM_BASES or row["rounding"] != "CEIL":
            fail("BOM rule has an unsupported quantity expression or rounding mode")
        number(row["multiplier"], "BOM rule multiplier", positive=True)
        for field in ("default_include", "optional", "simulated"):
            flag(row[field], f"bom_rules.{field}")
    capability_keys = set()
    for row in data["contractor_categories"]:
        key = (row["contractor_id"], row["category_id"])
        if key in capability_keys or key[0] not in contractors or key[1] not in categories:
            fail("Contractor capability has a duplicate or invalid reference")
        capability_keys.add(key)
        minimum = number(row["min_project_ac_mw"], "Contractor min AC")
        maximum = number(row["max_project_ac_mw"], "Contractor max AC")
        if maximum < minimum:
            fail("Contractor category capacity range is inverted")
        for field in ("category_expertise_100",):
            number(row[field], field, maximum=100)
        for field in ("category_cost_index", "duration_factor"):
            number(row[field], field, positive=True)
        number(row["similar_project_count"], "Similar project count")
        flag(row["simulated"], "contractor_categories.simulated")
    history_keys = unique(data["contractor_history"], "history_id", "contractor_history")
    if not history_keys:
        fail("Contractor history is missing")
    for row in data["contractor_history"]:
        if (row["contractor_id"], row["category_id"]) not in capability_keys:
            fail("Contractor history references an unsupported capability")
        for field in ("feedback_score_100", "on_time_pct"):
            number(row[field], field, maximum=100)
        number(row["completed_similar_projects"], "Completed comparable projects")
        flag(row["simulated"], "contractor_history.simulated")
    region_keys = set()
    for row in data["contractor_regions"]:
        key = (row["contractor_id"], row["region"])
        if key in region_keys or key[0] not in contractors or not key[1].strip():
            fail("Contractor region has a duplicate or invalid reference")
        region_keys.add(key)
        flag(row["serviceable"], "contractor_regions.serviceable")
        flag(row["simulated"], "contractor_regions.simulated")
    for row in data["contractors"]:
        capacity = number(row["capacity_mw"], "Contractor capacity", positive=True)
        if number(row["committed_mw"], "Seeded contractor commitment") > capacity:
            fail("Seeded contractor commitment exceeds capacity")
        for field in ("quality_score_100", "on_time_pct"):
            number(row[field], field, maximum=100)
        number(row["risk_score_1_to_5"], "Contractor risk", positive=True, maximum=5)
        number(row["base_cost_index"], "Contractor base cost index", positive=True)
        if row["verification_status"] not in {"verified", "unverified"}:
            fail("Unsupported contractor verification state")
        flag(row["simulated"], "contractors.simulated")
    for row in data["suppliers"]:
        for field in ("quality_score_100", "on_time_pct"):
            number(row[field], field, maximum=100)
        number(row["risk_score_1_to_5"], "Supplier risk", positive=True, maximum=5)
        if row["verification_status"] not in {"verified", "unverified"}:
            fail("Unsupported supplier verification state")
        flag(row["simulated"], "suppliers.simulated")
    offer_ids = unique(data["supplier_catalog"], "offer_id", "supplier_catalog")
    if not offer_ids:
        fail("Supplier catalog is empty")
    coverage = {item_id: set() for item_id in equipment}
    for row in data["supplier_catalog"]:
        if row["supplier_id"] not in suppliers or row["item_id"] not in equipment:
            fail("Supplier offer references an unknown supplier or SKU")
        if row["unit"] != equipment[row["item_id"]]["unit"]:
            fail("Supplier offer unit differs from its equipment SKU")
        if not row["specification"].strip() or not row["demo_model"].strip():
            fail("Supplier offer lacks model or specification evidence")
        for field in ("indicative_landed_unit_inr", "available_quantity", "lead_days"):
            number(row[field], f"Offer {field}")
        number(row["quality_score_100"], "Offer quality", maximum=100)
        number(row["risk_score_1_to_5"], "Offer risk", positive=True, maximum=5)
        flag(row["technically_compliant"], "supplier_catalog.technically_compliant")
        flag(row["simulated"], "supplier_catalog.simulated")
        if row["coverage"] != "all_demo_regions":
            fail("Unsupported supplier coverage descriptor")
        coverage[row["item_id"]].add(row["supplier_id"])
    if any(len(suppliers_for_sku) < 10 for suppliers_for_sku in coverage.values()):
        fail("A catalog SKU has fewer than ten distinct supplier organizations")
    if any(item_id not in coverage or not coverage[item_id] for _, item_id in rule_keys):
        fail("A BOM rule has no catalog supplier coverage")
    project_ids = unique(data["sample_projects"], "project_id", "sample_projects")
    expected = {(r["project_id"], r["item_id"]): r for r in data["sample_bom_expected"]}
    if len(expected) != len(data["sample_bom_expected"]):
        fail("Expected BOM fixture has duplicate project/SKU keys")
    generated_count = 0
    for row in data["sample_projects"]:
        if row["customer_id"] not in customers or row["category_id"] not in categories:
            fail("Sample project references an unknown customer or category")
        if not row["region"].strip():
            fail("Sample project has no region")
        for field in ("ac_mw", "dc_ac_ratio", "site_acres", "budget_max_inr", "target_duration_days",
                      "tender_response_days", "supplier_response_days"):
            number(row[field], f"Sample {field}", positive=True)
        if number(row["budget_min_inr"], "Sample minimum budget") > number(
            row["budget_max_inr"], "Sample maximum budget", positive=True
        ):
            fail("Sample budget range is inverted")
        weights_from_percent({key: row[f"{key}_weight_pct"] for key in ("cost", "quality", "schedule", "risk")})
        flag(row["simulated"], "sample_projects.simulated")
        bom = generate_bom(
            categories[row["category_id"]], data["bom_rules"], equipment,
            ac_mw=row["ac_mw"], dc_ac_ratio=row["dc_ac_ratio"], site_acres=row["site_acres"],
            include_water=flag(row["include_water_option"], "include_water_option"),
            include_rental=flag(row["include_rental_option"], "include_rental_option"),
        )
        generated_count += len(bom["lines"])
        fixture = {sku: item for (project_id, sku), item in expected.items() if project_id == row["project_id"]}
        if {line["item_id"] for line in bom["lines"]} != set(fixture):
            fail("Sample BOM item coverage differs from generated rules")
        for line in bom["lines"]:
            recorded = fixture[line["item_id"]]
            if line["unit"] != recorded["unit"] or Decimal(line["quantity"]) != Decimal(
                recorded["expected_quantity"]
            ) or Decimal(line["estimated_line_total_inr"]) != Decimal(recorded["indicative_line_total_inr"]):
                fail("Sample BOM quantity or total differs from the independent fixture")
    if generated_count != len(data["sample_bom_expected"]) or generated_count != 329:
        fail("Sample BOM total is not the expected 329 lines")
    for name, fields in {
        "expected_contractor_ranking": ("project_id", "contractor_id"),
        "expected_supplier_ranking": ("project_id", "item_id", "supplier_id"),
        "expected_grouped_rfqs": ("project_id", "example_contractor_id", "supplier_id"),
        "coverage_by_project_item": ("project_id", "item_id"),
        "project_fixture_summary": ("project_id", "category_id"),
    }.items():
        for row in data[name]:
            if row["project_id"] not in project_ids:
                fail(f"{name} references an unknown sample project")
            for field in fields[1:]:
                universe = contractors if "contractor" in field else suppliers if field == "supplier_id" else (
                    equipment if field == "item_id" else categories
                )
                if row[field] not in universe:
                    fail(f"{name} references an unknown {field}")
            if "simulated" in row:
                flag(row["simulated"], f"{name}.simulated")


def ensure_row(db, model, identifier, values, counts):
    existing = db.get(model, identifier)
    if existing:
        counts["reused"] += 1
        return existing
    row = model(id=identifier, **values)
    db.add(row)
    counts["inserted"] += 1
    return row


def fixture_credentials(data):
    return [
        {
            "user_id": row["user_id"],
            "role": row["role"],
            "display_name": row["display_name"],
            "organization": row["organization"],
            "email": row["email"],
            "password": row["demo_password"],
        }
        for row in data["demo_credentials"]
    ]


def import_pack(data: dict[str, list[dict]], credentials_path: Path) -> dict:
    database_name = urlsplit(settings.database_url.replace("postgresql+psycopg", "postgresql")).path.rsplit("/", 1)[-1]
    origin = urlsplit(settings.app_origin)
    if settings.environment not in {"development", "test"} or origin.hostname not in {"localhost", "127.0.0.1"}:
        fail("V2 demo import is allowed only in an explicitly local non-production environment")
    if database_name != "procureplan_dev" and not database_name.endswith(("_test", "_disposable")):
        fail("V2 demo import refuses a database outside the local dev/disposable naming policy")
    credentials_path = credentials_path.resolve()
    if not credentials_path.is_relative_to((ROOT / ".runtime").resolve()):
        fail("Private credentials output must stay under .runtime")
    old_credentials = json.loads(credentials_path.read_text(encoding="utf-8")) if credentials_path.exists() else {}
    proposed = {"label": "SIMULATED V2 LOCAL DEMO ONLY", "accounts": fixture_credentials(data)}
    if old_credentials.get("v2") not in (None, proposed):
        fail("Existing private V2 credentials differ; refusing to replace them")
    counts = {"inserted": 0, "reused": 0}
    credential_by_user = {row["user_id"]: row for row in data["demo_credentials"]}
    customer_by_id = {row["customer_id"]: row for row in data["customers"]}
    contractor_by_id = {row["contractor_id"]: row for row in data["contractors"]}
    supplier_by_id = {row["supplier_id"]: row for row in data["suppliers"]}
    regions_by_contractor = {}
    for row in data["contractor_regions"]:
        if flag(row["serviceable"], "serviceable"):
            regions_by_contractor.setdefault(row["contractor_id"], []).append(row["region"])
    history = {(r["contractor_id"], r["category_id"]): r for r in data["contractor_history"]}
    offers_by_supplier = {}
    for row in data["supplier_catalog"]:
        offers_by_supplier.setdefault(row["supplier_id"], []).append(row)
    with SessionLocal() as db:
        with db.begin():
            for row in data["demo_credentials"]:
                user_id = stable_id("user", row["user_id"])
                org_id = stable_id("org", row["org_id"])
                collision = db.scalar(select(User).where(User.email == row["email"].strip().casefold()))
                if collision and collision.id != user_id:
                    fail("A demo email already belongs to an unrelated account")
                ensure_row(
                    db, Organization, org_id,
                    {"name": row["organization"], "simulated": True}, counts,
                )
                ensure_row(
                    db, User, user_id,
                    {
                        "email": row["email"].strip().casefold(),
                        "name": row["display_name"],
                        "password_hash": password_hasher.hash(row["demo_password"]),
                        "active": True,
                    }, counts,
                )
                ensure_row(
                    db, Membership, stable_id("membership", f"{row['user_id']}:{row['role']}"),
                    {"user_id": user_id, "org_id": org_id, "role": row["role"], "active": True}, counts,
                )
                if row["role"] == "customer":
                    source = customer_by_id[row["user_id"]]
                    profile_data = {
                        "external_id": row["user_id"], "name": row["organization"],
                        "home_region": source["home_region"], "simulated": True,
                    }
                elif row["role"] == "contractor":
                    source = contractor_by_id[row["user_id"]]
                    profile_data = {
                        "external_id": row["user_id"], "name": source["company_name"],
                        "contact_name": source["contact_name"],
                        "regions": sorted(regions_by_contractor.get(row["user_id"], [])),
                        "capacity_mw": source["capacity_mw"],
                        "committed_mw": source["committed_mw"],
                        "quality_score_100": source["quality_score_100"],
                        "on_time_pct": source["on_time_pct"],
                        "risk_score_1_to_5": source["risk_score_1_to_5"],
                        "base_cost_index": source["base_cost_index"],
                        "confidence": "simulated", "simulated": True,
                    }
                elif row["role"] == "supplier":
                    source = supplier_by_id[row["user_id"]]
                    source_offers = offers_by_supplier[row["user_id"]]
                    profile_data = {
                        "external_id": row["user_id"], "name": source["company_name"],
                        "contact_name": source["contact_name"],
                        "quality_score_100": source["quality_score_100"],
                        "on_time_pct": source["on_time_pct"],
                        "risk_score_1_to_5": source["risk_score_1_to_5"],
                        "categories": sorted({offer["item_id"] for offer in source_offers}),
                        "regions": ["Andhra Pradesh", "Gujarat", "Kerala", "Punjab",
                                    "Rajasthan", "Tamil Nadu", "Telangana"],
                        "confidence": "simulated", "simulated": True,
                    }
                else:
                    continue
                ensure_row(
                    db, Profile, stable_id("profile", f"{row['org_id']}:{row['role']}"),
                    {"org_id": org_id, "kind": row["role"], "status": "VERIFIED", "data": profile_data,
                     "revision": 1}, counts,
                )
            for row in data["categories"]:
                ensure_row(
                    db, V2Category, stable_id("category", row["category_id"]),
                    {
                        "external_id": row["category_id"], "name": row["category_name"],
                        "mount_type": row["mount_type"],
                        "min_ac_mw": number(row["min_ac_mw"], "Category min AC"),
                        "max_ac_mw": number(row["max_ac_mw"], "Category max AC"),
                        "default_dc_ac_ratio": number(row["default_dc_ac_ratio"], "Default ratio"),
                        "planning_acres_per_mw_ac": number(row["planning_acres_per_mw_ac"], "Planning area"),
                        "inverter_kw": number(row["inverter_kw"], "Inverter kW"),
                        "transformer_mva": number(row["transformer_mva"], "Transformer MVA"),
                        "typical_min_days": int(row["typical_min_days"]),
                        "typical_max_days": int(row["typical_max_days"]),
                        "description": row["description"], "simulated": True,
                    }, counts,
                )
            for row in data["equipment"]:
                ensure_row(
                    db, V2Equipment, stable_id("equipment", row["item_id"]),
                    {
                        "external_id": row["item_id"], "group_name": row["group_name"],
                        "name": row["item_name"], "unit": row["unit"],
                        "specification": row["specification"],
                        "indicative_base_landed_inr": number(
                            row["indicative_base_landed_inr"], "Equipment price"
                        ), "simulated": True,
                    }, counts,
                )
            for row in data["bom_rules"]:
                ensure_row(
                    db, V2BomRule, stable_id("rule", f"{row['category_id']}:{row['item_id']}"),
                    {
                        "category_id": stable_id("category", row["category_id"]),
                        "equipment_id": stable_id("equipment", row["item_id"]),
                        "quantity_basis": row["quantity_basis"],
                        "multiplier": number(row["multiplier"], "Rule multiplier"),
                        "rounding": row["rounding"],
                        "default_include": flag(row["default_include"], "default_include"),
                        "optional": flag(row["optional"], "optional"),
                        "assumption": row["assumption"], "simulated": True,
                    }, counts,
                )
            for row in data["contractor_categories"]:
                owner = credential_by_user[row["contractor_id"]]
                recorded = history[(row["contractor_id"], row["category_id"])]
                ensure_row(
                    db, V2ContractorCapability,
                    stable_id("capability", f"{row['contractor_id']}:{row['category_id']}"),
                    {
                        "org_id": stable_id("org", owner["org_id"]),
                        "category_id": stable_id("category", row["category_id"]),
                        "external_contractor_id": row["contractor_id"],
                        "min_project_ac_mw": number(row["min_project_ac_mw"], "Min project AC"),
                        "max_project_ac_mw": number(row["max_project_ac_mw"], "Max project AC"),
                        "category_expertise_100": number(row["category_expertise_100"], "Expertise"),
                        "similar_project_count": int(row["similar_project_count"]),
                        "category_cost_index": number(row["category_cost_index"], "Category cost index"),
                        "duration_factor": number(row["duration_factor"], "Duration factor"),
                        "feedback_score_100": number(recorded["feedback_score_100"], "Feedback"),
                        "history_on_time_pct": number(recorded["on_time_pct"], "History on-time"),
                    }, counts,
                )
            for row in data["supplier_catalog"]:
                owner = credential_by_user[row["supplier_id"]]
                ensure_row(
                    db, V2SupplierOffer, stable_id("offer", row["offer_id"]),
                    {
                        "external_id": row["offer_id"],
                        "external_supplier_id": row["supplier_id"],
                        "org_id": stable_id("org", owner["org_id"]),
                        "equipment_id": stable_id("equipment", row["item_id"]),
                        "unit": row["unit"], "brand": row["demo_brand"],
                        "model": row["demo_model"], "specification": row["specification"],
                        "indicative_landed_unit_inr": number(row["indicative_landed_unit_inr"], "Offer price"),
                        "available_quantity": number(row["available_quantity"], "Offer available quantity"),
                        "lead_days": int(row["lead_days"]),
                        "quality_score_100": number(row["quality_score_100"], "Offer quality"),
                        "on_time_pct": number(row["on_time_pct"], "Offer on-time"),
                        "risk_score_1_to_5": number(row["risk_score_1_to_5"], "Offer risk"),
                        "coverage": {"kind": row["coverage"]},
                        "technically_compliant": flag(
                            row["technically_compliant"], "technically_compliant"
                        ), "active": True, "simulated": True,
                    }, counts,
                )
        # The transaction above commits before credentials are published locally.
    credentials_path.parent.mkdir(parents=True, exist_ok=True)
    old_credentials["v2"] = proposed
    temporary = credentials_path.with_suffix(".json.v2-tmp")
    temporary.write_text(json.dumps(old_credentials, indent=2), encoding="utf-8")
    os.replace(temporary, credentials_path)
    return counts


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pack", type=Path, default=DEFAULT_PACK)
    parser.add_argument("--credentials-out", type=Path, default=ROOT / ".runtime" / "demo-credentials.json")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--import", dest="apply", action="store_true")
    args = parser.parse_args(argv)
    data = load_pack(args.pack)
    summary = {
        "accounts": len(data["demo_credentials"]),
        "categories": len(data["categories"]),
        "equipment": len(data["equipment"]),
        "bom_rules": len(data["bom_rules"]),
        "catalog_offers": len(data["supplier_catalog"]),
        "sample_projects_checked_only": len(data["sample_projects"]),
    }
    if args.dry_run:
        print("V2 simulated demo validation passed; no database or credential files changed:", summary)
        return 0
    counts = import_pack(data, args.credentials_out)
    print("V2 simulated directory/catalog import complete:", summary, counts)
    print("Private credentials merged under .runtime; no sample projects imported")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (PackError, ValueError) as exc:
        print(f"V2 import refused: {exc}", file=sys.stderr)
        raise SystemExit(1)
