"""Evidence-scoped, versioned experiment planning for reviewed research gaps."""

import html
import json
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, field_validator, model_validator

from navigator.claims import get_graph
from navigator.gaps import GapMissing, get_gap
from navigator.impact import current_status
from navigator.store import fingerprint
from navigator.stress import Identity, Scope, _source_row

VERSION = "experiment-plan-v1"
PassageID = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}\.\d{1,6}\.[1-9]\d{0,5}$")]
Labels = {
    "problem": "Problem and motivation",
    "objective": "Research objective",
    "question": "Testable research question",
    "hypothesis": "Testable hypothesis or expected outcome",
    "method": "Proposed procedure",
    "datasets": "Candidate datasets and access checks",
    "variables": "Independent and dependent variables",
    "baselines": "Comparison baselines",
    "controls": "Control conditions",
    "metrics": "Evaluation metrics and decision rule",
    "confounding": "Potential confounders",
    "ablations": "Ablation design",
    "reproduction": "Reproducibility requirements",
    "resources": "Resource considerations",
    "failure_modes": "Failure modes and limitations",
    "ethics": "Ethical and access considerations",
    "assumptions": "Factual assumptions to verify",
}
REQUIRED = ("question", "hypothesis", "method", "datasets", "variables", "baselines", "controls", "metrics", "reproduction")
SUGGESTIONS = [
    {"field": "hypothesis", "text": "State a prediction, comparator and condition that would falsify it."},
    {"field": "metrics", "text": "Choose a primary outcome and define its measurement and decision rule before comparing results."},
    {"field": "controls", "text": "Hold the evaluation protocol fixed across conditions and record any deviations."},
    {"field": "ablations", "text": "Consider removing one proposed component at a time if that isolates its effect."},
    {"field": "reproduction", "text": "Record data versions, code revision, dependencies and configuration when they are known."},
    {"field": "ethics", "text": "Check reuse terms and research ethics requirements where relevant."},
]
Text = Annotated[str, StringConstraints(strip_whitespace=True, max_length=900)]


class PlanMissing(LookupError):
    pass


class Draft(Scope):
    gap_id: Identity | None = None
    previous_id: Identity | None = None
    fields: dict[str, Text] = Field(default_factory=dict, max_length=len(Labels))
    adopt_fields: list[str] = Field(default_factory=list, max_length=len(Labels))
    premise_ids: list[PassageID] = Field(default_factory=list, max_length=8)

    @field_validator("fields")
    @classmethod
    def known_fields(cls, values):
        if values.keys() - Labels.keys():
            raise ValueError("Unknown experiment design field.")
        return values

    @model_validator(mode="after")
    def has_origin(self):
        if self.gap_id and self.previous_id:
            raise ValueError("A revision must keep its original origin.")
        if not (self.gap_id or self.previous_id or self.fields.get("question")):
            raise ValueError("Provide a research question or a reviewed gap.")
        return self


class PlanReview(Scope):
    decision: Literal["approve_design", "changes_requested", "reject_design"]
    note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=800)]


def _load_origin(corpus, db, gap_id, scope):
    try:
        gap = get_gap(corpus, gap_id, scope, connection=db)
    except GapMissing as exc:
        raise PlanMissing(str(exc)) from exc
    return gap


def _gap_stamp(gap):
    return {
        "claim_status": gap["source_claim_review"], "revision": gap["revision"],
        "human_review": gap["reviews"][0]["id"] if gap["reviews"] else None,
        "search": [gap["runs"][0]["id"], gap["runs"][0]["status"]] if gap["runs"] else None,
        "screenings": [[item["id"], item["latest_screening"]["id"]] for item in gap["counterexamples"]
                       if item["latest_screening"]],
    }


