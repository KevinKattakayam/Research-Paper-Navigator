from uuid import UUID

from navigator.cloud_stress import stress_lane_candidates
from navigator.cloud_workspaces import SearchCitation


def test_stress_lanes_keep_exact_candidates_without_inferring_contradiction():
    source_paper, other_paper = "a" * 64, "b" * 64
    anchor = SearchCitation(id=f"{source_paper}.1.1", paper_id=source_paper, page=1,
        bbox=(40, 100, 500, 140), section="Results", kind="text",
        quote="Our results show cache latency decreased by 12 percent on the benchmark dataset.",
        provenance="server_verified", document_id=UUID(int=1))
    candidate = SearchCitation(id=f"{other_paper}.2.1", paper_id=other_paper, page=2,
        bbox=(40, 120, 500, 170), section="Evaluation", kind="text",
        quote="The independent benchmark found cache latency increased by 8 percent under load.",
        provenance="server_verified", document_id=UUID(int=2))
    claim = {"id": str(UUID(int=3)), "statement": anchor.quote}
    result = stress_lane_candidates(claim, anchor, [anchor, candidate])
    assert result["lanes"]["conflict"][0]["citation_id"] == candidate.id
    assert result["lanes"]["conflict"][0]["status"] == "candidate_requires_researcher_review"
    assert set(result["source_ids"]) == {anchor.id, candidate.id}
    assert "not verified support or contradiction" in result["interpretation"]
