"""Compose cited report revisions from scoped native artifacts and exact source excerpts."""

import csv
import html
import io
import json
import re
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from navigator import impact, numerical, reproducibility
from navigator.answers import DIRECTIVE

ARTIFACTS = {
    "claim": "Scientific claim", "comparison": "Contradiction assessment", "gap": "Research gap",
    "reproducibility": "Reproducibility assessment", "calculation": "Numerical verification",
    "stress_test": "Conclusion stress test", "experiment": "Experiment proposal",
    "literature_synthesis": "Literature review synthesis", "synthesis": "Multi-paper evidence matrix",
    "workflow": "Research workflow",
}
TEMPLATES = {"paper": "Individual paper analysis", "combined": "Combined research report", **ARTIFACTS}
SECTIONS = {"scope": "Research scope", "artifacts": "Research artifacts", "evidence": "Source evidence",
            "interpretation": "Researcher interpretation", "limitations": "Limitations", "bibliography": "Bibliography"}
Section = Literal["scope", "artifacts", "evidence", "interpretation", "limitations", "bibliography"]
Format = Literal["json", "md", "html", "csv", "bib", "ris"]
MAX_CITATIONS = 24
MAX_PER_ARTIFACT = 6
Identity = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]
RunID = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{32}$")]
SOURCE_PATTERN = r"^[a-f0-9]{64}\.(?:[0-9]{1,6}\.[1-9][0-9]{0,5}|layout1\.grid\.[1-9]\d{0,4}\.[1-9]\d{0,4}\.[1-9]\d{0,4})$"


class MissingReport(LookupError):
    pass


class ReportConflict(ValueError):
    pass


class Scope(BaseModel):
    model_config = ConfigDict(extra="forbid")
    paper_ids: list[Identity] = Field(min_length=1, max_length=5)


class ArtifactRef(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: str = Field(max_length=24)
    id: Annotated[str, StringConstraints(pattern=r"^(?:[a-f0-9]{32}|[a-f0-9]{64}|[1-9][0-9]{0,18})$")]

    @model_validator(mode="after")
    def known_artifact(self):
        if self.kind not in ARTIFACTS:
            raise ValueError("Choose a supported research artifact.")
        return self


class ReportDraft(Scope):
    template: str = Field(max_length=24)
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=180)]
    objective: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=600)]
    interpretation: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2400)] = ""
    artifacts: list[ArtifactRef] = Field(default_factory=list, max_length=3)
    citations: list[Annotated[str, StringConstraints(pattern=SOURCE_PATTERN)]] = Field(default_factory=list, max_length=12)
    sections: list[Section] = Field(default_factory=lambda: list(SECTIONS), min_length=3, max_length=len(SECTIONS))
    previous_id: RunID | None = None

    @model_validator(mode="after")
    def valid_draft(self):
        if self.template not in TEMPLATES:
            raise ValueError("Choose a supported report template.")
        if len(set(self.paper_ids)) != len(self.paper_ids) or self.template == "paper" and len(self.paper_ids) != 1:
            raise ValueError("Select distinct papers. An individual paper report requires one paper.")
        if self.template in ARTIFACTS and not any(item.kind == self.template for item in self.artifacts):
            raise ValueError("Select an artifact that matches the report template.")
        if self.template == "combined" and not (self.artifacts or self.citations):
            raise ValueError("Select stored evidence or a research artifact.")
        if len(set(self.sections)) != len(self.sections) or not {"scope", "evidence", "bibliography"}.issubset(self.sections):
            raise ValueError("Include scope, source evidence and bibliography once each.")
        if self.artifacts and "artifacts" not in self.sections:
            raise ValueError("Include the research artifacts section to display selected artifacts.")
        if self.interpretation and "interpretation" not in self.sections:
            raise ValueError("Include the researcher interpretation section to display your notes.")
        return self


class Review(Scope):
    decision: Literal["reviewed", "request_revision"]
    note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=800)]
    confirmed: Literal[True]


