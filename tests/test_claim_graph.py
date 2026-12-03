import json

from fastapi.testclient import TestClient

from navigator.api import create_app
from navigator.store import Corpus, JOB_MIGRATION, LAYOUT_MIGRATION, OCR_MIGRATION, RETRIEVAL_MIGRATION, SCHEMA
from test_orchestration import FIRST, SECOND, SETTINGS, add_corpus, envelope


def extraction_transport(_key, payload):
    assert payload["text"]["format"]["name"] == "scientific_claims"
    assert payload["tools"] == [] and payload["store"] is False
    evidence, = json.loads(payload["input"])["evidence"]
    citation = {part: evidence[part] for part in ("passage_id", "paper_id", "page")}
    citation["quotation"] = evidence["excerpt"]
    value = "spectroscopy" if evidence["paper_id"] == FIRST else "optical detector"
    return envelope({"claims": [{
        "statement": evidence["excerpt"], "supporting": [citation], "contradictory": [],
        "context": [
            {"kind": "method", "exact_value": value, "passage_id": citation["passage_id"]},
            {"kind": "dataset", "exact_value": "Imaginary-23", "passage_id": citation["passage_id"]},
        ],
    }]})


def extract(client, paper, passage=None):
    return client.post("/api/research/claims/extract", json={
        "paper_id": paper, "passage_ids": [passage or paper + ".1.2"], "allow_external": True,
    })


def graph(client, *scope, **filters):
    response = client.post("/api/research/graph", json={"paper_ids": list(scope), **filters})
    assert response.status_code == 200, response.text
    return response.json()


def test_extract_persist_review_connect_and_reopen_claims(tmp_path):
    corpus = add_corpus(tmp_path / "graph.sqlite3")
    with TestClient(create_app(corpus.path, research_settings=SETTINGS, research_transport=extraction_transport),
                    base_url="http://localhost") as client:
        first_result = extract(client, FIRST).json()
        second_result = extract(client, SECOND).json()
        first, = first_result["created"]
        second, = second_result["created"]
        assert first_result["warnings"] == [{"claim_id": first, "reason": "context_value_not_in_cited_quotation"}]
        assert extract(client, FIRST).json()["existing"] == [first]
        assert extract(client, FIRST, SECOND + ".1.2").status_code == 422
        assert len(graph(client, FIRST, match="spectroscopy")["claims"]) == 1
        assert not graph(client, FIRST, match="optical")["claims"]
        assert graph(client, FIRST, SECOND, limit=1)["has_more"]
        unauthorized = client.post(f"/api/research/claims/{first}/reviews",
                                   json={"paper_ids": [SECOND], "decision": "confirmed", "note": "Excluded scope"})
        assert unauthorized.status_code == 404
        for decision in ["needs_review", "confirmed"]:
            assert client.post(f"/api/research/claims/{first}/reviews",
                               json={"paper_ids": [FIRST], "decision": decision, "note": "Checked the source."}).status_code == 201
        link = {"source_id": first, "target_id": second, "relationship": "qualifies",
                "rationale": "The second report used a separate measurement method."}
        assert client.post("/api/research/relationships", json=link | {"paper_ids": [FIRST]}).status_code == 404
        assert client.post("/api/research/relationships", json=link | {"paper_ids": [FIRST, SECOND]}).status_code == 201

    with TestClient(create_app(corpus.path), base_url="http://localhost") as client:
        result = graph(client, FIRST, SECOND)
        assert result["schema_version"] == 1
        claim = next(item for item in result["claims"] if item["id"] == first)
        assert claim["extraction_model"] == SETTINGS.model
        assert claim["verification_status"] == "citation_validated"
        assert claim["review_status"] == "confirmed"
        assert [item["decision"] for item in claim["review_history"]] == ["confirmed", "needs_review"]
        assert [item["exact_value"] for item in claim["context"]] == ["spectroscopy"]
        citation, = claim["evidence"]
        assert citation["page"] == 1 and citation["bbox"] == [12.0, 20.0, 100.0, 60.0]
        assert client.get(f"/api/evidence/{citation['passage_id']}").json()["quote"] == citation["quotation"]
        assert result["relationships"][0]["assessment"] == "human_review"
        assert not graph(client, FIRST)["relationships"]
        assert client.delete(f"/api/papers/{SECOND}").status_code == 204
        assert not graph(client, FIRST, SECOND)["relationships"]
        assert not graph(client, SECOND)["claims"]


def test_rejects_unapproved_and_fabricated_claim_extraction(tmp_path):
    corpus = add_corpus(tmp_path / "graph.sqlite3")
    received = []

    def bad_transport(key, payload):
        received.append(payload)
        value = json.loads(extraction_transport(key, payload)["output"][0]["content"][0]["text"])
        value["claims"][0]["supporting"][0]["page"] = 99
        return envelope(value)

    with TestClient(create_app(corpus.path, research_settings=SETTINGS, research_transport=bad_transport),
                    base_url="http://localhost") as client:
        refused = client.post("/api/research/claims/extract",
                              json={"paper_id": FIRST, "passage_ids": [FIRST + ".1.2"], "allow_external": False})
        assert refused.status_code == 422 and not received
        result = extract(client, FIRST).json()
        assert result["created"] == []
        assert result["warnings"][0]["reason"] == "invalid_or_missing_citation"
        assert not graph(client, FIRST)["claims"]


def test_schema_5_migrates_with_existing_citations(tmp_path):
    corpus = Corpus(tmp_path / "legacy.sqlite3")
    with corpus.connect() as db:
        for schema in (*SCHEMA, *OCR_MIGRATION, LAYOUT_MIGRATION, *JOB_MIGRATION, *RETRIEVAL_MIGRATION):
            db.execute(schema)
        db.execute("PRAGMA user_version = 5")
        db.execute("""INSERT INTO papers(id, filename, page_count, pages_without_text, parser_version, pdf)
                   VALUES (?, 'legacy.pdf', 1, '[]', '1', x'00')""", (FIRST,))
        db.execute("""INSERT INTO passages(id, paper_id, ordinal, page, bbox, kind, quote)
                   VALUES (?, ?, 1, 1, '[1,2,3,4]', 'text', 'Existing evidence')""", (FIRST + ".1.1", FIRST))
    corpus.initialize()
    assert corpus.get_passage(FIRST + ".1.1")["quote"] == "Existing evidence"
    with corpus.connect() as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 14
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
