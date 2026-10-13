"""Explicit operator bootstrap and local password-reset adapter."""

import argparse
from datetime import datetime, timedelta, timezone
from getpass import getpass
from pathlib import Path
import secrets
import sys
from sqlalchemy import select

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps/api"))
from app.core.db import SessionLocal
from app.core.security import password_hasher, token_hash
from app.models import Membership, Organization, ResetToken, User


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["admin", "reset-link"])
    parser.add_argument("--email", required=True)
    args = parser.parse_args()
    with SessionLocal() as db:
        email = args.email.strip().lower()
        user = db.scalar(select(User).where(User.email == email))
        if args.command == "admin":
            if user:
                raise SystemExit("Account exists; bootstrap will not change privileges")
            password = getpass("New administrator password (12+ characters): ")
            if len(password) < 12:
                raise SystemExit("Password too short")
            org = Organization(name="ProcurePlan Administration", simulated=False)
            user = User(email=email, name="Administrator", password_hash=password_hasher.hash(password))
            db.add_all([org, user])
            db.flush()
            db.add(Membership(user_id=user.id, org_id=org.id, role="admin"))
            db.commit()
            print("Administrator created")
        else:
            if not user:
                raise SystemExit("Account unavailable")
            token = secrets.token_urlsafe(48)
            db.add(
                ResetToken(
                    user_id=user.id,
                    token_hash=token_hash(token),
                    expires_at=datetime.now(timezone.utc) + timedelta(minutes=30),
                )
            )
            db.commit()
            directory = ROOT / ".runtime" / "reset-links"
            directory.mkdir(parents=True, exist_ok=True)
            (directory / f"{user.id}.txt").write_text(token)
            print(
                f"Private single-use reset token written to .runtime/reset-links/{user.id}.txt; expires in 30 minutes"
            )


if __name__ == "__main__":
    main()
