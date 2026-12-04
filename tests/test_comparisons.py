import json

import pytest
from fastapi.testclient import TestClient

from navigator.api import create_app
from navigator.comparisons import MAX_EDGES_CONSIDERED, compatibility, propose_candidates
from navigator.pdf import Paper
from navigator.store import Corpus, fingerprint
from test_orchestration import SETTINGS, envelope, row

FIELDS = {
    "research_question": "effect on colony growth",
    "dataset": "GrowthBench",
    "dataset_version": "GrowthBench release 2",
    "population": "control-enrolled cultures",
    "method": "paired culture assay",
    "protocol": "same-hour measurement",
    "metric": "growth response",
    "metric_definition": "colony area versus pretreatment",
    "unit": "percent",
}


def study(corpus, name, sentence, overrides=None, dropped=(), *, ocr=False):
    context = FIELDS | (overrides or {})
    for key in dropped:
        context.pop(key, None)
    quotation = sentence + " " + ". ".join(context.values()) + "."
    paper = fingerprint(name.encode())
    claims_id = fingerprint(("claim:" + name + sentence).encode())
    passage = f"{paper}.{2 if ocr else 1}.1"
    data = row(quotation)
    if ocr:
        from dataclasses import replace
        data = replace(data, extraction="ocr")
    corpus.save(paper, name + ".pdf", name.encode(), Paper(name, None, 1, [], [data], [1] if ocr else [], {}))
    with corpus.connect() as db:
        db.execute(
            """INSERT INTO scientific_claims
                (id, schema_version, paper_id, statement, original_wording, extraction_model, verification_status)
                VALUES (?, 1, ?, ?, ?, 'fixture', 'citation_validated')""",
            (claims_id, paper, sentence, quotation),
        )
        db.execute("INSERT INTO claim_evidence VALUES (?,?,'supporting_candidate',?)", (claims_id, passage, quotation))
        db.executemany("INSERT INTO claim_context VALUES (?,?,?,?)",
                       [(claims_id, passage, key, value) for key, value in context.items()])
    return paper, claims_id, passage


def compare(client, left, right, scope=None, *, semantic=False, consent=True):
    return client.post("/api/research/comparisons", json={
        "left_id": left[1], "right_id": right[1], "paper_ids": scope if scope is not None else [left[0], right[0]],
        "semantic": semantic, "allow_external": consent,
    })


@pytest.mark.parametrize(("overrides", "drop", "relationship"), [
    ({}, (), "supports"),
    ({"dataset": "External GrowthBench"}, (), "not_comparable"),
    ({"metric_definition": "colony count versus pretreatment"}, (), "not_comparable"),
    ({"dataset_version": "GrowthBench release 3"}, (), "not_comparable"),
    ({"unit": "millimeters"}, (), "not_comparable"),
    ({"method": "unpaired culture assay"}, (), "methodological_difference"),
    ({"setting": "different temperature"}, (), "insufficient_evidence"),
    ({}, ("method",), "insufficient_evidence"),
    ({}, ("research_question",), "insufficient_evidence"),
])
def test_compatibility_gate_does_not_call_provider_for_known_mismatch_or_missing(tmp_path, overrides, drop, relationship):
    corpus = Corpus(tmp_path / "comparison.sqlite3")
    corpus.initialize()
    first = study(corpus, "first", "Growth increased.")
    second = study(corpus, "second", "Growth increased.", overrides, drop)

    def no_transport(_key, _payload):
        pytest.fail("The compatibility gate or missing consent should block these calls.")

    with TestClient(create_app(corpus.path, research_settings=SETTINGS, research_transport=no_transport),
                    base_url="http://localhost") as client:
        result = compare(client, first, second, semantic=relationship != "supports", consent=True).json()["result"]
        if relationship == "insufficient_evidence" and "setting" in overrides:
            # Single-sided settings are an unavailable condition, not a proven mismatch.
            assert result["findings"][12]["state"] == "unknown"
        assert result["relationship"] == relationship
        if relationship != "supports":
            assert result["semantic_status"] == "compatibility_gate"
        assert result["evidence_ids"]


def test_numeric_disagreement_is_not_contradiction_and_ocr_is_not_compared(tmp_path):
    corpus = Corpus(tmp_path / "comparison.sqlite3")
    corpus.initialize()
    first = study(corpus, "first", "Growth increased by 32%.", {"numerical_result": "32%"})
    second = study(corpus, "second", "Growth increased by 41%.", {"numerical_result": "41%", "unit": "%"})
    third = study(corpus, "third", "Growth increased by 50%.", {"numerical_result": "50%"}, ocr=True)
    with TestClient(create_app(corpus.path), base_url="http://localhost") as client:
        result = compare(client, first, second).json()["result"]
        assert result["relationship"] == "numerical_disagreement"
        assert result["numeric"]["absolute_difference"] == "9"
        assert result["numeric"]["unit"] == "percentage_points"
        assert result["numeric"]["left"]["page"] == 1
        assert "not inferred" in result["numeric"]["limitation"]
        result = compare(client, first, third).json()["result"]
        assert result["relationship"] == "insufficient_evidence"
        assert result["numeric"]["status"] == "uncertain_extraction"


