import csv
import io

import pytest
from fastapi.testclient import TestClient

from navigator.api import create_app
from navigator.impact import Query, inspect, signal
from navigator.store import Corpus
from navigator.workflows import Action, Definition, WorkflowQueue
from test_comparisons import study
from test_orchestration import FIRST, SECOND, add_corpus


@pytest.fixture
def corpus(tmp_path):
    return add_corpus(tmp_path / "reports.sqlite3")


def body(scope=None, **kwargs):
    return {"paper_ids": scope or [FIRST], "title": "Spectroscopy report", "template": "paper",
            "objective": "Document reported calibration.", **kwargs}


def test_saved_reports_revision_review_and_six_formats(corpus):
    with TestClient(create_app(corpus.path), base_url="http://localhost") as client:
        scope = {"paper_ids": [FIRST]}
        draft = body(title="<script>alert(3)</script>", objective="=SUM(A1:A10)", interpretation="<img src=x onerror=alert(1)>")
        r = client.post("/api/reports", json=draft)
        assert r.status_code == 201, r.text
        version = r.json()
        url = f"/api/reports/{version['id']}"
        source = version["citations"][0]
        assert source["page"] == 1 and source["id"].startswith(FIRST)
        assert source["quote"] in corpus.get_passage(source["id"])["quote"]
        assert client.post(url + "/preview", json={"paper_ids": [SECOND]}).status_code == 404
        assert client.post(url + "/export/json", json={"paper_ids": [SECOND]}).status_code == 404
        assert client.post("/api/reports/history", json={"paper_ids": [SECOND]}).json() == []
        assert client.post(url + "/review", json=scope | {"decision": "reviewed", "note": "Looked at source."}).status_code == 422
        review = client.post(url + "/review", json=scope | {"decision": "reviewed", "note": "Looked at source.", "confirmed": True})
        assert review.status_code == 200, review.text
        assert review.json()["review_status"] == "reviewed"
        for kind in ("json", "md", "html", "csv", "bib", "ris"):
            exported = client.post(url + "/export/" + kind, json=scope)
            assert exported.status_code == 200, exported.text
            assert f"research-report.{kind}" in exported.headers["content-disposition"]
            if kind == "json":
                assert exported.json()["citations"][0]["id"] == source["id"]
            elif kind == "html":
                assert "<script>" not in exported.text and "<img" not in exported.text
                assert "&lt;script&gt;" in exported.text and source["id"] in exported.text
            elif kind == "csv":
                assert ["Research scope", "'=SUM(A1:A10)"] in list(csv.reader(io.StringIO(exported.text)))
            elif kind == "md":
                assert "&lt;img" in exported.text and source["id"] in exported.text
            else:
                assert FIRST in exported.text and "Carbon methods" in exported.text
        changed = client.post("/api/reports", json=draft | {"previous_id": version["id"], "title": "Revised spectroscopy report"})
        assert changed.status_code == 201, changed.text
        assert changed.json()["revision"] == 2
        assert client.post(url + "/preview", json=scope).json()["dependency_status"]["state"] == "superseded"
        assert client.post("/api/reports", json=draft | {"previous_id": version["id"]}).status_code == 409
        assert client.delete(f"/api/papers/{FIRST}").status_code == 204
        assert client.post(url + "/preview", json=scope).status_code == 404
    with corpus.connect() as db:
        assert db.execute("SELECT count(*) FROM research_reports").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM report_reviews").fetchone()[0] == 0
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
        assert db.execute("PRAGMA quick_check").fetchone()[0] == "ok"


def test_artifact_provenance_missing_sources_and_transitive_staleness(corpus):
    paper, claim, passage = study(corpus, "assay", "The assay measured optical response.")
    queue = WorkflowQueue(corpus)
    workflow = queue.create(Definition(template="explore", objective="Optical response assay", paper_ids=[paper]))
    queue.action(workflow["id"], "start", Action(paper_ids=[paper]))
    assert queue.run_one()
    report_run = queue.create(Definition(template="report", objective="Prepare cited optical assay report",
                                         paper_ids=[paper], input_id=workflow["id"]))
    queue.action(report_run["id"], "start", Action(paper_ids=[paper]))
    assert queue.run_one()
    report_run = queue.inspect(report_run["id"], [paper])
    assert report_run["status"] == "completed"
    artifact = report_run["steps"][0]["result"]["artifacts"][0]
    assert artifact["kind"] == "report"
    selected = [paper]
    with TestClient(create_app(corpus.path), base_url="http://localhost") as client:
        refs = [{"kind": "claim", "id": claim}, {"kind": "workflow", "id": workflow["id"]}]
        draft = body(selected, template="combined", artifacts=refs, citations=[passage])
        assert client.post("/api/reports", json=draft | {"citations": [f"{SECOND}.1.1"]}).status_code == 404
        assert client.post("/api/reports", json=draft | {"citations": [f"{paper}.1.99"]}).status_code == 404
        assert client.post("/api/reports", json=draft | {"paper_ids": [SECOND], "citations": []}).status_code == 404
        r = client.post("/api/reports", json=draft)
        assert r.status_code == 201, r.text
        report = r.json()
        native = client.post(f"/api/reports/{artifact['id']}/preview", json={"paper_ids": selected})
        assert native.json()["artifacts"][0]["id"] == workflow["id"]
        assert report["citations"][0]["id"] == passage
        assert report["artifacts"][0]["findings"][0]["evidence"] == [passage]
        assert report["artifacts"][1]["id"] == workflow["id"]
        graph = inspect(corpus, Query(paper_ids=selected, kind="report", native_id=report["id"], direction="upstream"))
        assert {"report", "workflow", "claim", "passage"}.issubset({node["kind"] for node in graph["nodes"]})
        with corpus.connect() as db:
            signal(db, "claim", claim, "claim_revised")
        endpoint = "/api/reports/" + report["id"]
        stale = client.post(endpoint + "/preview", json={"paper_ids": selected}).json()
        assert stale["dependency_status"]["state"] == "stale"
        assert not stale["citations"] and not stale["artifacts"]
        assert client.post(endpoint + "/export/json", json={"paper_ids": selected}).status_code == 409
        # Corrected claims can be cited in new reports. A stale source-derived artifact needs a fresh analysis.
        assert client.post("/api/reports", json=draft).status_code == 201
        with corpus.connect() as db:
            signal(db, "passage", passage, "passage_revised")
        assert client.post("/api/reports", json=draft).status_code == 409
        with corpus.connect() as db:
            db.execute("DELETE FROM passages WHERE id=?", (passage,))
        assert client.post(endpoint + "/preview", json={"paper_ids": selected}).status_code == 404
