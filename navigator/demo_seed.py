"""Generate the portfolio corpus and recorded analyses from original synthetic material."""

import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

import pymupdf

from navigator import claims, comparisons, experiment, gaps, literature, numerical, reports, reproducibility, stress
from navigator.pdf import parse_pdf, render_passage
from navigator.store import Corpus, fingerprint, preview_key
from navigator.workflows import Action, Definition, WorkflowQueue

CONTEXT = {
    "research_question": "effect of calibration on optical drift",
    "dataset": "Synthetic Optics Benchmark",
    "population": "bench sensors",
    "method": "paired optical assay",
    "protocol": "same-hour measurement",
    "metric": "optical drift",
    "metric_definition": "change relative to baseline",
    "unit": "percent",
}
LIMITATION = "The study lacked independent validation."


def add_paper(corpus, label, statement, point, *, scenario="Optical calibration", context=None, limitation=LIMITATION):
    title = f"{scenario} study {label}"
    context = CONTEXT if context is None else context
    methods_text = "\n".join(". ".join(group) + "." for group in (
        list(context.values())[:3], list(context.values())[3:6], list(context.values())[6:],
    ))
    with pymupdf.open() as document:
        document.set_metadata({"title": title, "author": "Research Paper Navigator synthetic fixture"})
        page = document.new_page(width=580, height=430)
        page.insert_text((45, 60), title, fontsize=20)
        for top, heading, paragraph in (
            (110, "Methods", methods_text),
            (210, "Results", statement),
            (310, "Limitations", limitation),
        ):
            page.insert_text((45, top), heading, fontsize=14)
            if page.insert_textbox((45, top + 18, 535, top + 73), paragraph, fontsize=12) < 0:
                raise RuntimeError("Synthetic paragraph did not fit.")
        if scenario != "Optical calibration":
            table = document.new_page(width=580, height=430)
            table.insert_text((45, 60), "Table 1. Reported outcome", fontsize=16)
            for x in (45, 225, 390):
                table.draw_line((x, 90), (x, 154))
            for y in (90, 122, 154):
                table.draw_line((45, y), (390, y))
            for x, y, value in ((55, 111, "Measure"), (235, 111, "Reported value"),
                                (55, 143, "Change from baseline"), (235, 143, point)):
                table.insert_text((x, y), value, fontsize=11)
        pdf = document.tobytes(no_new_id=True)

    paper_id = fingerprint(pdf)
    filename = scenario.lower().replace(" ", "-") + f"-{label.lower()}.pdf"
    corpus.save(paper_id, filename, pdf, parse_pdf(pdf, structured=True))
    passages = corpus.search(" ".join([title, statement, limitation, *context.values()]), [paper_id], None, 16)
    result = next(row for row in passages if row["quote"] == statement)
    methods = next(row for row in passages if all(value in row["quote"] for value in context.values()))
    limitation_row = next(row for row in passages if row["quote"] == limitation)
    claim_id = fingerprint(f"authored-demo-claim:{paper_id}".encode())
    with corpus.connect() as db:
        db.execute(
            """INSERT INTO scientific_claims
                (id,schema_version,paper_id,statement,original_wording,extraction_model,verification_status)
                VALUES (?,1,?,?,?,'authored synthetic fixture','citation_validated')""",
            (claim_id, paper_id, statement, statement),
        )
        db.executemany("INSERT INTO claim_evidence VALUES (?,?,'supporting_candidate',?)",
                       [(claim_id, row["id"], row["quote"]) for row in (result, methods, limitation_row)])
        context = [(claim_id, methods["id"], key, value) for key, value in context.items()]
        context.extend(((claim_id, limitation_row["id"], "limitation", limitation),
                        (claim_id, result["id"], "numerical_result", point)))
        db.executemany("INSERT INTO claim_context VALUES (?,?,?,?)", context)
    _, preview_passages, _ = corpus.structure_inputs(paper_id)
    return paper_id, claim_id, result["id"], preview_passages


