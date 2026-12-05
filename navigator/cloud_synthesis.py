"""Bounded hosted evidence matrix using the original scientific synthesis vocabulary."""

import re
from collections import defaultdict
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from navigator.answers import DIRECTIVE
from navigator.cloud_claims import claim_for_comparison, compare_cloud_claims
from navigator.comparisons import propose_candidates
from navigator.synthesis import CONTEXT, ITEMS_PER_CELL, LABELS, _entry

PaperID = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]
DIMENSIONS = ("objectives", "methods", "datasets", "architecture", "metrics", "results", "limitations", "claims")
SECTION_CUES = {
    "objectives": re.compile(r"abstract|introduct|objective|research question", re.I),
    "methods": re.compile(r"method|approach|implementation|protocol", re.I),
    "datasets": re.compile(r"data|experiment|evaluation", re.I),
    "architecture": re.compile(r"architect|system|design|implementation", re.I),
    "metrics": re.compile(r"metric|measure|evaluation|experiment", re.I),
    "results": re.compile(r"result|finding|evaluation|experiment", re.I),
    "limitations": re.compile(r"limitation|discussion|future|conclusion", re.I),
}
TEXT_CUES = {
    "objectives": re.compile(r"\b(?:aim|objective|propose|investigate|study)\b", re.I),
    "methods": re.compile(r"\b(?:method|algorithm|protocol|training|implementation)\b", re.I),
    "datasets": re.compile(r"\b(?:dataset|corpus|benchmark|sample|participants)\b", re.I),
    "architecture": re.compile(r"\b(?:architecture|module|pipeline|component|system)\b", re.I),
    "metrics": re.compile(r"\b(?:metric|accuracy|precision|recall|latency|error rate)\b", re.I),
    "results": re.compile(r"\b(?:results?|improv\w*|outperform\w*|increas\w*|decreas\w*|reduc\w*)\b", re.I),
    "limitations": re.compile(r"\b(?:limitation|limited|future work|cannot|unable)\b", re.I),
}


class SynthesisCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    paper_ids: list[PaperID] = Field(min_length=2, max_length=4)
    dimensions: list[str] = Field(default_factory=lambda: list(DIMENSIONS), min_length=1, max_length=len(DIMENSIONS))

    @model_validator(mode="after")
    def valid_selection(self):
        if (len(set(self.paper_ids)) != len(self.paper_ids)
                or any(item not in DIMENSIONS for item in self.dimensions)
                or len(set(self.dimensions)) != len(self.dimensions)):
            raise ValueError("Select distinct verified papers and supported dimensions.")
        return self


class SynthesisReview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: str = Field(pattern="^(confirmed_within_scope|needs_review|reject)$")
    note: str = Field(min_length=1, max_length=600)


def _citation(row):
    return {"id": row.id, "paper_id": row.paper_id, "page": row.page, "bbox": row.bbox,
            "section": row.section, "quote": row.quote[:600]}


def build_cloud_synthesis(papers, passages, graph, dimensions):
    """Build a source-bounded matrix; comparison language comes from context-v1."""
    selected = {paper.id: paper for paper in papers}
    nodes = [node for node in graph["claims"] if node["paper_id"] in selected
             and (not node.get("reviews") or node["reviews"][0]["decision"] != "rejected")]
    by_citation = {row.id: row for rows in passages.values() for row in rows
                   if row.provenance == "server_verified" and row.kind == "text"
                   and not DIRECTIVE.search(row.quote)}
    cells = defaultdict(lambda: defaultdict(list))
    used = set()
    for node in nodes:
        source = by_citation.get(node["citation_id"])
        if source is None or node["statement"] not in source.quote:
            continue
        citation = _citation(source)
        if "claims" in dimensions:
            cells["claims"][source.paper_id].append(_entry(node["statement"], "reviewed_claim" if
                node.get("reviews") and node["reviews"][0]["decision"] == "confirmed" else
                "claim_candidate", [citation], claim_id=node["id"]))
        for dimension in dimensions:
            for field, value in node.get("context", {}).items():
                if field in CONTEXT.get(dimension, ()) and value in source.quote:
                    cells[dimension][source.paper_id].append(_entry(value, "reported_excerpt", [citation],
                                                                   claim_id=node["id"], field=field))
    for paper_id, rows in passages.items():
        for dimension in dimensions:
            if dimension == "claims":
                continue
            ranked = sorted((row for row in rows if row.id in by_citation
                             and len(row.quote.strip()) >= 50
                             and TEXT_CUES[dimension].search(row.quote)),
                            key=lambda row: (not bool(SECTION_CUES[dimension].search(row.section or "")),
                                             row.page, row.id))
            for row in ranked:
                if len(cells[dimension][paper_id]) >= ITEMS_PER_CELL:
                    break
                if (dimension, row.id) in used:
                    continue
                used.add((dimension, row.id))
                cells[dimension][paper_id].append(_entry(row.quote[:350], "reported_passage_candidate",
                                                        [_citation(row)], section=row.section))
    matrix = []
    citations = set()
    for dimension in dimensions:
        row_cells = []
        for paper_id in selected:
            entries = cells[dimension][paper_id][:ITEMS_PER_CELL]
            citations.update(source["id"] for entry in entries for source in entry["citations"])
            row_cells.append({"paper_id": paper_id, "state": "available" if entries else "unavailable",
                              "entries": entries})
        matrix.append({"key": dimension, "label": LABELS[dimension], "cells": row_cells})
    comparison_inputs = []
    for node in nodes:
        source = by_citation.get(node["citation_id"])
        if source and node["statement"] in source.quote:
            comparison_inputs.append(claim_for_comparison(node, source) |
                                     {"paper_id": source.paper_id})
    chosen, considered = propose_candidates(comparison_inputs, graph.get("edges", []), 8)
    nodes_by_id = {node["id"]: node for node in nodes}
    comparisons = []
    for pair in chosen:
        left, right = (nodes_by_id[pair[key]] for key in ("left_id", "right_id"))
        left_source, right_source = (by_citation[node["citation_id"]] for node in (left, right))
        result = compare_cloud_claims(((left, left_source), (right, right_source)))
        citations.update((left_source.id, right_source.id))
        comparisons.append({"left_id": left["id"], "right_id": right["id"], "result": result,
                            "signals": pair["signals"]})
    return {"version": "evidence-matrix-v1", "scope": list(selected),
            "papers": [{"id": paper.id, "title": paper.title or paper.filename,
                        "authors": paper.authors, "doi": paper.doi} for paper in papers],
            "rows": matrix, "comparisons": comparisons,
            "sampled": {"claims": len(nodes), "candidate_pairs_considered": considered,
                        "comparison_limit": 8},
            "source_ids": sorted(citations),
            "interpretation": "This matrix describes selected papers and sampled exact passages. A candidate excerpt is not a verified scientific finding. Missing cells do not prove absence; literal context comparisons do not establish validity or contradiction."}