def _visible(db, identity, scope):
    row = db.execute("SELECT * FROM research_reports WHERE id=?", (identity,)).fetchone()
    papers = {row[0] for row in db.execute("SELECT paper_id FROM report_papers WHERE report_id=?", (identity,))}
    if not row or not papers or not papers.issubset(scope):
        raise MissingReport("The report was not found in the selected papers.")
    return row, sorted(papers)


def _source(db, scope, identity):
    try:
        source = numerical._source(db, identity, scope)
    except numerical.MissingNumberSource:
        raise MissingReport("A citation was not found in the selected papers.") from None
    quote = source["quote"]
    if source["kind"] == "passage":
        source["section"] = db.execute("SELECT section FROM passages WHERE id=?", (identity,)).fetchone()[0]
    source["quote"] = quote[:700]
    source["excerpt_truncated"] = len(quote) > 700
    return source


def _current(db, scope, kind, native):
    try:
        node = impact._node(db, scope, kind=kind, native_id=native)
    except impact.ImpactMissing:
        raise MissingReport("A selected artifact was not found in the selected papers.") from None
    if impact._lifecycle(db, node, scope)["state"] != "current":
        raise ReportConflict("A selected artifact is stale or unavailable. Choose a current revision.")
    if kind == "workflow":
        status = db.execute("SELECT status FROM research_workflows WHERE id=?", (native,)).fetchone()
        if not status or status[0] not in {"completed", "partially_completed"}:
            raise ReportConflict("Select a completed workflow or an available partial result.")
    return node


def _candidate_nodes(db, scope, root):
    _, edges, truncated = impact._walk(db, scope, root["id"], "upstream", 5, 60)
    parents = {}
    for edge in edges:
        if edge["causal"]:
            parents.setdefault(edge["child"], []).append(edge["parent"])
    reachable = {root["id"]}
    layer = {root["id"]}
    while layer:
        layer = {parent for child in layer for parent in parents.get(child, [])} - reachable
        reachable.update(layer)
    rows = db.execute(
        """SELECT * FROM impact_nodes WHERE id IN (SELECT value FROM json_each(?))
           AND kind IN ('passage','table_cell') AND retired=0 ORDER BY kind,native_id""",
        (json.dumps(list(reachable)),),
    ).fetchall()
    # A deterministic prefix remains inspectable when a large artifact has more citations.
    return rows[:MAX_PER_ARTIFACT], truncated or len(rows) > MAX_PER_ARTIFACT


def _citation_node(db, scope, identity):
    source = _source(db, scope, identity)
    if DIRECTIVE.search(source["quote"]):
        raise ReportConflict("A selected excerpt includes document instructions. Choose another passage.")
    return _current(db, scope, source["kind"], identity)


