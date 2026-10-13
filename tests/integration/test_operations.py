from decimal import Decimal
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from uuid import uuid4
import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from app.models import Audit, Note, Project
from tests.integration import test_workflow as workflow_fixtures

receipt_scenario = workflow_fixtures.receipt_scenario
post = workflow_fixtures.post
revision = workflow_fixtures.revision

pytestmark = pytest.mark.integration


def test_export_snapshot_is_frozen_and_private(database, client_factory, dataset):
    owner = client_factory()
    pid = dataset["project"]["id"]
    exported = owner.get(f"/api/v1/projects/{pid}/reports/brief.csv")
    assert exported.status_code == 200
    sid = exported.headers["X-Report-Snapshot-ID"]
    first = exported.content
    assert sid.encode() in first and b"Simulated academic case" in first
    response = owner.patch(
        f"/api/v1/projects/{pid}",
        json={"name": "A later project revision", "expected_revision": 1},
        headers={"Idempotency-Key": str(uuid4())},
    )
    assert response.status_code == 200, response.text
    assert owner.get(f"/api/v1/exports/{sid}").content == first
    other = client_factory("other-customer")
    assert other.get(f"/api/v1/exports/{sid}").status_code == 404
    with Session(database) as db:
        assert db.get(Note, sid).data["report"]["project_revision"] == 1
        assert db.scalar(select(Audit).where(Audit.action == "report.exported")).data["snapshot_id"] == sid
    with pytest.raises(DBAPIError, match="immutable"):
        with database.begin() as connection:
            connection.execute(text("UPDATE notes SET data='{}'::jsonb WHERE id=:id"), {"id": sid})


def test_csv_formula_cells_are_escaped():
    from app.modules.workflow import csv_cell

    for value in ["=SUM(1,2)", " +cmd", "-1+2", "@data", "\t=evil", "\r=evil"]:
        assert csv_cell(value).startswith("'")
    assert csv_cell("普通文本") == "普通文本"


def test_closure_requires_original_quantity_inspections_and_replacements(database, client_factory, receipt_scenario):
    customer, contractor = client_factory(), client_factory("contractor-1")
    pid, poid = receipt_scenario["project_id"], receipt_scenario["po_id"]
    due = (datetime.now(ZoneInfo("Asia/Kolkata")).date() - timedelta(days=1)).isoformat()
    path = f"/api/v1/purchase-orders/{poid}"

    def close():
        return post(
            contractor,
            path + "/close",
            {"expected_revision": revision(contractor, pid), "reason": "Reconciled all physical and quality evidence"},
        )

    assert close().status_code == 422
    received = post(
        contractor,
        path + "/receipts",
        {
            "line_id": receipt_scenario["line_id"],
            "quantity": "100",
            "received_date": due,
            "expected_revision": revision(contractor, pid),
        },
    )
    assert received.status_code == 200, received.text
    rid = received.json()["id"]
    assert close().status_code == 422
    inspected = post(
        contractor,
        f"/api/v1/receipts/{rid}/inspect",
        {
            "accepted": "90",
            "rejected": "10",
            "reason": "Ten defects require separate replacement",
            "expected_revision": revision(contractor, pid),
        },
    )
    assert inspected.status_code == 200, inspected.text
    assert close().status_code == 422
    replacement = post(
        contractor,
        path + "/receipts",
        {
            "line_id": receipt_scenario["line_id"],
            "quantity": "10",
            "received_date": due,
            "replacement_for": rid,
            "expected_revision": revision(contractor, pid),
        },
    )
    assert replacement.status_code == 200, replacement.text
    second = post(
        contractor,
        f"/api/v1/receipts/{replacement.json()['id']}/inspect",
        {
            "accepted": "10",
            "rejected": "0",
            "reason": "Replacement inspected and accepted",
            "expected_revision": revision(contractor, pid),
        },
    )
    assert second.status_code == 200
    assert close().status_code == 200
    assert close().status_code == 409
    response = post(
        customer,
        f"/api/v1/projects/{pid}/complete",
        {"expected_revision": revision(customer, pid), "reason": "Customer confirms reconciled completed scope"},
    )
    assert response.status_code == 409, response.text
    with Session(database) as db:
        assert db.get(Project, pid).status == "IN_EXECUTION"
        assert db.get(Project, pid).reserved == Decimal("10000")