def test_scoped_semantic_results_review_persistence_and_deletion(tmp_path):
    corpus = Corpus(tmp_path / "comparison.sqlite3")
    corpus.initialize()
    first = study(corpus, "first", "Growth increased after exposure.")
    second = study(corpus, "second", "Growth decreased after exposure.")
    calls = []

    def transport(_key, payload):
        data = json.loads(payload["input"])
        calls.append(data)
        assert payload["tools"] == [] and payload["store"] is False
        return envelope({"relationship": "direct_contradiction",
                         "left_passage_ids": [data["left"]["evidence"][0]["id"]],
                         "right_passage_ids": [data["right"]["evidence"][0]["id"]]})

    with TestClient(create_app(corpus.path, research_settings=SETTINGS, research_transport=transport),
                    base_url="http://localhost") as client:
        assert compare(client, first, second, [first[0]], semantic=True).status_code == 404
        assert compare(client, first, (second[0], "e" * 64, second[2]), semantic=True).status_code == 404
        assert compare(client, first, second, semantic=True, consent=False).json()["result"]["semantic_status"] == "external_consent_required"
        assert not calls
        scope = {"paper_ids": [first[0], second[0]]}
        proposed = client.post("/api/research/comparisons/candidates", json=scope).json()
        assert len(proposed["candidates"]) == 1
        assert proposed["pair_checks"] < MAX_EDGES_CONSIDERED
        item = compare(client, first, second, semantic=True).json()
        assert item["result"]["relationship"] == "direct_contradiction"
        assert item["result"]["judgment"] == "model_judgment"
        assert set(item["result"]["evidence_ids"]) == {first[2], second[2]}
        assert len(calls) == 1
        path = f"/api/research/comparisons/{item['id']}"
        corrected = scope | {"decision": "corrected", "relationship": "qualifies", "note": "Reviewer found a qualifier."}
        assert client.post(path + "/reviews", json=corrected | {"paper_ids": [first[0]]}).status_code == 404
        assert client.post(path + "/reviews", json=scope | {"decision": "corrected", "relationship": "qualifies"}).status_code == 422
        audited = client.post(path + "/reviews", json=corrected).json()
        assert audited["result"]["relationship"] == "direct_contradiction"
        assert audited["reviews"][0]["relationship"] == "qualifies"
        assert client.post(path + "/inspect", json={"paper_ids": [second[0]]}).status_code == 404
        assert client.post(f"/api/research/claims/{first[1]}/reviews", json={
            "paper_ids": [first[0]], "decision": "rejected", "note": "The experimental setting needs correction.",
        }).status_code == 201
        assert client.post(path + "/inspect", json=scope).json()["stale"] is True

    with TestClient(create_app(corpus.path), base_url="http://localhost") as client:
        assert client.post(path + "/inspect", json=scope).json()["human_review_status"] == "corrected"
        assert client.get(f"/api/evidence/{first[2]}").json()["quote"].startswith("Growth increased")
        assert client.post("/api/research/comparisons/history", json=scope).json()[0]["id"] == item["id"]
        assert client.delete(f"/api/papers/{second[0]}").status_code == 204
        assert not client.post("/api/research/comparisons/history", json=scope).json()
        assert client.post(path + "/inspect", json=scope).status_code == 404
    with corpus.connect() as db:
        assert not db.execute("SELECT id FROM comparison_reviews").fetchall()
        assert not db.execute("SELECT left_id FROM comparison_candidates").fetchall()


@pytest.mark.parametrize("fault", ["cross_scope", "unknown_relationship", "numeric_overreach"])
def test_untrusted_semantic_judgments_leave_deterministic_result(tmp_path, fault):
    corpus = Corpus(tmp_path / "comparison.sqlite3")
    corpus.initialize()
    numeric = fault == "numeric_overreach"
    left = study(corpus, "first", "Growth increased.", {"numerical_result": "22%"} if numeric else {})
    right = study(corpus, "second", "Growth decreased.", {"numerical_result": "24%"} if numeric else {})

    def transport(_key, payload):
        data = json.loads(payload["input"])
        lhs = data["left"]["evidence"][0]["id"]
        rhs = data["right"]["evidence"][0]["id"]
        return envelope({"relationship": "unsupported" if fault == "unknown_relationship" else "direct_contradiction",
                         "left_passage_ids": [rhs if fault == "cross_scope" else lhs],
                         "right_passage_ids": [rhs]})

    with TestClient(create_app(corpus.path, research_settings=SETTINGS, research_transport=transport),
                    base_url="http://localhost") as client:
        result = compare(client, left, right, semantic=True).json()["result"]
        assert result["judgment"] == "deterministic"
        assert result["semantic_status"] == ("rejected_numeric_overreach" if numeric else "provider_unavailable_or_invalid")
        assert result["relationship"] == ("numerical_disagreement" if numeric else "insufficient_evidence")


def test_inverted_candidates_are_bounded_without_all_pair_enumeration():
    claims = [{"id": f"claim-{i:03}", "paper_id": str(i), "statement": "identical clinical lexical feature",
               "evidence": [], "context": []} for i in range(80)]
    results, budget = propose_candidates(claims, [], 12)
    assert len(results) == 12
    assert budget <= MAX_EDGES_CONSIDERED
    assert budget < 80 * 79 // 2


def test_explicitly_different_settings_are_context_dependent_without_causal_claim():
    def case(specific):
        fields = FIELDS | {"setting": specific}
        return {"evidence": [{"passage_id": "a", "role": "supporting_candidate", "quotation": ". ".join(fields.values())}],
                "context": [{"kind": key, "exact_value": val, "passage_id": "a"} for key, val in fields.items()],
                "statement": "Growth increased"}

    answer = compatibility(case("20 degrees"), case("35 degrees"))
    assert answer["relationship"] == "context_dependent_difference"
    assert "undetermined" in answer["explanation"]
