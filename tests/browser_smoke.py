"""Optional Chromium smoke test against an actual Uvicorn process."""

import argparse
import os
import socket
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

FIXTURES = """
import runpy
import sys
from pathlib import Path

paper_bytes = runpy.run_path('tests/test_workspace.py')['paper_bytes']
root = Path(sys.argv[1])
(root / 'quartz.pdf').write_bytes(paper_bytes('Quartz benchmark drift increased. Random seed was 24.'))
(root / 'amber.pdf').write_bytes(paper_bytes('Amber benchmark drift decreased after calibration.'))
(root / 'corrupt.pdf').write_bytes(b'%PDF-broken')
scanned_pdf = runpy.run_path('tests/test_ocr.py')['scanned_pdf']
(root / 'scan.pdf').write_bytes(scanned_pdf())
academic_pdf = runpy.run_path('tests/test_structure.py')['academic_pdf']
(root / 'academic.pdf').write_bytes(academic_pdf(include_partial=True))
(root / 'background.pdf').write_bytes(paper_bytes('The background specimen uses 12 observations.'))
(root / 'provider.pdf').write_bytes(paper_bytes('Carbon levels rose in a controlled chamber.'))
"""

MOCK_SERVER = """
import sys
import uvicorn
sys.path.insert(0, 'tests')
from test_retrieval import SETTINGS, FakeTransport
from test_orchestration import SETTINGS as RESEARCH_SETTINGS, envelope
from test_discovery import SampleTransport
from navigator.api import create_app
import json
def mock_research(_key, request):
    data = json.loads(request['input'])
    if request['text']['format']['name'] == 'query_refinement':
        return envelope({'queries': ['benchmark drift']})
    extraction = request['text']['format']['name'] == 'scientific_claims'
    evidence = data['evidence'][0] if extraction else next(item for item in data['evidence'] if 'Carbon levels' in item['excerpt'])
    citation = {field: evidence[field] for field in ('paper_id', 'passage_id', 'page')}
    citation['quotation'] = evidence['excerpt']
    claim = {'statement': evidence['excerpt'], 'supporting': [citation], 'contradictory': []}
    if extraction:
        claim['context'] = ([{'kind': 'setting', 'exact_value': 'controlled chamber', 'passage_id': evidence['passage_id']},
                             {'kind': 'limitation', 'exact_value': 'controlled chamber', 'passage_id': evidence['passage_id']}]
                            if 'controlled chamber' in evidence['excerpt'] else [])
    return envelope({'claims': [claim]})
uvicorn.run(create_app(embedding_settings=SETTINGS, embedding_transport=FakeTransport(),
                       research_settings=RESEARCH_SETTINGS, research_transport=mock_research,
                       discovery_transport=SampleTransport()), fd=int(sys.argv[1]))
"""


def wait_for_server(url, process):
    for _ in range(80):
        if process.poll() is not None:
            break
        try:
            with urllib.request.urlopen(f"{url}/readyz", timeout=0.5) as response:
                if response.status == 200:
                    return
        except (urllib.error.URLError, TimeoutError):
            time.sleep(0.1)
    raise RuntimeError("Uvicorn failed readiness.")


def open_stage(page, name):
    link = page.get_by_role("navigation", name="Research stages").get_by_role("link", name=name, exact=True)
    link.click()
    expect(link).to_have_attribute("aria-current", "page")


def check_stage_contrast(page):
    for scheme in ("light", "dark"):
        page.emulate_media(color_scheme=scheme)
        ratio = page.locator(".stage-nav [aria-current='page']").evaluate("""element => {
          const style = getComputedStyle(element);
          function luminance(color) {
            const values = color.match(/[0-9.]+/g).slice(0, 3).map(value => Number(value) / 255);
            const [r, g, b] = values.map(v => v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4);
            return 0.2126 * r + 0.7152 * g + 0.0722 * b;
          }
          const colors = [luminance(style.color), luminance(style.backgroundColor)];
          return (Math.max(...colors) + 0.05) / (Math.min(...colors) + 0.05);
        }""")
        assert ratio >= 4.5, (scheme, ratio)
    page.emulate_media(color_scheme="light")


