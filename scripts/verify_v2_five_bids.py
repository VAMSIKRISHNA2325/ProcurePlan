"""Five quote-backed bids and simultaneous award attempts on a disposable V2 DB.

Requires an already seeded *_test/*_disposable DATABASE_URL and private V2
credentials under .runtime. Creates one labeled simulated project; never resets data.
"""

import json
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.db import SessionLocal
from app.main import app
from app.models import Profile, V2Award


def checked(response, status=200):
    assert response.status_code == status, f"HTTP {response.status_code}: {response.text[:400]}"
    return response.json()


def main():
    assert os.environ["DATABASE_URL"].rsplit("/", 1)[-1].endswith(("_test", "_disposable"))
    private = Path(os.environ["V2_TEST_CREDENTIALS_PATH"])
    assert ".runtime" in private.parts
    accounts = json.loads(private.read_text(encoding="utf-8"))["v2"]["accounts"]
    by_id = {account["user_id"]: account for account in accounts}
    clients = []

    def login(account):
        client = TestClient(app, headers={"Origin": "http://localhost:3000"})
        token = checked(client.post("/api/v1/auth/login", json={
            "email": account["email"], "password": account["password"]}))["csrf_token"]
        client.headers["X-CSRF-Token"] = token
        clients.append(client)
        return client

    def get(client, path):
        return checked(client.get(f"/api/v1/v2{path}"))

    def revision(client, project_id):
        return get(client, f"/projects/{project_id}")["revision"]

    def post(client, path, body, status=200):
        return checked(client.post(f"/api/v1/v2{path}", json=body,
                    headers={"Idempotency-Key": str(uuid4())}), status)

    try:
        customer = login(by_id["CU001"])
        category = get(customer, "/categories")[0]
        project_id = post(customer, "/projects", {
            "name": "V2 five bid disposable acceptance", "category_id": category["id"],
            "location": "Amritsar, Simulated comparison site", "region": "Punjab",
            "ac_mw": "0.5", "dc_ac_ratio": "1.2", "site_acres": "2.43",
            "budget_min_inr": "0", "budget_max_inr": "100000000",
            "target_duration_days": 160, "tender_response_days": 7,
            "supplier_response_days": 3, "cost_weight_pct": 40,
            "quality_weight_pct": 30, "schedule_weight_pct": 20,
            "risk_weight_pct": 10,
        })["project_id"]
        shortlist = get(customer, f"/projects/{project_id}/shortlist")["top_five"]
        assert len(shortlist) == 5
        post(customer, f"/projects/{project_id}/tender", {
            "org_ids": [row["org_id"] for row in shortlist],
            "expected_revision": revision(customer, project_id)})
        contractors = []
        for row in shortlist:
            client = login(by_id[row["external_id"]])
            invitation_id = next(inv["id"] for inv in get(client, "/invitations")
                                 if inv["project_id"] == project_id)
            post(client, f"/invitations/{invitation_id}/respond", {
                "decision": "PREPARE", "expected_revision": revision(client, project_id)})
            contractors.append((client, invitation_id))
        # One compatible, disclosed higher-quantity variant must require explicit acceptance.
        variant_client, variant_invitation = contractors[0]
        proposal = get(variant_client, f"/invitations/{variant_invitation}")["proposal"]["data"]["lines"]
        edits = [{"id": line["id"], "quantity": str(Decimal(line["quantity"]) + (1 if index == 0 else 0)),
                  "required_by": line["required_by"]} for index, line in enumerate(proposal)]
        changed = checked(variant_client.patch(f"/api/v1/v2/invitations/{variant_invitation}/proposal",
            json={"lines": edits, "reason": "Disclose one additional unit",
                  "expected_revision": revision(variant_client, project_id)},
            headers={"Idempotency-Key": str(uuid4())}))
        assert changed["deviations"]
        with SessionLocal() as db:
            supplier_by_org = {row.org_id: row.data["external_id"] for row in db.scalars(
                select(Profile).where(Profile.kind == "supplier")) if "external_id" in row.data}
        suppliers = {}
        grouped_requests = 0
        for contractor, invitation_id in contractors:
            matches = get(contractor, f"/invitations/{invitation_id}/matches")["matches"]
            assert matches and all(row["top_five"] for row in matches)
            pairs = [{"line_id": row["line_id"], "offer_id": row["top_five"][0]["offer_id"]}
                     for row in matches]
            issued = post(contractor, f"/invitations/{invitation_id}/requests", {
                "selected": pairs, "expected_revision": revision(contractor, project_id)})
            assert issued["line_supplier_pair_count"] == len(pairs)
            grouped_requests += issued["group_count"]
            assert get(contractor, f"/invitations/{invitation_id}/readiness")["covered_lines"] == 0
            for request_id in issued["request_ids"]:
                request = get(contractor, f"/requests/{request_id}")
                supplier_id = supplier_by_org[request["supplier_org_id"]]
                supplier = suppliers.setdefault(supplier_id, None)
                if supplier is None:
                    supplier = login(by_id[supplier_id])
                    suppliers[supplier_id] = supplier
                responses = []
                for entry in request["lines"]:
                    line = entry["data"]["line"]
                    offer = entry["data"]["indicative_offer"]
                    responses.append({"request_line_id": entry["id"], "status": "CONFIRMED",
                        "quantity": line["quantity"], "unit_price_inr": offer["unit_price_inr"],
                        "brand": offer["brand"], "model": offer["model"],
                        "specification": line["specification"], "unit": line["unit"],
                        "delivery_date": (date.today() + timedelta(days=30)).isoformat(),
                        "valid_until": (datetime.now(timezone.utc) + timedelta(days=30)).isoformat()})
                post(supplier, f"/requests/{request_id}/responses", {
                    "lines": responses, "expected_revision": revision(supplier, project_id)})
            ready = get(contractor, f"/invitations/{invitation_id}/readiness")
            assert ready["covered_lines"] == ready["total_lines"] == len(matches)
            allocation = post(contractor, f"/invitations/{invitation_id}/allocation", {
                "expected_revision": revision(contractor, project_id)})
            assert allocation["status"] == "OPTIMAL"
            accepted = post(contractor, f"/invitations/{invitation_id}/respond", {
                "decision": "ACCEPT", "expected_revision": revision(contractor, project_id)})
            assert accepted["status"] == "ACCEPTED"
            bid = post(contractor, f"/invitations/{invitation_id}/bid", {
                "duration_days": 150, "terms": "Simulated five-bid comparison, no commitment",
                "expected_revision": revision(contractor, project_id)})
            assert bid["bid"]["status"] == "SUBMITTED"
        comparison = get(customer, f"/projects/{project_id}/comparison")
        assert len(comparison["bids"]) == len(comparison["ranking"]) == 5
        assert all(bid["eligible"] for bid in comparison["bids"])
        variant_bid = next(bid for bid in comparison["bids"] if bid["invitation_id"] == variant_invitation)
        assert variant_bid["deviations"]
        version = revision(customer, project_id)
        post(customer, f"/projects/{project_id}/award", {
            "bid_id": variant_bid["id"], "reason": "Reviewed compatible alternate proposal",
            "accept_variant": False, "expected_revision": version}, 422)
        lower = comparison["ranking"][-1]
        post(customer, f"/projects/{project_id}/award", {
            "bid_id": lower["bid_id"], "reason": "", "accept_variant": True,
            "expected_revision": version}, 422)
        other_customer = login(by_id["CU001"])
        body = {"bid_id": variant_bid["id"], "reason": "Reviewed compatible alternate proposal",
                "accept_variant": True, "expected_revision": version}
        def award_raw(client):
            return client.post(f"/api/v1/v2/projects/{project_id}/award", json=body,
                               headers={"Idempotency-Key": str(uuid4())}).status_code
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(award_raw, (customer, other_customer)))
        assert sorted(outcomes) == [200, 409], outcomes
        award = get(customer, f"/projects/{project_id}")
        assert award["status"] == "CONTRACTOR_AWARDED"
        with SessionLocal() as db:
            awards = list(db.scalars(select(V2Award).where(V2Award.project_id == project_id,
                                                        V2Award.active.is_(True))))
            assert len(awards) == 1 and awards[0].bid_id == variant_bid["id"]
        print(f"Five eligible quote-backed bids, {grouped_requests} grouped supplier requests, "
              "variant acceptance and one concurrent award: passed")
    finally:
        for client in clients:
            client.close()


if __name__ == "__main__":
    main()
