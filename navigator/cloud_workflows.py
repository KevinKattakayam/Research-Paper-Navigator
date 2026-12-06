"""Bounded, researcher-led hosted workflow over existing scientific artifacts.

Each checkpoint is an existing workspace artifact with current, exact evidence. The
workflow runs deterministically and makes no provider or OCR request.
"""
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from navigator.answers import DIRECTIVE
from navigator.workflows import VERSION as LOCAL_WORKFLOW_VERSION

PaperID = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]
Stage = Literal["claim", "gap", "challenge", "synthesis", "stress", "experiment"]
ORDER: tuple[Stage, ...] = ("claim", "gap", "challenge", "synthesis", "stress", "experiment")
DEPENDENCIES = {"claim": (), "gap": ("claim",), "challenge": ("gap",),
                "synthesis": ("claim", "challenge"), "stress": ("claim", "synthesis"),
                "experiment": ("gap", "stress")}
OPERATIONS = {"claim": "list", "gap": "list_gaps", "challenge": "list_challenges",
              "synthesis": "list_syntheses", "stress": "list_stress", "experiment": "list_plans"}
LIST_KEYS = {"claim": "claims"}


class WorkflowCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=160)]
    objective: Annotated[str, StringConstraints(strip_whitespace=True, min_length=6, max_length=450)]
    paper_ids: list[PaperID] = Field(min_length=1, max_length=4)

    @model_validator(mode="after")
    def unique_scope(self):
        if len(set(self.paper_ids)) != len(self.paper_ids) or DIRECTIVE.search(self.objective):
            raise ValueError("Select each paper once and use a research objective without instructions.")
        return self


class Checkpoint(BaseModel):
    model_config = ConfigDict(extra="forbid")
    stage: Stage
    artifact_id: UUID
    expected_revision: int = Field(ge=0, le=60)


class WorkflowDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    stage: Stage
    decision: Literal["approve", "request_changes"]
    note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=600)]
    expected_revision: int = Field(ge=0, le=60)


def visible_steps(workflow: dict) -> list[dict]:
    """Project persisted checkpoints into the original ordered workflow vocabulary."""
    steps = {row["stage"]: row for row in workflow.get("steps", [])}
    result = []
    for stage in ORDER:
        row = steps.get(stage) or {}
        dependencies = DEPENDENCIES[stage]
        ready = all(steps.get(dep, {}).get("decision") == "approve" for dep in dependencies)
        result.append({"id": stage, "depends_on": dependencies,
                       "state": row.get("state", "ready" if ready else "blocked"),
                       "artifact_id": row.get("artifact_id"), "citation_ids": row.get("source_ids", []),
                       "decision": row.get("decision"), "attempts": row.get("attempts", 0),
                       "ready": ready})
    return result


def artifact_sources(stage: Stage, artifact: dict, scope: list[str]) -> list[str]:
    """Read evidence links from the actual saved artifact, not from a client payload."""
    if stage == "claim":
        if artifact.get("paper_id") not in scope:
            raise ValueError("Claim paper is outside the workflow scope.")
        sources = [artifact.get("citation_id")]
    elif stage == "gap":
        if not set(artifact.get("scope") or []).issubset(scope):
            raise ValueError("Gap scope is outside the workflow scope.")
        sources = [artifact.get("citation_id")]
    elif stage == "challenge":
        sources = [row.get("citation_id") for row in artifact.get("candidates", [])]
        if not sources:
            raise ValueError("Challenge has no saved candidate evidence.")
    else:
        if not set(artifact.get("scope") or []).issubset(scope):
            raise ValueError("Artifact scope is outside the workflow scope.")
        sources = artifact.get("source_ids") or []
    result = list(dict.fromkeys(sources))
    if not result or len(result) > 160 or any(not isinstance(item, str) for item in result):
        raise ValueError("Checkpoint requires bounded exact source links.")
    return result


def definition(data: WorkflowCreate) -> dict:
    return {"version": LOCAL_WORKFLOW_VERSION, "title": data.title, "objective": data.objective,
            "paper_ids": sorted(data.paper_ids),
            "operations": [{"id": stage, "depends_on": list(DEPENDENCIES[stage])} for stage in ORDER],
            "max_attempts": 3, "external_requests": 0}
