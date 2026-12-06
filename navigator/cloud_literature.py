"""Workspace literature review contracts using the original protocol and screening vocabulary."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from navigator.literature import Decision, Protocol, Stage

PaperID = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]
PassageID = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}\.[0-9]{1,6}\.[1-9][0-9]{0,5}$")]
Note = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1200)]


class CloudReviewCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    protocol: Protocol
    paper_ids: list[PaperID] = Field(min_length=1, max_length=20)

    @model_validator(mode="after")
    def unique_papers(self):
        if len(set(self.paper_ids)) != len(self.paper_ids):
            raise ValueError("Select each source paper once.")
        return self


class CloudReviewRevision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_revision: int = Field(ge=1, le=20)
    protocol: Protocol


class CloudReviewScreen(BaseModel):
    model_config = ConfigDict(extra="forbid")
    paper_id: PaperID
    stage: Stage
    decision: Decision
    reason: Note
    citation_id: PassageID | None = None
    duplicate_of: PaperID | None = None

    @model_validator(mode="after")
    def valid_decision(self):
        if self.decision == "duplicate" and (self.duplicate_of is None or self.duplicate_of == self.paper_id):
            raise ValueError("Identify the other paper for a duplicate decision.")
        if self.decision != "duplicate" and self.duplicate_of is not None:
            raise ValueError("A duplicate target requires a duplicate decision.")
        if self.stage == "full_text" and self.decision == "included" and self.citation_id is None:
            raise ValueError("Include exact full-text evidence before final inclusion.")
        return self


class CloudReviewExtract(BaseModel):
    model_config = ConfigDict(extra="forbid")
    paper_id: PaperID
    field: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
    state: Literal["reported", "unavailable"]
    citation_id: PassageID | None = None
    quote: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1200)] | None = None
    quality: Literal["low", "moderate", "high", "unclear"] = "unclear"
    quality_note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=600)] = ""

    @model_validator(mode="after")
    def exact_reported_source(self):
        if self.state == "reported" and (not self.citation_id or not self.quote):
            raise ValueError("Reported evidence requires an exact citation and quotation.")
        if self.state == "unavailable" and (self.citation_id or self.quote):
            raise ValueError("Unavailable reporting cannot contain a fabricated citation.")
        return self


def suspected_duplicates(papers):
    """Flag shared file hashes or normalized DOIs without auto-excluding studies."""
    seen = {}
    result = {}
    for paper in papers:
        keys = [paper.id]
        if paper.doi:
            keys.append("doi:" + paper.doi.strip().casefold().removeprefix("https://doi.org/"))
        match = next((seen[key] for key in keys if key in seen), None)
        if match:
            result[paper.id] = match
        for key in keys:
            seen.setdefault(key, paper.id)
    return result


def review_progress(review):
    latest = _latest_screenings(review)
    counts = {name: 0 for name in ("awaiting_screening", "included", "excluded", "duplicate",
                                  "requires_full_text", "unresolved")}
    for paper in review["papers"]:
        decision = latest.get(paper["id"], {}).get("decision", "awaiting_screening")
        counts[decision] += 1
    return counts


def review_synthesis(review):
    """Describe reviewed included studies and exact extractions; never infer pooled effects."""
    latest = _latest_screenings(review)
    included = [paper for paper in review["papers"] if latest.get(paper["id"], {}).get("decision") == "included"]
    extractions = [row for row in review.get("extractions", []) if row["paper_id"] in {p["id"] for p in included}]
    citations = list(dict.fromkeys([row["citation_id"] for row in extractions if row.get("citation_id")]
                                    + [latest[p["id"]]["citation_id"] for p in included
                                       if latest[p["id"]].get("citation_id")]))
    return {"protocol_revision": review["revision"], "question": review["protocol"]["questions"],
            "progress": review_progress(review), "included_papers": included,
            "reported_extractions": [row for row in extractions if row["state"] == "reported"],
            "unavailable_extractions": [row for row in extractions if row["state"] == "unavailable"],
            "citation_ids": citations,
            "limitations": ["Only selected workspace papers were screened; this is not an exhaustive literature search.",
                            "Screening and quality labels are researcher judgments.",
                            "No pooled effect or independent scientific verification was calculated."]}


def _latest_screenings(review):
    """Stored decisions arrive newest first; preserve the first decision per paper."""
    latest = {}
    for row in review.get("screenings", []):
        latest.setdefault(row["paper_id"], row)
    return latest