def seed(path):
    corpus = Corpus(path)
    corpus.initialize()
    a = add_paper(corpus, "A", "Calibration decreased optical drift by 20%.", "20%")
    b = add_paper(corpus, "B", "Calibration increased optical drift by 10%.", "10%")
    scope = [a[0], b[0]]
    sources = [a[2], b[2]]
    claims.relate_claims(corpus, a[1], b[1], scope, "qualifies", "The two synthetic studies report opposite directions.")
    graph = claims.get_graph(corpus, scope, None, 10, 0)
    comparison = comparisons.compare(corpus, scope, (a[1], b[1]))
    gap_ids = gaps.generate(corpus, scope)["created"]
    gap = gaps.get_gap(corpus, gap_ids[0], scope)
    assessment = reproducibility.assess(corpus, scope, reproducibility.default_rubric())
    calculation = numerical.run(corpus, numerical.Calculation(
        paper_ids=[a[0]], operation="convert", target_unit="fraction",
        operands=[{"source_id": a[2], "original": "20%", "unit": "%"}],
    ))
    challenge = stress.run(corpus, stress.StressRequest(paper_ids=scope, claim_id=a[1]))
    plan = experiment.save(corpus, experiment.Draft(
        paper_ids=scope, premise_ids=sources,
        fields={"question": "Does calibration reduce optical drift on an independent sensor bench?",
                "hypothesis": "Median drift decreases relative to the uncalibrated control.",
                "controls": "Use the same measurement interval and randomize bench assignment.",
                "metrics": "Pre-register signed change from baseline as the primary outcome."},
    ))
    protocol = literature.create(corpus, literature.Protocol(
        title="Optical calibration evidence review", objectives="Compare reported signs of optical drift.",
        questions=["Which direction does drift change after calibration?"],
        inclusion=["Reports a paired optical assay"], exclusion=["Missing baseline comparison"],
        extraction_fields=["Reported outcome"],
    ))
    version, review_id = protocol["id"], protocol["review_id"]
    literature.add_local(corpus, review_id, literature.LocalPapers(protocol_id=version, paper_ids=scope))
    for candidate in literature.detail(corpus, review_id)["candidates"]:
        source = sources[scope.index(candidate["paper_id"])]
        literature.screen(corpus, review_id, candidate["id"], literature.Screening(
            protocol_id=version, stage="full_text", decision="included", reason="Paired assay with a baseline.",
            confirm=True, passage_id=source,
        ), reviewer="synthetic_fixture")
        literature.extract(corpus, review_id, candidate["id"], literature.Extraction(
            protocol_id=version, field="Reported outcome", state="reported", passage_id=source,
            quote=corpus.get_passage(source)["quote"],
        ))
    synthesis = literature.synthesize(corpus, review_id, literature.Synthesis(protocol_id=version, paper_ids=scope))
    review = literature.detail(corpus, review_id)
    queue = WorkflowQueue(corpus)
    workflow = queue.create(Definition(template="explore", objective="Compare optical drift after calibration",
                                       paper_ids=scope))
    queue.action(workflow["id"], "start", Action(paper_ids=scope))
    if not queue.run_one():
        raise RuntimeError("Synthetic workflow did not run.")
    workflow = queue.inspect(workflow["id"], scope)
    if workflow["status"] != "completed":
        raise RuntimeError("Synthetic workflow did not finish.")
    report = reports.save(corpus, reports.ReportDraft(
        paper_ids=scope, template="combined", title="Optical calibration evidence brief",
        objective="Document the conflicting results of two synthetic studies.", citations=sources,
        interpretation="Opposite reported directions motivate independent validation.",
        artifacts=[{"kind": "literature_synthesis", "id": synthesis["id"]},
                   {"kind": "workflow", "id": workflow["id"]}],
    ))
    previews = {}
    for row in a[3] + b[3]:
        previews[row["id"]] = render_passage(*corpus.source_for_passage(row["id"]))
    return {
        "papers": corpus.list_papers(10, 0), "sources": sources, "graph": graph,
        "comparison": comparison, "gap": gap, "assessment": assessment, "calculation": calculation,
        "stress": challenge, "plan": plan, "review": review, "workflow": workflow, "report": report,
    }, previews