def _initial(corpus, db, gap, scope):
    if not gap["reviews"] or gap["reviews"][0]["decision"] not in {"narrow_scope", "approve_within_scope"}:
        raise ValueError("Review the research gap before creating a design.")
    if gap["revision"] in {"source_claim_rejected", "rejected_by_researcher", "contradicted_by_existing_evidence"}:
        raise ValueError("Use a gap that has not been rejected or directly contradicted.")
    source = _source_row(db, gap["passage_id"], scope, gap["hypothesis"]["reported_wording"])
    if not source:
        raise PlanMissing("The originating evidence is unavailable.")
    graph = get_claim_context(corpus, db, gap["claim_id"], scope)
    related = []
    for item in gap["counterexamples"][:12]:
        raw = item["discovery_record"]["primary"]
        screening = item["latest_screening"]
        proof = _source_row(db, screening["passage_id"], scope) if screening and screening["passage_id"] else None
        related.append({"title": raw["title"], "identifier": raw["identifier"], "access": raw["access"],
                        "provider": raw["provider"], "status": screening["verdict"] if screening else "unreviewed",
                        "screening_id": screening["id"] if screening else None, "citation": proof})
    origin = {"kind": "reviewed_gap", "gap_id": gap["id"], "claim_id": gap["claim_id"], "stamp": _gap_stamp(gap)}
    return origin, [source], graph, related


def get_claim_context(corpus, db, claim_id, scope):
    records = get_graph(corpus, scope, None, 1, 0, claim_ids=[claim_id], connection=db)["claims"]
    if not records:
        return []
    claim = records[0]
    exact_support = {(ref["passage_id"], ref["quotation"]) for ref in claim["evidence"]
                     if ref["role"] == "supporting_candidate"}
    reported = []
    for item in claim["context"]:
        if item["kind"] not in {"dataset", "dataset_version", "method", "baseline", "protocol", "metric",
                                 "metric_definition", "population", "limitation", "setting"}:
            continue
        if not any(source == item["passage_id"] and item["exact_value"] in quote for source, quote in exact_support):
            continue
        citation = _source_row(db, item["passage_id"], scope, item["exact_value"])
        if citation:
            reported.append({"field": item["kind"], "citation": citation, "kind": "source_reported"})
    return reported


def _read(db, scope, identity):
    row = db.execute("SELECT * FROM experiment_plans WHERE id=?", (identity,)).fetchone()
    if not row:
        raise PlanMissing("The plan is unavailable in the selected papers.")
    snapshot = json.loads(row["snapshot"])
    if not set(snapshot["paper_ids"]).issubset(scope):
        raise PlanMissing("The plan is unavailable in the selected papers.")
    return row, snapshot


def _checklist(fields, premises, context, origin):
    checks = [{"field": key, "state": "specified_by_researcher" if fields.get(key, {}).get("text") and
               fields[key]["kind"] == "researcher_authored" else "review_required" if fields.get(key) else "missing"}
              for key in REQUIRED]
    checks.append({"field": "premises", "state": "citations_selected" if premises else "missing"})
    dataset_labels = {item["citation"]["quote"].casefold() for item in context if item["field"] == "dataset"}
    checks.append({"field": "dataset_compatibility", "state": "multiple_reported_datasets_require_comparison"
                   if len(dataset_labels) > 1 else "requires_external_validation"})
    checks.append({"field": "assumptions", "state": "requires_external_validation" if fields.get("assumptions")
                   else "consider_unstated_assumptions"})
    if origin["kind"] == "reviewed_gap" and origin["stamp"]["revision"] == "weakened_by_counterexamples":
        checks.append({"field": "counterexamples", "state": "scope_or_hypothesis_needs_qualification"})
    return checks


