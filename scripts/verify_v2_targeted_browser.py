"""Local four-role targeted V2 browser journey; screenshots remain in ignored .runtime."""

import json
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://localhost:3140"
EVIDENCE = ROOT / ".runtime" / "v2-browser-targeted"
ACCOUNTS = json.loads((ROOT / ".runtime" / "demo-credentials.json").read_text(encoding="utf-8"))["v2"]["accounts"]
BY_ORG = {row["organization"]: row for row in ACCOUNTS}
CUSTOMER = next(row for row in ACCOUNTS if row["user_id"] == "CU001")


def api(context, path):
    reply = context.request.get(f"{BASE}/api/v1/v2{path}")
    assert reply.status == 200, f"GET {path}: HTTP {reply.status}"
    return reply.json()


def login(browser, account):
    context = browser.new_context(viewport={"width": 1440, "height": 900}, timezone_id="Asia/Kolkata")
    page = context.new_page()
    role = "admin" if account["role"] == "observer" else account["role"]
    page.goto(f"{BASE}/login?role={role}")
    page.get_by_label("Work email").fill(account["email"])
    page.get_by_label("Password").fill(account["password"])
    page.get_by_role("button", name="Sign in", exact=False).click()
    page.wait_for_url("**/marketplace", timeout=30000)
    return context, page


