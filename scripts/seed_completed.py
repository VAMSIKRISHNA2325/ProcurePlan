"""Import the verified simulated completed case without resetting existing work."""

from datetime import date, datetime
import hashlib
import json
from pathlib import Path
import secrets
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.dev import private_environment

private_environment()
sys.path.insert(0, str(ROOT / "apps/api"))
from app.core.config import settings
from app.core.db import SessionLocal
from app.core.security import password_hasher
from app.models import Base, Note, Project
from sqlalchemy import Date, DateTime


def import_completed(db, password):
    if settings.environment == "production":
        raise ValueError("Refusing academic fixture import in production")
    path = ROOT / "fixtures/completed_case_v1.json"
    case = json.loads(path.read_text(encoding="utf-8"))
    assert case["classification"] == "SIMULATED_API_ACCEPTANCE_SNAPSHOT"
    if db.get(Project, case["completed_project_id"]):
        return {"existing": True, "project_id": case["completed_project_id"]}
    hashed = password_hasher.hash(password)
    for table in Base.metadata.sorted_tables:
        for original in case["tables"].get(table.name, []):
            row = dict(original)
            if table.name == "users":
                row["password_hash"] = hashed
            for column in table.columns:
                value = row.get(column.name)
                if value is not None and isinstance(column.type, DateTime):
                    row[column.name] = datetime.fromisoformat(value)
                elif value is not None and isinstance(column.type, Date):
                    row[column.name] = date.fromisoformat(value)
            db.execute(table.insert().values(**row))
    users = {row["id"]: row for row in case["tables"]["users"]}
    participants = {}
    for membership in case["tables"]["memberships"]:
        user = users[membership["user_id"]]
        slug = user["email"].split("@")[0].removeprefix("completed-")
        expected_role = (
            "contractor"
            if slug.startswith("contractor")
            else "supplier"
            if slug.startswith("supplier")
            else "admin"
            if slug == "reviewer"
            else "customer"
        )
        if membership["role"] == expected_role:
            participants[slug] = {
                "email": user["email"],
                "user_id": user["id"],
                "org_id": membership["org_id"],
                "membership_id": membership["id"],
                "role": expected_role,
            }
    customer = participants["customer"]
    db.add(
        Note(
            project_id=case["completed_project_id"],
            resource_id=case["completed_project_id"],
            kind="DEMO_PROVENANCE",
            org_id=customer["org_id"],
            actor_id=customer["user_id"],
            data={
                "fixture_version": case["fixture_version"],
                "fixture_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "academic_as_of": case["academic_as_of"],
                "classification": case["classification"],
                "disclaimer": case["disclaimer"],
            },
        )
    )
    db.commit()
    return {"project_id": case["completed_project_id"], "participants": participants}


def main():
    password = secrets.token_urlsafe(24)
    with SessionLocal() as db:
        result = import_completed(db, password)
    if result.get("existing"):
        print("Completed simulated case already exists; all work and credentials preserved")
        return
    directory = ROOT / ".runtime"
    directory.mkdir(exist_ok=True)
    (directory / "completed-demo-credentials.json").write_text(
        json.dumps({"label": "SIMULATED COMPLETED DEMO ONLY", "password": password, **result}, indent=2),
        encoding="utf-8",
    )
    print("Verified simulated completed case imported; private credentials: .runtime/completed-demo-credentials.json")


if __name__ == "__main__":
    main()