def _present(corpus, db, row, snapshot):
    origin = snapshot["origin"]
    stale = False
    if origin["kind"] == "reviewed_gap":
        try:
            gap = _load_origin(corpus, db, origin["gap_id"], snapshot["paper_ids"])
            stale = origin["stamp"] != _gap_stamp(gap)
        except PlanMissing:
            stale = True
    dependency = current_status(db, snapshot["paper_ids"], "experiment", row["id"])
    if dependency and dependency["state"] in {"requires_review", "stale", "missing_source"}:
        stale = True
    reviews = [dict(event) for event in db.execute(
        "SELECT * FROM experiment_reviews WHERE plan_id=? ORDER BY id DESC LIMIT 20", (row["id"],),
    )]
    return snapshot | {"id": row["id"], "previous_id": row["previous_id"], "created_at": row["created_at"],
                       "stale": stale, "reviews": reviews, "dependency_status": dependency,
                       "review_status": "requires_review" if stale else reviews[0]["decision"] if reviews else "draft"}


def save(corpus, request):
    scope = sorted(set(request.paper_ids))
    with corpus.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        if any(not db.execute("SELECT 1 FROM papers WHERE id=?", (paper,)).fetchone() for paper in scope):
            raise PlanMissing("A selected paper was not found.")
        fields = {}
        extra = []
        if request.previous_id:
            _, previous = _read(db, scope, request.previous_id)
            if previous["paper_ids"] != scope:
                raise ValueError("A revision requires the original paper scope.")
            fields.update(previous["fields"])
            extra = previous["researcher_evidence"]
            gap_id = previous["origin"].get("gap_id")
        else:
            gap_id = request.gap_id
        if gap_id:
            gap = _load_origin(corpus, db, gap_id, scope)
            origin, sources, context, related = _initial(corpus, db, gap, scope)
            if not request.previous_id:
                fields["question"] = {"text": gap["hypothesis"]["research_question"], "kind": "evidence_derived_suggestion"}
                fields["problem"] = {"text": gap["hypothesis"]["hypothesis"], "kind": "evidence_derived_suggestion"}
        else:
            origin, sources, context, related = {"kind": "researcher_question"}, [], [], []
        for key, value in request.fields.items():
            if value:
                if fields.get(key, {}).get("text") != value:
                    fields[key] = {"text": value, "kind": "researcher_authored"}
            else:
                fields.pop(key, None)
        for key in request.adopt_fields:
            if fields.get(key, {}).get("kind") != "evidence_derived_suggestion":
                raise ValueError("Only an unchanged evidence-derived suggestion can be adopted.")
            fields[key] = fields[key] | {"kind": "researcher_authored", "adopted_from": "evidence_derived_suggestion"}
        if not fields.get("question"):
            raise ValueError("A plan must have a question.")
        extra = {item["id"]: item for item in extra}
        for identity in request.premise_ids:
            source = _source_row(db, identity, scope)
            if not source:
                raise PlanMissing("Every selected premise must be an eligible source in the selected papers.")
            extra[identity] = source
        if len(extra) > 8:
            raise ValueError("A plan can retain up to eight researcher-selected premise citations.")
        citations = (sources + list(extra.values()) + [item["citation"] for item in context]
                     + [item["citation"] for item in related if item["citation"]])
        for citation in citations:
            if not _source_row(db, citation["id"], scope, citation["quote"]):
                raise PlanMissing("A cited premise changed. Select current evidence and rebuild the plan.")
        snapshot = {
            "version": VERSION, "paper_ids": scope, "origin": origin, "fields": fields, "gap_evidence": sources,
            "researcher_evidence": list(extra.values()), "reported_context": context, "related_studies": related,
            "checklist": _checklist(fields, citations, context, origin),
            "suggestions": [item | {"kind": "unverified_design_suggestion"} for item in SUGGESTIONS],
            "limitations": ["This is a plan for a proposed experiment.",
                            "Availability, licenses, feasibility and causal assumptions require validation.",
                            "Expected outcomes are testable hypotheses."],
        }
        payload = json.dumps(snapshot, ensure_ascii=False, sort_keys=True)
        identifier = fingerprint(json.dumps([request.previous_id, payload]).encode())
        saved = db.execute("INSERT OR IGNORE INTO experiment_plans(id,previous_id,gap_id,snapshot) VALUES(?,?,?,?)",
                           (identifier, request.previous_id, gap_id, payload)).rowcount
        if saved:
            db.executemany("INSERT INTO experiment_papers VALUES(?,?)", [(identifier, paper) for paper in scope])
            db.executemany("INSERT INTO experiment_sources VALUES(?,?)",
                           [(identifier, source) for source in sorted({item["id"] for item in citations})])
        row, snapshot = _read(db, scope, identifier)
        return _present(corpus, db, row, snapshot)


