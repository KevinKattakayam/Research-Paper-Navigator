"""Bounded, provenance-preserving evidence matrices over the selected corpus."""

import csv
import io
import json
from contextlib import nullcontext
from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from navigator.answers import DIRECTIVE
from navigator.claims import get_graph
from navigator.comparisons import normalize
from navigator.impact import register_matrix
from navigator.reproducibility import _load as load_reporting

CONTEXT = {
    "objectives": ("research_question", "hypothesis"),
    "methods": ("method", "protocol", "baseline"),
    "datasets": ("dataset", "dataset_version"),
    "populations": ("population", "sample_size"),
    "conditions": ("setting", "period", "assumption"),
    "architecture": ("architecture",),
    "metrics": ("metric", "metric_definition", "unit"),
    "results": ("numerical_result", "uncertainty"),
    "limitations": ("limitation",),
}
LABELS = {
    "publication": "Publication details", "objectives": "Objectives and hypotheses", "methods": "Methodology",
    "datasets": "Datasets and versions", "populations": "Study populations", "conditions": "Experimental conditions",
    "architecture": "Model architecture", "metrics": "Evaluation metrics", "results": "Reported numerical results",
    "claims": "Scientific claims", "conflicting_evidence": "Potentially conflicting passages",
    "limitations": "Reported limitations", "reproducibility": "Reproducibility reporting",
    "comparisons": "Reviewed claim relationships", "calculations": "Saved numerical calculations", "gaps": "Research gaps",
}
Dimension = Literal["publication", "objectives", "methods", "datasets", "populations", "conditions", "architecture",
                    "metrics", "results", "claims", "conflicting_evidence", "limitations", "reproducibility",
                    "comparisons", "calculations", "gaps"]
PaperID = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]
CLAIMS_PER_PAPER = 12
ITEMS_PER_CELL = 5


class MatrixRequest(BaseModel):
    paper_ids: list[PaperID] = Field(min_length=2, max_length=5)
    dimensions: list[Dimension] = Field(default_factory=lambda: list(LABELS), min_length=1, max_length=len(LABELS))
    dataset: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)] | None = None
    metric: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)] | None = None


class MatrixScopeError(LookupError):
    pass


def _citation(db, identity, paper_id, quotation=None):
    row = db.execute(
        "SELECT p.id,p.paper_id,p.page,p.bbox,p.quote,p.extraction,a.filename FROM passages p "
        "JOIN papers a ON a.id=p.paper_id WHERE p.id=? AND p.paper_id=?", (identity, paper_id),
    ).fetchone()
    if not row or (quotation is not None and quotation not in row["quote"]) or DIRECTIVE.search(row["quote"]):
        return None
    return dict(row) | {"quote": quotation if quotation is not None else row["quote"][:600],
                        "bbox": json.loads(row["bbox"])}


def _entry(text, kind, citations, **provenance):
    return {"text": text, "kind": kind, "citations": citations, "provenance": provenance}


def _matches_filter(entries, field, query):
    if query is None:
        return True
    named = [entry for entry in entries if entry["provenance"].get("field") == field]
    return any(normalize(query) in normalize(entry["text"]) for entry in (named or entries))


def _collect_claims(db, group, claim, dimensions):
    paper = claim["paper_id"]
    support, conflict = [], []
    for evidence in claim["evidence"]:
        source = _citation(db, evidence["passage_id"], paper, evidence["quotation"])
        if source:
            target = support if evidence["role"] == "supporting_candidate" else conflict
            target.append(source)
    if not support:
        return
    origin = {"claim_id": claim["id"], "claim_review": claim["review_status"], "model": claim["extraction_model"]}
    if "claims" in dimensions:
        group["claims"].append(_entry(claim["statement"], "reviewed_claim" if claim["review_status"] == "confirmed"
                                      else "extracted_claim_candidate", support[:3], **origin))
    if "conflicting_evidence" in dimensions:
        for source in conflict:
            group["conflicting_evidence"].append(_entry(source["quote"], "conflicting_candidate", [source], **origin))
    for dimension in dimensions:
        for field in claim["context"]:
            if field["kind"] not in CONTEXT.get(dimension, ()):
                continue
            text = field["exact_value"]
            citation = next((source for source in support if source["id"] == field["passage_id"] and text in source["quote"]), None)
            if citation:
                group[dimension].append(_entry(text, "reported_excerpt", [citation], field=field["kind"], **origin))


