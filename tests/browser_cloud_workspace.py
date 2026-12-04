"""Chromium acceptance for disposable local or hosted cloud workspaces."""

import argparse
import json
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def run_browser_checks(origin, screenshots, *, browser_executable="/usr/bin/google-chrome",
                       discovery=False, pipeline=False, hosted_account=None, evidence_report=False, saved_reports=False,
                       numerical=False):
    hosted = hosted_account is not None
    if hosted:
        from evaluation.private_pdf_delivery_acceptance import disposable_render_origin
        from evaluation.synthetic_pdf import synthetic_pdf

        disposable_render_origin(origin)
        email, password = hosted_account
        fixture, query, cited_page = synthetic_pdf(), "staging fixture", 1
    else:
        email, password = "a@example.test", "fixture"
        fixture, query, cited_page = b"%PDF-1.4", "mean difference", 2
    screenshots.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=browser_executable)
        for width in (1440, 768, 390):
            context = browser.new_context(viewport={"width": width, "height": 900}, ignore_https_errors=not hosted)
            page = context.new_page()
            page.goto(origin, timeout=45_000)
            expect(page.get_by_role("heading", name="Follow the evidence. Find the source.")).to_be_visible()
            expect(page.get_by_role("img", name="Research Paper Navigator showing a stored passage next to its highlighted source page")).to_be_visible()
            assert page.locator(".product-preview img").evaluate("(image) => image.complete && image.naturalWidth > 0")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.screenshot(path=screenshots / f"landing-{width}.png", full_page=True)
            expect(page.get_by_role("link", name="Get Started for Free")).to_have_attribute("href", "/create-account")
            page.goto(f"{origin}/workspace")
            def navigate(name):
                toggle = page.locator("#sidebar-toggle")
                if toggle.get_attribute("aria-expanded") == "false":
                    toggle.click()
                page.get_by_role("navigation", name="Research tools").get_by_role("link", name=name, exact=True).click()
            expect(page.get_by_role("heading", name="Your research, in one workspace.")).to_be_visible()
            page.screenshot(path=screenshots / f"login-{width}.png")
            page.get_by_label("Email").fill(email)
            page.get_by_label("Password").fill(password)
            page.get_by_role("button", name="Sign in").click()
            sidebar = page.locator("#sidebar-toggle")
            if sidebar.get_attribute("aria-expanded") == "false":
                sidebar.click()
            switcher = page.locator("#workspace-selector")
            if switcher.get_attribute("open") is None:
                switcher.locator("summary").click()
            page.get_by_label("New workspace").fill("Evidence review")
            page.get_by_role("button", name="Create workspace").click()
            expect(page.get_by_role("heading", name="Evidence review")).to_be_visible()
            expect(page.locator("#document-count")).to_have_text("0" if hosted else "1")
            navigate("Paper library")
            expect(page.get_by_role("heading", name="Paper library")).to_be_focused()
            if pipeline or hosted:
                page.get_by_label("Choose PDFs or drop them here").set_input_files({
                    "name": "approved.pdf", "mimeType": "application/pdf", "buffer": fixture,
                })
                page.get_by_role("button", name="Upload PDFs").click()
                expect(page.get_by_text("PDF queued.")).to_be_visible()
                job = page.get_by_text("· Ready ·", exact=False)
                if hosted:
                    for _ in range(14):
                        if job.is_visible():
                            break
                        page.get_by_role("button", name="Refresh status").click()
                        page.wait_for_timeout(1000)
                expect(job).to_be_visible()
                if hosted:
                    page.get_by_role("button", name="Refresh status").click()
            link = page.get_by_role("link", name="Open PDF 1")
            expect(link).to_be_visible()
            pdf = page.request.get(f"{origin}{link.get_attribute('href')}", headers={"Range": "bytes=0-4"})
            assert pdf.status == 206 and pdf.body() == b"%PDF-"
            page.screenshot(path=screenshots / f"library-{width}.png", full_page=True)
            if pipeline or hosted:
                navigate("Research assistant")
                page.get_by_label("Words or phrases").fill(query)
                page.get_by_role("button", name="Search evidence").click()
                expect(page.get_by_role("link", name=f"Open PDF at page {cited_page}")).to_be_visible()
                with page.expect_response(lambda response: response.url.endswith("/preview")) as preview:
                    page.get_by_role("button", name="Show exact highlight").click()
                image = page.get_by_role("img", name="PDF page with the selected citation outlined")
                expect(image).to_be_visible()
                assert preview.value.ok, f"Citation preview returned HTTP {preview.value.status} at {width}px"
                assert preview.value.body().startswith(b"\x89PNG\r\n\x1a\n")
                if evidence_report:
                    with page.expect_download() as artifact:
                        page.get_by_role("button", name="Export evidence report").click()
                    report = json.loads(artifact.value.path().read_text())
                    assert report["query"] == query and report["provider_interpretation"] is None
                    assert report["evidence"][0]["page"] == cited_page
                    assert report["evidence"][0]["id"].endswith(".100.1")
                page.screenshot(path=screenshots / f"assistant-{width}.png", full_page=True)
                if numerical:
                    page.get_by_role("button", name="Inspect numbers").click()
                    expect(page.get_by_role("heading", name="Numerical verification")).to_be_visible()
                    if hosted:
                        expect(page.get_by_text("No written numbers were found in the verified passage.")).to_be_visible()
                    else:
                        expect(page.get_by_role("cell", name="2.5", exact=True)).to_be_visible()
                    page.screenshot(path=screenshots / f"numerical-{width}.png", full_page=True)
            if discovery:
                navigate("Academic discovery")
                page.get_by_label("Keywords").fill("gravitational waves")
                page.get_by_role("checkbox").check()
                page.get_by_role("button", name="Search publications").click()
                if hosted:
                    expect(page.locator("#discovery-results li a").first).to_be_visible(timeout=15_000)
                else:
                    expect(page.get_by_role("link", name="Gravitational waves fixture")).to_be_visible()
                page.screenshot(path=screenshots / f"discovery-{width}.png", full_page=True)
            if saved_reports:
                navigate("Evidence reports")
                page.get_by_label("Report title").fill("Citation verification")
                page.get_by_label("Evidence query").fill(query)
                page.get_by_role("button", name="Save evidence report").click()
                expect(page.get_by_text("Citation verification", exact=True)).to_be_visible()
                page.reload()
                expect(page.get_by_text("Citation verification", exact=True)).to_be_visible()
                with page.expect_download() as artifact:
                    page.get_by_role("button", name="Download JSON").click()
                report = json.loads(artifact.value.path().read_text())
                assert report["missing_sources"] == 0
                assert report["evidence"][0]["page"] == cited_page
                page.screenshot(path=screenshots / f"reports-{width}.png", full_page=True)
            navigate("Settings")
            page.get_by_label("Theme").select_option("dark")
            page.get_by_role("button", name="Save settings").click()
            expect(page.locator("html")).to_have_attribute("data-theme", "dark")
            page.reload()
            expect(page.locator("html")).to_have_attribute("data-theme", "dark")
            navigate("Overview")
            expect(page.get_by_role("heading", name="Workspace overview")).to_be_focused()
            expect(page.locator("#document-count")).to_have_text("1")
            if hosted:
                expect(page.locator("#pending-count")).to_have_text("0")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.screenshot(path=screenshots / f"workspace-{width}.png", full_page=True)
            if hosted:
                page.on("dialog", lambda dialog: dialog.accept())
                navigate("Paper library")
                page.get_by_role("button", name="Delete PDF").click()
                expect(page.get_by_text("This workspace has no PDFs yet.")).to_be_visible()
                if saved_reports:
                    navigate("Evidence reports")
                    with page.expect_download() as artifact:
                        page.get_by_role("button", name="Download JSON").click()
                    report = json.loads(artifact.value.path().read_text())
                    assert report["missing_sources"] == 1 and report["evidence"] == []
                    page.get_by_role("button", name="Delete report").click()
                    expect(page.get_by_text("No saved evidence reports.")).to_be_visible()
                navigate("Settings")
                page.get_by_role("button", name="Delete empty workspace").click()
                expect(page.get_by_text("Create a workspace to get started.")).to_be_visible()
            page.get_by_role("button", name="Sign out").click()
            expect(page.get_by_role("heading", name="Sign in")).to_be_visible()
            context.close()
        browser.close()
    print("Cloud web workspace Chromium checks passed at 1440, 768, and 390 px.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin")
    parser.add_argument("--screenshots", type=Path, required=True)
    parser.add_argument("--browser-executable", default="/usr/bin/google-chrome")
    parser.add_argument("--discovery", action="store_true", help="Exercise the configured discovery transport.")
    parser.add_argument("--pipeline", action="store_true", help="Exercise the configured fixture PDF pipeline.")
    parser.add_argument("--evidence-report", action="store_true", help="Exercise the evidence report download.")
    parser.add_argument("--numerical", action="store_true", help="Exercise the configured numerical evidence check.")
    args = parser.parse_args()
    run_browser_checks(args.origin, args.screenshots, browser_executable=args.browser_executable,
                       discovery=args.discovery, pipeline=args.pipeline, evidence_report=args.evidence_report,
                       numerical=args.numerical)


if __name__ == "__main__":
    main()
