"""Shared scientific artifact persistence contract and hosted gap proposal adapter."""

from typing import Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from navigator.answers import DIRECTIVE
from navigator.gaps import ALGORITHM, propose_from_source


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
