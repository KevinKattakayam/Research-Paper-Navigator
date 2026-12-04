"""Smoke-test the public demo in Chromium against a local container or approved URL."""

import argparse
import json

from playwright.sync_api import expect, sync_playwright


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url")
    parser.add_argument("--browser-executable")
    args = parser.parse_args()
    url = args.url.rstrip("/")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=args.browser_executable)
        for width in (1280, 390):
            page = browser.new_page(viewport={"width": width, "height": 900}, accept_downloads=True)
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(url, timeout=120_000, wait_until="domcontentloaded")
            expect(page.get_by_role("heading", name="Do the calibration results agree?")).to_be_visible()
            expect(page.locator("#papers li")).to_have_count(2, timeout=20_000)
            expect(page.locator("#runs > details")).to_have_count(9)
            page.get_by_role("button", name="Search", exact=True).click()
            page.locator("#matches button").first.click()
            expect(page.locator("#citation")).to_be_visible()
            expect(page.locator("#quotation")).not_to_be_empty()
            expect(page.locator("#highlight")).to_be_visible()
            page.wait_for_function("document.querySelector('#highlight').naturalWidth > 0")
            page.get_by_text("Claim–evidence graph", exact=True).click()
            page.get_by_role("button", name="Open supporting passage").first.click()
            expect(page.locator("#quotation")).to_contain_text("Calibration")
            with page.expect_download() as event:
                page.get_by_role("link", name="JSON", exact=True).click()
            with event.value.path().open() as handle:
                report = json.load(handle)
            assert report["citations"] and report["title"] == "Optical calibration evidence brief"
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            assert not errors, errors
            page.close()
        browser.close()
    print("Public demo passed at desktop and mobile sizes.")


if __name__ == "__main__":
    main()
