"""Exercise the research desk with an explicitly disposable browser fixture."""

import argparse
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def run(origin, screenshots):
    screenshots.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path="/usr/bin/google-chrome")
        for width in (1440, 768, 390):
            context = browser.new_context(viewport={"width": width, "height": 900}, ignore_https_errors=True)
            page = context.new_page()
            page.goto(origin + "/workspace")
            page.get_by_label("Email").fill("a@example.test")
            page.get_by_label("Password").fill("fixture")
            page.get_by_role("button", name="Sign in", exact=True).click()
            if width == 1440:
                page.get_by_role("button", name="Create your first workspace").click()
                page.get_by_label("New workspace").fill("Evidence review")
                page.get_by_role("button", name="Create workspace", exact=True).click()
            expect(page.locator("#recent-papers")).to_contain_text("Calibration field study")
            assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
            page.screenshot(path=str(screenshots / f"overview-{width}.png"), full_page=True)
            page.get_by_role("link", name="Manage sources").click()
            page.get_by_label("Find a paper").fill("replication")
            expect(page.locator("#papers li")).to_have_count(1)
            expect(page.locator("#papers")).to_contain_text("Independent replication")
            page.screenshot(path=str(screenshots / f"library-{width}.png"), full_page=True)
            page.goto(origin + "/workspace#evidence-search")
            page.locator("#assistant-source-list").get_by_label("Calibration field study").check()
            page.get_by_label("Words or phrases").fill("random seed")
            with page.expect_request(lambda request: request.url.endswith("/research-assistant")) as sent:
                page.get_by_role("button", name="Search evidence").click()
            assert sent.value.post_data_json["document_ids"] == ["00000000-0000-0000-0000-00000000000a"]
            expect(page.locator("#evidence-results")).to_contain_text("The random seed was 73.")
            page.get_by_role("button", name="Show exact highlight").click()
            expect(page.get_by_role("img", name="PDF page with the selected citation outlined")).to_be_visible()
            expect(page.locator("#conversation-transcript")).to_contain_text("random seed")
            expect(page.locator("#conversation-transcript").get_by_role("link", name="Exact citation 1")).to_have_attribute(
                "href", "/api/cloud/workspaces/00000000-0000-0000-0000-000000000009/pdfs/"
                        "00000000-0000-0000-0000-00000000000a/citations/" + "a" * 64 + ".100.1/preview",
            )
            page.screenshot(path=str(screenshots / f"assistant-{width}.png"), full_page=True)
            page.goto(origin + "/workspace#reporting-comparison")
            page.locator("#reporting-papers").get_by_label("Calibration field study").check()
            page.locator("#reporting-papers").get_by_label("Independent replication").check()
            page.get_by_role("button", name="Compare papers").click()
            seed = page.get_by_role("row").filter(has_text="Random seeds")
            expect(seed).to_contain_text("Reporting signal found")
            expect(seed).to_contain_text("No signal in sampled text")
            seed.get_by_text("Evidence · page 1").click()
            expect(seed).to_contain_text("The random seed was 73.")
            assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
            page.screenshot(path=str(screenshots / f"comparison-{width}.png"), full_page=True)
            page.goto(origin + "/workspace#academic-discovery")
            page.get_by_label("Keywords").fill("calibration")
            page.get_by_text("Filter results", exact=True).click()
            page.get_by_label("Author").fill("Rivera")
            page.get_by_label("From year").fill("2021")
            page.get_by_role("checkbox", name="Send these search terms").check()
            page.get_by_role("button", name="Search publications").click()
            expect(page.get_by_role("link", name="Calibration methods fixture")).to_be_visible()
            page.get_by_text("Abstract", exact=True).click()
            expect(page.get_by_text("Authored abstract for browser acceptance.")).to_be_visible()
            page.screenshot(path=str(screenshots / f"discovery-{width}.png"), full_page=True)
            page.goto(origin + "/workspace#settings")
            page.get_by_label("Theme").select_option("dark")
            page.get_by_role("button", name="Save settings").click()
            expect(page.locator("html")).to_have_attribute("data-theme", "dark")
            page.goto(origin + "/workspace#overview")
            page.screenshot(path=str(screenshots / f"dark-{width}.png"), full_page=True)
            context.close()
    print(f"Research desk fixture Chromium passed at all three widths. Screenshots in {screenshots}.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin")
    parser.add_argument("screenshots", type=Path)
    args = parser.parse_args()
    run(args.origin.rstrip("/"), args.screenshots)
