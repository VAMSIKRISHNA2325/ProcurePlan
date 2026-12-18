"""Measure Punjab demo coverage on a newly imported, disposable PostgreSQL DB.

The check creates a unique local database ending in ``_test`` and never drops
or reuses an existing database. It prints aggregate counts only. Credentials
are written under ignored ``.runtime`` by the existing private pack importer.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
from uuid import uuid4

import psycopg
from psycopg import sql
from sqlalchemy import create_engine, func, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "apps/api"))
from scripts.dev import PYTHON, disposable, private_environment  # noqa: E402


def prepare_database() -> tuple[str, str]:
    private_environment()
    source = make_url(os.environ["DATABASE_URL"])
    if (os.environ.get("ENVIRONMENT", "development") not in {"development", "test"}
            or source.get_backend_name() != "postgresql"
            or source.host not in {"localhost", "127.0.0.1"}
            or source.port != 55432):
        raise RuntimeError("Coverage verification requires the local disposable PostgreSQL server")
    name = "procureplan_v2coverage_" + datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S") + "_test"
    target = source.set(database=name)
    target_url = target.render_as_string(hide_password=False)
    disposable(target_url, True)
    admin_url = source.set(drivername="postgresql", database="postgres").render_as_string(hide_password=False)
    with psycopg.connect(admin_url, autocommit=True) as conn:
        if conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (name,)).fetchone():
            raise RuntimeError("The proposed coverage test database already exists; run again in one second")
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    return name, target_url


def run_setup(name: str, target_url: str) -> None:
    environment = {**os.environ, "DATABASE_URL": target_url,
                   "APP_ORIGIN": "http://localhost:3140", "ENVIRONMENT": "test"}
    credentials = ROOT / ".runtime" / "v2-coverage" / name / "demo-credentials.json"
    steps = (
        ("migration", [PYTHON, "-m", "alembic", "-c", "apps/api/alembic.ini", "upgrade", "head"]),
        ("private pack import", [PYTHON, "scripts/import_v2_demo.py", "--import",
                                 "--credentials-out", credentials]),
        ("Punjab demo update", [PYTHON, "scripts/update_v2_punjab_demo.py", "--apply"]),
    )
    for label, argv in steps:
        result = subprocess.run([str(value) for value in argv], cwd=ROOT, env=environment,
                                capture_output=True, text=True, check=False)
        if result.returncode:
            raise RuntimeError(f"{label} failed in the disposable database; local output was withheld to protect credentials")


def verify(target_url: str) -> dict:
    # Import the application only after DATABASE_URL points at the fresh DB.
    from app.models import (Profile, Project, V2Award, V2Category, V2ContractorCapability,
                            V2Equipment, V2SupplierOffer)
    from app.modules.marketplace_v2 import contractor_candidates, matching_offers
    from app.v2_calculations import rank_contractors, rank_suppliers

    weights = {"cost": 40, "quality": 30, "schedule": 20, "risk": 10}
    due = (datetime.now(timezone.utc).date() + timedelta(days=120)).isoformat()
    engine = create_engine(target_url)
    try:
        with Session(engine) as db:
            if db.scalar(select(func.count()).select_from(Project)) or db.scalar(
                    select(func.count()).select_from(V2Award)):
                raise AssertionError("Coverage database contains project activity and is not fresh")
            profiles = list(db.scalars(select(Profile).where(Profile.kind.in_(
                ("customer", "contractor", "supplier")))))
            home_counts = {kind: sum(row.kind == kind and row.data.get("home_region") == "Punjab"
                                     and bool(row.data.get("home_district")) for row in profiles)
                           for kind in ("customer", "contractor", "supplier")}
            if home_counts != {"customer": 10, "contractor": 25, "supplier": 48}:
                raise AssertionError("The fresh seeded demo directory is not fully Punjab based")

            contractors = {}
            for category in db.scalars(select(V2Category).order_by(V2Category.external_id)):
                minimum = Decimal(category.min_ac_mw)
                maximum = Decimal(category.max_ac_mw)
                capacities = {"minimum": minimum, "midpoint": (minimum + maximum) / 2,
                              "maximum": maximum}
                counts = {}
                for point, capacity in capacities.items():
                    project = SimpleNamespace(region="Punjab", capacity_ac=capacity)
                    cohort = contractor_candidates(db, project, None, category)
                    result = rank_contractors(cohort, {
                        "ac_mw": str(capacity), "target_duration_days": category.typical_max_days,
                        "category_id": category.external_id, "region": "Punjab"}, weights)
                    counts[point] = len({row["org_id"] for row in result["rankings"]})
                contractors[category.external_id] = {
                    "normal_target_days": category.typical_max_days, "eligible": counts}

            suppliers = {}
            project = SimpleNamespace(id=str(uuid4()), region="Punjab")
            for equipment in db.scalars(select(V2Equipment).order_by(V2Equipment.external_id)):
                line = {"item_id": equipment.external_id, "unit": equipment.unit,
                        "specification": equipment.specification, "quantity": "1",
                        "required_by": due}
                viable, _ = matching_offers(db, project, line)
                ranked = rank_suppliers(viable, line["quantity"], weights)
                all_orgs = {row.org_id for row in db.scalars(select(V2SupplierOffer).where(
                    V2SupplierOffer.equipment_id == equipment.id))}
                suppliers[equipment.external_id] = {
                    "catalog_organizations": len(all_orgs),
                    "eligible_organizations": len({row["org_id"] for row in viable}),
                    "top_five": len(ranked["top_five"])}

            capability_count = db.scalar(select(func.count()).select_from(V2ContractorCapability))
            failures = {
                "contractor_categories": [key for key, value in contractors.items()
                                          if min(value["eligible"].values()) < 5],
                "supplier_items": [key for key, value in suppliers.items()
                                   if value["catalog_organizations"] < 10
                                   or value["eligible_organizations"] < 10
                                   or value["top_five"] != 5],
            }
            return {"home_profiles": home_counts, "contractor_capabilities": capability_count,
                    "categories": contractors, "supplier_items": suppliers,
                    "supplier_test_quantity": "1 each catalog unit", "supplier_need_in_days": 120,
                    "customer_weights_pct": weights, "failures": failures}
    finally:
        engine.dispose()


def main() -> int:
    name, target_url = prepare_database()
    run_setup(name, target_url)
    result = verify(target_url)
    print(json.dumps({"database": name, **result}, sort_keys=True, indent=2))
    return 1 if any(result["failures"].values()) else 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, RuntimeError, ValueError) as exc:
        print(f"Fresh coverage verification failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