def save(corpus, request, *, connection=None):
    if connection is None:
        with corpus.connect() as db, impact._bounded(db):
            db.execute("BEGIN IMMEDIATE")
            return save(corpus, request, connection=db)
    db = connection
    scope = sorted(request.paper_ids)
    library = [db.execute("SELECT id FROM papers WHERE id=?", (paper,)).fetchone() for paper in scope]
    if not all(library):
        raise MissingReport("A selected paper was not found.")
    identity = uuid4().hex
    family, revision = identity, 1
    if request.previous_id:
        previous, original_scope = _visible(db, request.previous_id, scope)
        if scope != original_scope:
            raise ReportConflict("Report revisions require the original set of papers.")
        family = previous["family"]
        revision = previous["revision"] + 1
        if db.execute("SELECT 1 FROM research_reports WHERE family=? AND revision=?", (family, revision)).fetchone():
            raise ReportConflict("Open the latest report revision before saving another.")
    roots = {}
    for ref in request.artifacts:
        node = _current(db, scope, ref.kind, ref.id)
        roots[node["id"]] = node
    citations = {}
    for source_id in request.citations:
        node = _citation_node(db, scope, source_id)
        citations[node["id"]] = node
    explicit = set(citations)
    for root in roots.values():
        candidates, _ = _candidate_nodes(db, scope, root)
        for node in candidates:
            if not DIRECTIVE.search(_source(db, scope, node["native_id"])["quote"]):
                citations[node["id"]] = node
    if not citations and request.template == "paper":
        rows = db.execute("""SELECT id,quote FROM passages WHERE paper_id=? AND kind<>'heading'
                             ORDER BY ordinal LIMIT 24""", (scope[0],))
        for row in rows:
            if not DIRECTIVE.search(row["quote"]):
                node = _citation_node(db, scope, row["id"])
                citations[node["id"]] = node
                if len(citations) >= MAX_PER_ARTIFACT:
                    break
    kept = list(citations.values())[:MAX_CITATIONS]
    db.execute(
        """INSERT INTO research_reports(id,family,revision,previous_id,title,objective,template,sections,interpretation)
           VALUES(?,?,?,?,?,?,?,?,?)""",
        (identity, family, revision, request.previous_id, request.title, request.objective, request.template,
         json.dumps(request.sections), request.interpretation),
    )
    db.executemany("INSERT INTO report_papers VALUES(?,?)", [(identity, paper) for paper in scope])
    db.executemany("INSERT INTO report_inputs VALUES(?,?,?)", [(identity, idx, index) for index, idx in enumerate(roots)])
    db.executemany("INSERT INTO report_citations VALUES(?,?,?,?)",
                   [(identity, node["id"], index, int(node["id"] in explicit)) for index, node in enumerate(kept)])
    dependencies = [("paper", paper, "report_corpus") for paper in scope]
    dependencies.extend((node["kind"], node["native_id"], "report_artifact") for node in roots.values())
    dependencies.extend((node["kind"], node["native_id"], "report_citation") for node in kept)
    impact.publish_node(db, "report", identity, scope, dependencies)
    if request.previous_id:
        impact.signal(db, "report", request.previous_id, "superseded")
    return _view(db, identity, scope)


def _native_report(db, table, field, identity):
    # Identifiers come only from the static projection allowlist below.
    row = db.execute(f"SELECT {field} FROM {table} WHERE id=?", (identity,)).fetchone()
    return json.loads(row[0]) if row else {}


