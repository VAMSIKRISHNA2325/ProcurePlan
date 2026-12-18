"""PostgreSQL evidence for the local simulated Punjab profile update."""

import json

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Membership, Organization, Profile, User
from scripts.import_v2_demo import PackError, stable_id
from scripts.update_v2_punjab_demo import (
    DEMO_COUNTS,
    PUNJAB_DISTRICTS,
    require_local_demo_target,
    update_demo_profiles,
)


def synthetic_roster():
    roster = []
    for role, prefix in (("customer", "CU"), ("contractor", "CT"), ("supplier", "SU")):
        for number in range(1, DEMO_COUNTS[role] + 1):
            key = f"{prefix}{number:03}"
            roster.append({
                "user_id": key, "org_id": f"ORG-{key}", "role": role,
                "email": f"{key.casefold()}@example.test",
            })
    return roster


def add_account(db, row, *, simulated=True):
    role = row["role"]
    user_key = row["user_id"]
    org_key = row["org_id"]
    user_id = stable_id("user", user_key)
    org_id = stable_id("org", org_key)
    data = {"external_id": user_key, "name": f"Directory {user_key}",
            "simulated": simulated, "custom_note": "keep this"}
    if role == "customer":
        data["home_region"] = "Gujarat"
    else:
        data["regions"] = ["Kerala", "Punjab"]
    db.add(Organization(id=org_id, name=f"Organization {user_key}", simulated=simulated))
    db.add(User(id=user_id, email=row["email"], name=f"User {user_key}",
                password_hash=f"existing-hash-{user_key}", active=True))
    db.flush()
    db.add(Membership(id=stable_id("membership", f"{user_key}:{role}"),
                      user_id=user_id, org_id=org_id, role=role, active=True))
    db.add(Profile(id=stable_id("profile", f"{org_key}:{role}"), org_id=org_id,
                   kind=role, status="VERIFIED", data=data, revision=4))


def test_punjab_update_is_complete_atomic_and_idempotent(dataset, database):
    roster = synthetic_roster()
    protected = {"user_id": "CU999", "org_id": "ORG-CU999", "role": "customer",
                 "email": "cu999@example.test"}
    with Session(database) as db, db.begin():
        for row in roster:
            add_account(db, row)
        add_account(db, protected, simulated=False)

    with Session(database) as db, db.begin():
        before_users = [(row.id, row.email, row.name, row.password_hash, row.active)
                        for row in db.scalars(select(User).order_by(User.id))]
        before_memberships = [(row.id, row.user_id, row.org_id, row.role, row.active)
                              for row in db.scalars(select(Membership).order_by(Membership.id))]
        before_orgs = [(row.id, row.name, row.simulated)
                       for row in db.scalars(select(Organization).order_by(Organization.id))]
        dry_run = update_demo_profiles(db, roster, apply=False)
        assert dry_run["would_update"] == 83
        assert "@example.test" not in json.dumps(dry_run)
        assert all(db.get(Profile, stable_id("profile", f"{row['org_id']}:{row['role']}"))
                   .data.get("home_region") != "Punjab" for row in roster)

    # A formerly seeded account that is now marked genuine prevents every write.
    last = roster[-1]
    last_org = stable_id("org", last["org_id"])
    with Session(database) as db, db.begin():
        db.get(Organization, last_org).simulated = False
    with pytest.raises(PackError, match="simulated demo match"):
        with Session(database) as db, db.begin():
            update_demo_profiles(db, roster, apply=True)
    with Session(database) as db, db.begin():
        assert db.get(Profile, stable_id("profile", f"{roster[0]['org_id']}:customer")).revision == 4
        db.get(Organization, last_org).simulated = True

    with Session(database) as db, db.begin():
        first = update_demo_profiles(db, roster, apply=True)
        assert first["updated"] == 83
        assert first["by_role"]["customer"]["updated"] == 10
        assert first["by_role"]["contractor"]["updated"] == 25
        assert first["by_role"]["supplier"]["updated"] == 48

    with Session(database) as db, db.begin():
        second = update_demo_profiles(db, roster, apply=True)
        assert second["updated"] == 0
        for role in DEMO_COUNTS:
            rows = sorted((row for row in roster if row["role"] == role), key=lambda row: row["user_id"])
            for index, row in enumerate(rows):
                profile = db.get(Profile, stable_id("profile", f"{row['org_id']}:{role}"))
                assert profile.data["home_region"] == "Punjab"
                assert profile.data["home_district"] == PUNJAB_DISTRICTS[index % len(PUNJAB_DISTRICTS)]
                assert profile.data["custom_note"] == "keep this"
                assert profile.revision == 5
                if role != "customer":
                    assert profile.data["regions"] == ["Kerala", "Punjab"]
        genuine = db.get(Profile, stable_id("profile", "ORG-CU999:customer"))
        assert genuine.data["home_region"] == "Gujarat"
        assert genuine.revision == 4
        assert before_users == [(row.id, row.email, row.name, row.password_hash, row.active)
                                for row in db.scalars(select(User).order_by(User.id))]
        assert before_memberships == [(row.id, row.user_id, row.org_id, row.role, row.active)
                                      for row in db.scalars(select(Membership).order_by(Membership.id))]
        assert before_orgs == [(row.id, row.name, row.simulated)
                               for row in db.scalars(select(Organization).order_by(Organization.id))]


@pytest.mark.parametrize("environment,origin,url", [
    ("production", "http://localhost:3140", "postgresql+psycopg://user@127.0.0.1/procureplan_dev"),
    ("development", "https://public.example", "postgresql+psycopg://user@127.0.0.1/procureplan_dev"),
    ("development", "http://localhost:3140", "postgresql+psycopg://user@remote.example/procureplan_dev"),
    ("development", "http://localhost:3140", "postgresql+psycopg://user@127.0.0.1/production"),
])
def test_refuses_nonlocal_or_production_targets(environment, origin, url):
    with pytest.raises(PackError, match="local non-production"):
        require_local_demo_target(environment, origin, url)
