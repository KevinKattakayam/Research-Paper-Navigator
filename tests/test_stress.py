from fastapi.testclient import TestClient

from navigator.api import create_app
from navigator.store import Corpus
from test_comparisons import study
from test_orchestration import SETTINGS, envelope

PATH = "/api/research/stress"


def test_stress_review_requires_in_scope_citations_and_is_invalidated(tmp_path):
    corpus = Corpus(tmp_path / "corpus.sqlite3")
    corpus.initialize()
    left = study(corpus, "positive", "The optical assay increased growth 40%.", {"numerical_result": "40%"})
    right = study(corpus, "negative", "The optical assay decreased growth 30%, only under shade.",
                  {"numerical_result": "30%", "setting": "under shade"})
    excluded = study(corpus, "out", "The optical assay failed to increase growth.", {"dataset": "Unrelated"})
    scope = {"paper_ids": [left[0], right[0]]}
    with TestClient(create_app(corpus.path), base_url="http://localhost") as client:
        linked = client.post("/api/research/relationships", json=scope | {
            "source_id": right[1], "target_id": left[1], "relationship": "contradicts", "rationale": "Compare reported directions.",
        })
        assert linked.status_code == 201, linked.text
        response = client.post(PATH, json=scope | {"claim_id": left[1]})
        assert response.status_code == 201, response.text
        result = response.json()
        assert result["automated_status"] == "requires_review" and result["review_status"] == "unreviewed"
        assert result["panels"]["conflict"][0]["id"] == right[2]
        assert all(item["id"] != excluded[2] for values in result["panels"].values() for item in values)
        pair, = result["comparisons"]
        assert pair["compatibility"] == "undetermined" and "setting" in pair["missing"]
        assert pair["numeric"]["status"] == "comparison_not_permitted"
        assert set(result["retrieval_trace"]) == {"support", "conflict", "qualification", "alternative", "limitations"}
        assert result["retrieval_trace"]["support"]["query"] != result["retrieval_trace"]["conflict"]["query"]
        endpoint = f"{PATH}/{result['id']}"
        assert client.post(endpoint + "/inspect", json={"paper_ids": [left[0]]}).status_code == 404
        assert client.post(PATH, json=scope | {"claim_id": left[1]}).json()["id"] == result["id"]
        decision = {"outcome": "conflicting_evidence_exists", "note": "Possible conflict; check lighting differences."}
        assert client.post(endpoint + "/reviews", json=scope | decision | {"evidence_ids": [excluded[2]]}).status_code == 422
        assert client.post(endpoint + "/reviews", json=scope | decision | {"evidence_ids": []}).status_code == 422
        reviewed = client.post(endpoint + "/reviews", json=scope | decision | {"evidence_ids": [right[2]]}).json()
        assert reviewed["review_status"] == "conflicting_evidence_exists"
        assert reviewed["reviews"][0]["evidence_ids"] == [right[2]]
        revision = client.post(PATH, json=scope | {
            "conclusion": "The optical assay increased growth in the reported lighting.", "previous_id": result["id"],
        }).json()
        assert revision["previous_id"] == result["id"]
        assert client.post(f"/api/research/claims/{right[1]}/reviews", json=scope | {
            "decision": "rejected", "note": "Reading corrected.",
        }).status_code == 201
        stale = client.post(endpoint + "/inspect", json=scope).json()
        assert stale["stale_reasons"] == ["claim_review_changed"]
        assert stale["review_status"] == "requires_review"
        assert client.post(endpoint + "/reviews", json=scope | decision | {"evidence_ids": [right[2]]}).status_code == 422
        assert client.delete(f"/api/papers/{right[0]}").status_code == 204
        assert client.post(endpoint + "/inspect", json=scope).status_code == 404
        assert client.post(PATH + "/history", json=scope).json() == []


def test_gap_and_matrix_origins_are_validated_and_offline_abstains(tmp_path):
    corpus = Corpus(tmp_path / "corpus.sqlite3")
    corpus.initialize()
    left = study(corpus, "one", "The optical assay improved yield.", {"limitation": "Calibration under shade omitted."})
    right = study(corpus, "two", "The optical assay used a small sample.")
    scope = {"paper_ids": [left[0], right[0]]}
    with TestClient(create_app(corpus.path), base_url="http://localhost") as client:
        gap = client.post("/api/research/gaps/generate", json=scope).json()["created"][0]
        result = client.post(PATH, json=scope | {"gap_id": gap})
        assert result.status_code == 201, result.text
        assert result.json()["origin"]["id"] == gap
        assert result.json()["original_sources"][0]["id"] == left[2]
        assert client.post(PATH, json={"paper_ids": [right[0]], "gap_id": gap}).status_code == 404
        review = client.post(f"/api/research/gaps/{gap}/reviews", json=scope | {
            "decision": "narrow_scope", "note": "Scope includes this corpus.",
        })
        assert review.status_code == 201, review.text
        stale = client.post(f"{PATH}/{result.json()['id']}/inspect", json=scope).json()
        assert stale["stale_reasons"] == ["gap_review_changed"]
        entry = {"paper_id": left[0], "dimension": "claims", "text": "The optical assay improved yield."}
        response = client.post(PATH, json=scope | {"matrix": entry})
        assert response.status_code == 201, response.text
        assert response.json()["origin"]["claim_id"] == left[1]
        assert client.post(PATH, json=scope | {"matrix": entry | {"text": "Forged conclusion text."}}).status_code == 404
        response = client.post(PATH, json=scope | {"conclusion": "Extraterrestrial ferrofluid defies gravity."})
        assert response.json()["automated_status"] == "insufficient_evidence"


def test_optional_decomposition_is_consented_and_only_one_mock_request(tmp_path):
    corpus = Corpus(tmp_path / "corpus.sqlite3")
    corpus.initialize()
    paper, _, _ = study(corpus, "one", "The optical assay improved yield.")
    calls = []

    def mock(_key, request):
        calls.append(request)
        return envelope({"queries": ["optical assay yield"]})

    with TestClient(create_app(corpus.path, research_settings=SETTINGS, research_transport=mock),
                    base_url="http://localhost") as client:
        query = {"paper_ids": [paper], "conclusion": "The optical assay improved yield.", "decompose": True}
        assert client.post(PATH, json=query).status_code == 422
        assert not calls
        result = client.post(PATH, json=query | {"allow_external": True})
        assert result.status_code == 201, result.text
        assert len(calls) == 1
        assert result.json()["retrieval_trace"]["support"]["executed_queries"][-1] == "optical assay yield"
        assert all("decomposition" not in [step["stage"] for step in trace["stages"]] for key, trace in
                   result.json()["retrieval_trace"].items() if key != "support")
