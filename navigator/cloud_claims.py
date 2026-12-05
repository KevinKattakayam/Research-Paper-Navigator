"""Extractive claim candidates and literal scientific compatibility for private PDFs."""

import re
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StringConstraints, model_validator

from navigator.claims import ContextKind, Relationship, ReviewDecision
from navigator.comparisons import ALGORITHM, ComparisonDecision, compatibility
from navigator.evidence_text import DIRECTIVE, reported_numbers

ExactContext = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
Note = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=600)]
CLAIM_CUES = re.compile(r"\b(?:we (?:find|show|demonstrate|propose|introduce|observe|report)|"
                        r"(?:results?|experiments?) (?:show|indicate|suggest)|"
                        r"increas\w*|reduc\w*|outperform\w*|limitation|significant\w*)\b", re.I)
EXCLUDED = re.compile(r"references|bibliography|works cited|acknowledg", re.I)
SENTENCES = re.compile(r"(?<=[.!?])\s+(?=[A-Z])|\n\s*\n")


class CloudClaimSave(BaseModel):
    model_config = ConfigDict(extra="forbid")
    citation_id: str = Field(min_length=68, max_length=80)
    statement: Annotated[str, StringConstraints(strip_whitespace=True, min_length=30, max_length=700)]
    context: dict[ContextKind, ExactContext] = Field(default_factory=dict, max_length=18)


class CloudClaimReview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: ReviewDecision
    note: Note


class CloudClaimEdge(BaseModel):
    model_config = ConfigDict(extra="forbid")
    relationship: Relationship
    note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=12, max_length=600)]


class CloudClaimPair(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_id: UUID
    target_id: UUID


class CloudComparisonReview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: ComparisonDecision
    note: Note


class CloudSemanticAssessment(CloudClaimPair):
    allow_external: StrictBool
    external_provider: Literal["groq", "gemini"]


class CloudSemanticReview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["confirmed_within_scope", "needs_review", "rejected"]
    note: Note


class CloudClaimChallengeSearch(BaseModel):
    """Search only selected private papers for candidate counterevidence."""

    model_config = ConfigDict(extra="forbid")
    claim_id: UUID
    paper_ids: list[Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]] = Field(min_length=1, max_length=4)

    @model_validator(mode="after")
    def unique_papers(self):
        if len(set(self.paper_ids)) != len(self.paper_ids):
            raise ValueError("Select each paper only once.")
        return self


def claim_candidates(sources):
    """Rank verbatim scientific statement candidates with section diversity."""
    candidates = []
    for source in sources:
        if (source.provenance != "server_verified" or source.kind != "text"
                or EXCLUDED.search(source.section or "") or DIRECTIVE.search(source.quote)):
            continue
        for sentence in SENTENCES.split(source.quote):
            statement = sentence.strip()
            if not 40 <= len(statement) <= 700 or not CLAIM_CUES.search(statement):
                continue
            score = 2 * bool(re.search(r"abstract|result|evaluation|discussion", source.section or "", re.I))
            score += bool(reported_numbers(statement))
            candidates.append((score, {
                "citation_id": source.id, "paper_id": source.paper_id, "page": source.page,
                "section": source.section, "statement": statement,
            }))
            break
    ordered = [row for _, row in sorted(candidates, key=lambda item: (-item[0], item[1]["page"]))]
    unique = {}
    for row in ordered:
        unique.setdefault((row["section"], row["page"]), row)
    return list(unique.values())[:12]


def claim_for_comparison(node, source):
    context = [{"kind": kind, "exact_value": value, "passage_id": source.id}
               for kind, value in node["context"].items()]
    return {"id": node["id"], "statement": node["statement"], "context": context,
            "review_status": node["reviews"][0]["decision"] if node["reviews"] else "needs_review",
            "evidence": [{"passage_id": source.id, "page": source.page, "quotation": source.quote,
                          "role": "supporting_candidate", "extraction": "native"}]}


def compare_cloud_claims(pairs):
    left, right = (claim_for_comparison(node, source) for node, source in pairs)
    report = compatibility(left, right)
    return {key: report[key] for key in (
        "compatibility_state", "relationship", "explanation", "required_information", "numeric", "limitation",
        "findings", "missing_information", "judgment", "verification_status",
    )} | {"algorithm": ALGORITHM,
         "left_citation_id": left["evidence"][0]["passage_id"],
         "right_citation_id": right["evidence"][0]["passage_id"]}
