"""Local-only, separate-role browser verification of the final V2 application."""

import json
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://localhost:3140"
EVIDENCE = ROOT / ".runtime" / "v2-browser-final"
ACCOUNTS = json.loads((ROOT / ".runtime" / "demo-credentials.json").read_text(encoding="utf-8"))["v2"]["accounts"]
BY_ORG = {row["organization"]: row for row in ACCOUNTS}
CUSTOMER = next(row for row in ACCOUNTS if row["user_id"] == "CU001")
ADMIN = next(row for row in ACCOUNTS if row["role"] == "observer")


def check(reply):
    assert reply.status == 200, f"HTTP {reply.status}: {reply.text()[:300]}"
    return reply.json()


def login(browser, account, destination):
    context = browser.new_context(viewport={"width": 1440, "height": 960}, timezone_id="Asia/Kolkata")
    page = context.new_page()
    role = "admin" if account["role"] == "observer" else account["role"]
    page.goto(f"{BASE}/login?role={role}")
    page.get_by_label("Work email").fill(account["email"])
    page.get_by_label("Password").fill(account["password"])
    page.get_by_role("button", name="Sign in", exact=False).click()
    page.wait_for_url(f"**{destination}", timeout=30000)
    return context, page


def paths(page):
    return page.locator('nav[aria-label="Primary navigation"] a').evaluate_all(
        "links => links.map(link => link.getAttribute('href'))")


def get(context, path):
    return check(context.request.get(f"{BASE}/api/v1/v2{path}"))


def wait_for(context, path, predicate, seconds=30):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        value = get(context, path)
        if predicate(value):
            return value
        time.sleep(0.5)
    raise AssertionError(f"Timed out waiting for persisted state at {path}")


