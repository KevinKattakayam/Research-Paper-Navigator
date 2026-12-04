"""Systematic review tests driven by local papers and mocked discovery."""

import csv
import io
import time

from fastapi.testclient import TestClient

from navigator.api import create_app
from navigator.store import Corpus
from test_comparisons import study
from test_discovery import ARXIV, SampleTransport

PATH = "/api/research/literature"


def protocol(**fields):
    return {"title": "Controlled calibration review", "objectives": "Compare optical benchmark methods.",
            "questions": ["Does calibration change drift?"], "inclusion": ["Reports optical methods"],
            "exclusion": ["No benchmark"], "search_terms": ["optical trees"], "from_year": 2020, "to_year": 2027,
            "providers": ["crossref", "arxiv"], "extraction_fields": ["Methodology", "Outcome"], **fields}


def screening(client, base, candidate, version, **fields):
    return client.post(f"{base}/candidates/{candidate}/screen",
                       json={"protocol_id": version, "stage": "full_text", "decision": "included",
                             "reason": "Meets the method criterion.", "confirm": True, **fields})


def test_scoped_review_protocol_revisions_and_evidence_dependencies(tmp_path):
    path = tmp_path / "review.sqlite3"
    corpus = Corpus(path)
    corpus.initialize()
    left = study(corpus, "left", "=SUM(1,2) was the example calibration formula.")
    right = study(corpus, "right", "Calibration used a standard sensor.")
    outside = study(corpus, "outside", "Another study has an unselected paper.")
    with TestClient(create_app(path), base_url="http://localhost") as client:
        spec = protocol(categories=["Field study"])
        created = client.post(PATH, json=spec).json()
        version, base = created["id"], f"{PATH}/{created['review_id']}"
        use = {"protocol_id": version, "paper_ids": [left[0], right[0]]}
        assert client.post(base + "/papers", json=use).status_code == 201
        assert client.post(base + "/papers", json=use).status_code == 201
        review = client.get(base).json()
        assert review["flow"]["candidates"] == 2 and review["flow"]["unscreened"] == 2
        candidates = {item["paper_id"]: item["id"] for item in review["candidates"]}
        a, b = candidates[left[0]], candidates[right[0]]
        assert screening(client, base, a, version, confirm=False).status_code == 422
        assert screening(client, base, a, version, stage="title").status_code == 409
        assert screening(client, base, a, version, stage="abstract", decision="excluded").status_code == 409
        assert screening(client, base, a, version, passage_id=outside[2]).status_code == 404
        assert screening(client, base, a, version, decision="duplicate", duplicate_of=b).status_code == 201
        assert screening(client, base, b, version, decision="duplicate", duplicate_of=a).status_code == 409
        assert screening(client, base, a, version, decision="excluded", reason="=Confounded").status_code == 201
        assert client.get(base).json()["exclusion_reasons"] == {"=Confounded": 1}
        assert screening(client, base, a, version, categories=["Unconfigured"]).status_code == 409
        for item, source in ((a, left[2]), (b, right[2])):
            assert screening(client, base, item, version, passage_id=source, categories=["Field study"]).status_code == 201
        assert client.get(base).json()["included_categories"] == {"Field study": 2}
        extract = f"{base}/candidates/{a}/extract"
        requirements = {"protocol_id": version, "field": "Methodology", "state": "reported"}
        assert client.post(extract, json=requirements | {"passage_id": right[2], "quote": "Calibration"}).status_code == 409
        assert client.post(extract, json=requirements | {"passage_id": left[2], "quote": "Invented text"}).status_code == 409
        evidence = client.post(extract, json=requirements | {"passage_id": left[2], "quote": "=SUM(1,2)"}).json()
        assert client.post(extract, json={"protocol_id": version, "field": "Outcome", "state": "unavailable"}).status_code == 201
        assert client.post(base + "/synthesis", json=use | {"paper_ids": [left[0], outside[0]]}).status_code == 409
        synthesis = client.post(base + "/synthesis", json=use)
        assert synthesis.status_code == 201, synthesis.text
        identity = synthesis.json()["id"]
        assert client.post(base + "/synthesis", json=use).json()["id"] == identity
        report = client.post("/api/reports", json={
            "paper_ids": use["paper_ids"], "title": "Included calibration studies", "objective": "Summarize the protocol evidence.",
            "template": "literature_synthesis", "artifacts": [{"kind": "literature_synthesis", "id": identity}],
        })
        assert report.status_code == 201, report.text
        findings = report.json()["artifacts"][0]["findings"]
        assert findings[0]["text"] == "Controlled calibration review · Revision 1"
        assert not any(item["label"] == "Recorded search" for item in findings)
        graph = client.post("/api/research/impact", json={
            "paper_ids": use["paper_ids"], "kind": "literature_synthesis", "native_id": identity, "direction": "upstream",
        }).json()
        assert {(item["kind"], item["native_id"]) for item in graph["nodes"]} >= {
            ("literature_extraction", str(evidence["id"])), ("passage", left[2]), ("literature_protocol", str(version)),
        }
        rows = list(csv.DictReader(io.StringIO(client.get(base + "?format=csv").text)))
        exported = next(row for row in rows if row["Quote"])
        assert exported["Quote"] == "'=SUM(1,2)" and exported["Passage ID"] == left[2]
        assert client.post(base + "/protocol", json=spec | {"previous_protocol_id": version,
                                                           "inclusion": ["Requires external calibration"]}).status_code == 201
        review = client.get(base).json()
        assert review["current"]["revision"] == 2
        assert review["flow"]["included"] == 0 and review["flow"]["unresolved"] == 2
        assert review["candidates"][0]["needs_reassessment"]
        assert review["syntheses"][0]["state"] == "requires_review"
        report_preview = client.post(f"/api/reports/{report.json()['id']}/preview", json={"paper_ids": use["paper_ids"]})
        assert not report_preview.json()["available"]
        old_protocol = client.post("/api/research/impact", json={
            "paper_ids": use["paper_ids"], "kind": "literature_protocol", "native_id": str(version),
        }).json()
        assert old_protocol["nodes"][0]["state"] == "superseded"
        history = client.get(f"{base}/candidates/{a}/history").json()
        assert [row["decision"] for row in history] == ["included", "excluded", "duplicate"]
        assert all(event["protocol_id"] == version for event in history)
        assert screening(client, base, a, version).status_code == 409
        new = review["current"]["id"]
        assert screening(client, base, a, new, passage_id=left[2]).status_code == 201
        assert client.post(extract, json=requirements | {"protocol_id": new, "passage_id": left[2], "quote": "=SUM(1,2)"}).status_code == 201
        assert client.delete(f"/api/papers/{left[0]}").status_code == 204
        after = client.get(base).json()
        assert after["flow"]["requires_full_text"] == 1
        assert "=SUM(1,2)" not in client.get(base + "?format=csv").text
        with corpus.connect() as db:
            assert not db.execute("SELECT * FROM literature_extractions WHERE passage_id=?", (left[2],)).fetchall()
    with TestClient(create_app(path), base_url="http://localhost") as client:
        assert len(client.get(base).json()["revisions"]) == 2
        assert client.get(base).json()["flow"]["ever_screened"] == 2


