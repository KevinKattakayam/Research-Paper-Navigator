"""Generate the portfolio corpus and recorded analyses from original synthetic material."""

import pymupdf

from navigator import claims, comparisons, experiment, gaps, literature, numerical, reports, reproducibility, stress
from navigator.pdf import parse_pdf, render_passage
from navigator.store import Corpus, fingerprint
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


def add_paper(corpus, label, statement, point):
    title = f"Optical calibration study {label}"
    methods_text = "\n".join(". ".join(group) + "." for group in (
        list(CONTEXT.values())[:3], list(CONTEXT.values())[3:6], list(CONTEXT.values())[6:],
    ))
    with pymupdf.open() as document:
        document.set_metadata({"title": title, "author": "Research Paper Navigator synthetic fixture"})
        page = document.new_page(width=580, height=430)
        page.insert_text((45, 60), title, fontsize=20)
        for top, heading, paragraph in (
            (110, "Methods", methods_text),
            (210, "Results", statement),
            (310, "Limitations", LIMITATION),
        ):
            page.insert_text((45, top), heading, fontsize=14)
            if page.insert_textbox((45, top + 18, 535, top + 73), paragraph, fontsize=12) < 0:
                raise RuntimeError("Synthetic paragraph did not fit.")
        pdf = document.tobytes(no_new_id=True)

    paper_id = fingerprint(pdf)
    corpus.save(paper_id, f"optical-calibration-{label.lower()}.pdf", pdf, parse_pdf(pdf, structured=True))
    passages = corpus.search(" ".join([title, statement, LIMITATION, *CONTEXT.values()]), [paper_id], None, 16)
    result = next(row for row in passages if row["quote"] == statement)
    methods = next(row for row in passages if all(value in row["quote"] for value in CONTEXT.values()))
    limitation = next(row for row in passages if row["quote"] == LIMITATION)
    claim_id = fingerprint(f"authored-demo-claim:{paper_id}".encode())
    with corpus.connect() as db:
        db.execute(
            """INSERT INTO scientific_claims
                (id,schema_version,paper_id,statement,original_wording,extraction_model,verification_status)
                VALUES (?,1,?,?,?,'authored synthetic fixture','citation_validated')""",
            (claim_id, paper_id, statement, statement),
        )
        db.executemany("INSERT INTO claim_evidence VALUES (?,?,'supporting_candidate',?)",
                       [(claim_id, row["id"], row["quote"]) for row in (result, methods, limitation)])
        context = [(claim_id, methods["id"], key, value) for key, value in CONTEXT.items()]
        context.extend(((claim_id, limitation["id"], "limitation", LIMITATION),
                        (claim_id, result["id"], "numerical_result", point)))
        db.executemany("INSERT INTO claim_context VALUES (?,?,?,?)", context)
    return paper_id, claim_id, result["id"], passages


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
