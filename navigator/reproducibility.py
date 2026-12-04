"""Versioned reporting assessments over locally available evidence."""

import json
import re
from contextlib import nullcontext
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from navigator.answers import DIRECTIVE
from navigator.store import fingerprint

VERSION = "reporting-rubric-v1"
PASSAGE_LIMIT = 600
CLAIM_CONTEXT_LIMIT = 500
State = Literal["fully_reported", "partially_reported", "not_found", "not_applicable", "unverifiable"]
Positive = {"fully_reported", "partially_reported"}

# Automatic matches only suggest reporting. A researcher checks completeness against the requirement.
DEFINITIONS = {
    "objective": ("study", "Research objective", "State what the study sets out to determine.", r"\b(?:aim|objective|research question)\b", "research_question"),
    "hypothesis": ("study", "Hypothesis", "State a testable prediction and its conditions.", r"\b(?:hypothesiz\w+|hypothesis)\b", "hypothesis"),
    "limitations": ("study", "Experimental limitations", "State a constraint and its impact on interpretation.", r"\b(?:a limitation|main limitations?|limited to)\b", "limitation"),
    "dataset_access": ("data", "Dataset availability", "Identify the data and give its access route or restrictions.", r"\b(?:data(?:set)? (?:are|is) available|data availability|data access)\b", None),
    "dataset_version": ("data", "Dataset version", "Identify the dataset revision, release or snapshot.", r"\bdataset (?:version|release|revision|snapshot)\b", "dataset_version"),
    "dataset_license": ("data", "Dataset license", "Identify the terms or license governing data reuse.", r"\b(?:data(?:set)? (?:license|licensing)|data (?:are|is) licensed)\b", None),
    "collection": ("data", "Data collection", "Describe the collection source, procedure and sampling.", r"\b(?:data (?:were |was )?collected|data collection)\b", None),
    "preprocessing": ("data", "Data preprocessing", "Describe the preparation steps and applied settings.", r"\bpre[- ]?process\w*\b", None),
    "code": ("implementation", "Source code availability", "Give the code location or explicit access restrictions.", r"\b(?:source code|code availability|code repository)\b", None),
    "software": ("implementation", "Software versions", "Name required software and its versions.", r"\b(?:software version|dependency versions?|python [23]\.\d+)\b", None),
    "architecture": ("implementation", "Model architecture", "Specify the model components and architecture.", r"\b(?:model architecture|network architecture|hidden layers?)\b", None),
    "initialization": ("implementation", "Model initialization", "Describe initialization, checkpoint identity or pretrained weights.", r"\b(?:initializ\w+|pretrained checkpoint)\b", None),
    "training": ("implementation", "Training methodology", "Describe training stages and the optimization procedure.", r"\b(?:training procedure|training schedule|trained (?:for|using|with))\b", None),
    "hyperparameters": ("implementation", "Hyperparameters", "List the values and any selection procedure.", r"\b(?:hyperparameters?|learning rate|batch size)\b", None),
    "seed": ("implementation", "Random seeds", "Give the seed values and what they control.", r"\b(?:random seeds?|seed values?)\b", None),
    "hardware": ("execution", "Hardware", "Name the hardware and relevant configuration.", r"\b(?:hardware configuration|gpu model|cpu model|nvidia [a-z])\b", None),
    "compute": ("execution", "Resource requirements", "Report runtime, memory or a measured compute requirement.", r"\b(?:gpu[- ]hours|cpu[- ]hours|peak memory|wall[- ]clock time)\b", None),
    "instructions": ("execution", "Replication instructions", "Give the steps needed to run and verify the experiment.", r"\b(?:replication instructions|reproduction instructions|to reproduce (?:the|our))\b", None),
    "external": ("execution", "External dependencies", "Identify external services or resources and any access restrictions.", r"\b(?:external dependencies|external api|third[- ]party service)\b", None),
    "protocol": ("evaluation", "Evaluation protocol", "Describe splits, evaluation procedure and experimental conditions.", r"\b(?:evaluation protocol|test split|evaluation procedure)\b", "protocol"),
    "metrics": ("evaluation", "Metric definitions", "Define the metrics and how their values are computed.", r"\b(?:metric definition|defined as|computed as)\b", "metric_definition"),
    "baselines": ("evaluation", "Baseline comparisons", "Identify the baselines and comparable settings.", r"\b(?:baseline methods?|compared (?:with|against)|comparison baseline)\b", "baseline"),
    "statistics": ("evaluation", "Statistical testing", "Name the test, assumptions and decision threshold.", r"\b(?:statistical test|p[- ]value|wilcoxon|t[- ]test)\b", None),
    "intervals": ("evaluation", "Confidence intervals", "State interval level, bounds and estimation procedure.", r"\bconfidence intervals?\b", None),
    "ablation": ("evaluation", "Ablation studies", "Identify removed components and report the corresponding comparisons.", r"\bablation(?: studies?| experiments?)?\b", None),
}
PATTERNS = {key: re.compile(value[3], re.I) for key, value in DEFINITIONS.items()}
CONTEXT_DIMENSIONS = {value[4]: key for key, value in DEFINITIONS.items() if value[4]}


