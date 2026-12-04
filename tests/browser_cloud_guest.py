"""Exercise the synthetic guest workspace in Chromium."""

import argparse
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def verify_guest(origin, screenshots):
    screenshots.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path="/usr/bin/google-chrome")
        for width in (1440, 768, 390):
            context = browser.new_context(viewport={"width": width, "height": 900})
            page = context.new_page()
            page.goto(f"{origin}/guest/", wait_until="domcontentloaded")
            expect(page.get_by_role("heading", name="Explore the evidence")).to_be_visible()
            skip = page.get_by_role("link", name="Skip to content")
            expect(skip).to_have_css("clip-path", "inset(50%)")
            skip.focus()
            expect(skip).to_be_focused()
            expect(skip).to_have_css("clip-path", "none")
            expect(page.locator("#matches button").first).to_be_visible()
            page.locator("#matches button").first.click()
            expect(page.locator("#citation")).to_be_visible()
            expect(page.locator("#citation-label")).to_contain_text(".pdf · page ")
            page.wait_for_function("document.getElementById('highlight').naturalWidth > 0")
            assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
            page.screenshot(path=str(screenshots / f"guest-evidence-{width}.png"), full_page=True)

            page.get_by_role("link", name="Paper library").click()
            expect(page.locator("#papers li").first).to_be_visible()
            page.get_by_role("link", name="Scientific analyses").click()
            page.get_by_text("Claim–evidence graph", exact=True).click()
            page.get_by_role("button", name="Open supporting passage").first.click()
            expect(page.get_by_role("heading", name="Evidence search")).to_be_visible()
            expect(page.locator("#citation")).to_be_focused()

            page.get_by_role("link", name="Report and exports").click()
            for kind in ("Markdown", "HTML", "JSON", "CSV", "BibTeX", "RIS"):
                expect(page.get_by_role("link", name=kind, exact=True)).to_be_visible()
            with page.expect_download() as downloaded:
                page.get_by_role("link", name="JSON", exact=True).click()
            assert downloaded.value.suggested_filename.endswith(".json")
            page.get_by_label("Appearance").select_option("dark")
            expect(page.locator("html")).to_have_attribute("data-theme", "dark")
            page.screenshot(path=str(screenshots / f"guest-report-dark-{width}.png"), full_page=True)
            assert page.request.get(f"{origin}/api/cloud/workspaces").status == 401
            context.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin")
    parser.add_argument("screenshots", type=Path)
    args = parser.parse_args()
    verify_guest(args.origin.rstrip("/"), args.screenshots)
