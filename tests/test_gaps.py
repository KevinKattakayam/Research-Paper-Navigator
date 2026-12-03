import json
import time

from fastapi.testclient import TestClient

from navigator.api import create_app
from navigator.store import Corpus, fingerprint
from test_comparisons import study
from test_discovery import ARXIV, SampleTransport
from test_workspace import paper_bytes


def setup_graph(path):
    corpus = Corpus(path)
    corpus.initialize()
    left = study(corpus, "first", "Growth increased after exposure.", {
        "method": "paired optical tree assay", "dataset": "Optical tree benchmark",
        "limitation": "No other research has studied this small validation sample.",
        "future_work": "Validate the optical tree protocol under varied conditions.",
    })
    right = study(corpus, "second", "Growth decreased after exposure.")
    return corpus, left, right


def build(client, *papers):
    scope = {"paper_ids": [paper[0] for paper in papers]}
    result = client.post("/api/research/gaps/generate", json=scope)
    assert result.status_code == 201, result.text
    gap, *_ = result.json()["created"]
    return f"/api/research/gaps/{gap}", scope


def test_local_proposals_keep_scope_and_discovery_unavailable(tmp_path):
    corpus, left, right = setup_graph(tmp_path / "gaps.sqlite3")
    with TestClient(create_app(corpus.path), base_url="http://localhost") as client:
        path, scope = build(client, left, right)
        assert not client.post("/api/research/gaps/generate", json=scope).json()["created"]
        candidate = client.post(path + "/inspect", json=scope).json()
        assert "within these selected papers" in candidate["hypothesis"]["hypothesis"]
        assert "cannot establish global novelty" in candidate["hypothesis"]["uncertainty"]
        assert len(candidate["hypothesis"]["search_plan"]) == 2
        assert candidate["source"]["passage_id"] == left[2]
        assert client.get(f"/api/evidence/{left[2]}").status_code == 200
        assert candidate["revision"] == "insufficient_literature_coverage"
        assert client.post(path + "/inspect", json={"paper_ids": [left[0]]}).status_code == 404
        assert client.post(path + "/challenge", json=scope | {"allow_external": True}).status_code == 409
        assert client.post(path + "/inspect", json=scope).json()["runs"] == []
        assert client.post(path + "/reviews", json=scope | {
            "decision": "approve_within_scope", "note": "No search yet.",
        }).status_code == 422
        assert client.post(f"/api/research/claims/{left[1]}/reviews", json=scope | {
            "decision": "rejected", "note": "Source interpretation needs correction.",
        }).status_code == 201
        assert client.post(path + "/inspect", json=scope).json()["revision"] == "source_claim_rejected"
        assert client.delete(f"/api/papers/{right[0]}").status_code == 204
        assert client.post(path + "/inspect", json=scope).status_code == 404


def test_counterexample_search_only_revises_from_verified_full_text_and_review(tmp_path, monkeypatch):
    corpus, left, right = setup_graph(tmp_path / "gaps.sqlite3")
    adapter = SampleTransport()
    monkeypatch.setattr("navigator.gaps.MAX_RUNS", 1)
    with TestClient(create_app(corpus.path, discovery_transport=adapter), base_url="http://localhost") as client:
        path, scope = build(client, left, right)
        assert client.post(path + "/challenge", json=scope | {"allow_external": False}).status_code == 422
        assert not adapter.calls
        searched = client.post(path + "/challenge", json=scope | {"allow_external": True})
        assert searched.status_code == 201, searched.text
        outcome = searched.json()
        assert [name for name, _ in adapter.calls] == ["crossref", "arxiv"]
        assert len(outcome["runs"][0]["searches"]) == 2
        assert all("history_id" in entry for entry in outcome["runs"][0]["searches"])
        # One mocked Crossref record was malformed, so coverage remains partial.
        assert outcome["revision"] == "insufficient_literature_coverage"
        assert client.post(path + "/challenge", json=scope | {"allow_external": True}).status_code == 409
        candidate, = outcome["counterexamples"]
        assert candidate["screening_hint"] == "requires_full_text_review"
        route = path + f"/counterexamples/{candidate['id']}/reviews"
        invalid = scope | {"verdict": "direct_counterexample", "note": "Read the abstract.", "passage_id": left[2]}
        assert client.post(route, json=invalid).status_code == 422
        no_proof = scope | {"verdict": "requires_full_text_review", "note": "The abstract is not dispositive."}
        screened = client.post(route, json=no_proof).json()
        assert screened["counterexamples"][0]["latest_screening"]["verdict"] == "requires_full_text_review"
        imported = client.post("/api/discovery/import", json={
            "arxiv_id": ARXIV, "confirm_authorized_download": True,
        }).json()
        for _ in range(80):
            job = client.get(f"/api/ingestion/jobs/{imported['id']}").json()
            if job["status"] in {"completed", "partially_completed", "failed"}:
                break
            time.sleep(.05)
        assert job["status"] == "partially_completed"
        imported_id = fingerprint(paper_bytes())
        proof = f"{imported_id}.1.2"
        payload = {"verdict": "direct_counterexample", "note": "Reviewed the fixture's full-text excerpt.",
                   "passage_id": proof}
        assert client.post(route, json=scope | payload).status_code == 422
        expanded_scope = {"paper_ids": [*scope["paper_ids"], imported_id]}
        review = client.post(route, json=expanded_scope | payload)
        assert review.status_code == 201, review.text
        assert review.json()["revision"] == "contradicted_by_existing_evidence"
        assert len(review.json()["counterexamples"][0]["review_history"]) == 2
        restricted = client.post(path + "/inspect", json=scope).json()
        assert restricted["counterexamples"][0]["latest_screening"] is None
        assert proof not in json.dumps(restricted)
        assert client.delete(f"/api/papers/{imported_id}").status_code == 204
        assert client.post(path + "/inspect", json=scope).json()["revision"] == "insufficient_literature_coverage"


def test_completed_search_requires_current_human_review_for_scoped_support(tmp_path):
    corpus, left, right = setup_graph(tmp_path / "gaps.sqlite3")
    adapter = SampleTransport()

    def valid(provider, path):
        raw = adapter(provider, path)
        if provider == "crossref":
            value = json.loads(raw)
            value["message"]["items"] = value["message"]["items"][:1]
            return json.dumps(value).encode()
        return raw

    with TestClient(create_app(corpus.path, discovery_transport=valid), base_url="http://localhost") as client:
        path, scope = build(client, left, right)
        result = client.post(path + "/challenge", json=scope | {"allow_external": True}).json()
        assert result["revision"] == "unresolved"
        candidate, = result["counterexamples"]
        client.post(path + f"/counterexamples/{candidate['id']}/reviews",
                    json=scope | {"verdict": "related_but_different", "note": "The abstract names a different entity."})
        state = client.post(path + "/reviews", json=scope | {
            "decision": "approve_within_scope", "note": "Supported within the reviewed search, with access limitations.",
        }).json()
        assert state["revision"] == "supported_within_searched_corpus"
        newer = client.post(path + "/challenge", json=scope | {"allow_external": True}).json()
        assert newer["revision"] == "unresolved"
        assert client.post(f"/api/research/claims/{left[1]}/reviews", json=scope | {
            "decision": "rejected", "note": "Source interpretation needs correction.",
        }).status_code == 201
        assert client.post(path + "/challenge", json=scope | {"allow_external": True}).status_code == 409
