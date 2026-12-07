"""Extractive claim candidates and literal scientific compatibility for private PDFs."""

import re
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StringConstraints, model_validator

from navigator.claims import ContextKind, Relationship, ReviewDecision
from navigator.comparisons import ALGORITHM, ComparisonDecision, compatibility
from navigator.evidence_text import DIRECTIVE, reported_numbers
from navigator.table_provenance import table_association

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
    context_sources: dict[ContextKind, str] = Field(default_factory=dict, max_length=18)
    table_links: dict[Literal["row_label", "column_heading", "table_caption", "statistical_context", "trial_count"], str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def linked_evidence(self):
        if set(self.context_sources) - set(self.context):
            raise ValueError("A field citation requires an exact field value.")
        if self.table_links and not {"row_label", "column_heading", "table_caption"}.issubset(self.table_links):
            raise ValueError("A table cell requires row, column and caption citations.")
        return self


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


class CloudTablePage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    paper_id: Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]
    page: int = Field(ge=1, le=24)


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


def claim_for_comparison(node, source, linked=None):
    linked = linked or {}
    metadata = node["context"].get("_provenance", {})
    sources = metadata.get("sources", {})
    table = metadata.get("table", {})
    score_id = sources.get("numerical_result", source.id)
    score = linked.get(score_id, source if score_id == source.id else None)
    table_valid = not table or (score is not None and all(key in table and table[key] in linked
                         for key in ("row_label", "column_heading", "table_caption"))
                         and table_association(score, linked[table["row_label"]],
                                               linked[table["column_heading"]], linked[table["table_caption"]]))
    # A detached table cell without a proven row, column and caption is ambiguous.
    if score_id != source.id and not table:
        table_valid = False
    table_details = None
    if table and table_valid:
        row = linked[table["row_label"]]
        table_details = {"caption_id": table["table_caption"], "column_id": table["column_heading"],
                         "row_id": row.id, "row_reference_marker": bool(re.search(r"\[\d+\]", row.quote))}
        if all(key in table and table[key] in linked for key in ("statistical_context", "trial_count")):
            table_details["statistical_context_id"] = table["statistical_context"]
            table_details["trial_count_id"] = table["trial_count"]
    context = []
    evidence = {source.id: source}
    for kind, value in node["context"].items():
        if kind.startswith("_"):
            continue
        citation_id = sources.get(kind, source.id)
        cited = linked.get(citation_id, source if citation_id == source.id else None)
        if cited is None or cited.paper_id != source.paper_id or value not in cited.quote:
            continue
        if kind == "numerical_result" and not table_valid:
            continue
        context.append({"kind": kind, "exact_value": value, "passage_id": cited.id})
        evidence[cited.id] = cited
    return {"id": node["id"], "statement": node["statement"], "context": context,
            "review_status": node["reviews"][0]["decision"] if node["reviews"] else "needs_review",
            "evidence": [{"passage_id": item.id, "page": item.page, "quotation": item.quote,
                          "role": "supporting_candidate", "extraction": "native"} for item in evidence.values()],
            "table_association_valid": table_valid, "table_details": table_details}


