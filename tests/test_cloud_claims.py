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
    assert result["result_comparison"]["verdict"] == "Insufficient evidence"
    assert result["result_comparison"]["profiles"][0]["fields"]["evaluation_split"] == "Not reported"
    assert result["result_comparison"]["performance_winner"] is None
    first["context"].update(evaluation_split="test split", averaging_method="macro")
    second["context"].update(evaluation_split="test split", averaging_method="macro")
    # A disclosure must be present in the exact source, not merely typed into the claim context.
    assert compare_cloud_claims([(first, left), (second, right)])["result_comparison"]["verdict"] == "Insufficient evidence"
    second["context"]["dataset"] = "fabricated dataset"
    report = compare_cloud_claims([(first, left), (second, right)])
    assert report["relationship"] == "insufficient_evidence"
    assert "dataset_or_population" in report["required_information"]


def test_result_verdict_uses_only_exact_disclosures():
    from navigator.cloud_workspaces import CloudCitation
    def make(paper, split):
        quote = (f"We report 90% accuracy for robustness on Trial v2, {split} split, using macro averaging "
                 "and kernel method under fixed protocol with baseline A in laboratory setting.")
        citation = CloudCitation(id=paper * 64 + ".1.1", paper_id=paper * 64, page=1,
            bbox=(1, 2, 3, 4), section="Results", kind="text", provenance="server_verified", quote=quote)
        context = {"research_question": "robustness", "dataset": "Trial", "dataset_version": "v2", "evaluation_split": split,
                   "metric": "accuracy", "metric_definition": "accuracy", "averaging_method": "macro",
                   "unit": "%", "protocol": "fixed protocol", "method": "kernel method",
                   "baseline": "baseline A", "setting": "laboratory setting", "numerical_result": "90%"}
        return {"id": paper, "statement": quote, "context": context, "reviews": []}, citation
    left, right = make("a", "test"), make("b", "test")
    equal = compare_cloud_claims([left, right])["result_comparison"]
    assert equal["verdict"] == "Comparable" and equal["performance_winner"] is None
    changed = make("b", "validation")
    mismatch = compare_cloud_claims([left, changed])["result_comparison"]
    assert mismatch["verdict"] == "Not directly comparable"
    assert any("evaluation split" in reason for reason in mismatch["reasons"])


def test_result_mismatches_missing_scores_and_numeric_accuracy():
    def pair(paper, *, dataset="Trial", metric="accuracy", score="90%", split="test"):
        quote = (f"We report {score} {metric} for robustness on {dataset} v2, {split} split, "
                 "using macro averaging and kernel method under fixed protocol with baseline A "
                 "in laboratory setting.")
        citation = CloudCitation(id=paper * 64 + ".2.1", paper_id=paper * 64, page=2,
            bbox=(1, 2, 3, 4), section="Results", kind="text", provenance="server_verified", quote=quote)
        context = {"research_question": "robustness", "dataset": dataset, "dataset_version": "v2",
            "evaluation_split": split, "metric": metric, "metric_definition": metric,
            "averaging_method": "macro", "unit": "%", "protocol": "fixed protocol",
            "method": "kernel method", "baseline": "baseline A", "setting": "laboratory setting",
            "numerical_result": score}
        return {"id": paper, "statement": quote, "context": context, "reviews": []}, citation
    left = pair("a")
    right = pair("b", score="91%")
    result = compare_cloud_claims([left, right])
    assert result["result_comparison"]["verdict"] == "Comparable"
    assert result["numeric"]["absolute_difference"] == "1"
    assert result["numeric"]["unit"] == "percentage_points"
    assert result["result_comparison"]["profiles"][0]["citation_id"] == left[1].id
    assert result["result_comparison"]["performance_winner"] is None
    for changed, field in ((pair("b", dataset="Other"), "dataset"),
                           (pair("b", metric="F1"), "metric"),
                           (pair("b", split="validation"), "evaluation split")):
        verdict = compare_cloud_claims([left, changed])["result_comparison"]
        assert verdict["verdict"] == "Not directly comparable"
        assert any(field in reason for reason in verdict["reasons"])
        assert verdict["performance_winner"] is None
    missing = pair("b")
    missing[0]["context"].pop("numerical_result")
    verdict = compare_cloud_claims([left, missing])["result_comparison"]
    assert verdict["verdict"] == "Insufficient evidence"
    assert verdict["profiles"][1]["fields"]["numerical_result"] == "Not reported"
    architecture = pair("b", score="91%")
    architecture[0]["context"]["method"] = "other architecture"
    architecture[1].quote = architecture[1].quote.replace("kernel method", "other architecture")
    controlled = compare_cloud_claims([left, architecture])["result_comparison"]
    assert controlled["verdict"] == "Comparable"
    assert controlled["performance_winner"] is None
