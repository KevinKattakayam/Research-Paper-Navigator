"""Check the production account entry pages in Chromium without supplying credentials."""

import argparse
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def verify_account_entry(origin, screenshots, *, google=False):
    screenshots.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path="/usr/bin/google-chrome")
        for width in (1440, 768, 390):
            page = browser.new_page(viewport={"width": width, "height": 900})
            response = page.goto(origin, wait_until="domcontentloaded", timeout=65_000)
            assert response.status == 200
            expect(page.get_by_role("heading", level=1)).to_contain_text("Follow the evidence.")
            expect(page.get_by_role("link", name="Explore Features")).to_be_visible()
            expect(page.get_by_role("link", name="Create Account", exact=True)).to_have_attribute("href", "/create-account")
            expect(page.get_by_text("guest", exact=False)).to_have_count(0)
            expect(page.get_by_text("staging", exact=False)).to_have_count(0)
            expect(page.get_by_role("img", name="Research Paper Navigator showing", exact=False)).to_have_js_property(
                "naturalWidth", 1100,
            )
            assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
            page.screenshot(path=str(screenshots / f"landing-{width}.png"), full_page=True)
            page.get_by_role("link", name="Get Started for Free").click()
            expect(page).to_have_url(f"{origin}/create-account")
            expect(page.get_by_role("heading", name="Create Account")).to_be_visible()
            google_button = page.get_by_role("button", name="Continue with Google")
            if google:
                expect(google_button).to_be_visible()
            else:
                expect(google_button).to_be_hidden()
                expect(page.get_by_role("status")).to_contain_text("Google sign-in is temporarily unavailable")
            assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
            page.screenshot(path=str(screenshots / f"create-account-{width}.png"), full_page=True)
            page.get_by_role("link", name="Sign In", exact=True).click()
            expect(page).to_have_url(f"{origin}/sign-in")
            expect(page.get_by_role("heading", name="Sign In")).to_be_visible()
            page.goto(f"{origin}/workspace?next=https://example.test")
            # Deployments may redirect to Sign In or serve the gate in place.
            # Neither path may follow an untrusted external next URL.
            if page.url == f"{origin}/sign-in":
                expect(page.get_by_role("heading", name="Sign In")).to_be_visible()
                if google:
                    expect(page.get_by_role("button", name="Continue with Google")).to_be_visible()
                else:
                    expect(page.get_by_role("status")).to_contain_text("Google sign-in is temporarily unavailable")
            else:
                expect(page.get_by_role("heading", name="Your research, in one workspace.")).to_be_visible()
                expect(page.get_by_label("Email")).to_be_visible()
            assert page.url.startswith(origin)
            assert not page.locator("a[href^='https://example.test']").count()
            assert page.request.get(f"{origin}/guest/").status == 404
            assert page.request.get(f"{origin}/guest/demo/sample").status == 404
            assert page.request.get(f"{origin}/api/cloud/workspaces").status == (401 if google else 404)
            page.close()
        browser.close()
    print("Chromium account entry passed at widths 1440, 768 and 390.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin")
    parser.add_argument("screenshots", type=Path)
    parser.add_argument("--google", action="store_true")
    arguments = parser.parse_args()
    verify_account_entry(arguments.origin.rstrip("/"), arguments.screenshots, google=arguments.google)
