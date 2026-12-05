"""Hosted, source-bounded experiment plans built with the original design checklist."""

from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from navigator.experiment import Labels, REQUIRED, SUGGESTIONS, VERSION, _checklist

PaperID = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]
Text = Annotated[str, StringConstraints(strip_whitespace=True, max_length=900)]


class CloudPlanCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    paper_ids: list[PaperID] = Field(min_length=1, max_length=4)
    gap_id: UUID | None = None
    previous_id: UUID | None = None
    fields: dict[str, Text] = Field(default_factory=dict, max_length=len(Labels))
    premise_ids: list[str] = Field(default_factory=list, max_length=8)

    @model_validator(mode="after")
    def valid_design(self):
        if (len(set(self.paper_ids)) != len(self.paper_ids)
                or len(set(self.premise_ids)) != len(self.premise_ids)
                or self.fields.keys() - Labels.keys()
                or self.gap_id and self.previous_id
                or not (self.gap_id or self.previous_id or self.fields.get("question"))):
            raise ValueError("Choose a reviewed gap, a revision, or a research question with valid fields.")
        return self


class CloudPlanReview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: str = Field(pattern="^(approve_design|changes_requested|reject_design)$")
    note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=800)]


def build_cloud_plan(data: CloudPlanCreate, gap: dict | None, previous: dict | None, sources: list) -> dict:
    """Rehydrate a revision without treating suggestions as validated methods or outcomes."""
    source_rows = {row.id: row for row in sources}
    if len(source_rows) != len(sources) or not sources or any(
            row.provenance != "server_verified" or row.kind != "text" or row.paper_id not in data.paper_ids
            for row in sources):
        raise ValueError("Select current, verified premise passages from the chosen papers.")
    if previous is not None:
        snapshot = previous["snapshot"]
        if snapshot["paper_ids"] != data.paper_ids or any(identity not in source_rows for identity in snapshot["source_ids"]):
            raise ValueError("A revision must preserve the original paper scope and current premises.")
        origin = dict(snapshot["origin"])
        fields = dict(snapshot["fields"])
        if origin["kind"] == "reviewed_gap":
            if (gap is None or gap["id"] != origin["gap_id"] or gap["scope"] != data.paper_ids
                    or not gap["reviews"] or gap["reviews"][0]["decision"] not in
                    {"approve_within_scope", "narrow_scope"} or gap["citation_id"] not in source_rows):
                raise ValueError("Review the current source gap before revising this plan.")
            origin["review_count"] = len(gap["reviews"])
    elif gap is not None:
        if (gap["scope"] != data.paper_ids or not gap["reviews"]
                or gap["reviews"][0]["decision"] not in {"approve_within_scope", "narrow_scope"}
                or gap["citation_id"] not in source_rows):
            raise ValueError("Review the source gap and include its exact passage before planning.")
        origin = {"kind": "reviewed_gap", "gap_id": gap["id"], "claim_id": gap["claim_id"],
                  "source_id": gap["citation_id"], "review_count": len(gap["reviews"]),
                  "stamp": {"revision": "reviewed"}}
        fields = {
            "question": {"text": gap["proposal"]["research_question"], "kind": "evidence_derived_suggestion"},
            "problem": {"text": gap["proposal"]["hypothesis"], "kind": "evidence_derived_suggestion"},
        }
    else:
        origin = {"kind": "researcher_question"}
        fields = {}
    for key, value in data.fields.items():
        if value:
            fields[key] = {"text": value, "kind": "researcher_authored"}
        else:
            fields.pop(key, None)
    if not fields.get("question"):
        raise ValueError("Specify a testable research question.")
    citations = [{"id": row.id, "paper_id": row.paper_id, "page": row.page,
                  "bbox": row.bbox, "section": row.section, "quote": row.quote[:700]}
                 for row in sources]
    checklist = _checklist(fields, citations, [], origin)
    return {"version": VERSION, "paper_ids": data.paper_ids, "origin": origin,
            "previous_id": str(data.previous_id) if data.previous_id else None,
            "fields": fields, "premises": citations, "source_ids": [item["id"] for item in citations],
            "checklist": checklist,
            "suggestions": [item | {"kind": "unverified_design_suggestion"} for item in SUGGESTIONS],
            "required_fields": list(REQUIRED),
            "limitations": ["This is a proposed experiment, not an executed study or verified result.",
                            "Dataset access, study feasibility, ethical constraints and causal assumptions require independent validation."]}
