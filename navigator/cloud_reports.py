"""Citation-resolved hosted scientific report composition and safe exports.

The report presents existing saved findings; it never invents synthesis or turns
reviewer judgments into verified scientific conclusions.
"""
import csv
import html
import io
import json
import re
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from navigator.reports import MAX_CITATIONS, Format

PaperID = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]
Kind = Literal["claim", "comparison", "gap", "challenge", "synthesis", "stress",
               "experiment", "literature", "workflow"]
KINDS = {"claim": "Claim", "comparison": "Context comparison", "gap": "Research gap",
         "challenge": "Gap challenge", "synthesis": "Multi-paper evidence matrix",
         "stress": "Conclusion stress test", "experiment": "Experiment plan",
         "literature": "Literature review synthesis", "workflow": "Research workflow"}


class ReportInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Kind
    id: UUID


class ScientificReportDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=180)]
    objective: Annotated[str, StringConstraints(strip_whitespace=True, min_length=6, max_length=600)]
    interpretation: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2400)] = ""
    paper_ids: list[PaperID] = Field(min_length=1, max_length=5)
    inputs: list[ReportInput] = Field(min_length=1, max_length=12)
    previous_id: UUID | None = None

    @model_validator(mode="after")
    def unique_selection(self):
        if len(set(self.paper_ids)) != len(self.paper_ids) or len({(i.kind, i.id) for i in self.inputs}) != len(self.inputs):
            raise ValueError("Select each paper and artifact only once.")
        return self


class ScientificReportReview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["reviewed", "request_revision"]
    note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=800)]


def artifact_citations(kind: Kind, artifact: dict) -> list[str]:
    if kind == "claim":
        return [artifact.get("citation_id")]
    if kind == "comparison":
        return [artifact.get("left_citation_id"), artifact.get("right_citation_id")]
    if kind == "gap":
        return [artifact.get("citation_id")]
    if kind == "challenge":
        return [item.get("citation_id") for item in artifact.get("candidates", [])]
    if kind in {"synthesis", "stress", "experiment"}:
        return artifact.get("source_ids") or []
    if kind == "literature":
        return artifact.get("snapshot", {}).get("citation_ids") or []
    return [source for step in artifact.get("steps", []) for source in step.get("source_ids", [])]


def report_sections(inputs: list[tuple[Kind, dict]]) -> list[dict]:
    """Expose recorded conclusions and uncertainty verbatim with explicit artifact type."""
    sections = []
    for kind, row in inputs:
        if kind == "claim":
            summary = "Recorded claim: " + (row.get("statement") or "wording unavailable")
            detail = row.get("context") or {}
        elif kind == "comparison":
            result = row.get("result") or {}
            summary = result.get("relationship") or result.get("classification") or "Context assessment"
            detail = result
        elif kind == "gap":
            proposal = row.get("proposal") or {}
            summary = proposal.get("hypothesis") or "Saved research gap"
            detail = proposal
        elif kind == "challenge":
            summary = row.get("query") or "Saved challenge search"
            detail = {"candidate_count": len(row.get("candidates", [])), "status": row.get("status"),
                      "screenings": [item.get("screenings", [])[:1] for item in row.get("candidates", [])]}
        elif kind == "synthesis":
            summary = "Saved multi-paper evidence matrix"
            detail = row.get("payload") or {}
        elif kind == "stress":
            summary = row.get("conclusion") or "Saved conclusion stress test"
            detail = {"reviews": row.get("reviews", []), "source_ids": row.get("source_ids", [])}
        elif kind == "experiment":
            summary = row.get("question") or "Proposed experiment"
            detail = row.get("snapshot") or {}
        elif kind == "literature":
            summary = "Selected-paper literature synthesis"
            detail = row.get("snapshot") or {}
        else:
            summary = row.get("definition", {}).get("objective") or "Research workflow"
            detail = {"status": row.get("status"), "progress": row.get("progress", [])}
        review = (row.get("reviews") or [{}])[0]
        review_state = review.get("decision") or review.get("outcome") or "not reviewed"
        sections.append({"kind": kind, "label": KINDS[kind], "id": row["id"],
                         "summary": str(summary)[:600], "record": detail,
                         "review_state": review_state,
                         "citation_ids": list(dict.fromkeys(artifact_citations(kind, row)))})
    return sections


