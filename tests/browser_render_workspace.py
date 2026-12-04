"""Chromium acceptance and real screenshots for the hosted six-stage workspace."""

import argparse
from pathlib import Path
import re

from playwright.sync_api import expect, sync_playwright


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url")
    parser.add_argument("--browser-executable")
    parser.add_argument("--screenshots", type=Path)
    parser.add_argument("--local-test-certificate", action="store_true")
    args = parser.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=args.browser_executable)
        for width, name in ((1440, "desktop"), (390, "mobile")):
            context = browser.new_context(viewport={"width": width, "height": 1000}, accept_downloads=True,
                                          ignore_https_errors=args.local_test_certificate)
            page = context.new_page()
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(args.url, wait_until="domcontentloaded", timeout=120_000)
            page.get_by_role("button", name="Open research workspace").click()
            expect(page.get_by_role("heading", name="Evidence workspace")).to_be_visible(timeout=20_000)
            expect(page.locator(".stage-nav a")).to_have_count(6)
            expect(page.locator("#library input[type=checkbox]")).to_have_count(6, timeout=20_000)
            assert not page.locator("#pdfs").is_visible()
            if args.screenshots:
                page.screenshot(path=args.screenshots / f"{name}-overview.png", full_page=True)
            page.get_by_role("link", name="Literature", exact=True).click()
            page.locator("#sample-catalog-query").fill("pavement")
            page.get_by_role("button", name="Find sample papers").click()
            expect(page.locator("#sample-catalog-results li")).to_have_count(2)
            page.get_by_role("link", name="Scientific analysis", exact=True).click()
            page.get_by_role("checkbox", name=re.compile("Urban cooling study A")).check()
            page.get_by_role("checkbox", name=re.compile("Urban cooling study B")).check()
            page.locator("#query").fill("shade pavement")
            page.get_by_role("button", name="Search passages").click()
            expect(page.locator("#matches li").first).to_contain_text("pavement", ignore_case=True)
            page.locator("#matches li").first.get_by_role("link").first.click()
            expect(page.locator("#source-image")).to_be_visible()
            page.wait_for_function("document.querySelector('#source-image').naturalWidth > 0")
            expect(page.locator("#source-caption")).not_to_be_empty()
            if args.screenshots:
                page.screenshot(path=args.screenshots / f"{name}-evidence.png", full_page=True)
            page.get_by_role("button", name="Load graph for selected papers").click()
            expect(page.locator("#claim-graph")).to_contain_text("14%")
            expect(page.locator("#claim-graph")).to_contain_text("6%")
            page.get_by_role("link", name="Research design", exact=True).click()
            expect(page.get_by_role("heading", name="Research design", exact=True)).to_be_visible()
            page.get_by_role("link", name="Research outputs", exact=True).click()
            page.locator("#report-template").select_option("paper")
            page.get_by_role("checkbox", name=re.compile("Urban cooling study B")).uncheck()
            page.locator("#report-title").fill("Urban shade evidence brief")
            page.locator("#report-objective").fill("Trace the calibration of the reported shade outcome.")
            page.get_by_role("button", name="Save report draft").click()
            expect(page.locator("#report-preview")).to_contain_text("Urban shade evidence brief", timeout=20_000)
            with page.expect_download() as event:
                page.get_by_role("button", name="Export report JSON").click()
            assert event.value.suggested_filename.endswith(".json")
            assert b"Urban shade evidence brief" in event.value.path().read_bytes()
            page.get_by_role("link", name="Settings", exact=True).click()
            page.get_by_role("button", name="Refresh provider status").click()
            expect(page.locator("#settings-providers")).to_contain_text("External models are off")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            assert not errors, errors
            page.get_by_role("button", name="End workspace").click()
            expect(page.get_by_role("button", name="Open research workspace")).to_be_visible()
            context.close()
        browser.close()
    print("Six-stage workspace passed at desktop and mobile widths.")


if __name__ == "__main__":
    main()
