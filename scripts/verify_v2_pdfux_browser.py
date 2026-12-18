"""Actual-browser PDF/dual-input acceptance; counted API fixture setup is disclosed.

Run with verify_v2_pdfux_isolated.py. Passwords, supplier sourcing, documents and
screenshots remain private under .runtime; no real invitations or commitments.
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from io import BytesIO
import hashlib
import json
import os
from pathlib import Path
import re
import time
from urllib.parse import parse_qs, urlparse
from uuid import uuid4
from zoneinfo import ZoneInfo

from playwright.sync_api import expect, sync_playwright
from pypdf import PdfReader

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = Path(os.environ.get("PROCUREPLAN_PDFUX_EVIDENCE", ROOT / ".runtime" / "pdfux-evidence")).resolve()
BASE = os.environ.get("PROCUREPLAN_PDFUX_URL", "http://localhost:3142").rstrip("/")
PHASE = os.environ.get("PROCUREPLAN_PDFUX_PHASE", "functional")


def select_role(page, role):
    label = role.title() + " Sign In"
    for element_role in ("button", "link"):
        action = page.get_by_role(element_role, name=label, exact=True)
        if action.count():
            action.click()
            return
    card = page.locator('article, .role-card, .workspace-card').filter(
        has=page.get_by_role("heading", name=role.title(), exact=True)).first
    card.get_by_role("button", name=re.compile(r"^Sign in", re.I)).click()


class Journey:
    def __init__(self, browser, accounts):
        self.browser = browser
        self.accounts = accounts
        self.by_org = {row["organization"]: row for row in accounts}
        self.contexts = []
        self.errors = []
        self.fixture_writes = []
        self.fixture_logins = 0
        self.pages = []
        self.pdfs = []
        self.screenshots = []
        self.contrast = []
        self.authentication = []
        self.keyboard_checks = []
        self.network_errors = []
        self.expected_console = []
        self.console_errors = []

    def page(self, context):
        page = context.new_page()
        self.pages.append(page)
        page.on("pageerror", lambda error: self.errors.append(str(error)))

        def response_error(response):
            if response.status >= 500 or (response.status >= 400 and
                    response.request.resource_type in {"script", "stylesheet", "font", "image"}):
                self.network_errors.append({"path": urlparse(response.url).path, "status": response.status,
                                            "resource_type": response.request.resource_type})

        def console_error(message):
            if message.type != "error":
                return
            target = self.expected_console if re.search(r"\b(?:401|403|409|422)\b", message.text) else self.console_errors
            target.append(message.text)

        page.on("response", response_error)
        page.on("console", console_error)
        return page

    def context(self):
        context = self.browser.new_context(viewport={"width": 1440, "height": 1000},
                                           timezone_id="Asia/Kolkata", accept_downloads=True)
        self.contexts.append(context)
        return context

    def login(self, account, fixture=False, intended=None):
        context = self.context()
        role = intended or ("admin" if account["role"] == "observer" else account["role"])
        if fixture:
            response = context.request.post(BASE + "/api/v1/auth/login", headers={"Origin": BASE},
                data={"email": account["email"], "password": account["password"]})
            assert response.status == 200, f"Fixture authentication HTTP {response.status}"
            self.fixture_logins += 1
            return context, None
        page = self.page(context)
        page.goto(BASE + "/login")
        page.wait_for_function("document.querySelector('input[name=email]') || document.body.innerText.includes('Choose your workspace')")
        if not page.locator('input[name="email"]').count():
            select_role(page, role)
        if PHASE == "finalvisual":
            self.capture(page, role + "-sign-in-form")
        page.locator('input[name="email"]').fill(account["email"])
        page.locator('input[name="password"]').fill(account["password"])
        page.get_by_role("button", name=re.compile(r"^Sign in$", re.I)).click()
        page.wait_for_url(lambda url: urlparse(url).path != "/login", timeout=30000)
        if PHASE == "finalvisual":
            expected_role = "observer" if role == "admin" else role
            expected_landing = "/admin" if role == "admin" else "/marketplace"
            assert urlparse(page.url).path == expected_landing
            identity = context.request.get(BASE + "/api/v1/auth/me")
            assert identity.status == 200 and identity.json()["active_membership"]["role"] == expected_role
            self.authentication.append({"workspace": role, "landing": expected_landing,
                                        "server_membership": expected_role, "passed": True})
        return context, page

    def api(self, context, path, expected=200):
        response = context.request.get(BASE + "/api/v1/v2" + path)
        assert response.status == expected, f"GET {path}: HTTP {response.status}"
        return response.json() if response.headers.get("content-type", "").startswith("application/json") else response

    def command(self, context, path, payload, project_id, method="POST", expected=200):
        revision = self.api(context, "/projects/" + project_id)["revision"]
        csrf = next(cookie["value"] for cookie in context.cookies(BASE) if cookie["name"] == "pp_csrf")
        response = context.request.fetch(BASE + "/api/v1/v2" + path, method=method,
            data={**payload, "expected_revision": revision},
            headers={"Origin": BASE, "X-CSRF-Token": csrf, "Idempotency-Key": str(uuid4())})
        self.fixture_writes.append({"method": method, "path": path, "status": response.status})
        assert response.status == expected, f"Fixture {method} {path}: HTTP {response.status}"
        return response.json()

    def wait(self, context, path, predicate, timeout=30):
        end = time.monotonic() + timeout
        value = None
        while time.monotonic() < end:
            value = self.api(context, path)
            if predicate(value):
                return value
            time.sleep(0.2)
        raise AssertionError("Saved-state condition timed out for " + path)

    def stage(self, page, number, name):
        numbered = page.locator(f'[data-step-number="{number}"]')
        if numbered.count():
            numbered.click()
        else:
            page.get_by_role("button", name=re.compile(r"^" + str(number) + r"[.\s]+" + name, re.I)).click()

    def capture(self, page, name):
        self.screenshot(page, name)
        if PHASE == "finalvisual":
            self.screenshot(page, name, mobile=True)
            page.set_viewport_size({"width": 1440, "height": 1000})

    def focus_check(self, locator, name):
        if PHASE != "finalvisual":
            return
        expect(locator).to_be_focused()
        style = locator.evaluate("""element => {
          const style=getComputedStyle(element);
          return {outline:style.outlineStyle,outlineWidth:parseFloat(style.outlineWidth),shadow:style.boxShadow};
        }""")
        assert (style["outline"] != "none" and style["outlineWidth"] >= 1) or style["shadow"] != "none", name
        self.keyboard_checks.append({"control": name, "visible_focus": True})

    def screenshot(self, page, name, mobile=False):
        if mobile:
            page.set_viewport_size({"width": 390, "height": 844})
        else:
            page.set_viewport_size({"width": 1440, "height": 1000})
        page.wait_for_load_state("networkidle", timeout=15000)
        page.evaluate("""async () => {
          if(document.activeElement instanceof HTMLElement) document.activeElement.blur();
          window.scrollTo({top:0,left:0,behavior:'instant'});
          for(const table of document.querySelectorAll('.table-scroll')) {
            table.scrollTop=0;table.scrollLeft=0;
          }
          await document.fonts.ready;
          await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
          await Promise.all(document.getAnimations().filter(animation => animation.effect?.getTiming().iterations !== Infinity)
            .map(animation => animation.finished.catch(() => {})));
        }""")
        filename = ("final-" if PHASE == "finalvisual" else "") + name + ("-mobile" if mobile else "") + ".png"
        page.screenshot(path=str(EVIDENCE / filename), full_page=True)
        overflow = page.evaluate("document.documentElement.scrollWidth > window.innerWidth + 2")
        assert not overflow, "Document horizontal overflow: " + name
        location = name + ("-mobile" if mobile else "-desktop")
        self.screenshots.append({"file": filename,
                                 "viewport": page.viewport_size, "document_overflow": False})
        if PHASE != "finalvisual":
            return
        samples = page.evaluate(r"""() => {
          const rgba = text => {
            const match = text.match(/rgba?\(([^)]+)\)/);
            if (!match) return null;
            const values = match[1].split(',').map(Number);
            return [values[0], values[1], values[2], values[3] ?? 1];
          };
          const over = (foreground, background) => {
            const alpha = foreground[3];
            return foreground.slice(0,3).map((value,index)=>value*alpha+background[index]*(1-alpha)).concat(1);
          };
          const background = element => {
            if(!element) return [255,255,255,1];
            return over(rgba(getComputedStyle(element).backgroundColor)||[0,0,0,0], background(element.parentElement));
          };
          const luminance = color => color.slice(0,3).map(value=>{
            value/=255;
            return value<=.04045 ? value/12.92 : Math.pow((value+.055)/1.055,2.4);
          }).reduce((total,value,index)=>total+value*[.2126,.7152,.0722][index],0);
          const samples=[];
          const nodes=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);
          let node;
          while((node=nodes.nextNode())) {
            const element=node.parentElement;
            const text=node.textContent.trim().replace(/\s+/g,' ');
            if(!element||!text||element.closest('script,style,svg,option,template,[hidden],[aria-hidden="true"],button:disabled,input:disabled,select:disabled,textarea:disabled'))continue;
            const style=getComputedStyle(element);
            if(style.visibility==='hidden'||style.display==='none')continue;
            const range=document.createRange();range.selectNodeContents(node);
            const box=range.getBoundingClientRect();
            if(box.width<=0||box.height<=0)continue;
            const raw=rgba(style.color);if(!raw)continue;
            const bg=background(element),fg=over(raw,bg),a=luminance(fg),b=luminance(bg);
            const ratio=(Math.max(a,b)+.05)/(Math.min(a,b)+.05);
            const size=parseFloat(style.fontSize),weight=parseInt(style.fontWeight)||400;
            const threshold=size>=24||(size>=18.6667&&weight>=700)?3:4.5;
            samples.push({text:text.slice(0,120),tag:element.tagName.toLowerCase(),foreground:style.color,
              background:bg.slice(0,3).map(Math.round),font_px:size,ratio:Number(ratio.toFixed(3)),threshold,passes:ratio>=threshold});
          }
          return samples;
        }""")
        self.contrast.extend({**sample, "location": location} for sample in samples)

    def pdf(self, page, name, button_name, expected_words):
        name = ("final-" if PHASE == "finalvisual" else "") + name
        with page.expect_download(timeout=30000) as download_info:
            page.get_by_role("button", name=button_name, exact=True).click()
        download = download_info.value
        assert download.suggested_filename.endswith(".pdf")
        destination = EVIDENCE / name
        download.save_as(destination)
        content = destination.read_bytes()
        assert content.startswith(b"%PDF-")
        reader = PdfReader(BytesIO(content))
        text = " ".join(" ".join(page.extract_text() for page in reader.pages).split())
        for expected in expected_words:
            assert expected in text, "PDF omitted expected saved content: " + expected
        self.pdfs.append({"file": name, "suggested_filename": download.suggested_filename,
                          "pages": len(reader.pages), "sha256": hashlib.sha256(content).hexdigest()})
        return reader, content, text

    def close(self):
        for context in self.contexts:
            context.close()


def priority_total(page):
    values = [int(page.get_by_role("slider", name=key + " priority", exact=True).input_value())
              for key in ("Cost", "Quality", "Schedule", "Risk")]
    assert sum(values) == 100
    return values


def customer_setup(journey, customer, customer_context):
    name = "Simulated PDF and UX verification " + datetime.now(ZoneInfo("Asia/Kolkata")).strftime("%Y%m%d%H%M%S")
    customer.goto(BASE + "/marketplace/new")
    customer.get_by_label("Project name", exact=True).fill(name)
    customer.locator('select[name="district"]').select_option("Amritsar")
    customer.get_by_label("Site address", exact=False).fill("Simulated academic verification site")
    customer.get_by_label("Available land (acres, optional)", exact=False).fill("2.43")
    start = datetime.now(ZoneInfo("Asia/Kolkata")).date() + timedelta(days=2)
    customer.get_by_label("Planned start date", exact=True).fill(start.isoformat())
    customer.get_by_label("Target completion date", exact=False).fill((start + timedelta(days=160)).isoformat())
    customer.get_by_label("Maximum project budget (INR)", exact=True).fill("100000000")
    customer.get_by_role("button", name="Next: Customer priorities", exact=True).click()
    cost_slider = customer.get_by_role("slider", name="Cost priority", exact=True)
    cost_input = customer.get_by_label("Cost priority percentage", exact=True)
    expect(cost_input).to_have_value("40")
    cost_slider.press("ArrowRight")
    journey.focus_check(cost_slider, "Cost priority slider")
    expect(cost_input).to_have_value(cost_slider.input_value())
    committed = priority_total(customer)
    cost_input.fill("")
    assert priority_total(customer) == committed
    cost_input.press("Tab")
    expect(cost_input).to_have_attribute("aria-invalid", "true")
    for invalid in ("-1", "101", "not a number", "47.5"):
        cost_input.fill(invalid)
        cost_input.press("Enter")
        expect(cost_input).to_have_attribute("aria-invalid", "true")
        assert priority_total(customer) == committed
    customer.get_by_role("button", name="Back to Project Details", exact=False).click()
    expect(customer.get_by_label("Project name", exact=True)).to_have_value(name)
    customer.get_by_role("button", name="Next: Customer priorities", exact=True).click()
    expect(cost_input).to_have_value("47.5")
    expect(cost_input).to_have_attribute("aria-invalid", "true")
    blocked_mutations = []

    def created(request):
        if request.method == "POST" and request.url.endswith("/api/v1/v2/projects"):
            blocked_mutations.append(request.url)

    customer.on("request", created)
    customer.get_by_role("button", name="Generate planning BOM", exact=True).click()
    customer.wait_for_load_state("networkidle")
    expect(customer.get_by_role("heading", name="Customer priorities", exact=True)).to_be_visible()
    assert not blocked_mutations and "draft=" not in customer.url
    assert not any(row["name"] == name for row in journey.api(customer_context, "/projects"))
    customer.remove_listener("request", created)
    for valid in ("47", "0", "100", "47"):
        cost_input.fill(valid)
        cost_input.press("Enter")
        expect(cost_slider).to_have_value(valid)
        priority_total(customer)
    customer.get_by_role("button", name="Reset to Default", exact=True).click()
    assert priority_total(customer) == [40, 30, 20, 10]
    for _ in range(5):
        cost_slider.press("ArrowRight")
    expect(cost_input).to_have_value("45")
    cost_input.fill("47")
    cost_input.press("Enter")
    works = customer.get_by_label("Works and labour amount (INR)", exact=True)
    works.fill("550000.25")
    works.press("Enter")
    expect(works).to_have_value("550000.25")
    works_slider = customer.get_by_role("slider", name="Works and labour", exact=True)
    expect(works_slider).to_have_value("55000025")
    works_slider.press("ArrowRight")
    assert Decimal(works.input_value()) % Decimal("10000") == 0
    assert Decimal(works_slider.input_value()) / 100 == Decimal(works.input_value())
    works.fill("100000001")
    works.press("Enter")
    expect(works).to_have_attribute("aria-invalid", "true")
    works.fill("550000.25")
    works.press("Enter")
    customer.get_by_label("Contractor fee provision amount (INR)", exact=True).fill("200000.50")
    customer.get_by_label("Contractor fee provision amount (INR)", exact=True).press("Enter")
    customer.get_by_label("Contingency amount (INR)", exact=True).fill("100000.75")
    customer.get_by_label("Contingency amount (INR)", exact=True).press("Enter")
    journey.capture(customer, "customer-dual-inputs")
    customer.get_by_role("button", name="Back to Project Details", exact=False).click()
    expect(customer.get_by_label("Project name", exact=True)).to_have_value(name)
    customer.get_by_role("button", name="Next: Customer priorities", exact=True).click()
    expect(works).to_have_value("550000.25")
    customer.get_by_role("button", name="Generate planning BOM", exact=True).click()
    expect(customer.get_by_role("heading", name="Generated BOM", exact=True)).to_be_visible(timeout=30000)
    project_id = customer.url.split("draft=", 1)[1].split("&", 1)[0]
    saved = journey.api(customer_context, "/projects/" + project_id)
    assert saved["planning"]["cost_weight_pct"] == "47"
    assert Decimal(saved["planning"]["works_inr"]) == Decimal("550000.25")
    journey.capture(customer, "customer-planning-bom")
    customer.reload()
    expect(customer.get_by_role("heading", name="Generated BOM", exact=True)).to_be_visible(timeout=30000)
    customer.get_by_role("button", name="Back to Customer Priorities", exact=False).click()
    expect(customer.get_by_label("Cost priority percentage", exact=True)).to_have_value("47")
    expect(customer.get_by_label("Works and labour amount (INR)", exact=True)).to_have_value("550000.25")
    customer.get_by_role("button", name="Next: Generated BOM", exact=True).click()
    customer.get_by_role("button", name="Next: Contractor recommendations", exact=True).click()
    journey.capture(customer, "customer-contractor-recommendations")
    customer.get_by_role("button", name="Next: RFQ confirmation", exact=True).click()
    customer.get_by_role("button", name="Send RFQ to Selected Contractors", exact=True).click()
    customer.wait_for_url("**/marketplace", timeout=30000)
    return project_id, name


def sourcing_and_exports(journey, contractor_context, contractor, project_id, name, invitation):
    invitation_id = invitation["id"]
    base_path = "/invitations/" + invitation_id
    contractor.goto(BASE + "/marketplace" + base_path)
    expect(contractor.get_by_role("heading", name=name, exact=True)).to_be_visible(timeout=30000)
    journey.capture(contractor, "contractor-pending-review")
    contractor.get_by_role("button", name="Prepare private proposal", exact=False).click()
    journey.wait(contractor_context, base_path, lambda row: row["invitation"]["status"] == "SOURCING")
    expect(contractor.get_by_role("heading", name="Prepare your private proposal", exact=True)).to_be_visible(timeout=30000)
    before = journey.api(contractor_context, base_path)["proposal"]
    first_line = before["data"]["lines"][0]
    quantity = contractor.get_by_label(first_line["item_name"] + " quantity", exact=True)
    quantity.fill(str(Decimal(first_line["quantity"]) + 1))
    options = contractor.locator('select[name="add_item"] option').evaluate_all(
        "nodes => nodes.map(node => ({value:node.value,label:node.textContent})).filter(node=>node.value)")
    assert options
    contractor.locator('select[name="add_item"]').select_option(options[0]["value"])
    expect(contractor.get_by_role("button", name="Download BOM PDF", exact=True)).to_be_disabled()
    contractor.get_by_role("button", name="Save proposal version", exact=True).click()
    saved = journey.wait(contractor_context, base_path, lambda row: row["proposal"]["version"] > before["version"])["proposal"]
    assert len(saved["data"]["lines"]) == len(before["data"]["lines"]) + 1
    # The UI finishes refreshing matches after the transaction is already visible over HTTP.
    expect(contractor.get_by_role("button", name="Send Supplier RFQs", exact=True)).to_be_enabled(timeout=30000)
    journey.stage(contractor, 2, "Prepare proposal")
    expect(contractor.get_by_role("button", name="Download BOM PDF", exact=True)).to_be_enabled()
    journey.capture(contractor, "contractor-proposal-pdf")
    reader, _, text = journey.pdf(contractor, "sample-bom.pdf", "Download BOM PDF",
        ["ProcurePlan Solar", "Bill of Materials", name, first_line["item_name"], "Contractor addition"])
    assert len(reader.pages) >= 2, "The representative 30+ line BOM should paginate"
    assert str(saved["version"]) in text
    for line in saved["data"]["lines"]:
        assert " ".join(line["item_name"].split()) in text
        assert " ".join(line["specification"].split()) in text
    assert sum("Material / category" in " ".join(page.extract_text().split()) for page in reader.pages) >= 2
    journey.stage(contractor, 6, "Accept invitation")
    expect(contractor.get_by_role("button", name="Download Supplier Confirmation Report", exact=True)).to_be_disabled()
    journey.api(contractor_context, base_path + "/exports/confirmation.pdf", 409)
    journey.capture(contractor, "contractor-coverage-incomplete")
    journey.stage(contractor, 3, "Match suppliers")
    expect(contractor.get_by_role("button", name="Send Supplier RFQs", exact=True)).to_be_enabled(timeout=30000)
    journey.capture(contractor, "contractor-supplier-matching-grouped-rfq")
    contractor.get_by_role("button", name="Send Supplier RFQs", exact=True).click()
    contractor.wait_for_url("**/marketplace/overview", timeout=30000)
    journey.capture(contractor, "contractor-sourcing-overview")
    requests = [row for row in journey.api(contractor_context, "/requests") if row["invitation_id"] == invitation_id]
    assert requests and len(requests) < len(saved["data"]["lines"])
    first_request = next((row for row in requests if row["line_count"] > 1), requests[0])
    supplier_context, supplier = journey.login(journey.by_org[first_request["supplier_name"]])
    supplier.goto(BASE + "/marketplace/requests/" + first_request["id"])
    expect(supplier.get_by_role("heading", name=name, exact=True)).to_be_visible(timeout=30000)
    journey.capture(supplier, "supplier-rfq-review")
    supplier.get_by_role("button", name="Next: Quote equipment", exact=True).click()
    for decision in supplier.locator('select[name^="status:"]').all():
        decision.select_option("CONFIRMED")
    journey.capture(supplier, "supplier-equipment-response")
    supplier.get_by_role("button", name="Next: Delivery and validity", exact=True).click()
    supplier.get_by_role("button", name="Next: Commercial terms", exact=True).click()
    supplier.get_by_role("button", name="Next: Review quotation", exact=True).click()
    journey.capture(supplier, "supplier-quotation-review")
    supplier.get_by_role("button", name="Submit Quotation", exact=True).click()
    expect(supplier.get_by_text("Quotation saved.", exact=False)).to_be_visible(timeout=30000)
    journey.capture(supplier, "supplier-saved-confirmation")
    # This extra genuine RFQ/response creates a distinguishable valid confirmed alternative.
    matches = journey.api(contractor_context, base_path + "/matches")
    requested = {(row["line_id"], row["offer_id"]) for row in matches["requested_pairs"]}
    line = matches["matches"][0]
    extra = next(offer for offer in line["top_five"] if (line["line_id"], offer["offer_id"]) not in requested)
    journey.command(contractor_context, base_path + "/requests",
        {"selected": [{"line_id": line["line_id"], "offer_id": extra["offer_id"]}]}, project_id)
    requests = [row for row in journey.api(contractor_context, "/requests") if row["invitation_id"] == invitation_id]
    suppliers = {first_request["supplier_name"]: supplier_context}
    validity = (datetime.now(timezone.utc) + timedelta(days=60)).isoformat()
    selected_fixture_response = None
    for request in requests:
        context = suppliers.get(request["supplier_name"])
        if not context:
            context, _ = journey.login(journey.by_org[request["supplier_name"]], fixture=True)
            suppliers[request["supplier_name"]] = context
        detail = journey.api(context, "/requests/" + request["id"])
        missing = []
        for entry in detail["lines"]:
            if entry.get("response"):
                continue
            line, offer = entry["data"]["line"], entry["data"]["indicative_offer"]
            payload = {"request_line_id": entry["id"], "status": "CONFIRMED", "quantity": line["quantity"],
                "unit_price_inr": str(Decimal(offer["unit_price_inr"]).quantize(Decimal("0.01"))),
                "brand": offer["brand"], "model": offer["model"], "specification": line["specification"],
                "unit": line["unit"], "delivery_date": line["required_by"], "valid_until": validity,
                "warranty_months": 24, "commercial_conditions": "Simulated nonbinding landed quotation"}
            missing.append(payload)
            if selected_fixture_response is None:
                selected_fixture_response = (context, request["id"], payload)
        if missing:
            journey.command(context, "/requests/" + request["id"] + "/responses", {"lines": missing}, project_id)
    ready = journey.api(contractor_context, base_path + "/readiness")
    assert ready["covered_lines"] == ready["total_lines"]
    journey.api(contractor_context, base_path + "/exports/confirmation.pdf", 409)
    contractor.goto(BASE + "/marketplace" + base_path)
    journey.stage(contractor, 5, "Check responses")
    journey.capture(contractor, "contractor-supplier-responses")
    contractor.get_by_role("button", name="Build feasible allocation", exact=True).click()
    journey.wait(contractor_context, base_path + "/readiness", lambda row: row["allocation_current"])
    expect(contractor.get_by_role("button", name="Download Supplier Confirmation Report", exact=True)).to_be_enabled(timeout=30000)
    _, original_bytes, confirmation_text = journey.pdf(contractor, "sample-supplier-confirmation-before-acceptance.pdf",
        "Download Supplier Confirmation Report", ["Supplier Confirmation", name, "Acceptance Pending", "nonbinding"])
    assert "alternative" in confirmation_text.lower()
    assert journey.api(contractor_context, base_path)["invitation"]["status"] == "SOURCING"
    history = journey.api(contractor_context, base_path + "/exports")
    original_snapshot = next(row for row in history if row["family"] == "confirmation")
    # Revise a currently confirmed quote, forcing the saved allocation/report stale.
    assert selected_fixture_response
    context, request_id, payload = selected_fixture_response
    revised = {**payload, "unit_price_inr": str(Decimal(payload["unit_price_inr"]) + Decimal("0.01"))}
    journey.command(context, "/requests/" + request_id + "/responses", {"lines": [revised]}, project_id)
    contractor.reload()
    journey.stage(contractor, 6, "Accept invitation")
    expect(contractor.get_by_role("button", name="Download Supplier Confirmation Report", exact=True)).to_be_disabled()
    journey.api(contractor_context, base_path + "/exports/confirmation.pdf", 409)
    archived = journey.api(contractor_context, base_path + "/exports/" + original_snapshot["id"] + ".pdf")
    assert archived.body() == original_bytes
    assert "superseded" in archived.headers["x-report-status"].lower()
    journey.stage(contractor, 5, "Check responses")
    contractor.get_by_role("button", name="Build feasible allocation", exact=True).click()
    journey.wait(contractor_context, base_path + "/readiness", lambda row: row["allocation_current"])
    journey.capture(contractor, "contractor-acceptance-pdf")
    journey.pdf(contractor, "sample-supplier-confirmation.pdf", "Download Supplier Confirmation Report",
        ["Supplier Confirmation", name, "Acceptance Pending", "nonbinding"])
    contractor.get_by_role("button", name="Accept Project and Proceed to Bid", exact=True).click()
    journey.wait(contractor_context, base_path, lambda row: row["invitation"]["status"] == "ACCEPTED")
    expect(contractor.get_by_role("button", name="Submit bid to customer", exact=True)).to_be_enabled(timeout=30000)
    journey.stage(contractor, 6, "Accept invitation")
    journey.pdf(contractor, "sample-supplier-confirmation-accepted.pdf", "Download Supplier Confirmation Report",
        ["Supplier Confirmation", "Contractor Accepted", "nonbinding"])
    if PHASE == "finalvisual":
        contractor.goto(BASE + "/marketplace/overview")
        contractor.get_by_role("link", name="Saved PDFs", exact=True).first.click()
        history = contractor.locator('details#documents')
        expect(history).to_be_visible(timeout=30000)
        if not history.evaluate("element => element.open"):
            history.locator("summary").click()
        expect(contractor.get_by_role("button", name="Download saved PDF", exact=True).first).to_be_visible(timeout=30000)
        journey.capture(contractor, "contractor-saved-documents")
    return invitation_id, supplier_context, supplier


def final_visual(journey, customer_context, customer, contractor_context, contractor,
                 supplier, project_id, invitation_id, project):
    path = "/invitations/" + invitation_id
    contractor.goto(BASE + "/marketplace" + path)
    journey.stage(contractor, 7, "Submit bid")
    contractor.get_by_label("Proposal terms", exact=True).fill("Simulated browser proposal with saved current supplier coverage")
    contractor.get_by_role("button", name="Submit bid to customer", exact=True).click()
    journey.wait(contractor_context, path, lambda row: bool(row["bid"]))
    for invitation in project["invitations"]:
        if invitation["id"] == invitation_id:
            continue
        context, _ = journey.login(journey.by_org[invitation["contractor_name"]], fixture=True)
        journey.command(context, "/invitations/" + invitation["id"] + "/respond",
                        {"decision": "DECLINE", "reason": "Simulated isolated verification exclusion"}, project_id)
    customer.goto(BASE + "/marketplace/projects/" + project_id)
    expect(customer.get_by_role("heading", name="Compare submitted bids", exact=True)).to_be_visible(timeout=30000)
    journey.capture(customer, "customer-bid-comparison")
    customer.locator('input[name="bid"]').first.check()
    customer.locator('input[name="accept_variant"]').check()
    customer.once("dialog", lambda dialog: dialog.accept())
    customer.get_by_role("button", name="Select contractor", exact=True).click()
    journey.wait(customer_context, "/projects/" + project_id, lambda row: row["status"] == "CONTRACTOR_AWARDED")
    for page, route, name in (
        (customer, "/marketplace", "customer-workspace"),
        (customer, "/marketplace/projects/" + project_id + "/execution", "customer-execution-gantt"),
        (contractor, "/marketplace/overview", "contractor-workspace"),
        (supplier, "/marketplace", "supplier-marketplace"),
        (supplier, "/marketplace/overview", "supplier-workspace"),
        (supplier, "/inbox", "supplier-inbox"),
    ):
        page.goto(BASE + route)
        page.locator("h1").first.wait_for()
        journey.capture(page, name)
    observer = next(account for account in journey.accounts if account["role"] == "observer")
    _, admin = journey.login(observer)
    journey.api(admin.context, "/invitations/" + invitation_id + "/exports/bom.pdf", 403)
    journey.api(admin.context, "/invitations/" + invitation_id + "/exports/confirmation.pdf", 403)
    for route, name in (("/admin", "admin-workspace"), ("/admin/feedback", "admin-feedback"),
                        ("/admin/suggestions", "admin-suggestions")):
        admin.goto(BASE + route)
        admin.locator("h1").first.wait_for()
        journey.capture(admin, name)
    auth_checks(journey, project_id, admin)


def auth_checks(journey, project_id, admin):
    customer_account = next(row for row in journey.accounts if row["user_id"] == "CU001")
    context = journey.context()
    login = journey.page(context)
    login.goto(BASE + "/login")
    expect(login.get_by_role("heading", name="Choose your workspace", exact=True)).to_be_visible()
    for role in ("Customer", "Contractor", "Supplier", "Admin"):
        expect(login.get_by_role("button", name=role + " Sign In", exact=True)).to_have_count(1)
    journey.capture(login, "login-role-selection")
    login.get_by_role("button", name="Customer Sign In", exact=True).focus()
    login.keyboard.press("Tab")
    journey.focus_check(login.get_by_role("button", name="Contractor Sign In", exact=True), "Workspace role card")
    select_role(login, "customer")
    expect(login.get_by_role("heading", name="Sign in as Customer", exact=True)).to_be_visible()
    password = login.locator('input[name="password"]')
    password.fill(customer_account["password"])
    login.get_by_role("button", name="Show password", exact=True).click()
    expect(password).to_have_attribute("type", "text")
    login.get_by_role("button", name="Hide password", exact=True).click()
    expect(password).to_have_attribute("type", "password")
    login.get_by_role("button", name="Back to Role Selection", exact=False).click()
    expect(login.get_by_role("heading", name="Choose your workspace", exact=True)).to_be_visible()
    select_role(login, "customer")
    expect(login.locator('input[name="password"]')).to_have_value("")
    login.get_by_role("button", name="Forgot your password?", exact=True).click()
    login.locator('input[name="email"]').fill(customer_account["email"])
    with login.expect_response(lambda response: response.url.endswith("/api/v1/auth/reset-request")) as reset_info:
        login.get_by_role("button", name="Request password reset", exact=True).click()
    assert reset_info.value.status == 200
    expect(login.get_by_text("If this account exists, reset instructions", exact=False)).to_be_visible()
    assert context.request.get(BASE + "/api/v1/auth/me").status == 401
    journey.authentication.append({"check": "show/hide password; back to role selection clears password; generic reset request",
                                   "reset_request_status": 200, "authenticated": False, "passed": True})
    journey.capture(login, "login-password-reset-request")
    login.get_by_role("button", name="Back to Role Selection", exact=False).click()
    select_role(login, "admin")
    login.locator('input[name="email"]').fill(customer_account["email"])
    login.locator('input[name="password"]').fill(customer_account["password"])
    with login.expect_response(lambda response: response.url.endswith("/api/v1/auth/login")) as denied_info:
        login.get_by_role("button", name=re.compile(r"^Sign in$", re.I)).click()
    assert denied_info.value.status == 403
    expect(login.locator('[role="alert"]').first).to_be_visible(timeout=30000)
    assert urlparse(login.url).path == "/login"
    assert context.request.get(BASE + "/api/v1/auth/me").status == 401
    assert not any(cookie["name"] == "pp_session" for cookie in context.cookies(BASE))
    journey.authentication.append({"check": "customer cannot sign in to Admin; no session issued",
                                   "status": 403, "passed": True})
    admin.set_viewport_size({"width": 1440, "height": 1000})
    admin.get_by_role("button", name="Sign out", exact=True).click()
    expect(admin.get_by_role("heading", name="Choose your workspace", exact=True)).to_be_visible(timeout=30000)
    assert admin.context.request.get(BASE + "/api/v1/auth/me").status == 401
    journey.authentication.append({"check": "logout revokes authenticated session and returns to roles", "passed": True})
    deep_context = journey.context()
    deep_page = journey.page(deep_context)
    destination = "/marketplace/projects/" + project_id
    deep_page.goto(BASE + destination)
    deep_page.wait_for_url("**/login?**", timeout=30000)
    assert parse_qs(urlparse(deep_page.url).query).get("next") == [destination]
    expect(deep_page.get_by_role("heading", name="Choose your workspace", exact=True)).to_be_visible()
    select_role(deep_page, "customer")
    deep_page.locator('input[name="email"]').fill(customer_account["email"])
    deep_page.locator('input[name="password"]').fill(customer_account["password"])
    deep_page.get_by_role("button", name=re.compile(r"^Sign in$", re.I)).click()
    deep_page.wait_for_url(BASE + destination, timeout=30000)
    journey.authentication.append({"check": "safe assigned customer project deep link preserved", "passed": True})


def main():
    parsed = urlparse(BASE)
    isolated_port = int(os.environ.get("PROCUREPLAN_PDFUX_PORT", "3142"))
    assert 1024 <= isolated_port <= 65535 and isolated_port not in {3000, 3140}
    assert parsed.hostname in {"localhost", "127.0.0.1"} and parsed.port == isolated_port, "Use the isolated local verification stack"
    assert EVIDENCE.is_relative_to((ROOT / ".runtime").resolve())
    credentials = Path(os.environ["PROCUREPLAN_PDFUX_CREDENTIALS"]).resolve()
    assert credentials.is_relative_to((ROOT / ".runtime").resolve())
    accounts = json.loads(credentials.read_text(encoding="utf-8"))["v2"]["accounts"]
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    report = {"status": "RUNNING", "phase": PHASE, "origin": BASE,
              "started_at": datetime.now(timezone.utc).isoformat(),
              "disclosure": "UI customer/project/proposal/download/one supplier/acceptance; explicitly counted API setup confirms remaining suppliers and revises a quote"}
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome", headless=True)
        journey = Journey(browser, accounts)
        try:
            customer_context, customer = journey.login(next(row for row in accounts if row["user_id"] == "CU001"))
            project_id, name = customer_setup(journey, customer, customer_context)
            project = journey.api(customer_context, "/projects/" + project_id)
            invitation = project["invitations"][0]
            contractor_context, contractor = journey.login(journey.by_org[invitation["contractor_name"]])
            invitation_id, supplier_context, supplier = sourcing_and_exports(
                journey, contractor_context, contractor, project_id, name, invitation)
            for context in (customer_context, supplier_context):
                journey.api(context, "/invitations/" + invitation_id + "/exports/bom.pdf", 403)
                journey.api(context, "/invitations/" + invitation_id + "/exports/confirmation.pdf", 403)
            other_context, _ = journey.login(journey.by_org[project["invitations"][1]["contractor_name"]], fixture=True)
            journey.api(other_context, "/invitations/" + invitation_id + "/exports/bom.pdf", 404)
            if PHASE == "finalvisual":
                final_visual(journey, customer_context, customer, contractor_context, contractor,
                             supplier, project_id, invitation_id, project)
            assert not journey.errors, journey.errors[:3]
            assert not journey.network_errors, journey.network_errors[:3]
            assert not journey.console_errors, journey.console_errors[:3]
            contrast_failures = [sample for sample in journey.contrast if not sample["passes"]]
            assert not contrast_failures, contrast_failures[:12]
            report.update(status="PASSED", project_id=project_id, invitation_id=invitation_id,
                          pdfs=journey.pdfs, fixture_mutations=journey.fixture_writes,
                          fixture_login_count=journey.fixture_logins, browser_runtime_errors=journey.errors)
            print("PDF/dual-input actual-browser journey passed: saved exact inputs; saved BOM download; complete/stale coverage gates; immutable report history; formal acceptance.")
            print("Explicit API fixture writes:", len(journey.fixture_writes), "; setup authentications:", journey.fixture_logins)
            if PHASE == "finalvisual":
                print("Four-role sign-in, reset request, role denial, logout and safe deep link: passed")
                print("Computed text contrast:", len(journey.contrast), "samples;", len(contrast_failures), "failures")
            print("Private screenshots and sample PDFs: .runtime/pdfux-evidence")
        except Exception as error:
            report.update(status="FAILED", failure=str(error), fixture_mutations=journey.fixture_writes,
                          fixture_login_count=journey.fixture_logins)
            for index, page in enumerate(journey.pages):
                if not page.is_closed():
                    try:
                        page.screenshot(path=str(EVIDENCE / f"{PHASE}-failure-{index}.png"), full_page=True)
                    except Exception:
                        pass
            raise
        finally:
            report["finished_at"] = datetime.now(timezone.utc).isoformat()
            report.update(screenshots=journey.screenshots, authentication_checks=journey.authentication,
                          keyboard_checks=journey.keyboard_checks,
                          network_errors=journey.network_errors, unexpected_console_errors=journey.console_errors,
                          expected_security_console_count=len(journey.expected_console),
                          contrast={"method": "WCAG sRGB foreground over composited solid ancestor backgrounds; rendered enabled text only; normal4.5:1/large3:1; no password values",
                                    "sample_count": len(journey.contrast),
                                    "failure_count": sum(not sample["passes"] for sample in journey.contrast),
                                    "samples": journey.contrast})
            (EVIDENCE / f"{PHASE}-browser.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
            journey.close()
            browser.close()


if __name__ == "__main__":
    main()