def test_mocked_search_reuse_and_verified_preprint_link(tmp_path):
    mock = SampleTransport()
    with TestClient(create_app(tmp_path / "review.sqlite3", discovery_transport=mock), base_url="http://localhost") as client:
        established = client.post(PATH, json=protocol(final_stage="abstract")).json()
        base, version = f"{PATH}/{established['review_id']}", established["id"]
        assert client.post(base + "/search", json={"protocol_id": version, "term": 0, "allow_external": False}).status_code == 422
        assert mock.calls == []
        result = client.post(base + "/search", json={"protocol_id": version, "term": 0, "allow_external": True}).json()
        assert len(mock.calls) == 2
        assert client.post(f"/api/discovery/history/{result['history_id']}/save", json={"name": "Optical calibration"}).status_code == 200
        copied = client.post(base + "/collect", json={"protocol_id": version, "history_id": result["history_id"]})
        assert copied.json()["already_collected"]
        second = client.post(base + "/search", json={"protocol_id": version, "term": 0, "allow_external": True}).json()
        assert second["reused"] == 1 and len(mock.calls) == 2
        review = client.get(base).json()
        candidate, = review["candidates"]
        assert candidate["access"] == "abstract_only" and candidate["has_import"]
        assert review["flow"]["collected_records"] == 2 and review["flow"]["deduplicated_at_collection"] == 1
        assert review["searches"][0]["coverage"]["providers"][0]["status"] == "partial"
        base_candidate = f"{base}/candidates/{candidate['id']}"
        assert screening(client, base, candidate["id"], version, stage="abstract").status_code == 201
        exact_history = client.get(base_candidate + "/history").json()
        assert any(item["abstract"] == "Original preprint abstract." for item in exact_history[0]["source_basis"])
        assert client.post(base_candidate + "/link-import", json={"protocol_id": version}).status_code == 409
        submission = client.post(base_candidate + "/import", json={"protocol_id": version, "confirm_authorized_download": True})
        assert submission.status_code == 202, submission.text
        for _ in range(80):
            response = client.post(base_candidate + "/link-import", json={"protocol_id": version})
            if response.status_code == 201:
                break
            time.sleep(.05)
        assert response.status_code == 201, response.text
        assert mock.calls[-1] == ("arxiv_pdf", "/pdf/" + ARXIV)
        assert client.get(base).json()["candidates"][0]["basis"] == "verified_preprint"


def test_disabled_discovery_records_no_synthetic_search(tmp_path):
    with TestClient(create_app(tmp_path / "review.sqlite3"), base_url="http://localhost") as client:
        created = client.post(PATH, json=protocol()).json()
        base = f"{PATH}/{created['review_id']}"
        refused = client.post(base + "/search", json={"protocol_id": created["id"], "term": 0, "allow_external": True})
        assert refused.status_code == 503
        assert client.get(base).json()["searches"] == []
