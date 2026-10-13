"""Read checkpoint inventory or verify an isolated restored academic application."""

from pathlib import Path
import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.dev import disposable, private_environment

private_environment()
sys.path.insert(0, str(ROOT / "apps/api"))
from app.core.db import SessionLocal
from app.core.config import settings
from app.models import Base, DecisionRun, Document, Project, Quote
from sqlalchemy import func, select


def inventory():
    with SessionLocal() as db:
        counts = {
            table.name: db.scalar(select(func.count()).select_from(table)) for table in Base.metadata.sorted_tables
        }
        documents = []
        for doc in db.scalars(select(Document)):
            if Path(doc.storage_key).name != doc.storage_key:
                raise ValueError("Unsafe stored evidence key")
            path = settings.upload_dir / doc.storage_key
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            if digest != doc.sha256 or path.stat().st_size != doc.size:
                raise ValueError("Stored evidence does not match document metadata")
            documents.append({"id": doc.id, "storage_key": doc.storage_key, "size": doc.size, "sha256": digest})
        return {"counts": counts, "documents": sorted(documents, key=lambda d: d["id"])}


def verify(checkpoint):
    disposable(settings.database_url, True)
    actual = inventory()
    assert actual == checkpoint, "Restored rows or private evidence differ from frozen checkpoint"
    from fastapi.testclient import TestClient
    from app.main import app

    credentials = json.loads((ROOT / ".runtime/demo-credentials.json").read_text())
    participants = credentials["participants"]
    clients = []

    def login(slug):
        client = TestClient(app, headers={"Origin": settings.app_origin})
        client.headers["Idempotency-Key"] = str(uuid4())
        clients.append(client)
        result = client.post(
            "/api/v1/auth/login", json={"email": participants[slug]["email"], "password": credentials["password"]}
        )
        assert result.status_code == 200
        me = result.json()
        client.headers["X-CSRF-Token"] = me["csrf_token"]
        if me["active_membership"] is None:
            result = client.post("/api/v1/auth/workspace", json={"membership_id": participants[slug]["membership_id"]})
            assert result.status_code == 200
        return client

    try:
        contractor = login("contractor-1")
        other = login("other-customer")
        supplier = login("supplier-2")
        with SessionLocal() as db:
            run = db.scalar(
                select(DecisionRun)
                .join(Project, Project.id == DecisionRun.project_id)
                .where(
                    DecisionRun.kind == "TOPSIS", Project.contractor_org_id == participants["contractor-1"]["org_id"]
                )
                .order_by(DecisionRun.created_at)
            )
            assert run is not None, "A historical TOPSIS run is required for recovery evidence"
            run_id, pid = run.id, run.project_id
            competitor = db.scalar(
                select(Quote).where(Quote.project_id == pid, Quote.org_id != participants["supplier-2"]["org_id"])
            )
            assert competitor is not None
            competitor_id = competitor.id
            doc = db.scalar(select(Document).order_by(Document.created_at))
            assert doc is not None, "Uploaded evidence is required for recovery evidence"
            doc_id, org_id, expected_hash = doc.id, doc.org_id, doc.sha256
        replay = contractor.post(f"/api/v1/runs/{run_id}/replay")
        assert replay.status_code == 200 and replay.json()["input_hash_matches"] and replay.json()["result_matches"]
        assert other.get(f"/api/v1/projects/{pid}").status_code == 404
        assert supplier.get(f"/api/v1/quotes/{competitor_id}").status_code == 403
        slug = next(key for key, p in participants.items() if isinstance(p, dict) and p.get("org_id") == org_id)
        owner = login(slug)
        download = owner.get(f"/api/v1/documents/{doc_id}/download")
        assert download.status_code == 200 and hashlib.sha256(download.content).hexdigest() == expected_hash
        assert other.get(f"/api/v1/documents/{doc_id}/download").status_code in {403, 404}
        admin = login("reviewer")
        revoked = admin.post("/api/v1/admin/memberships", json={"user_id": participants["supplier-2"]["user_id"], "org_id": participants["supplier-2"]["org_id"], "role": "supplier", "active": False, "reason": "Isolated recovery drill proves immediate revocation"})
        assert revoked.status_code == 200
        assert supplier.get("/api/v1/auth/me").status_code == 401
        return {
            "status": "PASSED",
            "verified_at": datetime.now(timezone.utc).isoformat(),
            "inventory": actual,
            "historical_run_id": run_id,
            "historical_input_and_result_match": True,
            "access_checks": {
                "other_customer_project": 404,
                "supplier_competitor_quote": 403,
                "authorized_private_download": 200,
                "other_customer_download": "denied",
                "revoked_session": 401,
            },
            "transport": "Restored PostgreSQL and restored private files with authoritative ASGI application; in-process HTTP",
        }
    finally:
        for client in clients:
            client.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["inventory", "verify"])
    parser.add_argument("--checkpoint")
    parser.add_argument("--output")
    args = parser.parse_args()
    result = inventory() if args.mode == "inventory" else verify(json.loads(Path(args.checkpoint).read_text()))
    rendered = json.dumps(result, indent=2)
    if args.output:
        Path(args.output).write_text(rendered, encoding="utf-8")
    else:
        print(rendered)


if __name__ == "__main__":
    main()
