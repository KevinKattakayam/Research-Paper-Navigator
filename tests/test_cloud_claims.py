from navigator.cloud_claims import claim_candidates, compare_cloud_claims
from navigator.cloud_workspaces import CloudCitation


def source(paper, value, *, section="Results", provenance="server_verified"):
    return CloudCitation(id=paper * 64 + ".1.1", paper_id=paper * 64, page=1, bbox=(1, 2, 3, 4), section=section,
        kind="text", provenance=provenance,
        quote=f"We report an accuracy of {value}% for robustness on dataset Trial, using kernel method with a fixed protocol and top-one accuracy.")


def test_extractive_claims_and_literal_context_comparison():
    left = source("a", 90)
    right = source("b", 91)
    bibliography = source("c", 90, section="References")
    client_text = source("d", 90, provenance="client_extracted")
    assert [row["statement"] for row in claim_candidates([left, bibliography, client_text])] == [left.quote]
    common = {"research_question": "robustness", "dataset": "Trial", "method": "kernel method",
              "protocol": "fixed protocol", "metric": "accuracy", "metric_definition": "top-one accuracy", "unit": "%"}
    first = {"id": "one", "statement": left.quote, "context": common | {"numerical_result": "90%"}, "reviews": []}
    second = {"id": "two", "statement": right.quote, "context": common | {"numerical_result": "91%"}, "reviews": []}
    result = compare_cloud_claims([(first, left), (second, right)])
    assert result["relationship"] == "numerical_disagreement"
    assert result["numeric"]["absolute_difference"] == "1"
    assert result["numeric"]["unit"] == "percentage_points"
    second["context"]["dataset"] = "fabricated dataset"
    report = compare_cloud_claims([(first, left), (second, right)])
    assert report["relationship"] == "insufficient_evidence"
    assert "dataset_or_population" in report["required_information"]
