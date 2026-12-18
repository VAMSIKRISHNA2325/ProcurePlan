"""Continue one guided simulated project through alternative sourcing, award and execution UI.

Run verify_v2_final_browser.py first to create the labeled project and its first
grouped requests. All actions use the rendered frontend and separate role contexts.
"""

from datetime import datetime
from zoneinfo import ZoneInfo

from playwright.sync_api import expect, sync_playwright

from verify_v2_final_browser import BASE, BY_ORG, CUSTOMER, EVIDENCE, get, login, wait_for

CASE_NAME = "V2 final guided BOM browser project"


def quick_login(browser, account):
    context = browser.new_context(viewport={"width": 1440, "height": 960}, timezone_id="Asia/Kolkata")
    response = context.request.post(f"{BASE}/api/v1/auth/login", headers={"Origin": BASE},
                                    data={"email": account["email"], "password": account["password"]})
    assert response.status == 200
    return context, context.new_page()


def main():
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    contexts = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome", headless=True)
        try:
            customer_ctx, customer = login(browser, CUSTOMER, "/marketplace")
            contexts.append(customer_ctx)
            project = next(row for row in get(customer_ctx, "/projects") if row["name"] == CASE_NAME)
            project_id = project["id"]
            assert project["status"] == "TENDER_OPEN", project["status"]
            invitations = get(customer_ctx, f"/projects/{project_id}")["invitations"]
            awarded_inv = next(row for row in invitations if row["status"] == "ACCEPTED")
            contractor_ctx, contractor = login(browser, BY_ORG[awarded_inv["contractor_name"]], "/marketplace")
            contexts.append(contractor_ctx)
            invitation_id = awarded_inv["id"]
            requests = [row for row in get(contractor_ctx, "/requests") if row["project_id"] == project_id]
            initial_count = len(requests)
            assert initial_count > 1
            declined_request = next(row for row in requests if row["line_count"] > 1 and row["responded_count"])
            supplier_ctx, supplier = login(browser, BY_ORG[declined_request["supplier_name"]], "/marketplace")
            contexts.append(supplier_ctx)
            supplier.goto(f"{BASE}/marketplace/requests/{declined_request['id']}")
            request_detail = get(supplier_ctx, f"/requests/{declined_request['id']}")
            first = request_detail["lines"][0]
            bom_line = first["data"]["line"]
            if first["response"]["status"] != "DECLINED":
                supplier.locator(f'select[name="status:{first["id"]}"]').select_option("DECLINED")
                supplier.get_by_role("button", name="Submit Quotation").click()
                wait_for(supplier_ctx, f"/requests/{declined_request['id']}",
                         lambda value: value["lines"][0]["response"]["status"] == "DECLINED")

            matches = get(contractor_ctx, f"/invitations/{invitation_id}/matches")
            row = next(item for item in matches["matches"] if item["line_id"] == bom_line["id"])
            requested = {(pair["line_id"], pair["offer_id"]) for pair in matches["requested_pairs"]}
            alternative = next(offer for offer in row["top_five"]
                               if (bom_line["id"], offer["offer_id"]) not in requested)
            contractor.goto(f"{BASE}/marketplace/invitations/{invitation_id}")
            contractor.locator("details").filter(has_text=bom_line["item_name"]).last.locator("summary").click()
            contractor.get_by_label(f"Request {bom_line['item_name']} from {alternative['supplier_name']}").check()
            contractor.get_by_role("button", name="Request additional suppliers").click()
            requests = wait_for(contractor_ctx, "/requests", lambda values: sum(
                value["project_id"] == project_id for value in values) > initial_count)
            requests = [value for value in requests if value["project_id"] == project_id]
            assert any(value["supplier_name"] == alternative["supplier_name"] for value in requests)

            for request in requests:
                if request["responded_count"] == request["line_count"]:
                    continue
                context, page = quick_login(browser, BY_ORG[request["supplier_name"]])
                contexts.append(context)
                page.goto(f"{BASE}/marketplace/requests/{request['id']}")
                expect(page.get_by_role("heading", name=CASE_NAME, level=1)).to_be_visible()
                page.get_by_role("button", name="Submit Quotation").click()
                saved = wait_for(context, f"/requests/{request['id']}",
                                 lambda value: value["responded_count"] == value["line_count"])
                assert all(line["response"]["status"] == "CONFIRMED" for line in saved["lines"])
                context.close()
                contexts.pop()
            covered = wait_for(contractor_ctx, f"/invitations/{invitation_id}/readiness",
                               lambda value: value["covered_lines"] == value["total_lines"])
            assert covered["total_lines"] > 20
            contractor.reload()
            expect(contractor.get_by_role("button", name="Build feasible allocation")).to_be_enabled()
            contractor.get_by_role("button", name="Build feasible allocation").click()
            wait_for(contractor_ctx, f"/invitations/{invitation_id}/readiness",
                     lambda value: bool(value["allocation_id"]))
            expect(contractor.get_by_role("heading", name="Submit contractor bid")).to_be_visible()
            contractor.get_by_label("Proposal terms").fill("Simulated browser bid with confirmed supplier coverage")
            contractor.get_by_role("button", name="Submit bid to customer").click()
            wait_for(contractor_ctx, f"/invitations/{invitation_id}", lambda value: bool(value["bid"]))

            for invitation in invitations:
                if invitation["id"] == invitation_id or invitation["status"] not in {"PENDING", "ACCEPTED"}:
                    continue
                context, page = quick_login(browser, BY_ORG[invitation["contractor_name"]])
                contexts.append(context)
                page.goto(f"{BASE}/marketplace/invitations/{invitation['id']}")
                if invitation["status"] == "ACCEPTED":
                    page.once("dialog", lambda dialog: dialog.accept())
                    page.get_by_role("button", name="Withdraw before bid").click()
                else:
                    page.get_by_role("button", name="Decline", exact=True).click()
                wait_for(context, f"/invitations/{invitation['id']}",
                         lambda value: value["invitation"]["status"] == "DECLINED")
                context.close()
                contexts.pop()

            customer.goto(f"{BASE}/marketplace/projects/{project_id}")
            expect(customer.get_by_role("heading", name="Compare submitted bids")).to_be_visible()
            customer.get_by_text("Compare itemized proposals and scores").click()
            customer.screenshot(path=str(EVIDENCE / "complete-bid-comparison.png"), full_page=True)
            customer.locator('input[name="bid"]').first.check()
            customer.once("dialog", lambda dialog: dialog.accept())
            customer.get_by_role("button", name="Select contractor").click()
            wait_for(customer_ctx, f"/projects/{project_id}",
                     lambda value: value["status"] == "CONTRACTOR_AWARDED")

            contractor.goto(f"{BASE}/marketplace/projects/{project_id}/execution")
            contractor.get_by_label("Engineering scope and review notes").fill(
                "Simulated confirmed allocation reviewed for project execution")
            contractor.get_by_role("button", name="Submit engineering BOQ", exact=True).click()
            state = wait_for(contractor_ctx, f"/projects/{project_id}/execution", lambda value: bool(value["plan"]))
            customer.goto(f"{BASE}/marketplace/projects/{project_id}/execution")
            customer.get_by_role("button", name="Approve engineering BOQ").click()
            wait_for(customer_ctx, f"/projects/{project_id}/execution",
                     lambda value: value["plan"]["status"] == "APPROVED")
            contractor.reload()
            contractor.get_by_role("button", name="Calculate and save schedule").click()
            wait_for(contractor_ctx, f"/projects/{project_id}/execution", lambda value: bool(value["schedule"]))
            contractor.get_by_role("button", name="Prepare grouped purchase orders").click()
            state = wait_for(contractor_ctx, f"/projects/{project_id}/execution", lambda value: bool(value["orders"]))
            assert len(state["orders"]) > 1
            customer.reload()
            customer.get_by_role("button", name="Release PO").first.click()
            state = wait_for(customer_ctx, f"/projects/{project_id}/execution",
                             lambda value: any(order["released_at"] for order in value["orders"]))
            order = next(item for item in state["orders"] if item["released_at"])
            delivery_ctx, delivery_page = quick_login(browser, BY_ORG[order["supplier_name"]])
            contexts.append(delivery_ctx)
            delivery_page.goto(f"{BASE}/marketplace/orders/{order['id']}")
            line = get(delivery_ctx, f"/orders/{order['id']}")["lines"][0]
            today = datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat()
            delivery_page.locator('select[name="status"]').select_option("DELIVERED")
            delivery_page.locator('input[name="quantity"]').fill(str(line["quantity"]))
            delivery_page.locator('input[name="expected_date"]').fill(today)
            delivery_page.locator('input[name="actual_date"]').fill(today)
            delivery_page.get_by_role("button", name="Save delivery update").click()
            wait_for(delivery_ctx, f"/orders/{order['id']}",
                     lambda value: float(value["lines"][0]["delivered"]) > 0)
            contractor.reload()
            receipt_form = contractor.locator('form.v2-order-form').filter(has_text=order["supplier_name"]).first
            receipt_form.locator('select[name="line_id"]').select_option(line["line_id"])
            receipt_form.locator('input[name="quantity"]').fill(str(line["quantity"]))
            receipt_form.locator('input[name="received_date"]').fill(today)
            receipt_form.get_by_role("button", name="Record physical receipt").click()
            state = wait_for(contractor_ctx, f"/projects/{project_id}/execution",
                             lambda value: any(row["line_id"] == line["line_id"] for row in value["receipts"]))
            receipt = next(row for row in state["receipts"] if row["line_id"] == line["line_id"])
            contractor.get_by_role("button", name="Record inspection").first.click()
            wait_for(contractor_ctx, f"/projects/{project_id}/execution",
                     lambda value: any(row["receipt_id"] == receipt["id"] for row in value["inspections"]))
            customer.reload()
            expect(customer.get_by_label("Project Gantt chart")).to_be_visible()
            customer.screenshot(path=str(EVIDENCE / "complete-customer-execution.png"), full_page=True)
            print("One guided project: declined item, alternative supplier, all quotes, bid, award, schedule, PO, delivery, receipt and inspection passed")
        finally:
            for context in reversed(contexts):
                context.close()
            browser.close()


if __name__ == "__main__":
    main()
