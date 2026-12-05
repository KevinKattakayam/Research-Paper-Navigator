"""Private-corpus scientific stress lanes based on the original deterministic engine."""

import re
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from navigator.answers import DIRECTIVE
from navigator.stress import LANES, MAX_PER_LANE, VERSION, Decision, _tokens

PaperID = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]


class CloudStressCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    claim_id: UUID
    paper_ids: list[PaperID] = Field(min_length=1, max_length=4)

    @model_validator(mode="after")
    def unique_scope(self):
        if len(set(self.paper_ids)) != len(self.paper_ids):
            raise ValueError("Select each paper only once.")
        return self


class CloudStressReview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    outcome: Decision
    note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=800)]
    evidence_ids: list[str] = Field(default_factory=list, max_length=8)


def stress_lane_candidates(claim: dict, anchor, sources: list) -> dict:
    """Find topical exact passages; lane membership remains a search signal only."""
    tokens = _tokens(claim["statement"])
    results = {}
    cited = {anchor.id}
    for lane, default_cues in LANES.items():
        cues = default_cues
        if lane == "conflict" and {"decreased", "declined", "reduced"}.intersection(tokens):
            cues = ("increased", "rose", "improved", *default_cues[1:])
        ranked = []
        for row in sources:
            if (row.id == anchor.id or row.provenance != "server_verified" or row.kind != "text"
                    or DIRECTIVE.search(row.quote)):
                continue
            text = row.quote.casefold()
            matched = [token for token in tokens if re.search(r"(?<!\w)" + re.escape(token) + r"(?!\w)", text)]
            if len(matched) < min(2, max(1, len(tokens) // 4)):
                continue
            cues_found = [cue for cue in cues if re.search(r"(?<!\w)" + re.escape(cue) + r"(?!\w)", text)]
            if cues and not cues_found:
                continue
            score = len(matched) + (2 if row.paper_id != anchor.paper_id else 0)
            score += bool(re.search(r"result|discussion|limitation|evaluation", row.section or "", re.I))
            ranked.append((score, row.id, row, matched, cues_found))
        candidates = []
        for _, _, row, matched, cues_found in sorted(ranked, key=lambda item: (-item[0], item[1]))[:MAX_PER_LANE]:
            cited.add(row.id)
            candidates.append({"citation_id": row.id, "paper_id": row.paper_id, "page": row.page,
                               "bbox": row.bbox, "section": row.section, "quote": row.quote[:900],
                               "matched_terms": matched, "lane_cues": cues_found,
                               "status": "candidate_requires_researcher_review"})
        results[lane] = candidates
    return {"version": VERSION, "claim_id": claim["id"], "conclusion": claim["statement"],
            "anchor": {"citation_id": anchor.id, "paper_id": anchor.paper_id,
                       "page": anchor.page, "bbox": anchor.bbox, "quote": anchor.quote[:900]},
            "lanes": results, "source_ids": sorted(cited), "retrieval": "selected_private_paper_exact_text",
            "interpretation": "Lane matches are possible evidence, not verified support or contradiction. Study context, methodology and full text require researcher review. An empty lane does not prove the absence of evidence."}
