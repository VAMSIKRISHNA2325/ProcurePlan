"""Finish the persisted guided browser project after a competing contractor withdrawal."""

from datetime import datetime
from zoneinfo import ZoneInfo

from playwright.sync_api import expect, sync_playwright

from verify_v2_complete_browser import CASE_NAME, quick_login
from verify_v2_final_browser import BASE, BY_ORG, CUSTOMER, EVIDENCE, get, login, wait_for


def main():
    contexts = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome", headless=True)
        try:
            customer_ctx, customer = login(browser, CUSTOMER, "/marketplace")
            contexts.append(customer_ctx)
            project = next(row for row in get(customer_ctx, "/projects") if row["name"] == CASE_NAME)
            project_id = project["id"]
            invitations = get(customer_ctx, f"/projects/{project_id}")["invitations"]
            winner = next(row for row in invitations if row["status"] == "BID_SUBMITTED")
            contractor_ctx, contractor = login(browser, BY_ORG[winner["contractor_name"]], "/marketplace")
            contexts.append(contractor_ctx)
            for invitation in invitations:
                if invitation["status"] != "ACCEPTED":
                    continue
                context, page = quick_login(browser, BY_ORG[invitation["contractor_name"]])
                contexts.append(context)
                page.goto(f"{BASE}/marketplace/invitations/{invitation['id']}")
                page.once("dialog", lambda dialog: dialog.accept())
                page.get_by_role("button", name="Withdraw before bid").click()
                wait_for(context, f"/invitations/{invitation['id']}",
                         lambda value: value["invitation"]["status"] == "DECLINED")
                context.close()
                contexts.pop()
            customer.goto(f"{BASE}/marketplace/projects/{project_id}")
            expect(customer.get_by_role("heading", name="Compare submitted bids")).to_be_visible()
            customer.locator('input[name="bid"]').first.check()
            customer.once("dialog", lambda dialog: dialog.accept())
            customer.get_by_role("button", name="Select contractor").click()
            wait_for(customer_ctx, f"/projects/{project_id}",
                     lambda value: value["status"] == "CONTRACTOR_AWARDED")
            customer.screenshot(path=str(EVIDENCE / "complete-customer-award.png"), full_page=True)

            contractor.goto(f"{BASE}/marketplace/projects/{project_id}/execution")
            contractor.get_by_label("Engineering scope and review notes").fill(
                "Simulated confirmed allocation reviewed for project execution")
            contractor.get_by_role("button", name="Submit engineering BOQ", exact=True).click()
            wait_for(contractor_ctx, f"/projects/{project_id}/execution", lambda value: bool(value["plan"]))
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
            supplier_ctx, supplier = quick_login(browser, BY_ORG[order["supplier_name"]])
            contexts.append(supplier_ctx)
            supplier.goto(f"{BASE}/marketplace/orders/{order['id']}")
            line = get(supplier_ctx, f"/orders/{order['id']}")["lines"][0]
            today = datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat()
            supplier.locator('select[name="status"]').select_option("DELIVERED")
            supplier.locator('input[name="quantity"]').fill(str(line["quantity"]))
            supplier.locator('input[name="expected_date"]').fill(today)
            supplier.locator('input[name="actual_date"]').fill(today)
            supplier.get_by_role("button", name="Save delivery update").click()
            wait_for(supplier_ctx, f"/orders/{order['id']}",
                     lambda value: float(value["lines"][0]["delivered"]) > 0)
            supplier.screenshot(path=str(EVIDENCE / "complete-supplier-delivery.png"), full_page=True)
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
            contractor.screenshot(path=str(EVIDENCE / "complete-contractor-inspection.png"), full_page=True)
            customer.reload()
            expect(customer.get_by_label("Project Gantt chart")).to_be_visible()
            customer.screenshot(path=str(EVIDENCE / "complete-customer-execution.png"), full_page=True)
            print("Same guided browser project: alternative quote, award, engineering, Gantt, PO, delivery, receipt and inspection passed")
        finally:
            for context in reversed(contexts):
                context.close()
            browser.close()


if __name__ == "__main__":
    main()