def _reporting(db, group, paper, dimensions):
    row = db.execute("SELECT id FROM reproducibility_runs WHERE paper_id=? ORDER BY rowid DESC LIMIT 1", (paper,)).fetchone()
    if not row:
        return
    report = load_reporting(db, row["id"], [paper])
    for dimension in report["items"]:
        proof = dimension["evidence"]
        source = _citation(db, proof["passage_id"], paper, proof["quote"]) if proof else None
        if not source:
            continue
        provenance = {"assessment_id": report["id"], "rubric_version": report["rubric"]["version"],
                      "review_id": dimension.get("review_id")}
        if "reproducibility" in dimensions:
            group["reproducibility"].append(_entry(f"{dimension['label']} · {dimension['state'].replace('_', ' ')}",
                                                  "reporting_assessment", [source], **provenance))
        if "architecture" in dimensions and dimension["key"] == "architecture":
            group["architecture"].append(_entry(proof["quote"], "reporting_indicator", [source], **provenance))


def _related(db, groups, included, claims, dimensions):
    marks = ",".join("?" for _ in included)
    if "comparisons" in dimensions and claims:
        ids = ",".join("?" for _ in claims)
        rows = db.execute(
            f"""SELECT r.id,r.left_id,r.right_id,r.result,v.relationship,v.id AS review_id
                FROM claim_comparisons r JOIN comparison_reviews v
                   ON v.id=(SELECT max(id) FROM comparison_reviews WHERE comparison_id=r.id)
                WHERE r.left_id IN ({ids}) AND r.right_id IN ({ids})
                   AND v.decision IN ('confirmed','corrected') ORDER BY r.id DESC LIMIT 12""", [*claims, *claims],
        ).fetchall()
        for row in rows:
            sides = [claims[row["left_id"]], claims[row["right_id"]]]
            if sides[0]["paper_id"] == sides[1]["paper_id"]:
                continue
            result = json.loads(row["result"])
            latest = {side["id"]: side["review_history"][0]["id"] if side["review_history"] else None for side in sides}
            if result.get("source_review_events") != latest:
                continue
            cited = [next((source for evidence in side["evidence"] if evidence["role"] == "supporting_candidate"
                           and (source := _citation(db, evidence["passage_id"], side["paper_id"], evidence["quotation"]))), None)
                     for side in sides]
            if all(cited):
                for side in sides:
                    groups[side["paper_id"]]["comparisons"].append(
                        _entry(row["relationship"].replace("_", " "), "reviewed_relationship", cited,
                               comparison_id=row["id"], review_id=row["review_id"]))
    if "calculations" in dimensions:
        rows = db.execute(
            f"""SELECT id,snapshot FROM numerical_runs r
                WHERE EXISTS (SELECT 1 FROM numerical_dependencies d WHERE d.run_id=r.id)
                  AND NOT EXISTS (SELECT 1 FROM numerical_dependencies d WHERE d.run_id=r.id AND d.paper_id NOT IN ({marks}))
                ORDER BY r.rowid DESC LIMIT 12""", included,
        ).fetchall()
        for row in rows:
            run = json.loads(row["snapshot"])
            revisions = run.get("compatibility", {}).get("claim_revisions", {})
            if any(identity not in claims or
                   (claims[identity]["review_history"][0]["id"] if claims[identity]["review_history"] else None) != review
                   for identity, review in revisions.items()):
                continue
            sources = [entry["source"] for entry in run["operands"]]
            if any(DIRECTIVE.search(source["quote"]) for source in sources):
                continue
            result = run["result"]
            text = f"{result['value']} {result['unit']}" if "value" in result else (
                f"{result['confidence_level_percent']}% CI [{result['lower']}, {result['upper']}] {result['unit']}")
            for paper in run["paper_ids"]:
                groups[paper]["calculations"].append(_entry(text, "deterministic_calculation", sources,
                                                            calculation_id=row["id"], formula=run["formula"]))
    if "gaps" in dimensions and claims:
        ids = ",".join("?" for _ in claims)
        rows = db.execute(
            f"""SELECT g.*, (SELECT decision FROM gap_reviews WHERE gap_id=g.id ORDER BY id DESC LIMIT 1) AS review
                FROM research_gaps g WHERE g.claim_id IN ({ids})
                AND NOT EXISTS (SELECT 1 FROM research_gap_scope s WHERE s.gap_id=g.id AND s.paper_id NOT IN ({marks}))
                ORDER BY g.rowid DESC LIMIT 12""", [*claims, *included],
        ).fetchall()
        for row in rows:
            paper = claims[row["claim_id"]]["paper_id"]
            hypothesis = json.loads(row["hypothesis"])
            cited = _citation(db, row["passage_id"], paper, hypothesis["reported_wording"])
            if cited and row["review"] != "reject":
                groups[paper]["gaps"].append(_entry(hypothesis["research_question"], "corpus_gap_hypothesis", [cited],
                                                    gap_id=row["id"], human_review=row["review"] or "not_reviewed"))


