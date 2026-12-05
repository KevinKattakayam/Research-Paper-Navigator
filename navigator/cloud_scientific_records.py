"""Shared scientific artifact persistence contract and hosted gap proposal adapter."""

from typing import Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from navigator.answers import DIRECTIVE
from navigator.gaps import ALGORITHM, propose_from_source
from navigator.gaps import matching_terms
from navigator.impact import EDGE_BUDGET, NODE_BUDGET


class ScientificRecordStore(Protocol):
    """Workspace-scoped artifact operations reusable by later scientific modules."""

    def scientific_records(self, actor, workspace: UUID, operation: str, options: dict): ...


class GapCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    claim_id: UUID
    paper_ids: list[str] = Field(min_length=1, max_length=4)


class GapReview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: str = Field(pattern="^(approve_within_scope|reject|narrow_scope|needs_review)$")
    note: str = Field(min_length=1, max_length=600)


class GapScreen(BaseModel):
    model_config = ConfigDict(extra="forbid")
    verdict: str = Field(pattern="^(direct_counterexample|partial_counterexample|related_but_different|insufficient_information|requires_full_text_review|not_relevant)$")
    note: str = Field(min_length=1, max_length=600)


def challenge_passages(rows, source_id: str, domain_terms: list[str]) -> list[dict]:
    """Rank exact stored passages as candidates; never assign a contradiction verdict."""
    ranked = []
    seen = set()
    for row in rows:
        if (row.id in seen or row.id == source_id or row.provenance != "server_verified"
                or row.kind != "text" or DIRECTIVE.search(row.quote)):
            continue
        seen.add(row.id)
        overlap = matching_terms(row.quote, domain_terms)
        if overlap:
            ranked.append((len(overlap), row.id, {"citation_id": row.id, "matched_terms": overlap,
                                                "screening_hint": "requires_full_text_review"}))
    return [candidate for _, _, candidate in sorted(ranked, key=lambda item: (-item[0], item[1]))[:8]]


def gap_evidence_dependencies(gaps: list[dict], runs: list[dict], claims: list[dict]) -> dict:
    """Project persisted gap provenance into the original bounded impact graph shape.

    All three inputs must come from the same authenticated workspace. An absent source
    is surfaced as missing rather than silently replaced with a plausible citation.
    """
    claim_ids = {row["id"] for row in claims}
    nodes: dict[str, dict] = {}
    edges: list[dict] = []

    def node(kind: str, identity: str, **details):
        key = f"{kind}:{identity}"
        nodes.setdefault(key, {"id": key, "kind": kind, **details})
        return key

    def link(child: str, parent: str, role: str):
        edges.append({"child": child, "parent": parent, "role": role})

    for gap in gaps[:40]:
        source = gap.get("source") or {}
        paper = source.get("paper_id")
        citation = gap.get("citation_id")
        if not paper or not citation:
            continue
        gap_node = node("gap", gap["id"], status="source_available")
        source_node = node("passage", citation, citation_id=citation, page=source.get("page"))
        link(gap_node, source_node, "reported_limitation_or_future_work")
        link(source_node, node("paper", paper), "source_paper")
        claim_id = gap.get("claim_id")
        if claim_id:
            claim_node = node("claim", claim_id, status="available" if claim_id in claim_ids else "missing")
            link(gap_node, claim_node, "source_claim")
            if claim_id in claim_ids:
                link(claim_node, source_node, "cited_evidence")
    for run in runs[:240]:
        gap_id = run.get("gap_id")
        if f"gap:{gap_id}" not in nodes:
            continue
        run_node = node("challenge_run", run["id"], status=run.get("status"))
        link(run_node, f"gap:{gap_id}", "challenges_gap")
        for candidate in run.get("candidates", [])[:8]:
            source = candidate.get("source") or {}
            citation = candidate.get("citation_id")
            if not citation or not source.get("paper_id"):
                continue
            candidate_node = node("challenge_candidate", candidate["id"],
                                  verdict=(candidate.get("screenings") or [{}])[0].get("verdict")
                                  or "requires_full_text_review")
            passage_node = node("passage", citation, citation_id=citation, page=source.get("page"))
            link(candidate_node, run_node, "found_in_run")
            link(candidate_node, passage_node, "exact_candidate_evidence")
            link(passage_node, node("paper", source["paper_id"]), "source_paper")
    kept = list(nodes.values())[:NODE_BUDGET]
    kept_ids = {item["id"] for item in kept}
    visible_edges = [edge for edge in edges if edge["child"] in kept_ids and edge["parent"] in kept_ids]
    return {"version": "gap-dependency-v1", "nodes": kept,
            "edges": visible_edges[:EDGE_BUDGET],
            "truncated": len(nodes) > NODE_BUDGET or len(visible_edges) > EDGE_BUDGET,
            "limitation": "This lineage covers saved gap hypotheses and private-paper challenges only."}


def cloud_gap_proposal(node: dict, source, scope: list[str]) -> dict | None:
    """Reuse the original gap algorithm on a verified hosted claim and citation."""
    if (source is None or source.provenance != "server_verified" or source.id != node.get("citation_id")
            or source.paper_id not in scope or DIRECTIVE.search(source.quote)
            or any(review.get("decision") == "rejected" for review in node.get("reviews", [])[:1])):
        return None
    context = node.get("context") or {}
    values = [{"kind": kind, "exact_value": value, "passage_id": source.id}
              for kind, value in context.items() if isinstance(value, str) and value in source.quote]
    chosen = next((item for item in values if item["kind"] in {"limitation", "future_work"}
                   and not DIRECTIVE.search(item["exact_value"])), None)
    if chosen is None:
        return None
    claim = {"statement": node["statement"], "context": values}
    proposal = propose_from_source(claim, chosen, {"quotation": source.quote})
    return {"algorithm": ALGORITHM, "claim_id": node["id"], "citation_id": source.id,
            "scope": sorted(set(scope)), "proposal": proposal} if proposal else None