def compose_report(draft: ScientificReportDraft, artifacts: list[tuple[Kind, dict]],
                   papers: list, sources: list) -> dict:
    if len(artifacts) != len(draft.inputs) or len(papers) != len(draft.paper_ids):
        raise ValueError("A selected report input is unavailable.")
    sections = report_sections(artifacts)
    source_ids = list(dict.fromkeys(id_ for section in sections for id_ in section["citation_ids"]))
    if not source_ids or len(source_ids) > MAX_CITATIONS or len(sources) != len(source_ids):
        raise ValueError("The report requires one to 24 exact, current citations.")
    source_by_id = {row.id: row for row in sources}
    if len(source_by_id) != len(sources) or any(
        identity not in source_by_id or source_by_id[identity].paper_id not in draft.paper_ids
        or source_by_id[identity].provenance != "server_verified"
        or source_by_id[identity].kind != "text" for identity in source_ids):
        raise ValueError("A report citation is unavailable in the selected corpus.")
    paper_rows = [{"id": row.id, "title": row.title or row.filename, "authors": row.authors,
                   "doi": row.doi, "filename": row.filename} for row in papers]
    citations = [{"id": row.id, "paper_id": row.paper_id, "page": row.page, "bbox": row.bbox,
                  "section": row.section, "quote": row.quote[:700],
                  "excerpt_truncated": len(row.quote) > 700} for row in sources]
    return {"version": "scientific-report-v1", "title": draft.title, "objective": draft.objective,
            "interpretation": draft.interpretation, "paper_ids": draft.paper_ids,
            "papers": paper_rows, "sections": sections, "citations": citations,
            "source_ids": source_ids,
            "limitations": ["This report presents saved, selected-workspace findings; it is not an exhaustive literature search.",
                            "Comparisons, quality labels and plan feasibility require independent researcher validation.",
                            "No pooled effect, causal estimate or new experiment was calculated by this report."],
            "uncertainty": "Missing or conflicting evidence remains unresolved unless a cited reviewed artifact states otherwise.",
            "dependencies": [{"artifact_kind": section["kind"], "artifact_id": section["id"],
                              "citation_ids": section["citation_ids"]} for section in sections]}