def build_matrix(corpus, request, *, publish=False, connection=None):
    scope = list(dict.fromkeys(request.paper_ids))
    if len(scope) < 2:
        raise MatrixScopeError("Select at least two different papers.")
    dimensions = list(dict.fromkeys(request.dimensions))
    claim_dimensions = set(dimensions) | {"datasets", "metrics"}
    filters = {"dataset": request.dataset, "metric": request.metric}
    available = {}
    groups = {}
    indexed = {}
    sampled = {}
    filtered_out = []
    with (corpus.connect() if connection is None else nullcontext(connection)) as db:
        if connection is None:
            db.execute("BEGIN IMMEDIATE" if publish else "BEGIN")
        for identity in scope:
            paper = db.execute("SELECT id,filename,title,authors,page_count FROM papers WHERE id=?", (identity,)).fetchone()
            if not paper:
                raise MatrixScopeError("A selected paper was not found.")
            graph = get_graph(corpus, [identity], None, CLAIMS_PER_PAPER, 0, connection=db)
            claims = [claim for claim in graph["claims"] if claim["review_status"] != "rejected"]
            sampled[identity] = {"claim_candidates_examined": len(graph["claims"]), "claim_limit_reached": graph["has_more"]}
            groups[identity] = {key: [] for key in LABELS}
            for claim in claims:
                _collect_claims(db, groups[identity], claim, claim_dimensions)
            if (not _matches_filter(groups[identity]["datasets"], "dataset", request.dataset)
                    or not _matches_filter(groups[identity]["metrics"], "metric", request.metric)):
                filtered_out.append(identity)
                continue
            available[identity] = dict(paper)
            indexed.update({claim["id"]: claim for claim in claims})
            if "publication" in dimensions:
                group = groups[identity]["publication"]
                for label, value in (("Title", paper["title"]), ("Authors", paper["authors"]), ("Publication date", None)):
                    if value:
                        group.append(_entry(f"{label}: {value}", "document_metadata", [],
                                            paper_id=identity, field=label, source="imported_pdf_metadata"))
                    else:
                        group.append(_entry(f"{label} unavailable", "unavailable", [], paper_id=identity, field=label))
            if {"reproducibility", "architecture"} & set(dimensions):
                _reporting(db, groups[identity], identity, dimensions)
        if available:
            _related(db, groups, list(available), indexed, dimensions)
        rows = []
        for key in dimensions:
            cells = []
            for identity in available:
                unique = {(entry["text"], tuple(item["id"] for item in entry["citations"])): entry
                           for entry in groups[identity][key] }
                entries = list(unique.values())
                cells.append({"paper_id": identity, "state": "available" if any(item["kind"] != "unavailable" for item in entries)
                              else "unavailable", "entries": entries[:ITEMS_PER_CELL], "truncated": len(entries) > ITEMS_PER_CELL})
            rows.append({"key": key, "label": LABELS[key], "cells": cells})
        matrix = {"version": "evidence-matrix-v1", "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
                "scope": scope, "filters": filters, "filtered_out": filtered_out, "papers": list(available.values()),
                "sampled": sampled, "rows": rows,
                "interpretation": "Findings describe the selected papers. Unavailable cells reflect the sampled evidence."}
        if publish and available:
            matrix["id"] = register_matrix(db, matrix)
        return matrix



def csv_report(matrix):
    stream = io.StringIO()
    writer = csv.writer(stream)
    writer.writerow(["dimension", "paper_id", "state", "evidence_type", "text", "citation_ids", "generated_at"])
    for row in matrix["rows"]:
        for cell in row["cells"]:
            for entry in cell["entries"] or [{"text": "", "kind": "unavailable", "citations": []}]:
                text = entry["text"]
                if text.lstrip().startswith(("=", "+", "-", "@")) or text.startswith(("\t", "\n", "\r")):
                    text = "'" + text
                writer.writerow([row["label"], cell["paper_id"], cell["state"], entry["kind"], text,
                                 " ".join(source["id"] for source in entry["citations"]), matrix["generated_at"]])
    return stream.getvalue()
