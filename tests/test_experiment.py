from fastapi.testclient import TestClient

from navigator.api import create_app
from navigator.experiment import REQUIRED
from navigator.store import Corpus
from test_comparisons import study
from test_discovery import SampleTransport

PATH = "/api/research/experiments"


def test_reviewed_gap_to_plan_versions_and_stale_export(tmp_path):
    corpus = Corpus(tmp_path / "plans.sqlite3")
    corpus.initialize()
    left = study(corpus, "first", "Optical assay measured growth.", {"limitation": "Calibration on open plots was not reported."})
    right = study(corpus, "second", "Optical response was measured separately.")
    alien = study(corpus, "alien", "Unselected private soil experiment.")
    scope = {"paper_ids": [left[0], right[0]]}
    with TestClient(create_app(corpus.path, discovery_transport=SampleTransport()), base_url="http://localhost") as client:
        gap = client.post("/api/research/gaps/generate", json=scope).json()["created"][0]
        assert client.post(PATH, json=scope | {"gap_id": gap}).status_code == 422
        assert client.post(f"/api/research/gaps/{gap}/challenge", json=scope | {"allow_external": True}).status_code == 201
        assert client.post(f"/api/research/gaps/{gap}/reviews", json=scope | {
            "decision": "narrow_scope", "note": "Compare only optical calibration under matched protocols.",
        }).status_code == 201
        response = client.post(PATH, json=scope | {"gap_id": gap})
        assert response.status_code == 201, response.text
        plan = response.json()
        assert plan["origin"]["gap_id"] == gap and plan["review_status"] == "draft"
        assert plan["gap_evidence"][0]["quote"] == "Calibration on open plots was not reported."
        assert plan["gap_evidence"][0]["id"] == left[2]
        assert plan["fields"]["question"]["kind"] == "evidence_derived_suggestion"
        assert plan["related_studies"] and plan["related_studies"][0]["citation"] is None
        assert plan["related_studies"][0]["status"] == "unreviewed"
        assert all(item["kind"] == "unverified_design_suggestion" for item in plan["suggestions"])
        assert client.post(PATH, json=scope | {"gap_id": gap, "premise_ids": [alien[2]]}).status_code == 404
        approval = {"decision": "approve_design", "note": "Reviewed the proposed test."}
        assert client.post(f"{PATH}/{plan['id']}/reviews", json=scope | approval).status_code == 422
        design = {key: f"Researcher specifies {key} for the proposed controlled optical assay." for key in REQUIRED if key != "question"}
        design["hypothesis"] = "Calibration may reduce drift.\n# Untrusted Markdown heading"
        revision = client.post(PATH, json=scope | {
            "previous_id": plan["id"], "fields": design, "adopt_fields": ["question"], "premise_ids": [right[2]],
        })
        assert revision.status_code == 201, revision.text
        revised = revision.json()
        assert revised["previous_id"] == plan["id"]
        assert revised["fields"]["question"]["adopted_from"] == "evidence_derived_suggestion"
        assert revised["fields"]["hypothesis"]["kind"] == "researcher_authored"
        assert [item["id"] for item in revised["researcher_evidence"]] == [right[2]]
        assert client.post(f"{PATH}/{plan['id']}/inspect", json=scope).json()["fields"] == plan["fields"]
        assert client.post(f"{PATH}/{revised['id']}/reviews", json=scope | approval).json()["review_status"] == "approve_design"
        exported = client.post(f"{PATH}/{revised['id']}/inspect?format=markdown", json=scope)
        assert f"/api/evidence/{left[2]}/page.png" in exported.text
        assert "\n    # Untrusted Markdown heading\n" in exported.text
        assert "## Related studies and counterexample screening" in exported.text
        assert client.post(f"{PATH}/{revised['id']}/inspect", json={"paper_ids": [left[0]]}).status_code == 404
        # A new gap assessment invalidates the approval, and the historical policy is preserved.
        assert client.post(f"/api/research/gaps/{gap}/reviews", json=scope | {
            "decision": "narrow_scope", "note": "Keep population fixed as well.",
        }).status_code == 201
        stale = client.post(f"{PATH}/{revised['id']}/inspect", json=scope).json()
        assert stale["stale"] and stale["review_status"] == "requires_review"
        assert stale["reviews"][0]["decision"] == "approve_design"
        assert client.delete("/api/papers/" + left[0]).status_code == 204
        assert client.post(f"{PATH}/{plan['id']}/inspect", json=scope).status_code == 404


def test_researcher_question_persists_without_credentials(tmp_path):
    corpus = Corpus(tmp_path / "plans.sqlite3")
    corpus.initialize()
    paper = study(corpus, "field", "Optical response was measured over a fixed interval.")
    scope = {"paper_ids": [paper[0]]}
    with TestClient(create_app(corpus.path), base_url="http://localhost") as client:
        saved = client.post(PATH, json=scope | {"fields": {"question": "Does calibration improve optical stability?"}})
        assert saved.status_code == 201, saved.text
        draft = saved.json()
        assert draft["origin"] == {"kind": "researcher_question"}
        assert any(item["field"] == "premises" and item["state"] == "missing" for item in draft["checklist"])
        assert not draft["reported_context"] and not draft["gap_evidence"]
        assert client.post(PATH, json=scope | {"fields": {"not_a_field": "unknown"}}).status_code == 422
    with TestClient(create_app(corpus.path), base_url="http://localhost") as client:
        assert client.post(PATH + "/history", json=scope).json()[0]["id"] == draft["id"]
        assert client.post(f"{PATH}/{draft['id']}/inspect", json=scope).json()["fields"] == draft["fields"]