class Dimension(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: str
    weight: int = Field(default=1, ge=1, le=20)
    applicability: Literal["required", "reviewer_decides"] = "reviewer_decides"
    requirement: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=240)]

    @model_validator(mode="after")
    def known_dimension(self):
        if self.key not in DEFINITIONS:
            raise ValueError("Unknown reproducibility dimension.")
        return self


class Rubric(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dimensions: list[Dimension] = Field(min_length=1, max_length=len(DEFINITIONS))
    partial_credit: int = Field(default=50, ge=0, le=100)
    missing_policy: Literal["include_unknown", "reviewed_only"] = "include_unknown"

    @model_validator(mode="after")
    def distinct_dimensions(self):
        if len({item.key for item in self.dimensions}) != len(self.dimensions):
            raise ValueError("Repeat each dimension at most once.")
        return self


def default_rubric():
    return Rubric(dimensions=[Dimension(key=key, requirement=value[2]) for key, value in DEFINITIONS.items()])


def rubric_snapshot(rubric):
    definition = rubric.model_dump()
    for item in definition["dimensions"]:
        item["category"], item["label"] = DEFINITIONS[item["key"]][:2]
    return {"version": VERSION, **definition}


class MissingAssessment(LookupError):
    pass


def _source(row, quote, signal):
    return {"passage_id": row["id"], "paper_id": row["paper_id"], "page": row["page"],
            "bbox": json.loads(row["bbox"]) if isinstance(row["bbox"], str) else row["bbox"],
            "extraction": row["extraction"], "quote": quote, "signal": signal}


def _inspect_sources(db, paper, rubric):
    sources = db.execute(
        """SELECT id,paper_id,page,bbox,ordinal,quote,extraction FROM passages WHERE paper_id=?
           ORDER BY page,ordinal LIMIT ?""", (paper["id"], PASSAGE_LIMIT + 1),
    ).fetchall()
    contexts = db.execute(
        """SELECT x.*,e.quotation,
                 (SELECT id FROM claim_reviews WHERE claim_id=c.id ORDER BY id DESC LIMIT 1) AS review_id,
                 (SELECT decision FROM claim_reviews WHERE claim_id=c.id ORDER BY id DESC LIMIT 1) AS decision
           FROM scientific_claims c JOIN claim_context x ON x.claim_id=c.id
           JOIN claim_evidence e ON e.claim_id=c.id AND e.passage_id=x.passage_id AND e.role='supporting_candidate'
           WHERE c.paper_id=? AND c.verification_status='citation_validated'
           ORDER BY c.rowid DESC,x.kind,x.passage_id,x.exact_value LIMIT ?""",
        (paper["id"], CLAIM_CONTEXT_LIMIT + 1),
    ).fetchall()
    return inspect_reporting_sources(paper, rubric, sources, contexts=contexts)


def inspect_reporting_sources(paper, rubric, sources, *, contexts=(), passage_limit=PASSAGE_LIMIT):
    """Evaluate reporting over exact passages already authorized by the caller."""
    sampled = sources[:passage_limit]
    eligible = {row["id"]: row for row in sampled if row["quote"].strip() and not DIRECTIVE.search(row["quote"])}
    keys = {item["key"] for item in rubric["dimensions"]}
    found = {}
    for context in contexts[:CLAIM_CONTEXT_LIMIT]:
        key = CONTEXT_DIMENSIONS.get(context["kind"])
        row = eligible.get(context["passage_id"])
        value = context["exact_value"]
        if (key in keys and key not in found and row and row["extraction"] == "native"
                and context["decision"] != "rejected" and value.strip()
                and value in context["quotation"] and value in row["quote"]):
            found[key] = _source(row, value, "claim_context") | {
                "claim_id": context["claim_id"], "claim_review_id": context["review_id"],
            }
    native = 0
    for row in eligible.values():
        native += row["extraction"] == "native"
        for key in keys:
            previous = found.get(key)
            if previous and previous["extraction"] == "native":
                continue
            if previous and row["extraction"] != "native":
                continue
            match = PATTERNS[key].search(row["quote"])
            if match:
                excerpt = row["quote"][max(0, match.start() - 100):match.end() + 220].strip()
                found[key] = _source(row, excerpt, "text_indicator")
    scan = {"passages_examined": len(sampled), "eligible_passages": len(eligible), "native_passages": native,
            "pages_examined": sorted({row["page"] for row in sampled}), "paper_page_count": paper["page_count"],
            "passage_limit": passage_limit, "passages_truncated": len(sources) > passage_limit,
            "claim_context_rows_examined": min(len(contexts), CLAIM_CONTEXT_LIMIT),
            "claim_context_truncated": len(contexts) > CLAIM_CONTEXT_LIMIT}
    items = []
    for dim in rubric["dimensions"]:
        source = found.get(dim["key"])
        if source and source["extraction"] == "native":
            state = "partially_reported"
        else:
            state = "unverifiable" if source or not native else "not_found"
        items.append(dim | {"state": state, "evidence": source})
    return scan, items


def summarize(items, rubric):
    scores = {}
    for name in ["overall", *sorted({item["category"] for item in items})]:
        subset = [item for item in items if name == "overall" or item["category"] == name]
        applicable = [item for item in subset if item["state"] != "not_applicable"]
        assessed = [item for item in applicable if item.get("review_id") is not None]
        scored = assessed if rubric["missing_policy"] == "reviewed_only" else applicable
        score_weight = sum(item["weight"] for item in scored)
        # Points have centiweight precision. Keep the denominator explicit, including unknown indicators.
        points = sum(item["weight"] * (100 if item["state"] == "fully_reported" else rubric["partial_credit"])
                     for item in scored if item["state"] in Positive)
        scores[name] = {
            "applicable_weight": sum(item["weight"] for item in applicable),
            "citation_covered_weight": sum(item["weight"] for item in applicable if item["evidence"]),
            "reviewed_weight": sum(item["weight"] for item in assessed),
            "earned_points": points, "possible_points": 100 * score_weight,
        }
    return scores


def assess(corpus, paper_ids, rubric, *, connection=None):
    rubric = rubric_snapshot(rubric)
    papers = sorted(set(paper_ids))
    with (corpus.connect() if connection is None else nullcontext(connection)) as db:
        if connection is None:
            db.execute("BEGIN IMMEDIATE")
        runs = []
        for identity in papers:
            paper = db.execute("SELECT id,page_count,parser_version FROM papers WHERE id=?", (identity,)).fetchone()
            if paper is None:
                raise MissingAssessment("A selected paper was not found.")
            scope, items = _inspect_sources(db, paper, rubric)
            snapshot = json.dumps({"rubric": rubric, "scope": scope, "items": items, "parser_version": paper["parser_version"]},
                                  ensure_ascii=False, sort_keys=True)
            run_id = fingerprint(json.dumps([identity, snapshot]).encode())
            inserted = db.execute("INSERT OR IGNORE INTO reproducibility_runs(id,paper_id,snapshot) VALUES(?,?,?)",
                                  (run_id, identity, snapshot)).rowcount
            if inserted:
                db.executemany("INSERT INTO reproducibility_sources VALUES(?,?)",
                               [(run_id, passage) for passage in sorted({
                                   item["evidence"]["passage_id"] for item in items if item["evidence"]
                               })])
            runs.append(run_id)
        return [_load(db, run_id, papers) for run_id in runs]


def _run(db, run_id, paper_ids):
    row = db.execute(
        """SELECT r.*, p.filename, p.title FROM reproducibility_runs r
           JOIN papers p ON p.id=r.paper_id WHERE r.id=?""", (run_id,),
    ).fetchone()
    if row is None or row["paper_id"] not in paper_ids:
        raise MissingAssessment("Assessment is unavailable in the selected papers.")
    return row


def _load(db, identity, paper_ids):
    result = dict(_run(db, identity, paper_ids))
    result.update(json.loads(result.pop("snapshot")))
    items = result["items"]
    claim_ids = {item["evidence"]["claim_id"] for item in items if item["evidence"] and "claim_id" in item["evidence"]}
    review_ids = {}
    if claim_ids:
        marks = ",".join("?" for _ in claim_ids)
        review_ids = {r["id"]: r["review_id"] for r in db.execute(
            f"""SELECT c.id,(SELECT max(id) FROM claim_reviews WHERE claim_id=c.id) AS review_id
                FROM scientific_claims c WHERE c.id IN ({marks})""", sorted(claim_ids),
        )}
    stale = []
    events = {}
    for event in db.execute(
        """SELECT * FROM (SELECT *,row_number() OVER (PARTITION BY dimension ORDER BY id DESC) AS revision
                          FROM reproducibility_reviews WHERE run_id=?)
           WHERE revision <= 10 ORDER BY id DESC""", (identity,),
    ):
        entry = dict(event)
        entry["evidence"] = json.loads(entry["evidence"]) if entry["evidence"] else None
        events.setdefault(entry["dimension"], []).append(entry)
    for item in items:
        history = events.get(item["key"], [])
        item["initial_assessment"] = {"state": item["state"], "evidence": item["evidence"]}
        item["review_history"] = history
        if history:
            latest = history[0]
            item.update(state=latest["state"], evidence=latest["evidence"], review_id=latest["id"])
        else:
            source = item["evidence"]
            if source and "claim_id" in source and (
                    source["claim_id"] not in review_ids or review_ids[source["claim_id"]] != source["claim_review_id"]):
                stale.append(item["key"])
                item.update(state="unverifiable", evidence=None)
    result["stale_dimensions"] = stale
    result["reporting_scores"] = summarize(items, result["rubric"])
    result["replication_plan"] = {
        "reported_details": [{"dimension": item["key"], "state": item["state"], "evidence": item["evidence"]}
                             for item in items if item["state"] in Positive],
        "clarifications": [{"dimension": item["key"], "question": item["requirement"]}
                           for item in items if item["state"] not in {"fully_reported", "not_applicable"}],
        "practical_reproducibility": "requires_access_and_execution_checks",
        "independent_reproduction": "not_assessed",
    }
    return result


def inspect(corpus, identity, paper_ids):
    with corpus.connect() as db:
        db.execute("BEGIN")
        return _load(db, identity, paper_ids)


def history(corpus, paper_ids):
    marks = ",".join("?" for _ in paper_ids)
    with corpus.connect() as db:
        return [dict(row) for row in db.execute(
            f"""SELECT r.id,r.paper_id,r.created_at,p.title,p.filename FROM reproducibility_runs r
                JOIN papers p ON p.id=r.paper_id WHERE r.paper_id IN ({marks})
                ORDER BY r.rowid DESC LIMIT 30""", paper_ids,
        )]


def review(corpus, identity, paper_ids, key, state, note, passage_id, quote):
    with corpus.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        run = _run(db, identity, paper_ids)
        item = next((item for item in json.loads(run["snapshot"])["items"] if item["key"] == key), None)
        if item is None:
            raise ValueError("This dimension is not in the assessment rubric.")
        if state == "not_applicable" and item["applicability"] == "required":
            raise ValueError("The selected rubric requires this dimension.")
        source = None
        if passage_id or quote:
            row = db.execute("SELECT * FROM passages WHERE id=? AND paper_id=?", (passage_id, run["paper_id"])).fetchone()
            if not row or not quote or quote not in row["quote"] or DIRECTIVE.search(row["quote"]):
                raise ValueError("Use an exact quotation from an eligible passage in this paper.")
            source = _source(row, quote, "human_review")
        if state in Positive and not source:
            raise ValueError("A positive assessment requires a source passage and exact quotation.")
        db.execute(
            """INSERT INTO reproducibility_reviews(run_id,dimension,state,note,passage_id,evidence)
               VALUES(?,?,?,?,?,?)""", (identity, key, state, note, passage_id, json.dumps(source) if source else None),
        )
        return _load(db, identity, paper_ids)