def _artifact_details(db, node, citations, scope):
    kind, identity = node["kind"], node["native_id"]
    evidence = {item["id"] for item in citations}
    if kind == "claim":
        row = db.execute("SELECT statement,extraction_model,verification_status FROM scientific_claims WHERE id=?",
                         (identity,)).fetchone()
        reviewed = db.execute("SELECT decision FROM claim_reviews WHERE claim_id=? ORDER BY id DESC LIMIT 1",
                              (identity,)).fetchone()
        refs = [row[0] for row in db.execute("SELECT passage_id FROM claim_evidence WHERE claim_id=? ORDER BY passage_id",
                                             (identity,)) if row[0] in evidence]
        if refs and reviewed and reviewed[0] == "rejected":
            return [{"label": "Review", "text": "Researcher rejected the extracted claim", "evidence": refs}]
        if row and refs:
            return [{"label": "Extracted claim candidate", "text": row["statement"], "evidence": refs,
                     "model": row["extraction_model"], "review": reviewed[0] if reviewed else "unreviewed"}]
    if kind == "calculation":
        snapshot = _native_report(db, "numerical_runs", "snapshot", identity)
        operands = snapshot.get("operands", [])
        refs = list(dict.fromkeys(item["source"]["id"] for item in operands))
        if refs and set(refs).issubset(evidence):
            values = ", ".join(item["original"] for item in operands)
            outcome = "; ".join(f"{key.replace('_', ' ')} {value}" for key, value in snapshot["result"].items())
            return [{"label": "Deterministic calculation", "text": f"{values} → {outcome}. Formula {snapshot['formula']}",
                     "evidence": refs}]
    if kind == "gap":
        hypothesis = _native_report(db, "research_gaps", "hypothesis", identity)
        row = db.execute("SELECT passage_id FROM research_gaps WHERE id=?", (identity,)).fetchone()
        if row and row[0] in evidence:
            return [{"label": "Corpus-level hypothesis", "text": hypothesis["hypothesis"], "evidence": [row[0]]}]
    if kind == "comparison":
        result = _native_report(db, "claim_comparisons", "result", identity)
        refs = [source for source in result.get("evidence_ids", []) if source in evidence]
        decision = db.execute("""SELECT decision,relationship FROM comparison_reviews WHERE comparison_id=?
                                 ORDER BY id DESC LIMIT 1""", (identity,)).fetchone()
        if refs and result.get("relationship"):
            if decision and decision["decision"] == "rejected":
                return [{"label": "Review", "text": "Researcher rejected the proposed relationship", "evidence": refs}]
            label = "Researcher-reviewed relationship" if decision and decision["relationship"] else "Saved proposed relationship"
            relationship = decision["relationship"] if decision and decision["relationship"] else result["relationship"]
            finding = {"label": label, "text": relationship.replace("_", " "), "evidence": list(dict.fromkeys(refs))}
            if result.get("model_provenance"):
                finding["model"] = result["model_provenance"]["model"]
                finding["review"] = decision["decision"] if decision else "unreviewed"
            return [finding]
    if kind == "reproducibility":
        report = reproducibility._load(db, identity, scope)
        return [{"label": item["label"], "text": item["state"].replace("_", " "),
                 "evidence": [item["evidence"]["passage_id"]]} for item in report["items"]
                if item["evidence"] and item["evidence"]["passage_id"] in evidence][:8]
    if kind == "stress_test":
        snapshot = _native_report(db, "stress_runs", "snapshot", identity)
        names = {"support": "Supporting candidate", "conflict": "Conflicting candidate",
                 "qualification": "Qualifying candidate", "alternative": "Alternative explanation candidate",
                 "limitations": "Limitation candidate"}
        return [{"label": names[lane], "text": "Retrieved for the saved conclusion.", "evidence": list(dict.fromkeys(refs))}
                for lane, items in snapshot.get("panels", {}).items()
                if lane in names and (refs := [item["id"] for item in items if item["id"] in evidence])]
    if kind == "experiment":
        snapshot = _native_report(db, "experiment_plans", "snapshot", identity)
        return [{"label": f"Proposed {key} · {item['kind'].replace('_', ' ')}", "text": item["text"], "evidence": []}
                for key, item in snapshot.get("fields", {}).items()
                if key in {"question", "hypothesis", "method", "baselines", "metrics"}]
    if kind == "literature_synthesis":
        row = db.execute(
            """SELECT p.id,p.revision,p.protocol FROM literature_syntheses s
               JOIN literature_protocols p ON p.id=s.protocol_id WHERE s.id=?""", (identity,),
        ).fetchone()
        if row:
            protocol = json.loads(row["protocol"])
            findings = [
                {"label": "Applied review protocol", "text": f"{protocol['title']} · Revision {row['revision']}", "evidence": []},
                {"label": "Final screening stage", "text": protocol["final_stage"].replace("_", " "), "evidence": []},
            ]
            for search in db.execute("""SELECT filters,coverage,found,searched_at FROM literature_searches
                                        WHERE protocol_id=? ORDER BY id LIMIT 6""", (row["id"],)):
                query = json.loads(search["filters"]).get("query") or "Unrecorded query"
                coverage = json.loads(search["coverage"]).get("providers", [])
                names = ", ".join(provider["provider"] for provider in coverage)
                findings.append({"label": "Recorded search",
                                 "text": f"{query} · {search['searched_at']} · {search['found']} collected records · {names}",
                                 "evidence": []})
            return findings
    return []