def main():
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    contexts = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome", headless=True)
        try:
            customer_ctx, customer = login(browser, CUSTOMER, "/marketplace")
            contexts.append(customer_ctx)
            assert paths(customer) == ["/marketplace/new", "/marketplace", "/profile", "/inbox"]
            expect(customer.get_by_role("heading", name="My Projects", level=1)).to_be_visible()
            projects = get(customer_ctx, "/projects")
            awarded = next(row for row in projects if row["status"] in {"CONTRACTOR_AWARDED", "IN_EXECUTION"})
            comparison = get(customer_ctx, f"/projects/{awarded['id']}/comparison")
            awarded_contractor = BY_ORG[comparison["selected_bid"]["contractor_name"]]
            customer.get_by_role("button", name="Ongoing").click()
            expect(customer.locator(f'a[href="/marketplace/projects/{awarded["id"]}"]').first).to_be_visible()
            customer.screenshot(path=str(EVIDENCE / "customer-projects.png"), full_page=True)

            # A new project remains in one guided journey until the RFQ is sent.
            case_name = "V2 final guided BOM browser project"
            existing = next((row for row in projects if row["name"] == case_name), None)
            if existing is None:
                customer.goto(f"{BASE}/marketplace/new")
                expect(customer.get_by_role("heading", name="Create solar project", level=1)).to_be_visible()
                customer.get_by_label("Project name").fill(case_name)
                customer.get_by_label("Site location").fill("Simulated browser site, Punjab")
                customer.locator('select[name="region"]').select_option(label="Punjab")
                customer.get_by_label("Available land (acres, optional)").fill("3")
                customer.get_by_label("Additional project requirements").fill("Simulated access road for delivery")
                start = datetime.now(ZoneInfo("Asia/Kolkata")).date() + timedelta(days=2)
                customer.get_by_label("Planned start date").fill(start.isoformat())
                customer.get_by_label("Target completion date").fill((start + timedelta(days=160)).isoformat())
                customer.get_by_label("Maximum project budget (INR)").fill("100000000")
                customer.get_by_role("button", name="Generate planning BOM").click()
                expect(customer.get_by_role("heading", name=f"Review {case_name}", level=1)).to_be_visible(timeout=30000)
                expect(customer.get_by_text("Planning bill of materials")).to_be_visible()
                customer.screenshot(path=str(EVIDENCE / "guided-bom-review.png"), full_page=True)
                original = get(customer_ctx, "/projects")
                draft = next(row for row in original if row["name"] == case_name)
                before_lines = get(customer_ctx, f"/projects/{draft['id']}")["bom"]["data"]["lines"]
                customer.locator('input[name^="quantity:"]').first.fill("2")
                customer.locator('input[name="remove"]').last.check()
                customer.locator('select[name="add_item"]').select_option(index=1)
                added_item = customer.locator('select[name="add_item"]').input_value()
                customer.get_by_role("button", name="Save BOM review").click()
                reviewed = wait_for(customer_ctx, f"/projects/{draft['id']}",
                    lambda value: value["bom"]["version"] > 1)
                assert len(reviewed["bom"]["data"]["lines"]) == len(before_lines)
                assert added_item in {line["item_id"] for line in reviewed["bom"]["data"]["lines"]}
                assert before_lines[-1]["item_id"] not in {line["item_id"] for line in reviewed["bom"]["data"]["lines"]}
                customer.get_by_role("button", name="Send RFQ to Selected Contractors").click()
                customer.wait_for_url("**/marketplace", timeout=30000)
            projects = get(customer_ctx, "/projects")
            guided = next(row for row in projects if row["name"] == case_name)
            assert guided["contractor_count"] == 5
            invitations = get(customer_ctx, f"/projects/{guided['id']}")["invitations"]
            invited = invitations[0]
            contractor_ctx, contractor = login(browser, BY_ORG[invited["contractor_name"]], "/marketplace")
            contexts.append(contractor_ctx)
            assert paths(contractor) == ["/marketplace", "/marketplace/overview", "/profile", "/inbox"]
            contractor.goto(f"{BASE}/marketplace/invitations/{invited['id']}")
            expect(contractor.get_by_role("heading", name=case_name, level=1)).to_be_visible()
            if invited["status"] == "PENDING":
                contractor.get_by_role("button", name="Accept and prepare proposal").click()
                expect(contractor.get_by_text("Your sourced proposal")).to_be_visible(timeout=30000)
            contractor.goto(f"{BASE}/marketplace/overview")
            expect(contractor.get_by_role("heading", name="Overview", level=1)).to_be_visible()
            expect(contractor.get_by_text(case_name)).to_be_visible()
            contractor.goto(f"{BASE}/marketplace/invitations/{invited['id']}")
            expect(contractor.get_by_text("Grouped RFQ preview")).to_be_visible(timeout=30000)
            contractor.screenshot(path=str(EVIDENCE / "contractor-matches.png"), full_page=True)
            requests = [row for row in get(contractor_ctx, "/requests") if row["project_id"] == guided["id"]]
            if not requests:
                contractor.get_by_role("button", name="Send grouped supplier RFQs").click()
                requests = [row for row in wait_for(contractor_ctx, "/requests",
                    lambda rows: any(row["project_id"] == guided["id"] for row in rows))
                    if row["project_id"] == guided["id"]]
            if not requests:
                print("Grouped RFQ UI response:", contractor.locator('[role="alert"]').all_text_contents())
                contractor.screenshot(path=str(EVIDENCE / "contractor-rfq-error.png"), full_page=True)
            assert len(requests) > 1
            selected_request = next(row for row in requests if row["line_count"] > 1)
            supplier_ctx, supplier = login(browser, BY_ORG[selected_request["supplier_name"]], "/marketplace")
            contexts.append(supplier_ctx)
            assert paths(supplier) == ["/marketplace", "/marketplace/overview", "/profile", "/inbox"]
            supplier.goto(f"{BASE}/marketplace/requests/{selected_request['id']}")
            expect(supplier.get_by_role("heading", name=case_name, level=1)).to_be_visible()
            expect(supplier.get_by_text("requested items")).to_be_visible()
            supplier.screenshot(path=str(EVIDENCE / "supplier-grouped-rfq.png"), full_page=True)
            if selected_request["responded_count"] == 0:
                supplier.get_by_role("button", name="Submit Quotation").click()
                expect(supplier.get_by_text("Response progress")).to_be_visible(timeout=30000)
            supplier.goto(f"{BASE}/marketplace/overview")
            expect(supplier.get_by_role("heading", name="Overview", level=1)).to_be_visible()
            supplier.screenshot(path=str(EVIDENCE / "supplier-overview.png"), full_page=True)

            # Awarded contractor and customer see the same persisted execution.
            awarded_ctx, awarded_page = login(browser, awarded_contractor, "/marketplace")
            contexts.append(awarded_ctx)
            awarded_page.goto(f"{BASE}/marketplace/projects/{awarded['id']}/execution")
            expect(awarded_page.get_by_role("heading", name=awarded["name"], level=1)).to_be_visible()
            state = get(awarded_ctx, f"/projects/{awarded['id']}/execution")
            if not state["plan"]:
                awarded_page.get_by_label("Engineering scope and review notes").fill(
                    "Simulated approved supplier allocation for execution planning")
                awarded_page.get_by_role("button", name="Submit engineering BOQ", exact=True).click()
                expect(awarded_page.get_by_text("DRAFT", exact=True).first).to_be_visible(timeout=30000)
            customer.goto(f"{BASE}/marketplace/projects/{awarded['id']}/execution")
            if get(customer_ctx, f"/projects/{awarded['id']}/execution")["plan"]["status"] == "DRAFT":
                customer.get_by_role("button", name="Approve engineering BOQ").click()
                expect(customer.get_by_text("APPROVED", exact=True).first).to_be_visible(timeout=30000)
            awarded_page.reload()
            state = get(awarded_ctx, f"/projects/{awarded['id']}/execution")
            if not state["schedule"]:
                awarded_page.get_by_role("button", name="Calculate and save schedule").click()
                expect(awarded_page.get_by_text("Planned completion")).to_be_visible(timeout=30000)
            awarded_page.screenshot(path=str(EVIDENCE / "contractor-gantt.png"), full_page=True)
            state = get(awarded_ctx, f"/projects/{awarded['id']}/execution")
            if not state["orders"]:
                awarded_page.get_by_role("button", name="Prepare grouped purchase orders").click()
                state = wait_for(awarded_ctx, f"/projects/{awarded['id']}/execution",
                    lambda value: len(value["orders"]) > 0)
            customer.reload()
            state = get(customer_ctx, f"/projects/{awarded['id']}/execution")
            if all(not row["released_at"] for row in state["orders"]):
                customer.get_by_role("button", name="Release PO").first.click()
                state = wait_for(customer_ctx, f"/projects/{awarded['id']}/execution",
                    lambda value: any(row["released_at"] for row in value["orders"]))
            customer.screenshot(path=str(EVIDENCE / "customer-execution.png"), full_page=True)

            # Released PO progress is reported by its supplier; only the awarded contractor records receipt.
            released = next(row for row in state["orders"] if row["released_at"])
            order_supplier_ctx, order_supplier = login(browser, BY_ORG[released["supplier_name"]], "/marketplace")
            contexts.append(order_supplier_ctx)
            order_supplier.goto(f"{BASE}/marketplace/orders/{released['id']}")
            expect(order_supplier.get_by_role("heading", name=awarded["name"], level=1)).to_be_visible()
            supplier_order = get(order_supplier_ctx, f"/orders/{released['id']}")
            line = supplier_order["lines"][0]
            today = datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat()
            if float(line["delivered"]) == 0:
                order_supplier.locator('select[name="status"]').select_option("DELIVERED")
                order_supplier.locator('input[name="quantity"]').fill(str(line["quantity"]))
                order_supplier.locator('input[name="expected_date"]').fill(today)
                order_supplier.locator('input[name="actual_date"]').fill(today)
                order_supplier.get_by_role("button", name="Save delivery update").click()
                supplier_order = wait_for(order_supplier_ctx, f"/orders/{released['id']}",
                    lambda value: float(value["lines"][0]["delivered"]) > 0)
            order_supplier.screenshot(path=str(EVIDENCE / "supplier-delivery.png"), full_page=True)
            awarded_page.reload()
            state = get(awarded_ctx, f"/projects/{awarded['id']}/execution")
            receipt = next((row for row in state["receipts"] if row["line_id"] == line["line_id"]), None)
            if receipt is None:
                receipt_form = awarded_page.locator('form.v2-order-form').filter(has_text=released["supplier_name"]).first
                receipt_form.locator('select[name="line_id"]').select_option(line["line_id"])
                receipt_form.locator('input[name="quantity"]').fill(str(line["quantity"]))
                receipt_form.locator('input[name="received_date"]').fill(today)
                receipt_form.get_by_role("button", name="Record physical receipt").click()
                state = wait_for(awarded_ctx, f"/projects/{awarded['id']}/execution",
                    lambda value: any(row["line_id"] == line["line_id"] for row in value["receipts"]))
                receipt = next(row for row in state["receipts"] if row["line_id"] == line["line_id"])
            if not any(row["receipt_id"] == receipt["id"] for row in state["inspections"]):
                awarded_page.get_by_role("button", name="Record inspection").first.click()
                wait_for(awarded_ctx, f"/projects/{awarded['id']}/execution",
                    lambda value: any(row["receipt_id"] == receipt["id"] for row in value["inspections"]))
            awarded_page.screenshot(path=str(EVIDENCE / "contractor-receipt.png"), full_page=True)

            # Monitoring Admin has aggregate traffic and submissions, with no project access.
            customer.goto(f"{BASE}/profile")
            customer.get_by_label("Subject").fill("Final browser workflow feedback")
            customer.get_by_label("Message").fill("The guided project and schedule screens were reviewed in a local browser.")
            customer.get_by_role("button", name="Submit feedback").click()
            expect(customer.get_by_text("Your submission was recorded")).to_be_visible(timeout=30000)
            admin_ctx, admin = login(browser, ADMIN, "/admin")
            contexts.append(admin_ctx)
            assert paths(admin) == ["/admin", "/admin/feedback", "/admin/suggestions"]
            expect(admin.get_by_role("heading", name="Platform Traffic", level=1)).to_be_visible()
            assert admin_ctx.request.get(f"{BASE}/api/v1/v2/projects/{guided['id']}").status == 403
            assert admin_ctx.request.get(f"{BASE}/api/v1/v2/directory/customers").status == 403
            admin.goto(f"{BASE}/admin/feedback")
            expect(admin.get_by_text("Final browser workflow feedback").first).to_be_visible(timeout=30000)
            admin.screenshot(path=str(EVIDENCE / "admin-feedback.png"), full_page=True)
            admin.goto(f"{BASE}/admin/suggestions")
            expect(admin.get_by_role("heading", name="Improvement Suggestions", level=1)).to_be_visible()
            print("Four role browser contexts, guided BOM/RFQ, grouped supplier request, execution, delivery/receipt and Admin monitoring: passed")
        finally:
            for context in contexts:
                context.close()
            browser.close()


if __name__ == "__main__":
    main()
