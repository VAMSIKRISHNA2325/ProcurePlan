"""Real PostgreSQL retry, privacy and explicitly dated notification evidence."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import worker
from app.models import (
    Boq,
    Delivery,
    Inspection,
    Invitation,
    Notification,
    Outbox,
    Portfolio,
    Project,
    PurchaseOrder,
    Receipt,
    Rfq,
    Tender,
)

pytestmark = pytest.mark.integration
AS_OF = datetime(2027, 3, 10, 6, tzinfo=timezone.utc)


def test_savepoint_failure_preserves_other_jobs_and_backoff(database, dataset, monkeypatch):
    with Session(database, expire_on_commit=False) as db:
        failing = Outbox(
            event="rfq.negotiation",
            data={"recipients": [dataset["supplier-1"]["org_id"]], "destination": "/workspace"},
            available_at=AS_OF,
        )
        valid = Outbox(
            event="rfq.negotiation",
            data={"recipients": [dataset["supplier-2"]["org_id"]], "destination": "/workspace"},
            available_at=AS_OF,
        )
        db.add_all([failing, valid])
        db.commit()
        failing_id, valid_id = failing.id, valid.id
    real_delivery = worker.deliver_notifications

    def fail_after_insert(db, event, as_of):
        real_delivery(db, event, as_of)
        if event.id == failing_id:
            raise RuntimeError("Injected delivery failure after a real notification insert")

    monkeypatch.setattr(worker, "deliver_notifications", fail_after_insert)
    assert worker.drain_once(AS_OF) == 1
    with Session(database) as db:
        failed = db.get(Outbox, failing_id)
        assert failed.attempts == 1 and failed.processed_at is None
        assert failed.available_at == AS_OF + timedelta(seconds=30)
        assert db.get(Outbox, valid_id).processed_at == AS_OF
        notices = list(db.scalars(select(Notification)))
        assert len(notices) == 1 and notices[0].user_id == dataset["supplier-2"]["user_id"]
    assert worker.drain_once(AS_OF + timedelta(seconds=29)) == 0
    monkeypatch.setattr(worker, "deliver_notifications", real_delivery)
    assert worker.drain_once(AS_OF + timedelta(seconds=30)) == 1
    with Session(database) as db:
        failed = db.get(Outbox, failing_id)
        assert failed.attempts == 2 and failed.processed_at is not None
        assert len(list(db.scalars(select(Notification)))) == 2
        failed.processed_at = None
        db.commit()
    assert worker.drain_once(AS_OF + timedelta(seconds=30)) == 1
    with Session(database) as db:
        assert len(list(db.scalars(select(Notification)))) == 2
        assert db.get(Outbox, failing_id).attempts == 3


def test_malformed_job_reaches_visible_failure_limit_without_spin(database, dataset):
    with Session(database, expire_on_commit=False) as db:
        event = Outbox(event="test.failure", data={"recipients": "not-an-array"}, available_at=AS_OF)
        db.add(event)
        db.commit()
        event_id = event.id
    cutoff = AS_OF
    # Independent concrete policy expectations: exponential delay with 1-hour cap.
    for attempt, delay in enumerate([30, 60, 120, 240, 480, 960, 1920, 3600], start=1):
        assert worker.drain_once(cutoff) == 0
        with Session(database) as db:
            failed = db.get(Outbox, event_id)
            assert failed.attempts == attempt and failed.processed_at is None
            assert failed.available_at == cutoff + timedelta(seconds=delay)
        cutoff += timedelta(seconds=delay)
    assert worker.drain_once(cutoff + timedelta(days=100)) == 0
    with Session(database) as db:
        assert db.get(Outbox, event_id).attempts == 8
        assert list(db.scalars(select(Notification))) == []


def test_explicit_private_recipients_and_generic_titles(database, dataset):
    with Session(database) as db:
        db.add(
            Outbox(
                project_id=dataset["project"]["id"],
                event="supplier-price-1234567",
                data={
                    "recipients": [dataset["supplier-1"]["org_id"]],
                    "destination": "/workspace",
                    "competitor_name": "Private competitor",
                    "quoted_value": "1234567",
                },
                available_at=AS_OF,
            )
        )
        db.commit()
    assert worker.drain_once(AS_OF) == 1
    with Session(database) as db:
        notices = list(db.scalars(select(Notification)))
        assert len(notices) == 1 and notices[0].user_id == dataset["supplier-1"]["user_id"]
        assert notices[0].title == "ProcurePlan update"
        assert "1234567" not in notices[0].title and "competitor" not in notices[0].title.lower()


@pytest.fixture
def scheduled_case(database, dataset):
    """Pre-existing simulated commitments isolate scheduler date/recipient policy."""
    with Session(database, expire_on_commit=False) as db:
        project = db.get(Project, dataset["project"]["id"])
        project.contractor_org_id = dataset["contractor-1"]["org_id"]
        project.status = "IN_EXECUTION"
        other = db.get(Project, dataset["other-project"]["id"])
        other.status = "CANCELLED"
        tender = Tender(
            project_id=project.id,
            version=1,
            status="OPEN",
            deadline=AS_OF + timedelta(hours=12),
            data={"fixture": "Simulated notification test"},
        )
        ignored_tender = Tender(
            project_id=other.id,
            version=1,
            status="OPEN",
            deadline=AS_OF - timedelta(hours=12),
            data={"fixture": "Closed simulated project"},
        )
        db.add_all([tender, ignored_tender])
        db.flush()
        for slug in ["contractor-1", "contractor-2"]:
            db.add(
                Invitation(
                    project_id=project.id,
                    tender_id=tender.id,
                    org_id=dataset[slug]["org_id"],
                    kind="contractor",
                    baseline_version=1,
                )
            )
        boq = Boq(
            project_id=project.id,
            version=1,
            status="APPROVED",
            actor_id=dataset["contractor-1"]["user_id"],
            data={"fixture": "Simulated scheduler test", "lines": []},
        )
        db.add(boq)
        db.flush()
        rfq = Rfq(
            project_id=project.id,
            boq_id=boq.id,
            package="modules",
            version=1,
            status="OPEN",
            deadline=AS_OF - timedelta(hours=1),
            data={"fixture": "Simulated scheduler test"},
        )
        db.add(rfq)
        db.flush()
        db.add(
            Invitation(
                project_id=project.id,
                rfq_id=rfq.id,
                org_id=dataset["supplier-1"]["org_id"],
                kind="supplier",
                baseline_version=1,
            )
        )
        portfolio = Portfolio(
            project_id=project.id,
            run_ids=[],
            total=10000,
            status="APPROVED",
            actor_id=dataset["contractor-1"]["user_id"],
            data={"fixture": "Simulated scheduler test"},
        )
        db.add(portfolio)
        db.flush()
        draft = PurchaseOrder(
            project_id=project.id,
            supplier_org_id=dataset["supplier-2"]["org_id"],
            portfolio_id=portfolio.id,
            status="DRAFT",
            total=10000,
            actor_id=dataset["contractor-1"]["user_id"],
            data={
                "lines": [
                    {
                        "line_id": "draft",
                        "procurement_dates": {"latest_initiation": "2027-03-09", "latest_release": "2027-03-10"},
                    }
                ]
            },
        )
        incomplete = PurchaseOrder(
            project_id=project.id,
            supplier_org_id=dataset["supplier-1"]["org_id"],
            portfolio_id=portfolio.id,
            status="ACKNOWLEDGED",
            total=10000,
            actor_id=dataset["contractor-1"]["user_id"],
            released_at=AS_OF - timedelta(days=5),
            data={
                "lines": [{"line_id": "modules", "quantity": "100"}],
                "tranches": [{"id": "modules", "quantity": "100", "due_date": "2027-03-09"}],
            },
        )
        completed = PurchaseOrder(
            project_id=project.id,
            supplier_org_id=dataset["supplier-3"]["org_id"],
            portfolio_id=portfolio.id,
            status="ACKNOWLEDGED",
            total=1000,
            actor_id=dataset["contractor-1"]["user_id"],
            released_at=AS_OF - timedelta(days=5),
            data={
                "lines": [{"line_id": "completed", "quantity": "20"}],
                "tranches": [{"id": "completed", "quantity": "20", "due_date": "2027-03-09"}],
            },
        )
        db.add_all([draft, incomplete, completed])
        db.flush()
        original = Receipt(
            project_id=project.id,
            po_id=incomplete.id,
            line_id="modules",
            quantity=90,
            received_date=datetime(2027, 3, 9).date(),
            data={"tranche_id": "modules"},
            actor_id=dataset["contractor-1"]["user_id"],
        )
        db.add(original)
        db.flush()
        db.add(
            Inspection(
                project_id=project.id,
                receipt_id=original.id,
                accepted=80,
                rejected=10,
                data={"reason": "Simulated defects"},
                actor_id=dataset["contractor-1"]["user_id"],
            )
        )
        db.add(
            Receipt(
                project_id=project.id,
                po_id=incomplete.id,
                line_id="modules",
                quantity=10,
                received_date=datetime(2027, 3, 10).date(),
                data={"tranche_id": "modules", "replacement_for": original.id},
                actor_id=dataset["contractor-1"]["user_id"],
            )
        )
        db.add(
            Receipt(
                project_id=project.id,
                po_id=completed.id,
                line_id="completed",
                quantity=20,
                received_date=datetime(2027, 3, 9).date(),
                data={"tranche_id": "completed"},
                actor_id=dataset["contractor-1"]["user_id"],
            )
        )
        db.add(
            Delivery(
                project_id=project.id,
                po_id=incomplete.id,
                line_id="modules",
                status="DELIVERED",
                data={"message": "Supplier reports delivery; physical original receipt remains incomplete"},
                actor_id=dataset["supplier-1"]["user_id"],
            )
        )
        db.commit()
        return {
            "project_id": project.id,
            "draft_id": draft.id,
            "incomplete_id": incomplete.id,
            "completed_id": completed.id,
            "tender_id": tender.id,
            "rfq_id": rfq.id,
        }


def test_scheduled_deadlines_order_dates_and_receipts_are_deduped(database, dataset, scheduled_case):
    assert worker.schedule_once(AS_OF) == 7
    assert worker.schedule_once(AS_OF + timedelta(minutes=1)) == 0
    assert worker.drain_once(AS_OF + timedelta(minutes=1)) == 7
    with Session(database) as db:
        events = list(db.scalars(select(Outbox)))
        assert len(events) == 7 and all(e.dedupe_key for e in events)
        by_type = {e.event: e for e in events}
        assert set(by_type) == {
            "tender.invitation.reminder",
            "tender.deadline.due",
            "rfq.deadline.passed",
            "purchase_order.initiation.overdue",
            "purchase_order.release.due",
            "purchase_order.receipt.overdue",
        }
        audiences = {
            "tender.deadline.due": {dataset[s]["user_id"] for s in ["customer", "contractor-1", "contractor-2"]},
            "rfq.deadline.passed": {dataset[s]["user_id"] for s in ["contractor-1", "supplier-1"]},
            "purchase_order.initiation.overdue": {dataset[s]["user_id"] for s in ["customer", "contractor-1"]},
            "purchase_order.release.due": {dataset[s]["user_id"] for s in ["customer", "contractor-1"]},
            "purchase_order.receipt.overdue": {
                dataset[s]["user_id"] for s in ["customer", "contractor-1", "supplier-1"]
            },
        }
        for event_type, expected in audiences.items():
            actual = set(
                db.scalars(select(Notification.user_id).where(Notification.outbox_id == by_type[event_type].id))
            )
            assert actual == expected
        assert by_type["purchase_order.receipt.overdue"].data["resource_id"].startswith(scheduled_case["incomplete_id"])
        assert not any(e.project_id == dataset["other-project"]["id"] for e in events)
        # Ten replacements cannot satisfy the last ten original ordered units.
        db.add(
            Receipt(
                project_id=scheduled_case["project_id"],
                po_id=scheduled_case["incomplete_id"],
                line_id="modules",
                quantity=Decimal("10"),
                received_date=datetime(2027, 3, 10).date(),
                data={"tranche_id": "modules"},
                actor_id=dataset["contractor-1"]["user_id"],
            )
        )
        db.commit()
    assert worker.schedule_once(AS_OF + timedelta(days=1)) == 4
    with Session(database) as db:
        receipt_events = list(db.scalars(select(Outbox).where(Outbox.event == "purchase_order.receipt.overdue")))
        assert len(receipt_events) == 1


def test_scheduler_requires_explicit_timezone():
    with pytest.raises(ValueError, match="timezone-aware"):
        worker.schedule_once(datetime(2027, 3, 10))


def test_unread_count_covers_entire_private_inbox(database, dataset, client_factory):
    with Session(database) as db:
        for _ in range(105):
            db.add(
                Outbox(
                    event="project.created", data={"recipients": [dataset["customer"]["org_id"]]}, available_at=AS_OF
                )
            )
        db.add(
            Outbox(event="project.created", data={"recipients": [dataset["supplier-1"]["org_id"]]}, available_at=AS_OF)
        )
        db.commit()
    while worker.drain_once(AS_OF):
        pass
    customer = client_factory()
    response = customer.get("/api/v1/notifications").json()
    assert len(response["notifications"]) == 100 and response["unread"] == 105
    older = customer.get("/api/v1/notifications?offset=100").json()
    assert len(older["notifications"]) == 5 and older["has_more"] is False
    assert not {n["id"] for n in response["notifications"]} & {n["id"] for n in older["notifications"]}
    assert customer.post(f"/api/v1/notifications/{response['notifications'][0]['id']}/read").status_code == 200
    assert customer.get("/api/v1/notifications").json()["unread"] == 104
    unread = customer.get("/api/v1/notifications?unread_only=true&offset=100").json()
    assert len(unread["notifications"]) == 4 and unread["total"] == 104
    supplier = client_factory("supplier-1")
    assert supplier.get("/api/v1/notifications").json()["unread"] == 1
