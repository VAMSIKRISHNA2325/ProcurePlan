"""Verify the authoritative five-category dropdown and defaults in a real browser."""

import argparse
from decimal import Decimal
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

EXPECTED_NAMES = {
    "Commercial ground mount", "Industrial captive ground mount", "Utility-scale fixed tilt",
    "Utility-scale tracker", "Elevated agrivoltaic ground mount",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", required=True)
    parser.add_argument("--credentials", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if urlsplit(args.origin).hostname not in {"localhost", "127.0.0.1"}:
        raise ValueError("Use a local disposable installation")
    args.output.mkdir(parents=True, exist_ok=True)
    accounts = json.loads(args.credentials.read_text(encoding="utf-8"))["v2"]["accounts"]
    account = next(row for row in accounts if row["role"] == "customer")
    report = {"status": "RUNNING", "origin": args.origin, "category_defaults": [],
              "screenshots": [], "browser_errors": [], "unexpected_console_errors": []}
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel="chrome", headless=True)
            context = browser.new_context(viewport={"width": 1440, "height": 1000}, timezone_id="Asia/Kolkata")
            expect.set_options(timeout=30000)
            page = context.new_page()
            page.on("pageerror", lambda error: report["browser_errors"].append(str(error)))
            page.on("console", lambda message: report["unexpected_console_errors"].append(message.text)
                    if message.type == "error" and not re.search(r"\b401\b", message.text) else None)
            page.goto(args.origin + "/login?role=customer")
            page.locator('input[name="email"]').fill(account["email"])
            page.locator('input[name="password"]').fill(account["password"])
            page.get_by_role("button", name=re.compile(r"^Sign in$", re.I)).click()
            page.wait_for_url("**/marketplace", timeout=30000)
            response = context.request.get(args.origin + "/api/v1/v2/categories")
            assert response.status == 200
            categories = response.json()
            assert {row["name"] for row in categories} == EXPECTED_NAMES
            page.goto(args.origin + "/marketplace/new")
            dropdown = page.locator('select[name="category_id"]')
            expect(dropdown).to_be_visible()
            expect(dropdown.locator("option")).to_have_count(5)
            assert set(dropdown.locator("option").all_text_contents()) == EXPECTED_NAMES
            capacity = page.locator('input[name="ac_mw"]')
            ratio = page.locator('input[name="dc_ac_ratio"]')
            for index, category in enumerate(categories, 1):
                dropdown.select_option(category["id"])
                expect(capacity).to_have_value(str(category["min_ac_mw"]))
                assert Decimal(capacity.get_attribute("min")) == Decimal(str(category["min_ac_mw"]))
                assert Decimal(capacity.get_attribute("max")) == Decimal(str(category["max_ac_mw"]))
                assert Decimal(ratio.input_value()) == Decimal(str(category["default_dc_ac_ratio"]))
                mount = page.get_by_text("Mounting", exact=True).locator("..").locator("strong")
                expect(mount).to_have_text(category["mount_type"])
                expect(page.get_by_label("State", exact=True)).to_have_value("Punjab")
                filename = f"category-{index}-defaults.png"
                page.screenshot(path=str(args.output / filename), full_page=True)
                report["screenshots"].append(filename)
                report["category_defaults"].append({key: category[key] for key in (
                    "name", "min_ac_mw", "max_ac_mw", "default_dc_ac_ratio", "mount_type")})
            # Expand the existing native select for the evidence image only. No
            # options or domain values are added/modified and no save is performed.
            dropdown.evaluate("element => { element.size = element.options.length; element.style.height = 'auto'; }")
            page.screenshot(path=str(args.output / "five-category-dropdown.png"), full_page=True)
            report["screenshots"].append("five-category-dropdown.png")
            report["dropdown_capture"] = "Existing native select expanded with size=5 for capture only; authoritative options unchanged"
            assert not report["browser_errors"] and not report["unexpected_console_errors"]
            report["status"] = "PASSED"
            context.close()
            browser.close()
        print("PASS: all five authoritative category options, capacity ranges, ratio defaults, mounting and Punjab location")
    except Exception as error:
        report.update(status="FAILED", failure=str(error))
        raise
    finally:
        (args.output / "category-browser.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
