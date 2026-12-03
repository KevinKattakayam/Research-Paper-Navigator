"""Chromium acceptance for the cloud web app against disposable fixture transports."""

import argparse
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin")
    parser.add_argument("--screenshots", type=Path, required=True)
    parser.add_argument("--browser-executable", default="/usr/bin/google-chrome")
    parser.add_argument("--discovery", action="store_true", help="Exercise the configured discovery transport.")
    parser.add_argument("--pipeline", action="store_true", help="Exercise the configured fixture PDF pipeline.")
    args = parser.parse_args()
    args.screenshots.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=args.browser_executable)
        for width in (1440, 768, 390):
            context = browser.new_context(viewport={"width": width, "height": 900}, ignore_https_errors=True)
            page = context.new_page()
            page.goto(args.origin)
            expect(page.get_by_role("heading", name="Your research, in one workspace.")).to_be_visible()
            page.screenshot(path=args.screenshots / f"login-{width}.png")
            page.get_by_label("Email").fill("a@example.test")
            page.get_by_label("Password").fill("fixture")
            page.get_by_role("button", name="Sign in").click()
            page.get_by_label("New workspace").fill("Evidence review")
            page.get_by_role("button", name="Create workspace").click()
            expect(page.get_by_role("heading", name="Evidence review")).to_be_visible()
            expect(page.locator("#document-count")).to_have_text("1")
            page.get_by_role("link", name="Paper library").click()
            expect(page.get_by_role("heading", name="Paper library")).to_be_focused()
            link = page.get_by_role("link", name="Open PDF 1")
            expect(link).to_be_visible()
            pdf = page.request.get(f"{args.origin}{link.get_attribute('href')}", headers={"Range": "bytes=0-4"})
            assert pdf.status == 206 and pdf.body() == b"%PDF-"
            if args.pipeline:
                page.get_by_label("Approved staging PDF").set_input_files({
                    "name": "approved.pdf", "mimeType": "application/pdf", "buffer": b"%PDF-1.4",
                })
                page.get_by_role("button", name="Queue approved PDF").click()
                expect(page.get_by_text("PDF queued.")).to_be_visible()
                expect(page.get_by_text("Ready", exact=False).filter(has_text="1 of 3 attempts")).to_be_visible()
                page.get_by_role("link", name="Research assistant").click()
                page.get_by_label("Words or phrases").fill("mean difference")
                page.get_by_role("button", name="Search evidence").click()
                expect(page.get_by_role("link", name="Open PDF at page 2")).to_be_visible()
                page.get_by_role("button", name="Show exact highlight").click()
                image = page.get_by_role("img", name="PDF page with the selected citation outlined")
                expect(image).to_be_visible()
                page.wait_for_function("document.querySelector('#citation-image').naturalWidth > 0")
                page.screenshot(path=args.screenshots / f"assistant-{width}.png", full_page=True)
            if args.discovery:
                page.get_by_role("link", name="Academic discovery").click()
                page.get_by_label("Keywords").fill("gravitational waves")
                page.get_by_role("checkbox").check()
                page.get_by_role("button", name="Search publications").click()
                expect(page.get_by_role("link", name="Gravitational waves fixture")).to_be_visible()
            page.get_by_role("link", name="Settings", exact=True).click()
            page.get_by_label("Theme").select_option("dark")
            page.get_by_role("button", name="Save settings").click()
            expect(page.locator("html")).to_have_attribute("data-theme", "dark")
            page.reload()
            expect(page.locator("html")).to_have_attribute("data-theme", "dark")
            page.get_by_role("link", name="Overview").click()
            expect(page.get_by_role("heading", name="Workspace overview")).to_be_focused()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.screenshot(path=args.screenshots / f"workspace-{width}.png", full_page=True)
            page.get_by_role("button", name="Sign out").click()
            expect(page.get_by_role("heading", name="Sign in")).to_be_visible()
            context.close()
        browser.close()
    print("Cloud web workspace Chromium checks passed at 1440, 768, and 390 px.")


if __name__ == "__main__":
    main()