def build_snapshot(destination):
    """Export only the synthetic evidence, previews and analysis records for hosting."""
    destination.mkdir()
    with TemporaryDirectory(prefix="rpn-fixture-build-") as directory:
        source_path = Path(directory) / "fixture.sqlite3"
        sample, previews = seed(source_path)
        snapshot = Corpus(destination / "evidence.sqlite3")
        snapshot.initialize()
        with snapshot.connect() as db:
            db.execute("ATTACH DATABASE ? AS fixture", (source_path.as_uri() + "?mode=ro",))
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                """INSERT INTO papers (id,filename,title,authors,page_count,pages_without_text,
                                       parser_version,pdf,created_at,ocr)
                   SELECT id,filename,title,authors,page_count,pages_without_text,parser_version,x'',created_at,ocr
                   FROM fixture.papers ORDER BY rowid"""
            )
            db.execute("INSERT INTO passages SELECT * FROM fixture.passages ORDER BY rowid")
    (destination / "sample.json").write_text(json.dumps(sample, ensure_ascii=False), encoding="utf-8")
    for identity, png in previews.items():
        (destination / f"{identity}.png").write_bytes(png)


def build_workspace_snapshot(destination):
    """Build the complete artifact corpus and region previews from authored papers only."""
    destination.mkdir()
    with TemporaryDirectory(prefix="rpn-workspace-build-") as directory:
        source_path = Path(directory) / "fixture.sqlite3"
        seed(source_path)
        corpus = Corpus(source_path)
        scenarios = (
            ("Urban cooling", "changes in pavement temperature", "Synthetic Street Benchmark", "test blocks",
             "paired surface measurement", "afternoon measurement", "surface temperature",
             "Shade reduced peak pavement temperature by 14%.", "14%",
             "Shade reduced peak pavement temperature by 6%.", "6%",
             "Only one summer season was observed."),
            ("Data deduplication", "changes in storage demand", "Synthetic Archive Benchmark", "document batches",
             "paired storage trial", "fixed corpus measurement", "storage demand",
             "Deduplication reduced storage demand by 33%.", "33%",
             "Deduplication reduced storage demand by 21%.", "21%",
             "Recovery time under network failure was excluded."),
        )
        for title, question, dataset, population, method, protocol, metric, left, lv, right, rv, limitation in scenarios:
            context = CONTEXT | dict(zip(("research_question", "dataset", "population", "method", "protocol", "metric"),
                                         (question, dataset, population, method, protocol, metric), strict=True))
            a = add_paper(corpus, "A", left, lv, scenario=title, context=context, limitation=limitation)
            b = add_paper(corpus, "B", right, rv, scenario=title, context=context, limitation=limitation)
            scope = [a[0], b[0]]
            claims.relate_claims(corpus, a[1], b[1], scope, "qualifies", "The synthetic studies report different magnitudes.")
            gaps.generate(corpus, scope)
        with corpus.connect() as db:
            rows = db.execute("SELECT id,pdf FROM papers").fetchall()
        for paper_id, pdf in rows:
            _, passages, stored = corpus.structure_inputs(paper_id)
            regions = [(row["page"], row["bbox"]) for row in passages]
            for grid in json.loads(stored)["grids"]:
                regions.append((grid["page"], grid["bbox"]))
                regions.extend((grid["page"], cell["bbox"]) for cell in grid["cells"] if cell["bbox"])
            for page, bbox in regions:
                key = preview_key(paper_id, page, bbox)
                (destination / f"{key}.png").write_bytes(render_passage(pdf, page, bbox))

        # secure_delete plus VACUUM ensures original PDF blobs are absent even from free pages.
        with closing(sqlite3.connect(source_path)) as db, closing(sqlite3.connect(destination / "evidence.sqlite3")) as snapshot:
            db.execute("PRAGMA secure_delete = ON")
            with db:
                db.execute("UPDATE papers SET pdf=CAST(id AS BLOB)")
            db.execute("VACUUM")
            db.backup(snapshot)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("--workspace", action="store_true")
    args = parser.parse_args()
    (build_workspace_snapshot if args.workspace else build_snapshot)(args.snapshot)
