"""Disposable, isolated API smoke journey using private V2 credentials.

Requires DATABASE_URL pointing to an already imported database ending in _test or
_disposable and V2_TEST_CREDENTIALS_PATH under .runtime. Does not reset data.
"""

import json
import os
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError

from app.core.db import SessionLocal
from app.main import app
from app.models import Outbox, Profile, User, V2Equipment, V2SupplierOffer


def check(reply, expected=200):
    assert reply.status_code == expected, f"HTTP {reply.status_code}: {reply.text[:500]}"
    return reply.json()


def main():
    assert os.environ["DATABASE_URL"].rsplit("/", 1)[-1].endswith(("_test", "_disposable"))
    credentials_path = Path(os.environ["V2_TEST_CREDENTIALS_PATH"])
    assert ".runtime" in credentials_path.parts
    accounts = json.loads(credentials_path.read_text(encoding="utf-8"))["v2"]["accounts"]
    assert len(accounts) == 84
    account_by_external = {row["user_id"]: row for row in accounts}
    clients = []

    def login(account):
        client = TestClient(app, headers={"Origin": "http://localhost:3000"})
        reply = check(client.post("/api/v1/auth/login", json={"email": account["email"],
                                                              "password": account["password"]}))
        client.headers["X-CSRF-Token"] = reply["csrf_token"]
        clients.append(client)
        return client

    def post(client, path, data, expected=200):
        return check(client.post(f"/api/v1/v2{path}", json=data,
                                 headers={"Idempotency-Key": str(uuid4())}), expected)

    def get(client, path, expected=200):
        return check(client.get(f"/api/v1/v2{path}"), expected)

    def revision(client, project_id):
        return get(client, f"/projects/{project_id}")["revision"]

    def exported_pdf(client, invitation_id, family):
        response = client.get(f"/api/v1/v2/invitations/{invitation_id}/exports/{family}.pdf")
        assert response.status_code == 200, response.text[:500]
        assert response.headers["content-type"] == "application/pdf"
        assert response.content.startswith(b"%PDF-") and len(response.content) > 1000
        destination = os.environ.get("V2_EXPORT_ARTIFACTS_DIR")
        if destination:
            folder = Path(destination).resolve()
            assert folder.is_relative_to(Path(".runtime").resolve())
            folder.mkdir(parents=True, exist_ok=True)
            (folder / f"sample-{family}-{response.headers['X-Report-Snapshot-ID']}.pdf").write_bytes(response.content)
        return response

    try:
        for account in accounts:
            client = login(account)
            me = check(client.get("/api/v1/auth/me"))
            assert me["active_membership"]["role"] == account["role"]
            client.close()
        clients.clear()
        print("Auth: 84/84 local demo accounts")
        with SessionLocal() as db:
            assert db.scalar(select(func.count()).select_from(V2Equipment)) == 42
            assert db.scalar(select(func.count()).select_from(V2SupplierOffer)) == 504
            offer_coverage = db.execute(select(V2SupplierOffer.equipment_id,
                func.count(func.distinct(V2SupplierOffer.org_id))).group_by(V2SupplierOffer.equipment_id)).all()
            assert len(offer_coverage) == 42 and all(count == 12 for _, count in offer_coverage)
            demo_users = db.scalars(select(User).where(User.email.like('%@example.test')))
            assert sum(user.password_hash.startswith('$argon2') for user in demo_users) == 84

        observer = login(account_by_external[next(row["user_id"] for row in accounts if row["role"] == "observer")])
        traffic = get(observer, "/platform/traffic")
        assert all(traffic["accounts_by_role"][role] >= count for role, count in
                   {"customer": 10, "contractor": 25, "supplier": 48, "observer": 1}.items())
        get(observer, "/directory/customers", 403)
        get(observer, "/projects", 403)
        get(observer, "/profile", 403)
        customer = login(account_by_external["CU001"])
        own = get(customer, "/profile")
        updated_contact = check(customer.patch("/api/v1/v2/profile", json={
            "full_name": own["name"], "email": own["email"],
            "contact_name": own["contact_name"], "phone": "0123456789",
            "address": own["address"], "website": own["website"],
            "expected_revision": own["revision"]},
            headers={"Idempotency-Key": str(uuid4())}))
        assert updated_contact["revision"] == own["revision"] + 1
        assert get(customer, "/profile")["phone"] == "0123456789"
        feedback = post(customer, "/feedback", {"category": "SUGGESTION", "subject": "Schedule view",
                     "message": "Please show material timing alerts in the execution workspace."})
        assert feedback["feedback_id"] in {row["id"] for row in get(
            observer, "/platform/feedback?category=SUGGESTION")["rows"]}
        category = get(customer, "/categories")[0]
        assert get(customer, "/planning-limits") == {"works": 100, "fee": 100, "contingency": 100}
        payload = {"name": "V2 disposable sourcing journey", "category_id": category["id"],
            "location": "Amritsar, Test site", "region": "Punjab", "ac_mw": "0.5", "dc_ac_ratio": "1.2",
            "site_acres": "2.43", "budget_min_inr": "0", "budget_max_inr": "100000000",
            "works_inr": "100000", "contractor_fee_inr": "20000", "contingency_inr": "30000",
            "target_duration_days": 160, "tender_response_days": 7, "supplier_response_days": 3,
            "cost_weight_pct": 40, "quality_weight_pct": 30, "schedule_weight_pct": 20,
            "risk_weight_pct": 10}
        post(customer, "/projects", {**payload, "region": "Gujarat"}, 422)
        created = post(customer, "/projects", payload)
        project_id = created["project_id"]
        detail = get(customer, f"/projects/{project_id}")
        check(customer.patch(f"/api/v1/v2/projects/{project_id}/planning", json={
            **payload, "planned_start_date": detail["planned_start_date"],
            "target_completion_date": detail["target_completion_date"],
            "cost_weight_pct": 35, "quality_weight_pct": 35,
            "works_inr": "120000", "expected_revision": detail["revision"]},
            headers={"Idempotency-Key": str(uuid4())}))
        detail = get(customer, f"/projects/{project_id}")
        assert detail["planning"]["works_inr"] == "120000.00"
        assert detail["config"]["weights"]["cost"] == "35"
        assert len(detail["bom"]["data"]["lines"]) > 20
        initial_lines = detail["bom"]["data"]["lines"]
        available_sku = next(row["item_id"] for row in get(customer, "/equipment")
                             if row["item_id"] not in {line["item_id"] for line in initial_lines})
        initial_edits = [{"id": line["id"], "quantity": line["quantity"],
                          "required_by": line["required_by"]} for line in initial_lines]
        added = check(customer.patch(f"/api/v1/v2/projects/{project_id}/bom", json={
            "lines": initial_edits, "add_lines": [{"item_id": available_sku, "quantity": "2",
            "required_by": detail["target_completion_date"]}], "reason": "Add catalog planning line",
            "expected_revision": revision(customer, project_id)},
            headers={"Idempotency-Key": str(uuid4())}))
        assert len(added["bom"]["lines"]) == len(initial_lines)+1
        removed = check(customer.patch(f"/api/v1/v2/projects/{project_id}/bom", json={
            "lines": initial_edits, "remove_ids": [available_sku],
            "reason": "Remove optional planning line", "expected_revision": revision(customer, project_id)},
            headers={"Idempotency-Key": str(uuid4())}))
        assert len(removed["bom"]["lines"]) == len(initial_lines)
        detail = get(customer, f"/projects/{project_id}")
        shortlist = get(customer, f"/projects/{project_id}/shortlist")
        assert len(shortlist["top_five"]) == 5
        tender = post(customer, f"/projects/{project_id}/tender",
                      {"org_ids": [row["org_id"] for row in shortlist["top_five"]],
                       "expected_revision": revision(customer, project_id)})
        assert len(tender["invitation_ids"]) == 5
        old_bom_lines = detail["bom"]["data"]["lines"]
        edits = [{"id": line["id"], "quantity": str(int(line["quantity"]) + (1 if index == 0 else 0)),
                  "required_by": line["required_by"]} for index, line in enumerate(old_bom_lines)]
        revised = check(customer.patch(f"/api/v1/v2/projects/{project_id}/bom",
            json={"lines": edits, "reason": "Revise first planning quantity", "expected_revision": revision(customer, project_id)},
            headers={"Idempotency-Key": str(uuid4())}))
        assert revised["reissued_tender_id"] != tender["tender_id"]
        assert get(customer, f"/projects/{project_id}")["bom"]["version"] == detail["bom"]["version"] + 1
        get(observer, f"/projects/{project_id}", 403)
        print(f"Project and tender: {len(detail['bom']['data']['lines'])} BOM lines, 5 invitations")
        chosen = shortlist["top_five"][0]
        contractor = login(account_by_external[chosen["external_id"]])
        invitation_id = next(row["id"] for row in get(contractor, "/invitations")
                             if row["project_id"] == project_id)
        pending_matches = get(contractor, f"/invitations/{invitation_id}/matches")
        assert all(row["top_five"] and row["eligible_count"] == len(row["all_eligible"])
                   for row in pending_matches["matches"])
        post(contractor, f"/invitations/{invitation_id}/respond",
             {"decision": "PREPARE", "expected_revision": revision(contractor, project_id)})
        post(contractor, f"/invitations/{invitation_id}/respond",
             {"decision": "ACCEPT", "expected_revision": revision(contractor, project_id)}, 409)
        proposal = get(contractor, f"/invitations/{invitation_id}")["proposal"]["data"]["lines"]
        proposal_edits = [{"id": line["id"], "quantity": line["quantity"],
                           "required_by": line["required_by"]} for line in proposal]
        added_proposal = check(contractor.patch(f"/api/v1/v2/invitations/{invitation_id}/proposal", json={
            "lines": proposal_edits, "add_lines": [{"item_id": available_sku, "quantity": "2",
            "required_by": detail["target_completion_date"]}], "reason": "Add proposal catalog item",
            "expected_revision": revision(contractor, project_id)},
            headers={"Idempotency-Key": str(uuid4())}))
        assert added_proposal["deviations"] == [{"line_id": available_sku, "change": "ADDED",
                                                  "reason": "Add proposal catalog item"}]
        saved_bom_pdf = exported_pdf(contractor, invitation_id, "bom")
        get(customer, f"/invitations/{invitation_id}/exports/bom.pdf", 403)
        check(contractor.patch(f"/api/v1/v2/invitations/{invitation_id}/proposal", json={
            "lines": proposal_edits[1:], "remove_ids": [proposal_edits[0]["id"], available_sku],
            "reason": "Attempt mandatory removal", "expected_revision": revision(contractor, project_id)},
            headers={"Idempotency-Key": str(uuid4())}), 422)
        cleared_proposal = check(contractor.patch(f"/api/v1/v2/invitations/{invitation_id}/proposal", json={
            "lines": proposal_edits, "remove_ids": [available_sku],
            "reason": "Remove my optional addition", "expected_revision": revision(contractor, project_id)},
            headers={"Idempotency-Key": str(uuid4())}))
        assert not cleared_proposal["deviations"]
        archived_bom = contractor.get(f"/api/v1/v2/invitations/{invitation_id}/exports/"
                                     f"{saved_bom_pdf.headers['X-Report-Snapshot-ID']}.pdf")
        assert archived_bom.content == saved_bom_pdf.content
        assert archived_bom.headers["X-Report-Status"] == "Superseded archival snapshot"
        proposed_change = check(contractor.patch(f"/api/v1/v2/invitations/{invitation_id}/proposal", json={
            "lines": [{**line, "proposed_specification": "Optional higher rating for customer review"}
                      if index == 0 else line for index, line in enumerate(proposal_edits)],
            "reason": "Request specification review", "expected_revision": revision(contractor, project_id)},
            headers={"Idempotency-Key": str(uuid4())}))
        assert any(row.get("change") == "PROPOSED_SPECIFICATION" for row in proposed_change["deviations"])
        proposed_line = get(contractor, f"/invitations/{invitation_id}")["proposal"]["data"]["lines"][0]
        assert proposed_line["specification"] == proposal[0]["specification"]
        assert proposed_line["proposed_specification"] == "Optional higher rating for customer review"
        constrained = [{**line, "constraints": {"max_unit_price_inr": "0.01"}} if index == 0 else line
                       for index, line in enumerate(proposal_edits)]
        check(contractor.patch(f"/api/v1/v2/invitations/{invitation_id}/proposal", json={
            "lines": constrained, "reason": "Test strict supplier price limit",
            "expected_revision": revision(contractor, project_id)},
            headers={"Idempotency-Key": str(uuid4())}))
        assert not get(contractor, f"/invitations/{invitation_id}/matches")["matches"][0]["top_five"]
        post(contractor, f"/invitations/{invitation_id}/requests",
             {"expected_revision": revision(contractor, project_id)}, 409)
        check(contractor.patch(f"/api/v1/v2/invitations/{invitation_id}/proposal", json={
            "lines": [{**line, "constraints": {},
                       "proposed_specification": "Optional higher rating for customer review"}
                      if index == 0 else line
                      for index, line in enumerate(proposal_edits)],
            "reason": "Restore feasible supplier sourcing",
            "expected_revision": revision(contractor, project_id)},
            headers={"Idempotency-Key": str(uuid4())}))
        assert get(contractor, f"/invitations/{tender['invitation_ids'][0]}")["invitation"]["status"] == "SUPERSEDED"
        for index, row in enumerate(shortlist["top_five"][1:]):
            other = login(account_by_external[row["external_id"]])
            iid = next(item["id"] for item in get(other, "/invitations") if item["project_id"] == project_id)
            get(other, f"/invitations/{invitation_id}", 404)
            if index == 0:
                post(other, f"/invitations/{iid}/respond",
                     {"decision": "PREPARE", "expected_revision": revision(other, project_id)})
            post(other, f"/invitations/{iid}/respond",
                 {"decision": "DECLINE", "expected_revision": revision(other, project_id)})
            assert get(other, f"/invitations/{iid}")["invitation"]["status"] == "DECLINED"
        matches = get(contractor, f"/invitations/{invitation_id}/matches")
        assert all(row["top_five"] for row in matches["matches"])
        chosen_pairs = [{"line_id": row["line_id"], "offer_id": row["top_five"][0]["offer_id"]}
                        for row in matches["matches"]]
        requested = post(contractor, f"/invitations/{invitation_id}/requests",
                         {"selected": chosen_pairs, "expected_revision": revision(contractor, project_id)})
        assert requested["line_supplier_pair_count"] == len(chosen_pairs)
        assert requested["group_count"] < len(chosen_pairs)
        assert len(get(contractor, f"/invitations/{invitation_id}/matches")["requested_pairs"]) == len(chosen_pairs)
        before = get(contractor, f"/invitations/{invitation_id}/readiness")
        assert before["covered_lines"] == 0
        get(contractor, f"/invitations/{invitation_id}/exports/confirmation.pdf", 409)
        post(contractor, f"/invitations/{invitation_id}/allocation",
             {"expected_revision": revision(contractor, project_id)}, 409)
        print(f"Supplier requests: {requested['group_count']} groups, {len(chosen_pairs)} lines")
        with SessionLocal() as db:
            supplier_by_org = {row.org_id: row.data["external_id"] for row in db.scalars(
                select(Profile).where(Profile.kind == "supplier")) if "external_id" in row.data}
        supplier_clients = {}
        for index, request_id in enumerate(requested["request_ids"]):
            req = get(contractor, f"/requests/{request_id}")
            supplier = login(account_by_external[supplier_by_org[req["supplier_org_id"]]])
            supplier_clients[req["supplier_org_id"]] = supplier
            if len(requested["request_ids"]) > 1:
                foreign = requested["request_ids"][1 if index == 0 else 0]
                get(supplier, f"/requests/{foreign}", 404)
            lines = []
            for entry in req["lines"]:
                line = entry["data"]["line"]
                offer = entry["data"]["indicative_offer"]
                lines.append({"request_line_id": entry["id"], "status": "CONFIRMED",
                    "quantity": line["quantity"], "unit_price_inr": offer["unit_price_inr"],
                    "brand": offer["brand"], "model": offer["model"],
                    "specification": line["specification"], "unit": line["unit"],
                    "delivery_date": (date.today()+timedelta(days=30)).isoformat(),
                    "valid_until": (datetime.now(timezone.utc)+timedelta(days=30)).isoformat()})
            if index == 0:
                declined = [{**lines[0], "status": "DECLINED"}, *lines[1:]]
                post(supplier, f"/requests/{request_id}/responses",
                     {"lines": declined, "expected_revision": revision(supplier, project_id)})
                assert get(contractor, f"/invitations/{invitation_id}/readiness")["missing_line_ids"]
                post(supplier, f"/requests/{request_id}/responses",
                     {"lines": [lines[0]], "expected_revision": revision(supplier, project_id)})
            else:
                post(supplier, f"/requests/{request_id}/responses",
                     {"lines": lines, "expected_revision": revision(supplier, project_id)})
        ready = get(contractor, f"/invitations/{invitation_id}/readiness")
        assert ready["covered_lines"] == ready["total_lines"], ready
        allocated = post(contractor, f"/invitations/{invitation_id}/allocation",
                         {"expected_revision": revision(contractor, project_id)})
        assert len(allocated["selected"]) == len(chosen_pairs)
        exported_pdf(contractor, invitation_id, "confirmation")
        assert get(contractor, f"/invitations/{invitation_id}")["invitation"]["status"] == "SOURCING"
        post(contractor, f"/invitations/{invitation_id}/bid",
             {"duration_days": 150, "terms": "Premature bid is forbidden",
              "expected_revision": revision(contractor, project_id)}, 409)
        accepted = post(contractor, f"/invitations/{invitation_id}/respond",
                        {"decision": "ACCEPT", "expected_revision": revision(contractor, project_id)})
        assert accepted["status"] == "ACCEPTED"
        exported_pdf(contractor, invitation_id, "confirmation")
        bid = post(contractor, f"/invitations/{invitation_id}/bid",
                   {"duration_days": 150, "terms": "Simulated proposal; no external commitment.",
                    "works_inr": "130000", "contractor_fee_inr": "25000",
                    "transportation_inr": "4000", "additional_charges_inr": "1500",
                    "contingency_inr": "35000",
                    "expected_revision": revision(contractor, project_id)})
        assert bid["bid"]["works_inr"] == "130000"
        assert bid["bid"]["transportation_inr"] == "4000"
        assert bid["bid"]["additional_charges_inr"] == "1500"
        assert any(row.get("change") == "PROPOSED_SPECIFICATION" for row in bid["bid"]["deviations"])
        assert Decimal(bid["bid"]["total_inr"]) == (Decimal(bid["bid"]["material_total_inr"])
            + Decimal("130000") + Decimal("4000") + Decimal("1500") + Decimal("25000") + Decimal("35000"))
        compared = get(customer, f"/projects/{project_id}/comparison")
        assert len(compared["ranking"]) == 1
        post(customer, f"/projects/{project_id}/award",
             {"bid_id": bid["bid"]["id"], "expected_revision": revision(customer, project_id)}, 422)
        awarded = post(customer, f"/projects/{project_id}/award",
                       {"bid_id": bid["bid"]["id"], "accept_variant": True,
                        "expected_revision": revision(customer, project_id)})
        assert awarded["status"] == "CONTRACTOR_AWARDED"
        awarded_project = get(customer, f"/projects/{project_id}")
        assert awarded_project["status"] == "CONTRACTOR_AWARDED"
        assert Decimal(awarded_project["planning"]["works_inr"]) == Decimal("135500")
        post(customer, f"/projects/{project_id}/award",
             {"bid_id": bid["bid"]["id"], "expected_revision": revision(customer, project_id)}, 409)
        get(observer, f"/projects/{project_id}/execution", 403)
        get(other, f"/projects/{project_id}/execution", 404)
        execution = get(contractor, f"/projects/{project_id}/execution")
        assert execution["award"]["selected"]
        plan = post(contractor, f"/projects/{project_id}/execution/plan", {
            "notes": "Engineering review of selected supplier materials",
            "line_notes": {}, "expected_revision": revision(contractor, project_id)})
        post(customer, f"/projects/{project_id}/execution/plan/{plan['plan_id']}/approve", {
            "expected_revision": revision(customer, project_id)})
        selected_line_ids = [line["line_id"] for line in execution["award"]["selected"]]
        activities = [
            {"id": "engineering", "name": "Detailed engineering", "duration": 10,
             "predecessors": [], "material_line_ids": []},
            {"id": "civil", "name": "Civil construction", "duration": 20,
             "predecessors": ["engineering"], "material_line_ids": []},
            {"id": "procurement", "name": "Procurement preparation", "duration": 15,
             "predecessors": ["engineering"], "material_line_ids": []},
            {"id": "installation", "name": "Equipment installation", "duration": 25,
             "predecessors": ["civil", "procurement"], "material_line_ids": selected_line_ids},
            {"id": "commissioning", "name": "Testing and commissioning", "duration": 10,
             "predecessors": ["installation"], "material_line_ids": []},
        ]
        scheduled = post(contractor, f"/projects/{project_id}/execution/schedule", {
            "activities": activities, "expected_revision": revision(contractor, project_id)})
        assert len(scheduled["result"]["material_requirements"]) == len(selected_line_ids)
        critical = [row["id"] for row in scheduled["result"]["critical_path"] if row["critical"]]
        assert critical[-2:] == ["installation", "commissioning"]
        assert scheduled["result"]["material_requirements"]
        progress = post(contractor, f"/projects/{project_id}/execution/activities/engineering/progress", {
            "actual_start_date": date.today().isoformat(), "progress_pct": "20.00",
            "note": "Simulated engineering work begun", "expected_revision": revision(contractor, project_id)})
        assert progress["progress_pct"] == "20.00"
        post(contractor, f"/projects/{project_id}/execution/activities/engineering/progress", {
            "actual_start_date": date.today().isoformat(), "progress_pct": "10.00",
            "note": "Regressing progress must fail", "expected_revision": revision(contractor, project_id)}, 409)
        assert get(customer, f"/projects/{project_id}/execution")["activity_progress"]["engineering"]["progress_pct"] == "20.00"
        prepared = post(contractor, f"/projects/{project_id}/execution/orders/prepare", {
            "expected_revision": revision(contractor, project_id)})
        assert prepared["order_count"] >= 1
        for order_id in prepared["order_ids"]:
            post(customer, f"/projects/{project_id}/execution/orders/{order_id}/release", {
                "expected_revision": revision(customer, project_id)})
        delayed_activities = [{**activity, "duration": 190} if activity["id"] == "civil" else activity
                              for activity in activities]
        post_release = post(contractor, f"/projects/{project_id}/execution/schedule", {
            "activities": delayed_activities, "reason": "Simulated site delay affecting supplier planning",
            "expected_revision": revision(contractor, project_id)})
        assert post_release["version"] == scheduled["version"] + 1
        assert post_release["result"]["target_variance"] > 0
        with SessionLocal() as db:
            notified = db.scalar(select(func.count(Outbox.id)).where(
                Outbox.project_id == project_id,
                Outbox.event == "v2.delivery.forecast.changed"))
            assert notified, "Released suppliers did not receive the changed delivery forecast"
        execution = get(contractor, f"/projects/{project_id}/execution")
        for order in execution["orders"]:
            supplier = supplier_clients[order["supplier_org_id"]]
            own_order = get(supplier, f"/orders/{order['id']}")
            assert own_order["project_id"] == project_id
            foreign_supplier = next(client for org, client in supplier_clients.items()
                                    if org != order["supplier_org_id"])
            get(foreign_supplier, f"/orders/{order['id']}", 404)
            for line in order["lines"]:
                post(supplier, f"/projects/{project_id}/execution/orders/{order['id']}/delivery", {
                    "line_id": line["line_id"], "status": "DELIVERED", "quantity": line["quantity"],
                    "expected_date": date.today().isoformat(), "actual_date": date.today().isoformat(),
                    "expected_revision": revision(supplier, project_id)})
                receipt = post(contractor, f"/projects/{project_id}/execution/orders/{order['id']}/receipt", {
                    "line_id": line["line_id"], "quantity": line["quantity"],
                    "received_date": date.today().isoformat(),
                    "expected_revision": revision(contractor, project_id)})
                post(contractor, f"/projects/{project_id}/execution/receipts/{receipt['receipt_id']}/inspect", {
                    "accepted": line["quantity"], "rejected": "0",
                    "expected_revision": revision(contractor, project_id)})
        assert all(row["status"] == "CLOSED" for row in get(customer,
            f"/projects/{project_id}/execution")["orders"])
        revised_schedule = post(contractor, f"/projects/{project_id}/execution/schedule", {
            "activities": activities, "reason": "Refresh forecast after recorded delivery and receipt",
            "expected_revision": revision(contractor, project_id)})
        assert revised_schedule["version"] == post_release["version"] + 1
        forecast = get(customer, f"/projects/{project_id}/execution")
        assert forecast["baseline_schedule"]["id"] == scheduled["schedule_id"]
        assert forecast["schedule"]["id"] == revised_schedule["schedule_id"]
        for activity in activities:
            post(contractor, f"/projects/{project_id}/execution/milestones", {
                "activity_id": activity["id"], "completed_date": date.today().isoformat(),
                "expected_revision": revision(contractor, project_id)})
        completed = post(customer, f"/projects/{project_id}/execution/complete", {
            "expected_revision": revision(customer, project_id)})
        assert completed["status"] == "COMPLETED"
        assert get(customer, f"/projects/{project_id}/comparison")["award"]
        with SessionLocal() as db:
            try:
                db.execute(text("UPDATE v2_orders SET total = total + 1 WHERE id = :id"),
                           {"id": prepared["order_ids"][0]})
                db.commit()
                raise AssertionError("Released order terms were mutable")
            except DBAPIError:
                db.rollback()
            try:
                db.execute(text("UPDATE v2_execution_plans SET status = 'DRAFT' WHERE id = :id"),
                           {"id": plan["plan_id"]})
                db.commit()
                raise AssertionError("Approved engineering BOQ was mutable")
            except DBAPIError:
                db.rollback()
        print("Post-award plan, critical path, actual progress, revised forecast, released orders, delivery, inspection and completion: passed")
        profile = get(contractor, "/contractor-profile")
        updated = check(contractor.patch("/api/v1/v2/contractor-profile", json={
            "capacity_mw": str(Decimal(profile["capacity_mw"])+1),
            "committed_mw": profile["committed_mw"], "regions": profile["regions"],
            "expected_revision": profile["revision"]}, headers={"Idempotency-Key": str(uuid4())}))
        assert updated["status"] == "UNVERIFIED"
        assert chosen["external_id"] not in {row["external_id"] for row in get(
            customer, f"/projects/{project_id}/shortlist")["rankings"]}
        ticket_key = str(uuid4())
        ticket_body = {"subject": "Simulated help request", "message": "Local disposable verification only"}
        first = check(customer.post("/api/v1/v2/help/tickets", json=ticket_body,
                                    headers={"Idempotency-Key": ticket_key}))
        second = check(customer.post("/api/v1/v2/help/tickets", json=ticket_body,
                                     headers={"Idempotency-Key": ticket_key}))
        assert first == second
        print("Supplier confirmations, optimal allocation, bid and customer selection: passed")
    finally:
        for client in clients:
            client.close()


if __name__ == "__main__":
    main()