def export_report(snapshot: dict, format: Format) -> tuple[str, str]:
    """Return content type and escaped export; only current persisted snapshots may call this."""
    if format == "json":
        return "application/json", json.dumps(snapshot, ensure_ascii=False, indent=2)
    refs = {row["id"]: f"{next((paper['title'] for paper in snapshot['papers'] if paper['id']==row['paper_id']), 'Paper')}, p. {row['page']}" for row in snapshot["citations"]}
    if format == "md":
        def safe(value):
            return str(value).replace("\\", "\\\\").replace("[", "\\[").replace("]", "\\]").replace("<", "&lt;")
        lines = [f"# {safe(snapshot['title'])}", "", f"**Objective:** {safe(snapshot['objective'])}", "",
                 "## Scope", "", *[f"- {safe(p['title'])}" for p in snapshot["papers"]], ""]
        for section in snapshot["sections"]:
            lines += [f"## {safe(section['label'])}", "", safe(section["summary"]),
                      "", f"Researcher review: {safe(section['review_state'])}", ""]
            lines += [f"- [{safe(refs[citation])}](#source-{snapshot['source_ids'].index(citation)+1})"
                      for citation in section["citation_ids"] if citation in refs]
            lines += ["", "Recorded analysis details:", ""]
            lines += ["    " + line for line in json.dumps(section["record"], ensure_ascii=False, indent=2).splitlines()]
            lines.append("")
        lines += ["## Researcher interpretation", "", safe(snapshot["interpretation"] or "No interpretation recorded."),
                  "", "## Uncertainty and limitations", "", safe(snapshot["uncertainty"]), ""]
        lines += [f"- {safe(item)}" for item in snapshot["limitations"]]
        lines += ["", "## Exact source evidence", ""]
        for index, row in enumerate(snapshot["citations"], 1):
            lines += [f"### Source {index}: {safe(refs[row['id']])}", "", safe(row["quote"]), ""]
        return "text/markdown; charset=utf-8", "\n".join(lines)
    if format == "html":
        esc = lambda value: html.escape(str(value), quote=True)
        cards = []
        for section in snapshot["sections"]:
            citations = "".join(f"<li><a href='#source-{snapshot['source_ids'].index(identity)+1}'>"
                                f"{esc(refs[identity])}</a></li>" for identity in section["citation_ids"] if identity in refs)
            cards.append(f"<section class='card'><p class='eyebrow'>{esc(section['label'])}</p>"
                         f"<h2>{esc(section['summary'])}</h2><p>Researcher review: {esc(section['review_state'])}</p>"
                         f"<ul>{citations}</ul><details><summary>Recorded analysis details</summary>"
                         f"<pre>{esc(json.dumps(section['record'], ensure_ascii=False, indent=2))}</pre>"
                         "</details></section>")
        evidence = "".join(f"<section class='source' id='source-{index}'><h3>Source {index}: {esc(refs[row['id']])}</h3>"
                           f"<p>{esc(row['quote'])}</p></section>" for index, row in enumerate(snapshot["citations"], 1))
        paper_list = "".join(f"<li>{esc(paper['title'])}</li>" for paper in snapshot["papers"])
        limits = "".join(f"<li>{esc(item)}</li>" for item in snapshot["limitations"])
        body = ("<!doctype html><html lang='en'><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
                "<title>Scientific report</title><style>body{font:16px/1.6 system-ui;color:#202333;background:#f6f7fa;margin:0}"
                "main{max-width:900px;margin:3rem auto;padding:0 1.5rem}h1{font-size:2.2rem}h2{font-size:1.25rem}"
                "a{color:#5143ca}.card,.source{background:white;border:1px solid #e8eaf0;border-radius:12px;padding:1.5rem;margin:1rem 0}"
                "pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f6f7fa;padding:1rem;border-radius:8px}"
                ".eyebrow{color:#5143ca;text-transform:uppercase;letter-spacing:.08em;font-size:.8rem;font-weight:700}"
                "@media print{body{background:white}.card,.source{break-inside:avoid}}</style><main>"
                f"<p class='eyebrow'>Scientific report</p><h1>{esc(snapshot['title'])}</h1>"
                f"<p><strong>Objective:</strong> {esc(snapshot['objective'])}</p><h2>Research scope</h2><ul>{paper_list}</ul>"
                + "".join(cards) + f"<section class='card'><h2>Researcher interpretation</h2><p>{esc(snapshot['interpretation'] or 'No interpretation recorded.')}</p></section>"
                f"<section class='card'><h2>Uncertainty and limitations</h2><p>{esc(snapshot['uncertainty'])}</p><ul>{limits}</ul></section>"
                "<h2>Exact source evidence</h2>" + evidence + "</main></html>")
        return "text/html; charset=utf-8", body
    if format == "csv":
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(["artifact_kind", "artifact_id", "summary", "source", "page", "quote"])
        citation_rows = {row["id"]: row for row in snapshot["citations"]}
        def cell(value):
            value = str(value)
            return "'" + value if value.startswith(("=", "+", "-", "@", "\t", "\r")) else value
        for section in snapshot["sections"]:
            for citation in section["citation_ids"]:
                row = citation_rows[citation]
                writer.writerow([cell(section["kind"]), cell(section["id"]), cell(section["summary"]),
                                 cell(refs[citation]), row["page"], cell(row["quote"])])
        return "text/csv; charset=utf-8", output.getvalue()
    if format == "bib":
        entries = []
        for index, paper in enumerate(snapshot["papers"], 1):
            def bib_value(value):
                return re.sub(r"[\r\n]", " ", str(value)).replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}")
            name = bib_value(paper["title"])
            doi = bib_value(paper.get("doi") or "")
            entries.append(f"@misc{{rpn{index},\n  title = {{{name}}},\n  doi = {{{doi}}}\n}}")
        return "application/x-bibtex; charset=utf-8", "\n\n".join(entries)
    if format == "ris":
        lines = []
        for paper in snapshot["papers"]:
            lines += ["TY  - JOUR", "TI  - " + paper["title"].replace("\n", " "),
                      "DO  - " + re.sub(r"[\r\n]", " ", paper.get("doi") or ""), "ER  - ", ""]
        return "application/x-research-info-systems; charset=utf-8", "\n".join(lines)
    raise ValueError("Unsupported report export format.")
