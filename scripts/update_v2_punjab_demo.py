"""Relocate the existing simulated V2 directory profiles to Punjab.

The validated private pack identifies the 10 customers, 25 contractors and 48
suppliers. This local-only command merges home location fields into their
existing profiles. It does not create accounts or change service coverage,
credentials, the catalog, projects, or the private pack.

    python scripts/update_v2_punjab_demo.py --dry-run
    python scripts/update_v2_punjab_demo.py --apply
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from urllib.parse import urlsplit

from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "apps/api"))
from scripts.import_v2_demo import DEFAULT_PACK, PackError, load_pack, stable_id  # noqa: E402
from app.core.config import settings  # noqa: E402
from app.core.db import SessionLocal  # noqa: E402
from app.models import Membership, Organization, Profile, User  # noqa: E402

PUNJAB_DISTRICTS = (
    "Jalandhar", "Ludhiana", "Amritsar", "Patiala", "Bathinda",
    "Mohali", "Hoshiarpur", "Kapurthala", "Sangrur",
)
DEMO_COUNTS = {"customer": 10, "contractor": 25, "supplier": 48}


def require_local_demo_target(environment: str, origin: str, database_url: str) -> None:
    """Refuse production, remote hosts, and non-demo database names."""
    parsed = make_url(database_url)
    database_name = parsed.database or ""
    if (
        environment not in {"development", "test"}
        or urlsplit(origin).hostname not in {"localhost", "127.0.0.1"}
        or parsed.get_backend_name() != "postgresql"
        or parsed.host not in {"localhost", "127.0.0.1", "postgres"}
        or (database_name != "procureplan_dev" and not database_name.endswith(("_test", "_disposable")))
    ):
        raise PackError("Punjab demo update is allowed only on a local non-production PostgreSQL demo database")


def update_demo_profiles(db: Session, credentials: list[dict], *, apply: bool) -> dict:
    """Validate the complete seeded roster, then merge location fields atomically.

    The caller owns the transaction. A missing, colliding, or non-demo account
    aborts the entire update; no replacement account is generated.
    """
    roster = {role: sorted(
        (row for row in credentials if row["role"] == role),
        key=lambda row: row["user_id"],
    ) for role in DEMO_COUNTS}
    if any(len(roster[role]) != expected for role, expected in DEMO_COUNTS.items()):
        raise PackError("Validated V2 demo roster must contain 10 customers, 25 contractors and 48 suppliers")
    if len({row["user_id"] for rows in roster.values() for row in rows}) != sum(DEMO_COUNTS.values()):
        raise PackError("Validated V2 demo roster contains duplicate user identifiers")

    plans: list[tuple[Profile, dict]] = []
    by_role = {role: {"checked": 0, "would_update" if not apply else "updated": 0}
               for role in DEMO_COUNTS}
    for role, rows in roster.items():
        for index, row in enumerate(rows):
            user_id = stable_id("user", row["user_id"])
            org_id = stable_id("org", row["org_id"])
            membership_id = stable_id("membership", f"{row['user_id']}:{role}")
            profile_id = stable_id("profile", f"{row['org_id']}:{role}")
            user = db.get(User, user_id)
            org = db.get(Organization, org_id)
            membership = db.get(Membership, membership_id)
            profile = db.get(Profile, profile_id, with_for_update=apply)
            if (
                user is None or user.email != row["email"].strip().casefold()
                or org is None or org.simulated is not True
                or membership is None or membership.user_id != user_id
                or membership.org_id != org_id or membership.role != role
                or profile is None or profile.org_id != org_id or profile.kind != role
                or not isinstance(profile.data, dict)
                or profile.data.get("simulated") is not True
                or profile.data.get("external_id") != row["user_id"]
            ):
                raise PackError(f"A seeded {role} account is missing or no longer a verified simulated demo match")
            proposed = dict(profile.data)
            proposed["home_region"] = "Punjab"
            proposed["home_district"] = PUNJAB_DISTRICTS[index % len(PUNJAB_DISTRICTS)]
            by_role[role]["checked"] += 1
            if proposed != profile.data:
                by_role[role]["would_update" if not apply else "updated"] += 1
                plans.append((profile, proposed))

    if apply:
        for profile, proposed in plans:
            profile.data = proposed
            profile.revision += 1

    key = "updated" if apply else "would_update"
    return {
        "mode": "apply" if apply else "dry-run",
        "profiles_checked": sum(DEMO_COUNTS.values()),
        key: sum(value[key] for value in by_role.values()),
        "by_role": by_role,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pack", type=Path, default=DEFAULT_PACK)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)
    require_local_demo_target(settings.environment, settings.app_origin, settings.database_url)
    data = load_pack(args.pack)
    with SessionLocal() as db:
        with db.begin():
            summary = update_demo_profiles(db, data["demo_credentials"], apply=args.apply)
    print(json.dumps(summary, sort_keys=True))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except PackError as exc:
        print(f"Punjab demo update refused: {exc}", file=sys.stderr)
        raise SystemExit(1)
    except SQLAlchemyError:
        print("Punjab demo update failed; database transaction rolled back", file=sys.stderr)
        raise SystemExit(1)