def main():
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    contexts = []
    errors = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome", headless=True)
        try:
            customer_context, customer = login(browser, CUSTOMER)
            contexts.append(customer_context)
            customer.on("pageerror", lambda error: errors.append(str(error)))
            project_name = "Targeted V2 browser case " + datetime.now(ZoneInfo("Asia/Kolkata")).strftime("%Y%m%d%H%M%S")
            customer.goto(f"{BASE}/marketplace/new")
            expect(customer.get_by_role("heading", name="Project details", level=1)).to_be_visible()
            customer.get_by_label("Project name").fill(project_name)
            customer.locator('select[name="district"]').select_option("Amritsar")
            customer.get_by_label("Site address").fill("Simulated academic test site")
            customer.get_by_label("Available land (acres, optional)").fill("2.43")
            start = datetime.now(ZoneInfo("Asia/Kolkata")).date() + timedelta(days=2)
            customer.get_by_label("Planned start date").fill(start.isoformat())
            customer.get_by_label("Target completion date").fill((start + timedelta(days=160)).isoformat())
            customer.get_by_label("Maximum project budget (INR)").fill("100000000")
            customer.get_by_role("button", name="Next: Customer priorities").click()
            expect(customer.get_by_role("heading", name="Customer priorities", level=1)).to_be_visible()
            customer.get_by_label("Cost priority", exact=True).focus()
            customer.get_by_label("Cost priority", exact=True).press("ArrowRight")
            expect(customer.get_by_text("Total priority: 100%", exact=True)).to_be_visible()
            guarded_departures = []
            customer.on("dialog", lambda dialog: (guarded_departures.append(dialog.message), dialog.dismiss()))
            customer.get_by_role("link", name="Back to My Projects").click()
            assert guarded_departures and "unsaved" in guarded_departures[-1].lower()
            expect(customer.get_by_role("heading", name="Customer priorities", level=1)).to_be_visible()
            adjusted_cost = customer.get_by_label("Cost priority", exact=True).input_value()
            customer.get_by_role("button", name="Back to Project Details").click()
            expect(customer.get_by_label("Project name")).to_have_value(project_name)
            customer.get_by_role("button", name="Next: Customer priorities").click()
            expect(customer.get_by_label("Cost priority", exact=True)).to_have_value(adjusted_cost)
            customer.get_by_role("button", name="Reset to Default").click()
            expect(customer.get_by_label("Cost priority", exact=True)).to_have_value("40")
            customer.get_by_label("Cost priority", exact=True).press("ArrowRight")
            customer.screenshot(path=str(EVIDENCE / "customer-sliders.png"), full_page=True)
            customer.get_by_role("button", name="Generate planning BOM").click()
            expect(customer.get_by_role("heading", name="Generated BOM", level=1)).to_be_visible(timeout=30000)
            customer.screenshot(path=str(EVIDENCE / "customer-bom.png"), full_page=True)
            draft_id = customer.url.split("draft=", 1)[1].split("&", 1)[0]
            saved = api(customer_context, "/projects/" + draft_id)
            assert saved["planning"]["region"] == "Punjab" and saved["planning"]["location"].startswith("Amritsar,")
            assert sum(int(saved["planning"][key + "_weight_pct"]) for key in ("cost", "quality", "schedule", "risk")) == 100
            customer.reload()
            expect(customer.get_by_role("heading", name="Generated BOM", level=1)).to_be_visible(timeout=30000)
            customer.get_by_role("button", name="Next: Contractor recommendations").click()
            expect(customer.get_by_role("heading", name="Contractor recommendations", level=1)).to_be_visible()
            shortlist = api(customer_context, "/projects/" + draft_id + "/shortlist")
            assert len(shortlist["top_five"]) == 5
            customer.screenshot(path=str(EVIDENCE / "customer-shortlist.png"), full_page=True)
            customer.get_by_role("button", name="Next: RFQ confirmation").click()
            customer.get_by_role("button", name="Send RFQ to Selected Contractors").click()
            customer.wait_for_url("**/marketplace", timeout=30000)
            project = api(customer_context, "/projects/" + draft_id)
            assert project["status"] == "TENDER_OPEN" and len(project["invitations"]) == 5
            invitation = project["invitations"][0]
            contractor_context, contractor = login(browser, BY_ORG[invitation["contractor_name"]])
            contexts.append(contractor_context)
            contractor.on("pageerror", lambda error: errors.append(str(error)))
            contractor.goto(f"{BASE}/marketplace/invitations/{invitation['id']}")
            expect(contractor.get_by_role("heading", name=project_name, level=1)).to_be_visible()
            expect(contractor.get_by_role("heading", name="Complete customer planning BOM")).to_be_visible()
            assert contractor.locator("table").first.locator("tbody tr").count() >= 20
            pending_matches = api(contractor_context, "/invitations/" + invitation["id"] + "/matches")
            assert all(len(row["top_five"]) == 5 for row in pending_matches["matches"])
            assert all(all(offer.get("specification") and offer.get("available_quantity")
                           and offer.get("on_time_pct") for offer in row["top_five"])
                       for row in pending_matches["matches"])
            contractor.screenshot(path=str(EVIDENCE / "contractor-pending-review.png"), full_page=True)
            contractor.get_by_role("button", name="Prepare private proposal", exact=False).click()
            expect(contractor.get_by_text("Sourcing", exact=False).first).to_be_visible(timeout=30000)
            assert api(contractor_context, "/invitations/" + invitation["id"])["invitation"]["status"] == "SOURCING"
            contractor.get_by_role("button", name="Next: Match suppliers").click()
            expect(contractor.get_by_role("heading", name="Choose supplier offers")).to_be_visible()
            expect(contractor.get_by_role("button", name="Send Supplier RFQs")).to_be_enabled(timeout=120000)
            contractor.get_by_role("button", name="Back to Prepare proposal").click()
            expect(contractor.get_by_role("heading", name="Prepare your private proposal")).to_be_visible()
            contractor.get_by_role("button", name="Next: Match suppliers").click()
            contractor.screenshot(path=str(EVIDENCE / "contractor-match-step.png"), full_page=True)
            contractor.get_by_role("button", name="Send Supplier RFQs").click()
            contractor.wait_for_url("**/marketplace/overview", timeout=30000)
            requests = [row for row in api(contractor_context, "/requests") if row["invitation_id"] == invitation["id"]]
            assert requests and len(requests) < len(pending_matches["matches"])
            contractor.screenshot(path=str(EVIDENCE / "contractor-sourcing-overview.png"), full_page=True)
            request = requests[0]
            supplier_context, supplier = login(browser, BY_ORG[request["supplier_name"]])
            contexts.append(supplier_context)
            supplier.on("pageerror", lambda error: errors.append(str(error)))
            supplier.goto(f"{BASE}/marketplace/requests/{request['id']}")
            expect(supplier.get_by_role("heading", name=project_name, level=1)).to_be_visible()
            supplier.get_by_role("button", name="Next: Quote equipment").click()
            for decision in supplier.locator('select[name^="status:"]').all():
                decision.select_option("CONFIRMED")
            supplier.get_by_role("button", name="Next: Delivery and validity").click()
            assert supplier.get_by_role("heading", name="Delivery and quote validity").count() == 1, (
                supplier.locator('[role="alert"]').all_text_contents()
            )
            supplier.get_by_role("button", name="Back to Equipment Quote").click()
            assert all(row.input_value() == "CONFIRMED" for row in supplier.locator('select[name^="status:"]').all())
            supplier.get_by_role("button", name="Next: Delivery and validity").click()
            supplier.get_by_role("button", name="Next: Commercial terms").click()
            supplier.get_by_role("button", name="Next: Review quotation").click()
            supplier.screenshot(path=str(EVIDENCE / "supplier-review.png"), full_page=True)
            supplier.get_by_role("button", name="Submit Quotation").click()
            expect(supplier.get_by_text("Quotation saved", exact=False)).to_be_visible(timeout=30000)
            assert api(supplier_context, "/requests/" + request["id"])["responded_count"] == request["line_count"]
            supplier.screenshot(path=str(EVIDENCE / "supplier-saved.png"), full_page=True)
            assert not errors, errors[:3]
            print("Punjab wizard, persisted priorities, pending invitation, preliminary sourcing, grouped RFQ and supplier stages: passed")
            print("Screenshots: .runtime/v2-browser-targeted")
        finally:
            for context in contexts:
                context.close()
            browser.close()


if __name__ == "__main__":
    main()