def compare_cloud_claims(pairs):
    selected = [(item[0], item[1], item[2] if len(item) > 2 else {}) for item in pairs]
    left, right = (claim_for_comparison(node, source, linked) for node, source, linked in selected)
    report = compatibility(left, right)
    fields = ("dataset", "dataset_version", "evaluation_split", "metric", "metric_definition",
              "averaging_method", "numerical_result", "unit", "protocol", "sample_size",
              "method", "baseline", "uncertainty", "variability")
    profiles = []
    for node, source, linked in selected:
        verified = claim_for_comparison(node, source, linked)
        validated = {item["kind"]: item["exact_value"] for item in verified["context"]}
        field_citations = {item["kind"]: item["passage_id"] for item in verified["context"]}
        profiles.append({"paper_id": source.paper_id, "citation_id": source.id, "page": source.page,
                         "section": source.section, "fields": {key: validated.get(key, "Not reported") for key in fields},
                         "field_citations": field_citations})
        details = verified["table_details"]
        if details and details.get("statistical_context_id") and details.get("trial_count_id"):
            context_source = linked[details["statistical_context_id"]]
            trial_source = linked[details["trial_count_id"]]
            score_source = linked.get(field_citations.get("numerical_result"))
            token = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*±\s*(\d+(?:\.\d+)?)\s*%?\s*",
                                 score_source.quote if score_source else "")
            trial = re.search(r"\b(\d+)\s+trials?\b", trial_source.quote, re.I)
            if token and trial and re.search(r"\b(?:std|standard deviation)\b", context_source.quote, re.I):
                profiles[-1]["statistics"] = {"mean": token.group(1), "standard_deviation": token.group(2),
                                                "trials": int(trial.group(1)),
                                                "citation_ids": list(dict.fromkeys((score_source.id, context_source.id,
                                                                                     trial_source.id)))}
    by_name = {item["facet"]: item["state"] for item in report["findings"]}
    scores_valid = all(len(reported_numbers(profile["fields"]["numerical_result"])) == 1
                       and profile["fields"]["numerical_result"] != "Not reported"
                       and profile["field_citations"].get("numerical_result") is not None
                       for profile in profiles)
    # Model or treatment is the intervention in a controlled comparison. A difference there
    # does not by itself invalidate descriptive score comparability. Evaluation conditions do.
    decisive = ("dataset", "dataset_version", "evaluation_split", "metric", "metric_definition",
                "averaging_method", "unit", "protocol", "setting")
    conflicts = [key for key in decisive if by_name[key] == "differs"]
    missing = [key for key in decisive if by_name[key] in {"unknown", "ambiguous"}]
    table_pair = (left["table_details"], right["table_details"])
    shared_table = (all(table_pair) and selected[0][1].paper_id == selected[1][1].paper_id
                    and table_pair[0]["caption_id"] == table_pair[1]["caption_id"])
    baseline_provenance_uncertain = (shared_table and
        table_pair[0]["row_reference_marker"] != table_pair[1]["row_reference_marker"])
    if not left["table_association_valid"] or not right["table_association_valid"]:
        verdict = "Insufficient evidence"
        reasons = ["The numerical cell cannot be uniquely linked to its row, column and table caption."]
    elif conflicts:
        verdict = "Not directly comparable"
        reasons = [f"Disclosed {key.replace('_', ' ')} differs." for key in conflicts]
    elif baseline_provenance_uncertain:
        verdict = "Insufficient evidence"
        reasons = ["A referenced baseline row has unresolved execution provenance."]
    elif shared_table and scores_valid and by_name["dataset"] == "matches" and by_name["metric"] == "matches":
        verdict = "Comparable"
        reasons = ["Both values share an exact cited table and disclosed dataset and metric; "
                   "the comparison is descriptive and does not establish superiority."]
    elif missing or report["verification_status"] != "citation_validated" or not scores_valid:
        verdict = "Insufficient evidence"
        reasons = [f"{key.replace('_', ' ').capitalize()} is not reported consistently for both results."
                   for key in missing]
        if not scores_valid:
            reasons.append("Both reported scores require unambiguous native numerical evidence and matching units.")
        if not reasons:
            reasons.append("Both results require valid supporting citations.")
    else:
        verdict = "Comparable"
        reasons = ["The disclosed dataset, evaluation, metric and protocol fields match exactly; "
                   "model or treatment differences are descriptive interventions."]
    return {key: report[key] for key in (
        "compatibility_state", "relationship", "explanation", "required_information", "numeric", "limitation",
        "findings", "missing_information", "judgment", "verification_status",
    )} | {"algorithm": ALGORITHM, "result_comparison": {
        "verdict": verdict, "reasons": reasons, "profiles": profiles,
        "performance_winner": None,
        "limitation": "Matching disclosed fields does not establish statistical superiority or study validity."},
         "left_citation_id": left["evidence"][0]["passage_id"],
         "right_citation_id": right["evidence"][0]["passage_id"]}