def _view(db, identity, scope):
    previous, papers = _visible(db, identity, scope)
    report = dict(previous)
    report["sections"] = json.loads(report["sections"])
    report["paper_ids"] = papers
    dependency = impact.current_status(db, papers, "report", identity)
    report["dependency_status"] = dependency
    report["available"] = dependency["state"] in {"current", "superseded"}
    report["reviews"] = [dict(row) for row in db.execute(
        "SELECT decision,note,reviewed_at FROM report_reviews WHERE report_id=? ORDER BY id DESC LIMIT 20", (identity,))]
    report["review_status"] = report["reviews"][0]["decision"] if report["reviews"] else "draft"
    report["revisions"] = [dict(row) for row in db.execute(
        """SELECT id,revision,created_at FROM research_reports WHERE family=? ORDER BY revision DESC LIMIT 30""", (report["family"],))]
    report.update(papers=[], citations=[], explicit_citations=[], artifacts=[], limitations=[
        "The report describes the selected corpus and sampled source excerpts.",
        "Source citations identify evidence locations. Scientific interpretations require researcher review.",
    ])
    if not report["available"]:
        report["interpretation"] = ""
        report["reviews"] = [{"decision": row["decision"], "reviewed_at": row["reviewed_at"]} for row in report["reviews"]]
        return report
    report["papers"] = [dict(row) for row in db.execute(
        """SELECT p.id,p.filename,p.title,p.authors,p.page_count FROM papers p JOIN report_papers s ON p.id=s.paper_id
           WHERE s.report_id=? ORDER BY p.id""", (identity,))]
    citations = db.execute(
        """SELECT n.*,c.explicit FROM report_citations c JOIN impact_nodes n ON n.id=c.node_id
           WHERE c.report_id=? ORDER BY c.position""", (identity,)).fetchall()
    report["citations"] = [_source(db, papers, node["native_id"]) | {"number": index}
                           for index, node in enumerate(citations, start=1)]
    report["explicit_citations"] = [row["native_id"] for row in citations if row["explicit"]]
    if not report["citations"]:
        report["limitations"].append("No eligible source excerpts were available in the selected evidence.")
    artifacts = db.execute(
        """SELECT n.* FROM report_inputs i JOIN impact_nodes n ON n.id=i.node_id
           WHERE i.report_id=? ORDER BY i.position""", (identity,)).fetchall()
    indexed = {item["id"]: item for item in report["citations"]}
    for artifact in artifacts:
        nodes, truncated = _candidate_nodes(db, papers, artifact)
        kind, native = artifact["kind"], artifact["native_id"]
        report["artifacts"].append({"kind": kind, "id": native, "label": ARTIFACTS[kind],
                                    "citation_numbers": [indexed[node["native_id"]]["number"] for node in nodes
                                                         if node["native_id"] in indexed],
                                    "coverage_limited": truncated,
                                    "findings": _artifact_details(db, artifact, report["citations"], papers)})
    return report


def inspect(corpus, identity, scope):
    with corpus.connect() as db, impact._bounded(db):
        db.execute("BEGIN")
        return _view(db, identity, scope)


def history(corpus, scope):
    with corpus.connect() as db:
        return [dict(row) for row in db.execute(
            """SELECT r.id,r.title,r.template,r.revision,r.created_at FROM research_reports r WHERE
               NOT EXISTS (SELECT 1 FROM report_papers p WHERE p.report_id=r.id
                           AND p.paper_id NOT IN (SELECT value FROM json_each(?)))
               ORDER BY created_at DESC,id DESC LIMIT 30""", (json.dumps(scope),))]


def review(corpus, identity, request):
    with corpus.connect() as db, impact._bounded(db):
        db.execute("BEGIN IMMEDIATE")
        _visible(db, identity, request.paper_ids)
        _current(db, request.paper_ids, "report", identity)
        db.execute("INSERT INTO report_reviews(report_id,decision,note) VALUES(?,?,?)",
                   (identity, request.decision, request.note))
        impact.signal(db, "report", identity, "review_changed")
        return _view(db, identity, request.paper_ids)