def check_browser(url, directory, executable, screenshot, ocr_enabled, mock_provider):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=executable)
        page = browser.new_page(viewport={"width": 1440, "height": 930})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(url)
        assert page.locator("[id]").evaluate_all("(nodes) => new Set(nodes.map(node => node.id)).size === nodes.length")
        expect(page.get_by_text("Your library is empty.")).to_be_visible()
        page.get_by_label("PDF files").set_input_files(
            [directory / filename for filename in ("quartz.pdf", "amber.pdf", "corrupt.pdf")]
        )
        page.get_by_role("button", name="Import PDFs").click()
        expect(page.get_by_text("quartz.pdf · imported", exact=False)).to_be_visible()
        expect(page.get_by_text("corrupt.pdf", exact=False)).to_be_visible()
        page.get_by_label("PDF files").set_input_files(directory / "quartz.pdf")
        page.get_by_role("button", name="Import PDFs").click()
        expect(page.get_by_text("quartz.pdf · duplicate")).to_be_visible()

        overview = page.get_by_role("region", name="Workspace activity")
        expect(overview.get_by_role("button", name="Fixture paper (quartz.pdf)")).to_be_visible()
        stage = page.get_by_role("navigation", name="Research stages").get_by_role("link", name="Scientific analysis", exact=True)
        stage.focus()
        page.keyboard.press("Enter")
        expect(page.get_by_role("heading", name="Scientific analysis", exact=True)).to_be_focused()
        expect(overview).not_to_be_visible()
        check_stage_contrast(page)
        for width in (390, 768, 1024, 1440):
            page.set_viewport_size({"width": width, "height": 930})
            assert page.locator("body").evaluate("(el) => el.scrollWidth <= window.innerWidth")
        query = page.get_by_role("searchbox", name="Keywords", exact=True)
        query.fill("benchmark")
        query.press("Enter")
        expect(page.get_by_text("2 matching passages")).to_be_visible()
        citation = page.get_by_role("link", name="quartz.pdf · Page 1 · 1. Methods")
        citation.focus()
        page.keyboard.press("Enter")
        expect(page.get_by_role("heading", name="Source page")).to_be_focused()
        expect(page.get_by_role("img", name="Page 1, with the cited passage outlined")).to_be_visible()
        expect(page.locator("#source-caption")).to_have_text("quartz.pdf · Page 1")
        if screenshot:
            page.evaluate("window.scrollTo(0, 0)")
            page.screenshot(path=screenshot, animations="disabled")

        # Exercise a narrow viewport and scoped search.
        page.set_viewport_size({"width": 390, "height": 844})
        assert page.locator("body").evaluate("(el) => el.scrollWidth <= window.innerWidth")
        library = page.get_by_role("complementary", name="Paper library")
        library.get_by_role("checkbox", name="Fixture paper (quartz.pdf)").check()
        page.get_by_label("Search scope", exact=True).select_option("selected")
        query.press("Enter")
        expect(page.get_by_text("1 matching passage", exact=True)).to_be_visible()
        page.get_by_text("Evidence settings", exact=True).click()
        page.get_by_label("Include nearby passages from the same section").check()
        query.press("Enter")
        expect(page.get_by_text("Additional section context", exact=True)).to_be_visible()
        page.get_by_text("Additional section context", exact=True).click()
        expect(page.get_by_text("Selected by section parent", exact=True)).to_be_visible()
        page.get_by_label("Include nearby passages from the same section").uncheck()
        repro = page.get_by_role("region", name="Reproducibility", exact=True)
        amber = library.get_by_role("checkbox", name="Fixture paper (amber.pdf)")
        amber.check()
        open_stage(page, "Literature")
        review = page.get_by_role("region", name="Systematic literature review")
        review.get_by_role("button", name="New review").click()
        review.get_by_label("Review title", exact=True).fill("Calibration literature review")
        review.get_by_label("Research objectives", exact=True).fill("Compare benchmark calibration.")
        review.get_by_label("Research questions (one per line)", exact=True).fill("Does calibration affect drift?")
        review.get_by_label("Inclusion criteria (one per line)", exact=True).fill("Reports benchmark drift")
        review.get_by_label("Exclusion criteria (one per line)", exact=True).fill("No calibration data")
        review.get_by_label("Search terms (one per line)", exact=True).fill("optical trees")
        review.get_by_role("button", name="Create literature review").click()
        expect(review.get_by_text("Protocol version 1 · 0 candidates.")).to_be_visible()
        review.get_by_role("button", name="Add selected local papers").click()
        expect(review.get_by_text("Candidates: 2", exact=True)).to_be_visible()
        study = review.locator("details.review-candidate").filter(
            has=page.locator("summary").filter(has_text="quartz.pdf"))
        study.locator(":scope > summary").click()
        study.get_by_label("Screening outcome", exact=True).select_option("included")
        study.get_by_label("Screening reason", exact=True).fill("The paper reports benchmark drift.")
        study.get_by_label("Confirm this researcher decision").check()
        study.get_by_role("button", name="Save screening decision").click()
        expect(review.get_by_text("Included: 1", exact=True)).to_be_visible()
        study.get_by_text("Extract evidence from the linked paper", exact=True).click()
        study.get_by_label("Extraction source passage", exact=True).select_option(
            label="Page 1 · Quartz benchmark drift increased. Random seed was 24."
        )
        study.get_by_label("Exact extraction quote", exact=True).fill("Random seed was 24.")
        study.get_by_role("button", name="Save extracted evidence").click()
        expect(review.get_by_text("Extracted evidence saved.", exact=True)).to_be_visible()
        review.get_by_text("Evidence extraction matrix", exact=True).click()
        extraction = review.get_by_role("table", name="Extracted evidence by included study")
        expect(extraction.get_by_text("Random seed was 24.", exact=True)).to_be_visible()
        assert page.locator("body").evaluate("(el) => el.scrollWidth <= window.innerWidth")
        extraction.get_by_role("link", name="quartz.pdf · Page 1", exact=True).click()
        expect(page.get_by_role("img", name="Page 1, with the cited passage outlined")).to_be_visible()
        with page.expect_download() as exported:
            review.get_by_role("button", name="Export extraction CSV").click()
        assert exported.value.suggested_filename == "literature-review.csv"
        open_stage(page, "Scientific analysis")
        repro.get_by_text("Configure reporting rubric", exact=True).click()
        expect(repro.get_by_role("group", name="Random seeds", exact=True)).to_be_visible()
        repro.get_by_label("Partial reporting credit (%)").fill("40")
        repro.get_by_text("Configure reporting rubric", exact=True).click()
        repro.get_by_role("button", name="Assess reproducibility").click()
        expect(repro.get_by_role("table", name="Reproducibility comparison")).to_be_visible()
        quartz = repro.get_by_role("article").filter(has=page.get_by_role("heading", name="quartz.pdf", exact=True))
        quartz.get_by_text("Random seeds · Partially reported", exact=True).click()
        quartz.get_by_role("link", name="Inspect reported evidence · Page 1").click()
        expect(page.locator("#source-caption")).to_have_text("quartz.pdf · Page 1")
        quartz.get_by_text("Review Random seeds", exact=True).click()
        quartz.get_by_role("combobox", name="Assessment state", exact=True).select_option("fully_reported")
        quartz.get_by_role("textbox", name="Review rationale", exact=True).fill("The methods provide the exact seed.")
        quartz.get_by_role("button", name="Save reproducibility review").click()
        expect(repro.get_by_text("Saved review for Random seeds.")).to_be_visible()
        expect(quartz.get_by_text("Random seeds · Fully reported", exact=True)).to_be_visible()
        with page.expect_download() as exported:
            repro.get_by_role("button", name="Export reproducibility JSON").click()
        assert exported.value.suggested_filename == "reproducibility-assessments.json"
        repro.get_by_role("button", name="Load assessment history").click()
        repro.get_by_role("button", name="quartz.pdf ·", exact=False).click()
        expect(quartz.get_by_text("Random seeds · Fully reported", exact=True)).to_be_visible()
        matrix = page.get_by_role("region", name="Compare papers", exact=True)
        matrix.get_by_text("Filter and choose dimensions", exact=True).click()
        expect(matrix.get_by_role("checkbox", name="Reproducibility reporting")).to_be_checked()
        matrix.get_by_label("Dataset", exact=True).fill("not reported by either fixture")
        matrix.get_by_role("button", name="Build evidence matrix").click()
        expect(matrix.get_by_text("No selected papers matched the dataset and metric filters.")).to_be_visible()
        matrix.get_by_label("Dataset", exact=True).clear()
        matrix.get_by_text("Filter and choose dimensions", exact=True).click()
        matrix.get_by_role("button", name="Build evidence matrix").click()
        expect(matrix.get_by_role("table", name="Multi-paper evidence matrix")).to_be_visible()
        matrix.get_by_text("Random seeds · fully reported", exact=True).click()
        matrix.get_by_role("link", name="quartz.pdf · Page 1").click()
        expect(page.get_by_role("img", name="Page 1, with the cited passage outlined")).to_be_visible()
        with page.expect_download() as exported:
            matrix.get_by_role("button", name="Export current evidence matrix CSV").click()
        assert exported.value.suggested_filename == "research-evidence-matrix.csv"
        impact = page.get_by_role("region", name="Evidence dependencies")
        matrix.get_by_role("button", name="Trace matrix dependencies").click()
        expect(impact.get_by_role("heading", name="Selected artifact")).to_be_visible()
        expect(impact.get_by_role("heading", name="synthesis", exact=True)).to_be_visible()
        expect(impact.get_by_role("heading", name="1 step upstream")).to_be_visible()
        stress = page.get_by_role("region", name="Conclusion stress testing")
        stress.get_by_label("Scientific conclusion", exact=True).fill("Benchmark drift increased.")
        stress.get_by_role("button", name="Run conclusion stress test").click()
        expect(stress.get_by_text("Potential counterevidence", exact=True)).to_be_visible()
        counter = stress.locator("details").filter(has=page.get_by_text("Potential counterevidence", exact=True))
        expect(counter.get_by_text("Amber benchmark drift decreased after calibration.")).to_be_visible()
        counter.get_by_role("link", name="amber.pdf · Page 1").click()
        expect(page.get_by_role("img", name="Page 1, with the cited passage outlined")).to_be_visible()
        stress.get_by_label("Stress-test outcome").select_option("conflicting_evidence_exists")
        stress.get_by_label("Stress-test review rationale").fill("The other benchmark reports the opposite direction.")
        stress.get_by_role("checkbox", name="amber.pdf · Page 1", exact=False).check()
        stress.get_by_role("button", name="Save stress-test review").click()
        expect(stress.get_by_text("Assessment status · conflicting evidence exists")).to_be_visible()
        with page.expect_download() as exported:
            stress.get_by_role("button", name="Export stress-test JSON").click()
        assert exported.value.suggested_filename == "conclusion-stress-test.json"
        experiment = page.get_by_role("region", name="Experiment planning")
        experiment.get_by_label("Research question", exact=True).fill("Which calibration reduces benchmark drift?")
        experiment.get_by_role("button", name="Create experiment plan").click()
        expect(experiment.get_by_text("Experiment plan · draft")).to_be_visible()
        experiment.get_by_text("Edit experimental design", exact=True).click()
        experiment.get_by_label("Testable hypothesis or expected outcome").fill("A fixed comparator may reduce drift.")
        experiment.get_by_role("button", name="Save experiment revision").click()
        expect(experiment.get_by_role("button", name="Open previous experiment version")).to_be_visible()
        expect(experiment.get_by_text("A fixed comparator may reduce drift.", exact=False)).to_be_visible()
        with page.expect_download() as exported:
            experiment.get_by_role("button", name="Export experiment Markdown").click()
        assert exported.value.suggested_filename == "experimental-research-plan.md"
        open_stage(page, "Research outputs")
        workflows = page.get_by_role("region", name="Research workflows")
        workflow_status = workflows.get_by_role("status")
        workflows.get_by_label("Workflow template").select_option("comparison")
        workflows.get_by_label("Workflow objective").fill("Compare benchmark drift")
        workflows.get_by_role("button", name="Create workflow draft").click()
        expect(workflow_status).to_have_text("draft")
        workflows.get_by_role("button", name="Start workflow").click()
        expect(workflow_status).to_have_text("completed")
        workflows.get_by_role("button", name="Open checkpointed evidence matrix").click()
        expect(matrix.get_by_role("table", name="Multi-paper evidence matrix")).to_be_visible()
        open_stage(page, "Research outputs")
        workflows.get_by_role("link", name="quartz.pdf · Page 1").click()
        expect(page.locator("#source-caption")).to_have_text("quartz.pdf · Page 1")
        workflows.get_by_role("button", name="Load workflow history").click()
        workflows.get_by_role("button", name="Compare benchmark drift · completed").click()
        workflows.get_by_text("Execution trace", exact=True).click()
        expect(workflows.get_by_text("checkpoint · build matrix", exact=False)).to_be_visible()
        workflows.get_by_role("button", name="Trace workflow dependencies").click()
        expect(impact.get_by_role("heading", name="workflow", exact=True)).to_be_visible()
        open_stage(page, "Scientific analysis")
        # Restore the original matrix root for the existing deletion scenario.
        matrix.get_by_role("button", name="Trace matrix dependencies").click()
        open_stage(page, "Research outputs")
        reports = page.get_by_role("region", name="Research reports")
        reports.get_by_label("Report template").select_option("workflow")
        reports.get_by_label("Report title").fill("Evidence for calibration")
        reports.get_by_label("Report objective").fill("Record evidence for benchmark drift.")
        reports.get_by_role("textbox", name="Researcher interpretation").fill("Check whether the two methods used equivalent datasets.")
        reports.get_by_text("Evidence and section order", exact=True).click()
        reports.get_by_role("button", name="Find saved report artifacts").click()
        reports.get_by_role("checkbox", name="Research workflow ·", exact=False).check()
        reports.get_by_role("button", name="Save report draft").click()
        expect(reports.get_by_role("status")).to_have_text("Saved report preview.")
        reports.get_by_role("link", name="quartz.pdf · Page 1", exact=False).click()
        expect(page.locator("#source-caption")).to_have_text("quartz.pdf · Page 1")
        reports.get_by_text("Review this report", exact=True).click()
        reports.get_by_label("Report review note").fill("Reviewed the highlighted calibration passages.")
        reports.get_by_role("button", name="Confirm report reviewed").click()
        expect(reports.get_by_text("Revision 1 · reviewed", exact=False)).to_be_visible()
        with page.expect_download() as exported:
            reports.get_by_role("button", name="Export report Markdown").click()
        assert exported.value.suggested_filename == "research-report.md"
        reports.get_by_role("button", name="Edit as next revision").click()
        reports.get_by_label("Report title").fill("Revised evidence for calibration")
        reports.get_by_role("button", name="Save report revision").click()
        expect(reports.get_by_text("Revision 2 · draft", exact=False)).to_be_visible()
        workflows.get_by_label("Workflow template").select_option("explore")
        workflows.get_by_label("Workflow objective").fill("Investigate benchmark drift")
        workflows.get_by_label("Request API-assisted query refinement").check()
        if mock_provider:
            workflows.get_by_text("Execution limits", exact=True).click()
            workflows.get_by_label("Spending limit (millionths of USD)").fill("4000")
        workflows.get_by_role("button", name="Create workflow draft").click()
        workflows.get_by_role("button", name="Start workflow").click()
        if mock_provider:
            expect(workflow_status).to_have_text("awaiting approval")
            workflows.get_by_role("button", name="Approve external refinement").click()
            expect(workflow_status).to_have_text("completed")
            expect(workflows.get_by_text("Provider request · input tokens", exact=False)).to_be_visible()
        else:
            expect(workflow_status).to_have_text("blocked configuration · research provider unavailable")
            workflows.get_by_role("button", name="Cancel workflow").click()
            expect(workflow_status).to_have_text("cancelled")
        assert page.locator("body").evaluate("(el) => el.scrollWidth <= window.innerWidth")
        amber.uncheck()
        open_stage(page, "Scientific analysis")
        query.fill("unfindable")
        query.press("Enter")
        expect(page.get_by_text("No matching evidence in the selected corpus.")).to_be_visible()
        page.once("dialog", lambda dialog: dialog.accept())
        library.get_by_role("button", name="Remove Fixture paper (quartz.pdf)").click()
        expect(repro.get_by_text("Paper removed. Choose the remaining papers to assess.")).to_be_visible()
        expect(matrix.get_by_text("A source paper was removed. Rebuild the evidence matrix.")).to_be_visible()
        open_stage(page, "Research design")
        expect(stress.get_by_text("A source paper was removed. Choose the remaining papers and run a new assessment.")).to_be_visible()
        expect(experiment.get_by_text("A source paper was removed. Reopen an available plan.")).to_be_visible()
        open_stage(page, "Research outputs")
        expect(workflow_status).to_have_text("A workflow source was removed.")
        expect(reports.get_by_role("status")).to_have_text("A report source was removed.")
        open_stage(page, "Research design")
        affected_matrix = impact.locator("section").filter(has=page.get_by_role("heading", name="Selected artifact"))
        expect(affected_matrix.get_by_text("missing source", exact=True)).to_be_visible()
        expect(library.get_by_role("checkbox", name="Fixture paper")).to_have_count(1)
        page.reload()
        expect(library.get_by_role("checkbox", name="Fixture paper")).to_have_count(1)
        page.get_by_label("PDF files").set_input_files(directory / "academic.pdf")
        page.get_by_role("button", name="Import PDFs").click()
        library.get_by_role("button", name="Inspect Annotated academic fixture (academic.pdf)").click()
        expect(page.get_by_role("link", name="1.1 Instruments")).to_be_visible()
        expect(page.get_by_role("cell", name="1.25", exact=True)).to_be_visible()
        page.get_by_role("link", name="Inspect table on page 2").click()
        expect(page.get_by_role("img", name="Page 2, with the cited passage outlined")).to_be_visible()
        partial = page.get_by_text("Table 1. Collection constraints", exact=True)
        partial.click()
        region = page.locator("details").filter(has=partial)
        expect(region.get_by_text("The table region is unverified and has no extracted cells.")).to_be_visible()
        links = region.get_by_role("link", name="Inspect table text on page 3", exact=True)
        expect(links).to_have_count(2)
        links.first.click()
        expect(page.get_by_role("img", name="Page 3, with the cited passage outlined")).to_be_visible()
        figure = page.get_by_role("listitem").filter(has=page.get_by_role("link", name="Figure 1. Fixture measurement chart", exact=True))
        expect(figure.get_by_text("One candidate image region", exact=True)).to_be_visible()
        figure.get_by_role("link", name="Inspect image region 1 on page 3", exact=True).click()
        expect(page.get_by_role("img", name="Page 3, with the cited passage outlined")).to_be_visible()
        library.get_by_role("checkbox", name="Annotated academic fixture (academic.pdf)").check()
        open_stage(page, "Scientific analysis")
        math = page.get_by_role("region", name="Scientific calculations")
        math.get_by_role("button", name="Refresh calculation sources").click()
        math.get_by_label("Operation", exact=True).select_option("convert")
        math.get_by_label("Baseline source").select_option(label="academic.pdf · Page 2 · cell 2, 2 · 1.25")
        math.get_by_label("Baseline unit").select_option("s")
        math.get_by_label("Target unit").select_option("ms")
        math.get_by_role("button", name="Calculate from evidence").click()
        expect(math.get_by_role("heading", name="1250 ms", exact=True)).to_be_visible()
        math.get_by_role("link", name="academic.pdf · Page 2").click()
        expect(page.get_by_role("img", name="Page 2, with the cited passage outlined")).to_be_visible()
        library.get_by_role("checkbox", name="Annotated academic fixture (academic.pdf)").uncheck()
        page.get_by_label("PDF files").set_input_files(directory / "background.pdf")
        page.get_by_role("button", name="Queue PDFs").click()
        jobs = page.get_by_role("region", name="Ingestion jobs")
        expect(jobs.get_by_text("partially completed · 1 attempt")).to_be_visible()
        expect(library.get_by_role("checkbox", name="Fixture paper (background.pdf)")).to_be_visible()
        open_stage(page, "Literature")
        review.get_by_role("button", name="Load reviews", exact=True).click()
        review.get_by_label("Saved review", exact=True).select_option(label="Calibration literature review")
        expect(review.get_by_text("Needs full text: 1", exact=True)).to_be_visible()
        if mock_provider:
            if not review.get_by_label("Authorize sending the protocol search term", exact=True).is_visible():
                review.get_by_text("Collect studies and inspect search history", exact=True).click()
            review.get_by_label("Authorize sending the protocol search term", exact=True).check()
            review.get_by_role("button", name="Search configured academic providers").click()
            expect(review.get_by_text("Search recorded with provider coverage.")).to_be_visible()
            expect(review.get_by_text("Candidates: 3", exact=True)).to_be_visible()
            page.get_by_label("PDF files").set_input_files(directory / "provider.pdf")
            page.get_by_role("button", name="Import PDFs").click()
            library.get_by_role("checkbox", name="Fixture paper (provider.pdf)").check()
            open_stage(page, "Scientific analysis")
            page.get_by_label("Search scope", exact=True).select_option("selected")
            page.get_by_label("Retrieval", exact=True).select_option("dense")
            query.fill("atmosphere")
            query.press("Enter")
            expect(page.get_by_text("Allow sending the search query before using external embeddings.")).to_be_visible()
            page.get_by_label("Allow sending selected passages or search queries to the configured provider").check()
            page.get_by_role("button", name="Send selected passages for indexing").click()
            expect(page.get_by_text("Indexed 4 passages.")).to_be_visible()
            query.press("Enter")
            expect(page.locator("#matches").get_by_text("Carbon levels rose in a controlled chamber.", exact=True)).to_be_visible()
            page.get_by_role("link", name="provider.pdf · Page 1 · 1. Methods").click()
            expect(page.get_by_role("img", name="Page 1, with the cited passage outlined")).to_be_visible()
            page.get_by_label("Question", exact=True).fill("How were carbon levels measured?")
            page.get_by_label("Allow sending the question and excerpts from selected papers for drafting and configured verification").check()
            page.get_by_role("button", name="Check evidence", exact=True).click()
            expect(page.get_by_text("Answer ready. Review the cited sources.")).to_be_visible()
            expect(page.get_by_text("Scientific support not yet verified.", exact=True)).to_be_visible()
            page.get_by_role("link", name="Supporting source · provider.pdf · Page 1").click()
            expect(page.get_by_text("provider.pdf · Page 1", exact=True)).to_be_visible()
            graph = page.get_by_role("region", name="Scientific claim graph")
            graph.get_by_role("checkbox", name="provider.pdf · Page 1 · Carbon levels rose in a controlled chamber.").check()
            graph.get_by_label("Allow sending the checked passages from one paper for claim extraction").check()
            graph.get_by_role("button", name="Extract claim candidates").click()
            expect(graph.get_by_text("Saved 1 new claim candidates.", exact=False)).to_be_visible()
            graph.get_by_label("Review decision for claim 1").select_option("confirmed")
            graph.get_by_role("button", name="Save review").click()
            expect(graph.get_by_text("Candidate with validated citations · confirmed", exact=False)).to_be_visible()
            graph.get_by_role("link", name="Page 1 · supporting candidate").click()
            expect(page.get_by_text("provider.pdf · Page 1", exact=True)).to_be_visible()
            library.get_by_role("checkbox", name="Fixture paper (amber.pdf)").check()
            page.get_by_label("Retrieval", exact=True).select_option("lexical")
            query.fill("benchmark")
            query.press("Enter")
            graph.get_by_role("checkbox", name="amber.pdf · Page 1", exact=False).check()
            graph.get_by_role("button", name="Extract claim candidates").click()
            expect(graph.get_by_text("Saved 1 new claim candidates.", exact=False)).to_be_visible()
            graph.get_by_role("button", name="Load graph for selected papers").click()
            explorer = page.get_by_role("region", name="Scientific contradiction explorer")
            explorer.get_by_role("button", name="Compare selected claims").click()
            expect(explorer.get_by_text("Proposed relationship: insufficient evidence", exact=True)).to_be_visible()
            expect(explorer.get_by_text("Experimental context and compatibility", exact=True)).to_be_visible()
            explorer.get_by_label("Comparison review decision").select_option("confirmed")
            explorer.get_by_role("button", name="Save comparison review").click()
            expect(explorer.get_by_text("Review: confirmed.", exact=False)).to_be_visible()
            explorer.get_by_role("button", name="Load comparison history").click()
            explorer.get_by_role("button", name="Open comparison 1").click()
            expect(explorer.get_by_text("Review: confirmed.", exact=False)).to_be_visible()
            open_stage(page, "Literature")
            page.get_by_text("Academic literature discovery", exact=True).click()
            discovery = page.locator("#literature-discovery")
            discovery.get_by_label("Academic keywords").fill("optical trees")
            discovery.get_by_label("Allow sending my search or DOI to the selected metadata providers").check()
            discovery.get_by_role("button", name="Search literature", exact=True).click()
            expect(discovery.get_by_role("link", name="Corpus study of optical trees")).to_be_visible()
            discovery.get_by_label("Search strategy name").fill("Optical study search")
            discovery.get_by_role("button", name="Save strategy").click()
            expect(discovery.get_by_text("Saved strategy: Optical study search")).to_be_visible()
            page.once("dialog", lambda dialog: dialog.accept())
            discovery.get_by_role("button", name="Queue public preprint PDF").click()
            expect(discovery.get_by_text("Follow it in the paper library.", exact=False)).to_be_visible()
            open_stage(page, "Research design")
            gaps = page.get_by_role("region", name="Research gap explorer")
            gaps.get_by_role("button", name="Generate hypotheses from cited limitations").click()
            gaps.get_by_role("button", name="Inspect gap hypothesis").click()
            expect(gaps.get_by_text("Counterexample search plan", exact=True)).to_be_visible()
            gaps.get_by_role("button", name="Authorize and run this search").click()
            expect(gaps.get_by_role("link", name="Corpus study of optical trees")).to_be_visible()
            gaps.get_by_role("textbox", name="Screening note 1").fill("The abstract needs full-text review.")
            gaps.get_by_role("button", name="Save screening review").click()
            expect(gaps.get_by_text("Reviewed: requires full text review", exact=False)).to_be_visible()
            with page.expect_download() as exported:
                gaps.get_by_role("button", name="Export hypothesis and provenance").click()
            assert exported.value.suggested_filename.startswith("research-gap-")
            gaps.get_by_label("Hypothesis decision").select_option("narrow_scope")
            gaps.get_by_label("Hypothesis review note").fill("Keep the study limited to controlled conditions.")
            gaps.get_by_role("button", name="Save hypothesis review").click()
            gaps.get_by_role("button", name="Plan an experiment for this gap").click()
            experiment.get_by_role("button", name="Create experiment plan").click()
            expect(experiment.locator("dd").filter(has_text="Which studies address")).to_contain_text("evidence derived suggestion")
            experiment.get_by_role("link", name="Gap source · provider.pdf · Page 1", exact=True).click()
            expect(page.get_by_role("img", name="Page 1, with the cited passage outlined")).to_be_visible()
            experiment.get_by_role("button", name="Trace experiment dependencies").click()
            expect(impact.get_by_role("heading", name="experiment", exact=True)).to_be_visible()
            gaps.get_by_label("Hypothesis decision").select_option("narrow_scope")
            gaps.get_by_label("Hypothesis review note").fill("Keep both calibration and study conditions fixed.")
            gaps.get_by_role("button", name="Save hypothesis review").click()
            expect(gaps.get_by_text("Keep both calibration and study conditions fixed.", exact=False)).to_be_visible()
            selected_artifact = impact.locator("section").filter(has=page.get_by_role("heading", name="Selected artifact"))
            selected_artifact.get_by_role("button", name="Trace downstream from here").click()
            expect(impact.get_by_text("Cause · gap review changed", exact=True)).to_be_visible()
            impact.get_by_role("button", name="Acknowledge change", exact=True).click()
            expect(impact.get_by_text("Dependency review · reviewed", exact=True)).to_be_visible()
        else:
            open_stage(page, "Scientific analysis")
            expect(page.get_by_text("Semantic search requires an embedding API configuration.")).to_be_visible()
            page.get_by_label("Question", exact=True).fill("What does the benchmark report?")
            page.get_by_role("button", name="Check evidence", exact=True).click()
            expect(page.get_by_text("Answer generation requires a research API configuration.", exact=False)).to_be_visible()
            expect(page.get_by_text("Candidate evidence", exact=True)).to_be_visible()
            open_stage(page, "Literature")
            page.get_by_text("Academic literature discovery", exact=True).click()
            expect(page.get_by_text("Academic discovery is disabled in server configuration.")).to_be_visible()
        open_stage(page, "Settings")
        settings = page.get_by_role("region", name="Provider access and usage")
        settings.get_by_role("button", name="Refresh provider status").click()
        if mock_provider:
            expect(settings.get_by_text("fixture-research-model", exact=True)).to_be_visible()
            expect(settings.get_by_text("Daily limit:", exact=False)).to_have_count(2)
        else:
            expect(settings.get_by_text("Configuration required.", exact=True)).to_have_count(3)
        if ocr_enabled:
            open_stage(page, "Scientific analysis")
            page.get_by_label("PDF files").set_input_files(directory / "scan.pdf")
            page.get_by_role("button", name="Import PDFs").click()
            expect(library.get_by_text("2 pages · OCR on 2 pages")).to_be_visible()
            query.fill("quartz scan")
            query.press("Enter")
            page.get_by_role("link", name="scan.pdf · Page 2 · OCR transcription").click()
            expect(page.get_by_text("Verify the OCR transcription against the source image.")).to_be_visible()
        assert not errors, errors
        browser.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--app-python", required=True)
    parser.add_argument("--browser-executable")
    parser.add_argument("--screenshot")
    parser.add_argument("--tessdata", help="Enable English OCR using the given Tesseract data folder")
    parser.add_argument("--mock-provider", action="store_true", help="Use the offline fixture embedding transport")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="rpn-browser-") as root, socket.socket() as sock:
        directory = Path(root)
        subprocess.run([args.app_python, "-c", FIXTURES, root], check=True)
        sock.bind(("127.0.0.1", 0))
        sock.listen()
        port = sock.getsockname()[1]
        env = os.environ | {"RPN_DATABASE_PATH": str(directory / "corpus.sqlite3")}
        env.pop("RPN_EMBEDDING_MODEL", None)
        env.pop("RPN_OPENAI_API_KEY", None)
        env.pop("RPN_RESEARCH_MODEL", None)
        env.pop("RPN_RESEARCH_VERIFIER_MODEL", None)
        env.pop("RPN_RESEARCH_OPENAI_API_KEY", None)
        env.pop("RPN_DISCOVERY_ENABLED", None)
        env.pop("RPN_DISCOVERY_CONTACT", None)
        if args.tessdata:
            env.update(RPN_OCR_LANGUAGE="eng", TESSDATA_PREFIX=args.tessdata)
        else:
            env.pop("RPN_OCR_LANGUAGE", None)
        log_path = directory / "uvicorn.log"
        address = str(sock.fileno())
        command = ["-c", MOCK_SERVER, address] if args.mock_provider else ["-m", "uvicorn", "navigator.api:app", "--fd", address]
        with log_path.open("wb") as log, subprocess.Popen(
            [args.app_python, *command],
            env=env, pass_fds=(sock.fileno(),), stdout=log, stderr=log,
        ) as server:
            try:
                url = f"http://127.0.0.1:{port}"
                wait_for_server(url, server)
                check_browser(url, directory, args.browser_executable, args.screenshot,
                              bool(args.tessdata), args.mock_provider)
                print("Chromium workspace smoke passed.")
            except Exception:
                print(log_path.read_text())
                raise
            finally:
                server.terminate()
                server.wait(timeout=10)


if __name__ == "__main__":
    main()