def inspect(corpus, scope, identity):
    with corpus.connect() as db:
        db.execute("BEGIN")
        row, snapshot = _read(db, scope, identity)
        return _present(corpus, db, row, snapshot)


def history(corpus, scope):
    marks = ",".join("?" for _ in scope)
    with corpus.connect() as db:
        return [dict(row) for row in db.execute(
            f"""SELECT id,previous_id,created_at,json_extract(snapshot,'$.fields.question.text') AS question
                FROM experiment_plans r WHERE NOT EXISTS
                (SELECT 1 FROM experiment_papers p WHERE p.plan_id=r.id AND p.paper_id NOT IN ({marks}))
                ORDER BY r.rowid DESC LIMIT 25""", scope,
        )]


def review(corpus, identity, request):
    with corpus.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row, snapshot = _read(db, request.paper_ids, identity)
        current = _present(corpus, db, row, snapshot)
        if current["stale"]:
            raise ValueError("The originating gap changed. Save a new version before reviewing.")
        if request.decision == "approve_design":
            pending = [item["field"] for item in snapshot["checklist"] if item["state"] in {"missing", "review_required"}]
            if pending:
                raise ValueError("Specify and review the missing design items before approval: " + ", ".join(pending) + ".")
        db.execute("INSERT INTO experiment_reviews(plan_id,decision,note) VALUES(?,?,?)",
                   (identity, request.decision, request.note))
        return _present(corpus, db, row, snapshot)


def markdown(plan):
    def quote(value):
        # Indented literal blocks prevent user-authored headings, HTML and hyperlinks from becoming markup.
        return "\n".join("    " + line for line in value.splitlines())

    lines = ["# Experimental research plan", "", f"Version `{plan['id']}` · {plan['created_at']}",
             f"Review status: {plan['review_status'].replace('_', ' ')}", "", "## Scope",
             *[f"- `{paper}`" for paper in plan["paper_ids"]]]
    for key, label in Labels.items():
        if entry := plan["fields"].get(key):
            lines.extend(["", "## " + label, "", entry["kind"].replace("_", " "), "", quote(entry["text"])])
    lines.extend(["", "## Reported evidence", ""])
    evidence = [*plan["gap_evidence"], *plan["researcher_evidence"],
                *[item["citation"] for item in plan["reported_context"]],
                *[item["citation"] for item in plan["related_studies"] if item["citation"]]]
    for item in {(entry["id"], entry["quote"]): entry for entry in evidence}.values():
        label = html.escape(item["filename"]).replace("[", "&#91;").replace("]", "&#93;")
        lines.extend([f"- [{label} · Page {item['page']}](/api/evidence/{item['id']}/page.png) · `{item['id']}`",
                      "", quote(item["quote"]), ""])
    if plan["related_studies"]:
        lines.extend(["## Related studies and counterexample screening", ""])
        for item in plan["related_studies"]:
            lines.extend([quote(item["title"]), "",
                          f"{item['provider']} · {item['access']} · {item['status'].replace('_', ' ')}", ""])
    if plan["reviews"]:
        lines.extend(["## Review history", ""])
        for item in plan["reviews"]:
            lines.extend([f"{item['created_at']} · {item['decision'].replace('_', ' ')}", "", quote(item["note"]), ""])
    lines.extend(["## Design checks", "", *[f"- {item['field']}: {item['state'].replace('_', ' ')}"
                                             for item in plan["checklist"]], "", "## Limitations", "",
                  *[f"- {line}" for line in plan["limitations"]]])
    return "\n".join(lines) + "\n"
