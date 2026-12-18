"""Opt-in real Chromium journeys against the non-production, live PostgreSQL app.

Run with PROCUREPLAN_BROWSER_TESTS=1, API and web running, and the private local
seed credentials present. No database fixture is requested and no database is
reset. Every new project, bid, quote, approval and receipt is explicitly simulated.
Browser contexts retain cookies only in memory; credentials are never evidence.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
import csv
import hashlib
import io
import json
import math
import os
from pathlib import Path
import platform
import re
from time import perf_counter, sleep
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from playwright.sync_api import BrowserContext, Page, expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
BASE = os.environ.get("PROCUREPLAN_BROWSER_URL", "http://localhost:3140").rstrip("/")
EVIDENCE = ROOT / "trackers" / "evidence"
CREDENTIALS = Path(os.environ.get("PROCUREPLAN_BROWSER_CREDENTIALS", str(ROOT / ".runtime" / "demo-credentials.json")))
pytestmark = pytest.mark.e2e


class BrowserJourney:
    def __init__(self, browser, private):
        self.browser = browser
        self.private = private
        self.contexts: dict[str, BrowserContext] = {}
        self.pages: dict[str, Page] = {}
        self.authenticated: set[str] = set()
        self.pid: str | None = None
        self.metrics = {
            "status": "RUNNING", "simulated": True,
            "started_at": datetime.now(timezone.utc).isoformat(),
            "conditions": {"base_url": BASE, "browser": "headless Chromium", "browser_version": browser.version,
                           "operating_system": platform.platform(), "machine": platform.machine(),
                           "viewports": [{"width": 1440, "height": 1000}, {"width": 840, "height": 1000}],
                           "timezone": "Asia/Kolkata", "application": "Next.js production + live FastAPI + PostgreSQL",
                           "navigation_measurement": "perf_counter from full navigation to networkidle and visible rendered record; networkidle includes 500 ms quiet period; two warmups excluded"},
            "ui_actions": [], "api_setup": [], "negative_access_checks": [],
            "runtime_js_errors": [], "unexpected_console_errors": [], "expected_console_messages": [],
            "failed_network_responses": [],
            "screenshots": [], "keyboard": {}, "performance": {},
            "contrast": {"method": "WCAG sRGB relative luminance; computed foreground over the nearest solid/composited ancestor background; visible enabled semantic text; normal 4.5:1, large 3:1", "samples": []},
        }

    def redact(self, text):
        result = str(text).replace(self.private["password"], "[REDACTED]")
        return re.sub(r'(?i)(?:pp_session|pp_csrf|csrf_token)[=:][^\s;,]+', '[REDACTED TOKEN]', result)

    def context(self, slug):
        if slug not in self.contexts:
            context = self.browser.new_context(viewport={"width": 1440, "height": 1000}, timezone_id="Asia/Kolkata")
            page = context.new_page()
            page.set_default_timeout(15000)
            page.on("pageerror", lambda error: self.metrics["runtime_js_errors"].append({"role": slug, "error": self.redact(error)}))

            def console(message):
                if message.type != "error":
                    return
                text = self.redact(message.text)
                # Signed-out /auth/me returns 401 before login by design. Network
                # errors for deliberate direct requests are not JS exceptions.
                if "401 (Unauthorized)" in text and slug not in self.authenticated:
                    self.metrics["expected_console_messages"].append({"role": slug, "reason": "signed-out authentication check", "message": text})
                else:
                    self.metrics["unexpected_console_errors"].append({"role": slug, "message": text})

            page.on("console", console)
            page.on("response", lambda response: self.metrics["failed_network_responses"].append({"role": slug, "status": response.status, "method": response.request.method, "path": response.url.split("?")[0].removeprefix(BASE)}) if response.status >= 400 else None)
            self.contexts[slug], self.pages[slug] = context, page
        return self.contexts[slug], self.pages[slug]

    def stage(self, description):
        print("BROWSER: " + description, flush=True)

    def visit(self, slug, path):
        _, page = self.context(slug)
        same_document = page.url.split("#")[0] == (BASE + path).split("#")[0]
        page.goto(BASE + path, wait_until="networkidle")
        if same_document:
            # Hash-only navigation does not refresh source revisions. A new
            # role action deliberately reloads the current project snapshot.
            page.reload(wait_until="networkidle")
        return page

    def settle(self, page):
        page.wait_for_load_state("networkidle")
        expect(page.locator(".loading")).to_have_count(0)

    def screenshot(self, slug, name, *, full_page=True, scroll_top=True):
        page = self.pages[slug]
        self.settle(page)
        page.evaluate("""async scrollTop => {
          if(document.activeElement instanceof HTMLElement) document.activeElement.blur();
          if(scrollTop) window.scrollTo({top:0,left:0,behavior:'instant'});
          await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
          await Promise.all(document.getAnimations().filter(a => a.effect?.getTiming().iterations !== Infinity).map(a => a.finished.catch(()=>{})));
        }""", scroll_top)
        self.contrast(page, name)
        path = EVIDENCE / ("browser-" + name + ".png")
        page.screenshot(path=str(path), full_page=full_page)
        self.metrics["screenshots"].append(str(path.relative_to(ROOT)).replace("\\", "/"))

    def contrast(self, page, location):
        samples = page.evaluate("""() => {
          const rgba = text => { const match = text.match(/rgba?\\(([^)]+)\\)/); if (!match) return null; const values = match[1].split(',').map(Number); return [values[0],values[1],values[2],values[3] ?? 1]; };
          const over = (front, back) => { const a=front[3]; return [front[0]*a+back[0]*(1-a),front[1]*a+back[1]*(1-a),front[2]*a+back[2]*(1-a),1]; };
          const background = element => { if(!element)return [255,255,255,1]; const c=rgba(getComputedStyle(element).backgroundColor)||[0,0,0,0];return over(c,background(element.parentElement)); };
          const luminance = c => c.slice(0,3).map(v=>{v=v/255;return v<=.04045?v/12.92:Math.pow((v+.055)/1.055,2.4)}).reduce((n,v,i)=>n+v*[.2126,.7152,.0722][i],0);
          const found=[];
          const modal=document.querySelector('[role="dialog"]');
          for(const element of document.querySelectorAll('h1,h2,h3,p,small,nav a,label > span,th,td,button,input,textarea,select,.status,.eyebrow,.breadcrumb,.text-link,em,.landing-nav-tag,.hero-footnote,.metric > span,.tender-summary span,.run-meta span,.project-id,.capacity-pill,.revision-tag,.guardrail-list span,.timezone')) {
            if(modal&&!modal.contains(element))continue;
            const isControl=['INPUT','TEXTAREA','SELECT'].includes(element.tagName);
            const controlName=isControl?`Control: ${element.getAttribute('aria-label')||Array.from(element.labels||[]).map(label=>label.textContent.trim()).join(' ')||element.name||element.type}`:'';
            const style=getComputedStyle(element), box=element.getBoundingClientRect(), text=(isControl?controlName:element.textContent).trim().replace(/\\s+/g,' ').slice(0,120);
            if(!text||!box.width||!box.height||style.visibility==='hidden'||style.display==='none'||element.closest('[aria-hidden="true"],button:disabled,input:disabled'))continue;
            const raw=rgba(style.color);if(!raw)continue; const bg=background(element),fg=over(raw,bg),l1=luminance(fg),l2=luminance(bg),ratio=(Math.max(l1,l2)+.05)/(Math.min(l1,l2)+.05),size=parseFloat(style.fontSize),weight=parseInt(style.fontWeight)||400;
            const threshold=size>=24||(size>=18.6667&&weight>=700)?3:4.5;
            const category=element.closest('nav')?'navigation':element.closest('form')?'form':element.classList.contains('status')?'status':element.closest('table')?'table':'copy';
            found.push({text,tag:element.tagName.toLowerCase(),category,foreground:style.color,background:bg.slice(0,3).map(Math.round),font_px:size,ratio:Number(ratio.toFixed(3)),threshold,passes:ratio>=threshold});
          }
          return found;
        }""")
        for sample in samples:
            sample["location"] = location
            self.metrics["contrast"]["samples"].append(sample)

    def api(self, slug, method, path, payload=None, *, expected=(200,), project_revision=False, multipart=None):
        context, _ = self.context(slug)
        headers = {"Origin": BASE, "Idempotency-Key": str(uuid4())}
        if method != "GET":
            me = context.request.get(BASE + "/api/v1/auth/me")
            assert me.status == 200, "Authenticated request context required"
            headers["X-CSRF-Token"] = me.json()["csrf_token"]
        body = deepcopy(payload) if payload is not None else None
        if project_revision:
            assert self.pid
            body = dict(body or {})
            body["expected_revision"] = self.api("customer", "GET", f"/projects/{self.pid}")["project"]["revision"]
        options = {"headers": headers}
        if multipart is not None:
            options["multipart"] = multipart
        elif body is not None:
            options["data"] = body
        response = context.request.fetch(BASE + "/api/v1" + path, method=method, **options)
        assert response.status in expected, self.redact(f"{method} {path}: {response.status}: {response.text()}")
        return response.json() if response.headers.get("content-type", "").startswith("application/json") else response.body()

    def negative(self, slug, path):
        context, _ = self.context(slug)
        response = context.request.get(BASE + "/api/v1" + path)
        assert response.status in {403, 404}, f"Confidential resource unexpectedly readable: {path}, {response.status}"
        self.metrics["negative_access_checks"].append({"role": slug, "method": "GET", "path": path, "status": response.status})

    def login_ui(self, slug):
        user = self.private["participants"][slug]
        role = "reviewer" if user["role"] == "admin" else user["role"]
        page = self.visit(slug, f"/login?role={role}&next=%2Fworkspace")
        expect(page.get_by_label("Work email", exact=True)).to_be_visible()
        try:
            page.get_by_label("Work email", exact=False).fill(user["email"])
            page.get_by_label("Password", exact=False).fill(self.private["password"])
            page.get_by_role("button", name="Sign in", exact=True).click()
        except Exception as error:
            raise AssertionError(self.redact(error)) from None
        page.wait_for_url("**/workspace")
        page.wait_for_load_state("networkidle")
        picker = page.get_by_role("combobox", name="Choose assigned workspace")
        expect(picker).to_be_visible()
        if picker.input_value() != user["membership_id"]:
            picker.select_option(user["membership_id"])
        self.settle(page)
        if not page.url.split("?", 1)[0].endswith("/workspace"):
            page.goto(BASE + "/workspace")
            self.settle(page)
        me = self.api(slug, "GET", "/auth/me")
        assert me["active_membership"]["role"] == user["role"]
        assert me["active_membership"]["org_id"] == user["org_id"]
        self.authenticated.add(slug)
        self.metrics["ui_actions"].append({"action": "role-selected login + assigned workspace", "role": user["role"]})
        return page

    def login_api_setup(self, slug):
        context, _ = self.context(slug)
        user = self.private["participants"][slug]
        response = context.request.post(BASE + "/api/v1/auth/login", data={"email": user["email"], "password": self.private["password"]}, headers={"Origin": BASE})
        assert response.status == 200, "Auxiliary authenticated setup login failed"
        self.api(slug, "POST", "/auth/workspace", {"membership_id": user["membership_id"]})
        self.authenticated.add(slug)
        self.metrics["api_setup"].append({"action": "auxiliary context login", "participant": slug})

    def project_page(self, slug, tab="overview"):
        page = self.visit(slug, f"/projects/{self.pid}#{tab}")
        self.settle(page)
        if slug == "customer":
            expect(page.locator(".customer-journey")).to_be_visible()
            expect(page.locator(".project-tabs")).to_have_count(0)
            return page
        expect(page.get_by_role("tab", name={"overview": "Overview", "contractors": "Contractor selection", "engineering": "Engineering BOQ", "sourcing": "RFQs & quotes", "decisions": "AHP & TOPSIS", "portfolio": "Supplier portfolio", "orders": "Purchase orders", "schedule": "Schedule", "receipts": "Receipts & quality", "reports": "Reports"}[tab], exact=True)).to_have_attribute("aria-selected", "true")
        return page

    def dialog(self, page, title):
        page.get_by_role("button", name=title, exact=True).click()
        dialog = page.get_by_role("dialog", name=title, exact=True)
        expect(dialog).to_be_visible()
        return dialog

    def ui_submit(self, page, dialog, button, path, *, expected=(200, 201)):
        with page.expect_response(lambda r: r.url.endswith("/api/v1" + path) and r.request.method in {"POST", "PUT", "PATCH"}) as pending:
            dialog.get_by_role("button", name=button, exact=True).click()
        response = pending.value
        assert response.status in expected, self.redact(f"UI action {path}: {response.status}: {response.text()}")
        result = response.json()
        expect(page.get_by_role("dialog")).to_have_count(0)
        self.settle(page)
        self.metrics["ui_actions"].append({"action": button, "path": path, "status": response.status})
        return result

    def reason(self, dialog, text="SIMULATED browser verification: independent reviewed academic decision"):
        dialog.get_by_label("Decision reason", exact=False).fill(text)

    def finish(self):
        self.metrics["finished_at"] = datetime.now(timezone.utc).isoformat()
        contrast_samples = self.metrics["contrast"]["samples"]
        self.metrics["contrast"]["sample_count"] = len(contrast_samples)
        self.metrics["contrast"]["failure_count"] = sum(not sample["passes"] for sample in contrast_samples)
        EVIDENCE.mkdir(parents=True, exist_ok=True)
        (EVIDENCE / "browser-metrics.json").write_text(json.dumps(self.metrics, indent=2), encoding="utf-8")
        for context in self.contexts.values():
            context.close()


def test_live_postgresql_role_browser_journey():
    if os.environ.get("PROCUREPLAN_BROWSER_TESTS") != "1":
        pytest.skip("Opt-in only: set PROCUREPLAN_BROWSER_TESTS=1 with the local PostgreSQL API, production web and private simulated seed running")
    assert CREDENTIALS.is_file(), "Run the non-production simulated seed before browser verification"
    private = json.loads(CREDENTIALS.read_text(encoding="utf-8"))
    assert private["label"] == "SIMULATED LOCAL DEMO ONLY"
    assert BASE.startswith(("http://localhost:", "http://127.0.0.1:")), "This simulated browser journey is local-only"
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        journey = BrowserJourney(browser, private)
        try:
            _run_journey(journey)
            assert not journey.metrics["runtime_js_errors"], journey.metrics["runtime_js_errors"]
            assert not journey.metrics["unexpected_console_errors"], journey.metrics["unexpected_console_errors"]
            journey.metrics["status"] = "PASSED"
        except Exception as error:
            journey.metrics["status"] = "FAILED"
            journey.metrics["failure"] = journey.redact(error)
            for slug in ("customer", "contractor-1", "supplier-1", "reviewer"):
                if slug not in journey.pages:
                    continue
                try:
                    journey.screenshot(slug, "failure-" + slug)
                except Exception:
                    pass
            raise AssertionError(journey.redact(error)) from None
        finally:
            journey.finish()
            browser.close()


def test_live_guided_customer_draft():
    """Real draft navigation cannot expose future tools or mutate the saved brief."""
    if os.environ.get("PROCUREPLAN_CUSTOMER_GUIDE_CHECKS") != "1":
        pytest.skip("Opt-in only: set PROCUREPLAN_CUSTOMER_GUIDE_CHECKS=1 with the live simulated demo")
    private = json.loads(CREDENTIALS.read_text(encoding="utf-8"))
    assert private["label"] == "SIMULATED LOCAL DEMO ONLY"
    assert BASE.startswith(("http://localhost:", "http://127.0.0.1:"))
    record = {"status": "RUNNING", "classification": "SIMULATED_LIVE_BROWSER_READ_ONLY_PROCUREMENT", "started_at": datetime.now(timezone.utc).isoformat(), "checks": []}
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        journey = BrowserJourney(browser, private)
        try:
            page = journey.login_ui("customer")
            projects = journey.api("customer", "GET", "/projects")
            draft = next(p for p in projects if p["status"] == "DRAFT" and p["simulated"])
            journey.pid = draft["id"]
            before = journey.api("customer", "GET", f"/projects/{draft['id']}")["project"]
            writes = []
            page.on("request", lambda req: writes.append(req.url) if req.method in {"POST", "PATCH", "PUT", "DELETE"} and "/api/v1/" in req.url and "/auth/" not in req.url else None)
            page = journey.visit("customer", f"/projects/{draft['id']}#decisions")
            journey.settle(page)
            expect(page.locator(".project-tabs")).to_have_count(0)
            expect(page.locator(".milestone-ribbon")).to_have_count(0)
            expect(page.get_by_text("Step 1 of 6 · Project brief", exact=True)).to_be_visible()
            expect(page.get_by_role("button", name="Continue to priorities", exact=True)).to_be_visible()
            for name in ("Award contractor", "Customer approval", "Approve supplier portfolio", "Review & release order"):
                expect(page.get_by_role("button", name=name, exact=True)).to_have_count(0)
            expect(page.get_by_label("Resource ID", exact=True)).to_have_count(0)
            expect(page.get_by_text("Gamma", exact=True)).to_have_count(0)
            expect(page.locator(".customer-records[open]")).to_have_count(0)
            record["checks"].append("Future deep link returns to draft guide; future tools, UUID fields and raw settings are absent")
            journey.screenshot("customer", "customer-guide-draft")
            page.get_by_role("button", name="Continue to priorities", exact=True).click()
            expect(page.get_by_role("heading", name="Confirm what matters most", exact=True)).to_be_focused()
            expect(page.get_by_label("Maximum number of suppliers", exact=True)).to_be_visible()
            page.get_by_role("button", name="Continue to submission", exact=True).click()
            expect(page.get_by_role("heading", name="Ready to submit?", exact=True)).to_be_visible()
            journey.settle(page)
            assert not writes, "Reviewing unchanged priorities must not write a new preference version"
            dialog = journey.dialog(page, "Submit project brief")
            expect(dialog.get_by_role("button", name="Submit for prequalification", exact=True)).to_be_visible()
            page.keyboard.press("Escape")
            expect(page.get_by_role("dialog")).to_have_count(0)
            expect(page.get_by_role("button", name="Submit project brief", exact=True)).to_be_focused()
            record["checks"].append("Brief → priorities → submission, unchanged review has no domain writes, confirmation supports Escape/return focus")
            page.get_by_text("Review project details and previous decisions", exact=True).click()
            expect(page.get_by_label("Project record", exact=True)).to_be_visible()
            expect(page.get_by_label("Project record", exact=True).locator("option")).to_have_count(2)
            available = page.get_by_label("Project record", exact=True).locator("option").evaluate_all("options => options.map(o => o.value)")
            assert set(available) == {"overview", "reports"}
            page.get_by_role("button", name="Return to current step", exact=True).click()
            expect(page.get_by_role("heading", name="Ready to submit?", exact=True)).to_be_visible()
            record["checks"].append("Past records are opt-in and limited to reached stages; returning preserves the draft review position")
            page.set_viewport_size({"width": 840, "height": 1000})
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")
            journey.screenshot("customer", "customer-guide-draft-tablet")
            after = journey.api("customer", "GET", f"/projects/{draft['id']}")["project"]
            assert after["revision"] == before["revision"] and after["status"] == "DRAFT"
            assert not journey.metrics["runtime_js_errors"] and not journey.metrics["unexpected_console_errors"]
            contrast = journey.metrics["contrast"]["samples"]
            assert not [s for s in contrast if not s["passes"]]
            record.update(status="PASSED", project_id=draft["id"], domain_writes=len(writes), contrast_samples=len(contrast), contrast_failures=0, viewports=[1440, 840], runtime_js_errors=[], unexpected_console_errors=[], screenshots=journey.metrics["screenshots"])
        except Exception as error:
            record.update(status="FAILED", failure=journey.redact(error))
            raise AssertionError(journey.redact(error)) from None
        finally:
            record["finished_at"] = datetime.now(timezone.utc).isoformat()
            (EVIDENCE / "customer-guide-draft.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
            browser.close()


def test_live_readonly_visual_contrast():
    """Repeat rendering checks after a CSS change without creating another case."""
    if os.environ.get("PROCUREPLAN_BROWSER_VISUAL_CHECKS") != "1":
        pytest.skip("Opt-in only: set PROCUREPLAN_BROWSER_VISUAL_CHECKS=1 after a successful live journey")
    evidence_file = EVIDENCE / "browser-metrics.json"
    previous = json.loads(evidence_file.read_text(encoding="utf-8"))
    assert previous["status"] == "PASSED", "A successful full browser journey is required"
    private = json.loads(CREDENTIALS.read_text(encoding="utf-8"))
    assert private["label"] == "SIMULATED LOCAL DEMO ONLY"
    assert BASE.startswith(("http://localhost:", "http://127.0.0.1:"))
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        journey = BrowserJourney(browser, private)
        journey.pid = previous["project_id"]
        try:
            journey.stage("read-only final rendering, form contrast and screenshot framing")
            guest = journey.visit("guest", "/")
            journey.screenshot("guest", "final-landing-desktop")
            guest.set_viewport_size({"width": 840, "height": 1000})
            journey.screenshot("guest", "final-landing-tablet")
            for slug in ("customer", "contractor-1", "supplier-1", "reviewer"):
                journey.login_ui(slug)
                journey.screenshot(slug, "final-workspace-" + slug)
            customer = journey.visit("customer", "/workspace")
            customer.get_by_role("link", name="New solar project", exact=True).click()
            journey.settle(customer)
            journey.contrast(customer, "final-new-project-form")
            customer.get_by_label("Project brief template", exact=False).select_option("custom")
            expect(customer.get_by_label("Custom reference scope", exact=False)).to_be_visible()
            journey.contrast(customer, "final-custom-project-form")
            for tab in ("overview", "contractors", "engineering", "sourcing", "decisions", "portfolio", "orders", "schedule", "receipts", "reports"):
                page = journey.project_page("contractor-1", tab)
                journey.contrast(page, "final-contractor-project-" + tab)
                if tab == "receipts":
                    journey.screenshot("contractor-1", "final-receipts-inspection")
                title = {"engineering": "Create BOQ revision", "schedule": "Revise execution schedule", "decisions": "New AHP session", "receipts": "Record physical receipt"}.get(tab)
                if title:
                    journey.dialog(page, title)
                    journey.contrast(page, "final-form-" + tab)
                    page.keyboard.press("Escape")
                    expect(page.get_by_role("dialog")).to_have_count(0)
            for tab in ("sourcing", "orders"):
                page = journey.project_page("supplier-1", tab)
                journey.contrast(page, "final-supplier-project-" + tab)
            for slug, paths in {"customer": ["/profile", "/inbox"], "supplier-1": ["/profile"]}.items():
                for path in paths:
                    page = journey.visit(slug, path)
                    journey.settle(page)
                    journey.contrast(page, "final-" + slug + path.replace("/", "-"))
            reviewer = journey.visit("reviewer", "/admin")
            journey.settle(reviewer)
            journey.contrast(reviewer, "final-admin-tables")
            template_section = reviewer.locator("section").filter(has=reviewer.get_by_role("heading", name="Criteria & scope templates", exact=True))
            template_section.scroll_into_view_if_needed()
            journey.screenshot("reviewer", "final-admin-template-audit", full_page=False, scroll_top=False)
            journey.dialog(reviewer, "Create template version")
            journey.screenshot("reviewer", "final-admin-template-dialog", full_page=False, scroll_top=False)
            reviewer.keyboard.press("Escape")
            customer = journey.visit("customer", "/workspace")
            customer.set_viewport_size({"width": 840, "height": 1000})
            assert customer.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")
            journey.screenshot("customer", "final-workspace-tablet")
            journey.project_page("customer", "orders")
            assert customer.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")
            journey.screenshot("customer", "final-project-tablet")
            assert not journey.metrics["runtime_js_errors"], journey.metrics["runtime_js_errors"]
            assert not journey.metrics["unexpected_console_errors"], journey.metrics["unexpected_console_errors"]
            failures = [sample for sample in journey.metrics["contrast"]["samples"] if not sample["passes"]]
            assert not failures, failures[:15]
            journey.metrics["status"] = "PASSED"
        except Exception as error:
            journey.metrics["status"] = "FAILED"
            journey.metrics["failure"] = journey.redact(error)
            raise AssertionError(journey.redact(error)) from None
        finally:
            visual = journey.metrics
            visual["finished_at"] = datetime.now(timezone.utc).isoformat()
            samples = visual["contrast"]["samples"]
            visual["contrast"]["sample_count"] = len(samples)
            visual["contrast"]["failure_count"] = sum(not sample["passes"] for sample in samples)
            visual["scope"] = "Read-only rendering of the completed simulated case after a CSS adjustment; no new project, bid, quote, decision, order or receipt; original full journey and latency samples preserved"
            previous["visual_recheck"] = visual
            journey.metrics = previous
            journey.finish()
            browser.close()


def _run_journey(j: BrowserJourney):
    people = j.private["participants"]
    now = datetime.now(ZoneInfo("Asia/Kolkata"))
    today = now.date()
    name = "SIMULATED BROWSER Solar " + now.strftime("%Y%m%d-%H%M%S")
    j.stage("public landing and four independent role logins")
    guest = j.visit("guest", "/")
    expect(guest.get_by_role("heading", level=1)).to_contain_text("Solar procurement management")
    j.screenshot("guest", "landing-desktop")
    guest.set_viewport_size({"width": 840, "height": 1000})
    assert guest.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")
    j.screenshot("guest", "landing-tablet")
    customer = j.login_ui("customer")
    contractor = j.login_ui("contractor-1")
    supplier = j.login_ui("supplier-1")
    reviewer = j.login_ui("reviewer")
    j.login_api_setup("other-customer")
    j.login_api_setup("contractor-2")
    j.login_api_setup("contractor-3")
    j.login_api_setup("supplier-2")
    for slug in ("customer", "contractor-1", "supplier-1", "reviewer"):
        j.screenshot(slug, "workspace-" + slug)
    me = j.api("customer", "GET", "/auth/me")
    assert len(me["memberships"]) == 2
    picker = customer.get_by_role("combobox", name="Choose assigned workspace")
    assert set(picker.locator("option").evaluate_all("options => options.map(option => option.value)")) == {m["id"] for m in me["memberships"]}
    secondary = next(m for m in me["memberships"] if m["role"] == "contractor")
    picker.select_option(secondary["id"])
    j.settle(customer)
    expect(customer.get_by_role("heading", level=1)).to_have_text("Contractor workspace")
    picker.select_option(people["customer"]["membership_id"])
    j.settle(customer)
    j.metrics["ui_actions"].append({"action": "multi-role chooser exposes exactly two assigned memberships; contractor/customer switch verified"})

    j.stage("customer creates, reviews and submits a 5 MW brief through the UI")
    customer.get_by_role("link", name="New solar project", exact=True).click()
    customer.wait_for_load_state("networkidle")
    for title, value in {"Project name": name, "Site location": "SIMULATED Jalandhar site", "DC capacity (MW)": "5", "AC capacity (MW)": "4", "Service region": "Punjab", "Project budget (INR)": "50000000", "Planned start": (today + timedelta(days=30)).isoformat(), "Target commissioning": (today + timedelta(days=180)).isoformat()}.items():
        customer.get_by_label(title, exact=title != "Service region").fill(value)
    customer.get_by_role("button", name="Continue", exact=True).click()
    customer.get_by_label(re.compile("Minimum quality score")).fill("70")
    customer.get_by_role("button", name="Continue", exact=True).click()
    with customer.expect_response(lambda r: r.url.endswith("/api/v1/projects") and r.request.method == "POST") as pending:
        customer.get_by_role("button", name="Create project draft", exact=True).click()
    response = pending.value
    assert response.status == 201, j.redact(response.text())
    project = response.json()
    j.pid = project["id"]
    j.metrics["project_id"] = j.pid
    j.metrics["project_name"] = name
    assert project["simulated"] and project["status"] == "DRAFT" and float(project["capacity_dc"]) == 5
    customer.wait_for_url("**/projects/" + j.pid)
    j.settle(customer)
    expect(customer.get_by_role("heading", level=1)).to_have_text(name)
    j.metrics["ui_actions"].append({"action": "three-step customer project wizard", "status": response.status, "dc_mw": 5, "ac_mw": 4})
    j.screenshot("customer", "project-customer-draft")
    dialog = j.dialog(customer, "Edit brief")
    assert dialog.evaluate("element => element.contains(document.activeElement)")
    j.contrast(customer, "customer-edit-dialog")
    customer.keyboard.press("Shift+Tab")
    assert customer.evaluate("document.activeElement.textContent.trim().startsWith('Save')")
    customer.keyboard.press("Tab")
    assert customer.evaluate("document.activeElement.getAttribute('aria-label')") == "Close dialog"
    box = customer.locator(".dialog-backdrop").bounding_box()
    assert box and box["width"] == 1440 and box["height"] == 1000
    customer.keyboard.press("Escape")
    expect(customer.get_by_role("dialog")).to_have_count(0)
    assert customer.get_by_role("button", name="Edit brief", exact=True).evaluate("element => element === document.activeElement")
    j.metrics["keyboard"] = {"focus_enters_dialog": True, "shift_tab_wraps_to_submit": True, "tab_wraps_to_close": True, "escape_closes": True, "focus_returns_to_trigger": True, "body_portal_covers_viewport": True}
    reviewer = j.visit("reviewer", "/admin")
    j.settle(reviewer)
    dialog = j.dialog(reviewer, "Assign project reviewer")
    candidates = dialog.locator('select[name="project_id"]')
    candidate_ids = candidates.locator("option").evaluate_all("options => options.map(option => option.value)")
    assert j.pid in candidate_ids, "Administrative reviewer queue must include the newly created unassigned project"
    candidates.select_option(j.pid)
    dialog.get_by_label("Reviewer organization ID").fill(people["reviewer"]["org_id"])
    j.reason(dialog)
    j.ui_submit(reviewer, dialog, "Save reviewer assignment", "/admin/reviewer")
    customer = j.project_page("customer")
    customer.get_by_role("button", name="Continue to priorities", exact=True).click()
    customer.get_by_role("button", name="Continue to submission", exact=True).click()
    dialog = j.dialog(customer, "Submit project brief")
    submitted = j.ui_submit(customer, dialog, "Submit for prequalification", f"/projects/{j.pid}/submit")
    assert submitted["status"] == "CONTRACTOR_PREQUALIFICATION"
    customer = j.project_page("customer", "contractors")
    dialog = j.dialog(customer, "Run contractor shortlist")
    shortlist = j.ui_submit(customer, dialog, "Apply eligibility & Factor Rating", f"/projects/{j.pid}/shortlist/run")
    result = shortlist["data"]["result"]
    assert len(result["rankings"]) == 3 and len(result["excluded"]) == 2
    customer.get_by_text("Why some contractors were excluded", exact=True).click()
    expect(customer.get_by_role("heading", name="Excluded before ranking", exact=True)).to_be_visible()
    j.screenshot("customer", "contractor-shortlist")
    dialog = j.dialog(customer, "Invite contractors")
    dialog.get_by_label("Verified contractor organizations").select_option([r["id"] for r in result["rankings"]])
    dialog.get_by_label(re.compile("Response deadline")).fill((now + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M"))
    j.reason(dialog)
    tender = j.ui_submit(customer, dialog, "Create tender invitation", f"/projects/{j.pid}/tenders")
    j.negative("other-customer", f"/projects/{j.pid}")
    j.negative("other-customer", f"/projects/{j.pid}/reports/brief.csv")
    j.negative("customer", f"/projects/{people['other-project']['id']}")

    j.stage("contractor UI bid builder, common-scope comparison and reviewer evaluation")
    contractor = j.project_page("contractor-1", "contractors")
    assert contractor.get_by_role("tab", name="Engineering BOQ", exact=True).count() == 0
    dialog = j.dialog(contractor, "Submit bid revision")
    for field, value in {"Total bid (INR)": "10000000", "Provisional materials (INR)": "8000000", "Contractor fee (INR)": "1000000", "Works cost (INR)": "1000000"}.items():
        dialog.get_by_label(field, exact=False).fill(value)
    data = {"scope": [{"line_id": line["id"], "status": "included", "detail": "SIMULATED browser technical basis"} for line in tender["data"]["scope"]], "technical_proposal": "SIMULATED browser EPC proposal; no external commitment", "schedule": [], "assumptions": [], "exclusions": []}
    dialog.get_by_label("Preliminary scope, specifications & evidence").fill(json.dumps(data))
    bids = {1: j.ui_submit(contractor, dialog, "Submit bid", f"/tenders/{tender['id']}/bids")}
    for number, total in ((2, 11000000), (3, 8000000)):
        scope = [{"line_id": line["id"], "status": "excluded" if number == 2 and line["id"] == "scada" else "lower-spec" if number == 3 and line["id"] == "transformer" else "included"} for line in tender["data"]["scope"]]
        bids[number] = j.api(f"contractor-{number}", "POST", f"/tenders/{tender['id']}/bids", {"data": {"scope": scope, "technical_proposal": "SIMULATED auxiliary browser comparison fixture"}, "total": str(total), "materials": str(total - 2000000), "fee": "1000000", "works": "1000000"}, expected=(201,), project_revision=True)
        j.metrics["api_setup"].append({"action": "auxiliary comparable bid with explicit scope deviation", "participant": f"contractor-{number}"})
    assert [b["id"] for b in j.api("contractor-1", "GET", f"/tenders/{tender['id']}/bids")] == [bids[1]["id"]]
    baselines = [j.api(f"contractor-{n}", "GET", f"/tenders/{tender['id']}") for n in (1, 2, 3)]
    assert all(b["data"] == baselines[0]["data"] and b["deadline"] == baselines[0]["deadline"] for b in baselines)
    j.api("customer", "POST", f"/tenders/{tender['id']}/reopen", {"deadline": (datetime.now(timezone.utc) + timedelta(seconds=2)).isoformat(), "reason": "SIMULATED browser precondition: common response window closes after all three responses"}, project_revision=True)
    j.metrics["api_setup"].append({"action": "customer-controlled common response-window revision; actual clock, no monkeypatch"})
    sleep(2.2)
    reviewer = j.project_page("reviewer", "contractors")
    dialog = j.dialog(reviewer, "Normalize & evaluate bids")
    evaluations = [{"bid_id": bids[n]["id"], "technical_scores": {key: score for key in tender["data"]["technical_weights"]}, "compliant": True, "adjustments": [{"id": "browser-scada-adjustment", "scope_id": "scada", "amount": "200000", "reason": "SIMULATED independently normalized omitted SCADA scope"}] if n == 2 else [], "reason": "SIMULATED independent technical review; lower transformer specification stays noncompliant"} for n, score in ((1, 90), (2, 80), (3, 95))]
    dialog.get_by_label("Evidence-based evaluation by bid").fill(json.dumps(evaluations))
    evaluation = j.ui_submit(reviewer, dialog, "Create evaluation snapshot", f"/tenders/{tender['id']}/evaluate")
    assert [r["id"] for r in evaluation["data"]["result"]["rankings"]] == [bids[1]["id"], bids[2]["id"]]
    assert evaluation["data"]["result"]["excluded"][0]["id"] == bids[3]["id"]
    customer = j.project_page("customer", "contractors")
    dialog = j.dialog(customer, "Award contractor")
    dialog.get_by_label("Choose contractor", exact=True).select_option(bids[1]["id"])
    j.reason(dialog)
    j.ui_submit(customer, dialog, "Approve contractor award", f"/projects/{j.pid}/contractor-award")
    j.screenshot("customer", "contractor-award")

    j.stage("contractor engineering and schedule forms; reviewer and buyer approvals")
    contractor = j.project_page("contractor-1", "engineering")
    dialog = j.dialog(contractor, "Create BOQ revision")
    for field, value in {"Stable line ID": "browser-modules", "Description": "SIMULATED browser PV modules", "Package category": "modules", "Quantity": "100", "Unit": "unit", "Schedule activity ID": "browser-install", "Engineering specification": "SIMULATED reviewed modules specification; not a certified plant design"}.items():
        dialog.get_by_label(field, exact=False).fill(value)
    dialog.get_by_label("Mandatory scope line", exact=True).check()
    dialog.get_by_label("Revision summary", exact=False).fill("SIMULATED browser independent execution baseline")
    boq = j.ui_submit(contractor, dialog, "Submit for technical review", f"/projects/{j.pid}/boqs")
    reviewer = j.project_page("reviewer", "engineering")
    dialog = j.dialog(reviewer, "Technical review")
    dialog.get_by_label("Review decision", exact=False).select_option("approve")
    j.reason(dialog)
    j.ui_submit(reviewer, dialog, "Record technical review", f"/boqs/{boq['id']}/review")
    customer = j.project_page("customer", "engineering")
    dialog = j.dialog(customer, "Customer approval")
    dialog.get_by_role("combobox", name=re.compile("^Decision")).select_option("approve")
    j.reason(dialog)
    j.ui_submit(customer, dialog, "Record customer decision", f"/boqs/{boq['id']}/approve")
    contractor = j.project_page("contractor-1", "schedule")
    dialog = j.dialog(contractor, "Revise execution schedule")
    for field, value in {"Stable activity ID": "browser-install", "Activity name": "SIMULATED browser installation", "Duration (calendar days)": "1", "Earliest start constraint": (today + timedelta(days=60)).isoformat()}.items():
        dialog.get_by_label(field, exact=False).fill(value)
    dialog.get_by_role("button", name="+ Link material", exact=True).click()
    dialog.get_by_label("Approved BOQ line", exact=False).select_option("browser-modules")
    dialog.get_by_label("Required by activity", exact=False).select_option("browser-install")
    dialog.get_by_label("Lead Days", exact=False).fill("10")
    dialog.get_by_label("Safety Days", exact=False).fill("3")
    dialog.get_by_label("Approval Days", exact=False).fill("4")
    dialog.get_by_label("Staging Days", exact=False).fill("2")
    dialog.get_by_label("Schedule revision reason", exact=False).fill("SIMULATED browser activity-linked material forecast")
    j.ui_submit(contractor, dialog, "Validate dependencies & save forecast", f"/projects/{j.pid}/schedule")
    j.screenshot("contractor-1", "schedule")

    j.stage("supplier profile evidence, independent verification and private RFQ quote UI")
    supplier = j.visit("supplier-1", "/profile")
    j.settle(supplier)
    profile = j.api("supplier-1", "GET", "/profiles/me")["profile"]
    dialog = j.dialog(supplier, "Update profile")
    profile_data = deepcopy(profile["data"])
    profile_data["evidence_label"] = "SIMULATED browser-reviewed supplier capability; no field certification"
    dialog.get_by_label("Capability resources, certifications & history").fill(json.dumps(profile_data))
    j.ui_submit(supplier, dialog, "Save profile revision", "/profiles/me")
    profile = j.api("supplier-1", "GET", "/profiles/me")["profile"]
    assert profile["status"] == "UNVERIFIED"
    reviewer = j.visit("reviewer", "/admin")
    j.settle(reviewer)
    row = reviewer.get_by_role("row").filter(has=reviewer.get_by_text(people["supplier-1"]["org_id"], exact=True))
    # Human organization names take precedence in the table; use the profile ID
    # as a stable source identity rather than a copied display-name expectation.
    if row.count() == 0:
        row = reviewer.get_by_role("row").filter(has=reviewer.get_by_text(profile["id"], exact=True))
    row.get_by_role("button", name="Verify profile", exact=True).click()
    dialog = reviewer.get_by_role("dialog", name="Verify profile", exact=True)
    dialog.get_by_label("Verification decision", exact=False).select_option("VERIFIED")
    j.reason(dialog)
    j.ui_submit(reviewer, dialog, "Record verification decision", f"/profiles/{profile['id']}/verify")
    contractor = j.project_page("contractor-1", "sourcing")
    dialog = j.dialog(contractor, "Create package RFQ")
    dialog.get_by_label("Approved engineering baseline", exact=False).select_option(boq["id"])
    dialog.get_by_label("Procurement package", exact=False).fill("SIMULATED browser module package")
    dialog.locator('input[name="line_ids"]').check()
    dialog.get_by_label("Verified supplier organizations").select_option([people[f"supplier-{n}"]["org_id"] for n in (1, 2)])
    dialog.get_by_label(re.compile("Response deadline")).fill((now + timedelta(days=2)).strftime("%Y-%m-%dT%H:%M"))
    dialog.get_by_label("Minimum warranty (months)", exact=False).fill("12")
    rfq = j.ui_submit(contractor, dialog, "Open private RFQ invitations", f"/projects/{j.pid}/rfqs")
    supplier = j.project_page("supplier-1", "sourcing")
    assert supplier.get_by_role("tab", name="Engineering BOQ", exact=True).count() == 0
    dialog = j.dialog(supplier, "Submit quote revision")
    for field, value in {"Unit rate (INR)": "100", "Tax (INR)": "0", "Freight (INR)": "0", "Discount (INR)": "0", "Submitted landed total (INR)": "10000", "Committed lead time (calendar days)": "10", "Warranty (months)": "24", "Available package capacity": "100", "Quote valid until": (today + timedelta(days=180)).isoformat(), "Commercial terms": "SIMULATED browser terms; no real commercial commitment", "Submission / revision summary": "SIMULATED initial browser supplier offer"}.items():
        dialog.get_by_label(field, exact=False).fill(value)
    dialog.get_by_label("Criterion evidence values").fill(json.dumps({"quality": 90, "risk": 5}))
    quote = j.ui_submit(supplier, dialog, "Submit confidential offer", f"/rfqs/{rfq['id']}/quotes")
    j.screenshot("supplier-1", "supplier-private-quote")
    other_quote = j.api("supplier-2", "POST", f"/rfqs/{rfq['id']}/quotes", {"total": "12000", "data": {"lines": [{"line_id": "browser-modules", "quantity": "100", "unit": "unit", "unit_rate": "120", "tax": "0", "freight": "0", "discount": "0"}], "criteria": {"quality": 90, "risk": 10}, "lead_days": 15, "warranty_months": 24, "capacity": "100", "valid_until": (today + timedelta(days=180)).isoformat(), "compliant": True, "terms": "SIMULATED auxiliary competitor quote", "change_summary": "SIMULATED browser comparison precondition", "documents": []}}, expected=(201,), project_revision=True)
    j.metrics["api_setup"].append({"action": "auxiliary competing supplier quotation", "participant": "supplier-2"})
    j.negative("supplier-1", f"/quotes/{other_quote['id']}")
    j.negative("supplier-2", f"/quotes/{quote['id']}")
    j.negative("other-customer", f"/rfqs/{rfq['id']}")
    document = j.api("supplier-2", "POST", "/documents", multipart={"project_id": j.pid, "resource_kind": "quote", "resource_id": other_quote["id"], "file": {"name": "simulated-competitor-evidence.pdf", "mimeType": "application/pdf", "buffer": b"%PDF-1.7\nSIMULATED private competing quotation evidence\n%%EOF"}})["document"]
    j.metrics["api_setup"].append({"action": "resource-bound private competing quotation evidence upload"})
    j.negative("supplier-1", f"/documents/{document['id']}/download")
    j.negative("customer", f"/documents/{document['id']}/download")
    j.negative("other-customer", f"/documents/{document['id']}/download")

    j.stage("reciprocal AHP UI, inconsistent approval denial, TOPSIS and feasible portfolio")
    contractor = j.project_page("contractor-1", "decisions")
    dialog = j.dialog(contractor, "New AHP session")
    dialog.get_by_label("RFQ package", exact=False).select_option(rfq["id"])
    dialog.get_by_role("button", name="+ Add local criterion", exact=True).click()
    dialog.get_by_role("button", name="+ Add local criterion", exact=True).click()
    for left, right, ratio in (("quality", "criterion5", "5"), ("quality", "criterion6", "9"), ("criterion5", "criterion6", "7")):
        dialog.get_by_label(f"{left} importance relative to {right}", exact=False).select_option(ratio)
    inconsistent = j.ui_submit(contractor, dialog, "Calculate weights & consistency", f"/rfqs/{rfq['id']}/ahp")
    assert inconsistent["status"] == "INCONSISTENT" and inconsistent["data"]["result"]["groups"]["quality"]["cr"] > 0.10
    j.api("contractor-1", "POST", f"/runs/{inconsistent['id']}/approve", expected=(422,), project_revision=True)
    j.metrics["negative_access_checks"].append({"role": "contractor-1", "method": "POST", "path": f"/runs/{inconsistent['id']}/approve", "status": 422, "reason": "inconsistent AHP cannot be approved"})
    j.screenshot("contractor-1", "ahp-inconsistent")
    dialog = j.dialog(contractor, "New AHP session")
    dialog.get_by_label("RFQ package", exact=False).select_option(rfq["id"])
    ahp = j.ui_submit(contractor, dialog, "Calculate weights & consistency", f"/rfqs/{rfq['id']}/ahp")
    assert ahp["data"]["result"]["acceptable"]
    dialog = j.dialog(contractor, "Approve AHP weights")
    j.ui_submit(contractor, dialog, "Approve judgment snapshot", f"/runs/{ahp['id']}/approve")
    dialog = j.dialog(contractor, "Rank eligible quotes")
    dialog.get_by_label("RFQ package", exact=False).select_option(rfq["id"])
    dialog.get_by_label("Approved AHP snapshot", exact=False).select_option(ahp["id"])
    start = perf_counter()
    ranking = j.ui_submit(contractor, dialog, "Run TOPSIS", f"/rfqs/{rfq['id']}/rank")
    j.metrics["performance"]["two_supplier_topsis_ui_seconds"] = perf_counter() - start
    assert ranking["data"]["result"]["rankings"][0]["id"] == quote["id"]
    j.screenshot("contractor-1", "topsis-ranking")
    contractor = j.project_page("contractor-1", "portfolio")
    dialog = j.dialog(contractor, "Compare feasible portfolios")
    dialog.get_by_label("Current TOPSIS runs", exact=False).select_option(ranking["id"])
    dialog.get_by_label("Choice impact reason", exact=False).fill("SIMULATED transparent cost, lead time and capacity choice")
    portfolio = j.ui_submit(contractor, dialog, "Evaluate portfolio alternatives", f"/projects/{j.pid}/portfolios")
    assert portfolio["data"]["result"]["feasible"] and portfolio["data"]["result"]["supplier_count"] == 1
    customer = j.project_page("customer", "portfolio")
    dialog = j.dialog(customer, "Approve supplier portfolio")
    j.reason(dialog)
    j.ui_submit(customer, dialog, "Approve & reserve budget", f"/portfolios/{portfolio['id']}/approve")
    j.screenshot("customer", "portfolio-approved")

    j.stage("buyer order release, supplier acknowledgment/progress, physical receipt and inspection UI")
    contractor = j.project_page("contractor-1", "orders")
    dialog = j.dialog(contractor, "Prepare draft purchase orders")
    dialog.get_by_label("Customer-approved portfolio", exact=False).select_option(portfolio["id"])
    prepared = j.ui_submit(contractor, dialog, "Generate draft orders", f"/projects/{j.pid}/purchase-orders")
    order = prepared["purchase_orders"][0]
    customer = j.project_page("customer", "orders")
    dialog = j.dialog(customer, "Review & release order")
    released = j.ui_submit(customer, dialog, "Authorize customer release", f"/purchase-orders/{order['id']}/release")
    frozen_terms = deepcopy(released["data"])
    supplier = j.project_page("supplier-1", "orders")
    dialog = j.dialog(supplier, "Acknowledge order")
    j.ui_submit(supplier, dialog, "Record acknowledgment", f"/purchase-orders/{order['id']}/acknowledge")
    dialog = j.dialog(supplier, "Update production / dispatch")
    dialog.get_by_label("Purchase-order line", exact=False).select_option("browser-modules")
    dialog.get_by_label("Production / dispatch state", exact=False).select_option("PRODUCTION")
    dialog.get_by_label("Expected site arrival", exact=False).fill((today + timedelta(days=55)).isoformat())
    dialog.get_by_label("Progress note", exact=False).fill("SIMULATED browser production update")
    j.ui_submit(supplier, dialog, "Save supplier progress", f"/purchase-orders/{order['id']}/deliveries")
    j.screenshot("supplier-1", "supplier-order-production")
    contractor = j.project_page("contractor-1", "receipts")
    dialog = j.dialog(contractor, "Record physical receipt")
    dialog.get_by_label("Purchase-order line", exact=False).select_option("browser-modules")
    dialog.get_by_label("Received quantity", exact=False).fill("60")
    dialog.get_by_label("Received date", exact=False).fill(today.isoformat())
    receipt = j.ui_submit(contractor, dialog, "Save site receipt", f"/purchase-orders/{order['id']}/receipts")
    dialog = j.dialog(contractor, "Inspect receipt")
    dialog.get_by_label("Accepted quantity", exact=False).fill("50")
    dialog.get_by_label("Rejected quantity", exact=False).fill("10")
    j.reason(dialog, "SIMULATED browser quality inspection: ten units require replacement")
    j.ui_submit(contractor, dialog, "Finalize quality inspection", f"/receipts/{receipt['id']}/inspect")
    performance = j.api("contractor-1", "GET", f"/projects/{j.pid}/performance")
    kpis = performance["suppliers"][0]["kpis"]
    assert float(kpis["accepted"]) == 50 and float(kpis["rejected"]) == 10
    assert float(kpis["qar"]) == pytest.approx(100 * 50 / 60)
    assert j.api("customer", "GET", f"/purchase-orders/{order['id']}")["data"] == frozen_terms
    j.screenshot("contractor-1", "receipts-inspection")

    j.stage("private report export and audited administrator template form")
    customer = j.project_page("customer", "reports")
    assert customer.get_by_role("button", name="Supplier eligibility & quotes", exact=True).count() == 0
    customer.get_by_role("button", name="Effective project budget", exact=True).click()
    j.settle(customer)
    with customer.expect_download() as pending:
        customer.get_by_role("link", name="Export CSV", exact=True).click()
    download = pending.value
    content = Path(download.path()).read_bytes()
    rows = list(csv.reader(io.StringIO(content.decode("utf-8-sig"))))
    assert "project_id" in rows[0] and rows[1][rows[0].index("project_id")] == j.pid
    assert "Simulated academic case" in content.decode("utf-8")
    assert other_quote["id"] not in content.decode("utf-8")
    j.metrics["ui_actions"].append({"action": "role-filtered budget CSV export", "sha256": hashlib.sha256(content).hexdigest(), "bytes": len(content)})
    j.screenshot("customer", "budget-report")
    reviewer = j.visit("reviewer", "/admin")
    j.settle(reviewer)
    dialog = j.dialog(reviewer, "Create template version")
    dialog.get_by_label("Template family", exact=False).select_option("supplier")
    dialog.get_by_label("Version name", exact=False).fill("SIMULATED BROWSER supplier criteria " + now.strftime("%H%M%S"))
    dialog.get_by_label("Supplier criterion IDs, hierarchy & directions").fill(json.dumps({"criteria": [{"id": "cost", "group": "cost", "direction": "cost"}, {"id": "quality", "group": "quality", "direction": "benefit"}, {"id": "lead", "group": "schedule", "direction": "cost"}, {"id": "risk", "group": "risk", "direction": "cost"}]}))
    j.reason(dialog, "SIMULATED browser records a versioned four-group supplier criterion preset")
    template = j.ui_submit(reviewer, dialog, "Save a new configuration version", "/admin/templates")
    assert template["template"]["kind"] == "supplier"
    j.screenshot("reviewer", "admin-template-audit")
    customer = j.visit("customer", "/inbox")
    j.settle(customer)
    j.screenshot("customer", "action-inbox")
    j.metrics["notification_count"] = len(j.api("customer", "GET", "/notifications")["notifications"])

    j.stage("tablet layout and ten-sample warm navigation latency for lists and detail")
    customer = j.project_page("customer")
    customer.get_by_role("combobox", name="Choose assigned workspace").select_option(secondary["id"])
    customer.wait_for_url("**/workspace")
    j.settle(customer)
    assert customer.locator(".project-register").get_by_role("link", name=re.compile(re.escape(name))).count() == 0
    customer.get_by_role("combobox", name="Choose assigned workspace").select_option(people["customer"]["membership_id"])
    j.settle(customer)
    j.metrics["ui_actions"].append({"action": "switch from private customer project detail to assigned contractor workspace; previous project data absent"})
    customer = j.visit("customer", "/workspace")
    j.settle(customer)
    customer.set_viewport_size({"width": 840, "height": 1000})
    assert customer.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")
    j.screenshot("customer", "workspace-tablet")
    customer = j.project_page("customer", "orders")
    assert customer.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")
    j.screenshot("customer", "project-tablet")
    customer.set_viewport_size({"width": 1440, "height": 1000})
    for kind, path in (("project_list", "/workspace"), ("project_detail", f"/projects/{j.pid}")):
        samples = []
        for index in range(12):
            start = perf_counter()
            customer.goto(BASE + path, wait_until="networkidle")
            j.settle(customer)
            if kind == "project_list":
                expect(customer.locator(".project-register").get_by_role("link", name=re.compile(re.escape(name))).first).to_be_visible()
            else:
                expect(customer.get_by_role("heading", level=1)).to_have_text(name)
            if index >= 2:
                samples.append(perf_counter() - start)
        percentile = sorted(samples)[math.ceil(.95 * len(samples)) - 1]
        j.metrics["performance"][kind] = {"samples_seconds": samples, "n": len(samples), "p95_seconds": percentile, "target_seconds": 2.0, "within_target": percentile <= 2.0}
        assert percentile <= 2.0, f"Measured warm {kind} p95 {percentile:.3f}s exceeds the 2s target"
    j.metrics["dataset"] = {"project_records_visible_to_customer": len(j.api("customer", "GET", "/projects")), "contractor_bids_in_case": 3, "package_rfqs_in_case": 1, "supplier_quotes_in_case": 2, "received_quantity": 60, "accepted_quantity": 50, "rejected_quantity": 10}
    j.metrics["tested_ui_boundary"] = "Shared login, assigned workspaces, customer project/shortlist/tender/award, reviewer technical evaluation and BOQ approval, contractor BOQ/schedule/RFQ/AHP/TOPSIS/portfolio/PO/receipt/inspection, supplier profile/quote/acknowledgment/progress, buyer BOQ/portfolio/PO approval, reports/CSV, admin verification/template, tablet layout and dialog keyboard"
    j.metrics["not_measured"] = ["Real participant usability", "20-supplier browser calculation latency", "Hosted HTTPS deployment", "Late receipt in this browser case; late defective behavior has separate PostgreSQL acceptance evidence"]
    j.stage("completed live UI journey; all persisted records remain labelled simulated")