def _text_sections(report):
    numbers = {source["id"]: source["number"] for source in report["citations"]}
    sources = []
    for source in report["citations"]:
        section = f", {source['section']}" if source.get("section") else ""
        sources.append(f"[{source['number']}] {source['filename']}, page {source['page']}{section} "
                       f"({source['extraction']}, {source['id']}) · {source['quote']}")
    artifacts = []
    for artifact in report["artifacts"]:
        refs = " ".join(f"[{index}]" for index in artifact["citation_numbers"])
        artifacts.append(f"{artifact['label']} · {artifact['id']} {refs}")
        for item in artifact["findings"]:
            refs = " ".join(f"[{numbers[source]}]" for source in item["evidence"])
            attribution = f" · Model {item['model']} · {item['review']}" if item.get("model") else ""
            artifacts.append(f"{item['label']} · {item['text']} {refs}{attribution}")
    values = {"scope": [report["objective"], f"{len(report['paper_ids'])} selected papers."],
              "evidence": sources, "artifacts": artifacts,
              "interpretation": [report["interpretation"]] if report["interpretation"] else [],
              "limitations": report["limitations"],
              "bibliography": [f"{p['title'] or p['filename']}" + (f" · {p['authors']}" if p["authors"] else "")
                               + f" · {p['filename']} · {p['id']}" for p in report["papers"]]}
    return [(SECTIONS[section], values[section]) for section in report["sections"] if values[section]]


def _markdown(text):
    return re.sub(r"([\\\x60*_{}\[\]()#+!|])", r"\\\1", html.escape(" ".join(text.split()), quote=False))


def _csv_cell(value):
    text = str(value if value is not None else "")
    return "'" + text if text.lstrip().startswith(("=", "+", "-", "@")) or text.startswith(("\t", "\r", "\n")) else text


def export(report, kind):
    if not report["available"]:
        raise ReportConflict("Current evidence is required before exporting this report.")
    stamp = f"Generated {report['created_at']} · Revision {report['revision']} · {report['review_status']} · {report['dependency_status']['state']}"
    if kind == "json":
        return json.dumps(report, ensure_ascii=False, indent=2), "application/json"
    if kind == "md":
        parts = ["# " + _markdown(report["title"]), _markdown(stamp)]
        for label, lines in _text_sections(report):
            parts += ["## " + label, *(_markdown(line) for line in lines)]
        return "\n\n".join(parts) + "\n", "text/markdown"
    if kind == "html":
        title = html.escape(report["title"])
        parts = ['<!doctype html><html lang="en"><head><meta charset="utf-8"><title>', title,
                 "</title></head><body><h1>", title, "</h1><p>", html.escape(stamp), "</p>"]
        for label, lines in _text_sections(report):
            parts.extend([f"<section><h2>{html.escape(label)}</h2>", *(f"<p>{html.escape(line)}</p>" for line in lines), "</section>"])
        return "\n".join([*parts, "</body></html>"]), "text/html"
    if kind == "csv":
        stream = io.StringIO()
        writer = csv.writer(stream)
        writer.writerow(["section", "text"])
        writer.writerow(["Report", _csv_cell(report["title"])])
        writer.writerow(["Version", stamp])
        writer.writerows([_csv_cell(label), _csv_cell(line)] for label, lines in _text_sections(report) for line in lines)
        return stream.getvalue(), "text/csv"
    entries = []
    for paper in report["papers"]:
        title = " ".join((paper["title"] or paper["filename"]).split())
        authors = " ".join((paper["authors"] or "").split())
        source = f"Local PDF {paper['filename']} SHA256 {paper['id']}"
        if kind == "bib":
            escape = lambda value: "".join({"{": r"\{", "}": r"\}", "\\": r"\textbackslash{}",
                                            "%": r"\%", "#": r"\#", "&": r"\&", "_": r"\_", "$": r"\$",
                                            "^": r"\textasciicircum{}", "~": r"\textasciitilde{}"}.get(c, c)
                                           for c in " ".join(value.split()))
            fields = [f"  title = {{{escape(title)}}}", f"  note = {{{escape(source)}}}"]
            if authors:
                # The PDF authors field is free-form; retain it as reported rather than guessing a split.
                fields.append(f"  author = {{{{{escape(authors)}}}}}")
            entries.append("@misc{rpn" + paper["id"] + ",\n" + ",\n".join(fields) + "\n}")
        else:
            lines = ["TY  - GEN", "TI  - " + title]
            if authors:
                lines.append("AU  - " + authors)
            lines.extend(["N1  - " + " ".join(source.split()), "ER  - "])
            entries.append("\n".join(lines))
    return "\n\n".join(entries) + "\n", "text/plain" if kind == "bib" else "application/x-research-info-systems"
