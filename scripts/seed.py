"""Non-destructive simulated case bootstrap. Never issues real commitments."""

from datetime import date
from pathlib import Path
import json
import secrets
import sys
from sqlalchemy import select

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps/api"))
from app.core.config import settings
from app.core.db import SessionLocal
from app.core.security import password_hasher
from app.models import Membership, Organization, Preference, Profile, Project, User

PACKAGES = ["modules", "inverters", "structures", "transformer", "cables", "switchgear", "scada", "civil"]


def seed(db, password):
    existing = db.scalar(select(User).where(User.email == "customer@demo.procureplan.local"))
    if existing:
        return {"existing": True}
    password_hash = password_hasher.hash(password)
    records = {}
    participants = [
        ("customer", "Suryodaya Energy", "customer"),
        ("other-customer", "Aruna Energy", "customer"),
        ("reviewer", "Independent Technical Review", "admin"),
    ]
    participants += [
        (f"contractor-{i + 1}", name, "contractor")
        for i, name in enumerate(
            ["Helio EPC", "Suncrest Engineering", "Prakash Solar", "Capacity Limited EPC", "Coastal EPC"]
        )
    ]
    participants += [
        (f"supplier-{i + 1}", name, "supplier")
        for i, name in enumerate(
            ["Aster Solar", "Gridline Systems", "Solis Components", "Verde Energy", "Meridian Supply", "Terra Works"]
        )
    ]
    for slug, name, role in participants:
        org = Organization(name=name, simulated=True)
        user = User(email=f"{slug}@demo.procureplan.local", name=name, password_hash=password_hash)
        db.add_all([org, user])
        db.flush()
        membership = Membership(user_id=user.id, org_id=org.id, role=role)
        db.add(membership)
        db.flush()
        records[slug] = {
            "user_id": user.id,
            "org_id": org.id,
            "membership_id": membership.id,
            "email": user.email,
            "role": role,
        }
        if role == "contractor":
            index = int(slug.rsplit("-", 1)[1])
            db.add(
                Profile(
                    org_id=org.id,
                    kind=role,
                    status="VERIFIED",
                    data={
                        "regions": ["Tamil Nadu"] if index == 5 else ["Punjab"],
                        "capacity_mw": 2 if index == 4 else 10,
                        "experience_mw": 45 - index * 5,
                        "on_time": 95 - index * 2,
                        "quality": 94 - index,
                        "safety": 95,
                        "resources": 90 - index,
                        "availability_days": 10 + index,
                        "certificates": [
                            {"name": "Simulated contractor compliance", "valid": True, "expires_at": "2030-01-01"}
                        ],
                        "evidence_label": "SIMULATED; not engineering certification",
                        "confidence": "simulated",
                    },
                )
            )
        elif role == "supplier":
            db.add(
                Profile(
                    org_id=org.id,
                    kind=role,
                    status="VERIFIED",
                    data={
                        "regions": ["Punjab"],
                        "categories": PACKAGES,
                        "capacities": [
                            {"category": category, "unit": "unit", "window": "default", "amount": "10000"}
                            for category in PACKAGES
                        ],
                        "certificates": [
                            {"name": "Simulated supplier compliance", "valid": True, "expires_at": "2030-01-01"}
                        ],
                        "service_score": 80,
                        "rating": 80,
                        "quality": 90,
                        "evidence_label": "SIMULATED; manually prepared case",
                        "confidence": "simulated",
                    },
                )
            )
    customer, other, reviewer = records["customer"], records["other-customer"], records["reviewer"]
    # A deliberately multi-role identity exercises explicit workspace choice.
    customer_user = db.get(User, customer["user_id"])
    db.add(Membership(user_id=customer_user.id, org_id=customer["org_id"], role="contractor"))
    for owner, name in [(customer, "Punjab Solar · 5 MW"), (other, "Aruna · Private project")]:
        project = Project(
            owner_org_id=owner["org_id"],
            reviewer_org_id=reviewer["org_id"],
            name=name,
            status="DRAFT",
            capacity_dc=5,
            capacity_ac=4,
            location="Jalandhar, Punjab",
            region="Punjab",
            budget=50000000,
            currency="INR",
            start_date=date(2026, 11, 1),
            target_date=date(2027, 8, 1),
            simulated=True,
        )
        db.add(project)
        db.flush()
        mapping = {
            "customer_weights": {"cost": 0.24, "quality": 0.32, "schedule": 0.16, "risk": 0.08, "experience": 0.2},
            "supplier_groups": {"cost": 0.3, "quality": 0.4, "schedule": 0.2, "risk": 0.1},
            "approved": True,
            "version": 1,
        }
        # Use the pure mapping function when available to preserve one algorithm.
        from app.decision import customer_mapping

        mapping = customer_mapping(
            {"cost": 24, "quality": 32, "schedule": 16, "risk": 8, "experience": 20}, approved=True, version=1
        )
        db.add(
            Preference(
                project_id=project.id,
                version=1,
                approved=True,
                actor_id=owner["user_id"],
                data={
                    "mapping": mapping,
                    "guardrails": {
                        "max_suppliers": 4,
                        "contingency": "0",
                        "coordination_cost": "0",
                        "min_quality": 70,
                        "latest_delivery": None,
                        "gamma": 0,
                    },
                    "reference_scope": [{"id": key, "description": key.title(), "mandatory": True} for key in PACKAGES],
                    "reference_disclaimer": "Preliminary, non-binding simulated reference scope",
                },
            )
        )
        records["project" if owner == customer else "other-project"] = {"id": project.id}
    db.commit()
    return records


def main():
    if settings.environment == "production":
        raise SystemExit("Refusing simulated seed in production")
    password = secrets.token_urlsafe(24)
    with SessionLocal() as db:
        records = seed(db, password)
    if records.get("existing"):
        print("Simulated seed already exists; preserved all records and credentials")
        return
    directory = ROOT / ".runtime"
    directory.mkdir(exist_ok=True)
    (directory / "demo-credentials.json").write_text(
        json.dumps({"label": "SIMULATED LOCAL DEMO ONLY", "password": password, "participants": records}, indent=2),
        encoding="utf-8",
    )
    print("Simulated case created. Local credentials: .runtime/demo-credentials.json (not published)")


if __name__ == "__main__":
    main()
