from fastapi.testclient import TestClient

from navigator.api import create_app
from navigator import store
from test_comparisons import study

PATH = "/api/research/reproducibility"


def dimension(key, weight, applicability="reviewer_decides"):
    return {"key": key, "weight": weight, "applicability": applicability, "requirement": "Check the exact disclosure."}


def test_scoped_assessment_weighting_review_and_restart(tmp_path):
    corpus = store.Corpus(tmp_path / "corpus.sqlite3")
    corpus.initialize()
    left = study(corpus, "first", "Random seed was 42.")
    right = study(corpus, "second", "No additional parameters were documented.")
    scope = {"paper_ids": [left[0], right[0]]}
    rubric = {"dimensions": [dimension("seed", 3, "required"), dimension("code", 2), dimension("protocol", 1)],
              "partial_credit": 25}
    with TestClient(create_app(corpus.path), base_url="http://localhost") as client:
        response = client.post(PATH, json=scope | {"rubric": rubric})
        assert response.status_code == 201, response.text
        runs = {run["paper_id"]: run for run in response.json()}
        report = runs[left[0]]
        assert report["scope"]["native_passages"] == 1
        assert [item["state"] for item in report["items"]] == ["partially_reported", "not_found", "partially_reported"]
        assert report["items"][2]["evidence"]["signal"] == "claim_context"
        assert report["reporting_scores"]["overall"] == {
            "applicable_weight": 6, "citation_covered_weight": 4, "reviewed_weight": 0,
            "earned_points": 100, "possible_points": 600,
        }
        again = client.post(PATH, json=scope | {"rubric": rubric}).json()
        assert {run["id"] for run in again} == {run["id"] for run in runs.values()}
        run = PATH + "/" + report["id"]
        assert client.post(run + "/inspect", json={"paper_ids": [right[0]]}).status_code == 404
        for passage, quote in [(left[2], "Random seed was 99."), (right[2], "No additional parameters"),
                               (None, None), (left[2], None)]:
            invalid = client.post(run + "/reviews", json=scope | {
                "dimension": "seed", "state": "fully_reported", "note": "Read the methods.",
                "passage_id": passage, "quote": quote,
            })
            assert invalid.status_code == 422
        assert client.post(run + "/reviews", json=scope | {
            "dimension": "seed", "state": "not_applicable", "note": "Required by the rubric.",
        }).status_code == 422

        approved = client.post(run + "/reviews", json=scope | {
            "dimension": "seed", "state": "fully_reported", "note": "The paper states the seed.",
            "passage_id": left[2], "quote": "Random seed was 42.",
        })
        assert approved.status_code == 201, approved.text
        assert approved.json()["reporting_scores"]["overall"]["earned_points"] == 325
        assert client.post(run + "/reviews", json=scope | {
            "dimension": "code", "state": "not_applicable", "note": "No software is required for this fixture.",
        }).json()["reporting_scores"]["overall"]["possible_points"] == 400
        alternate = client.post(PATH, json=scope | {"rubric": rubric | {"missing_policy": "reviewed_only"}}).json()
        assert all(item["reporting_scores"]["overall"]["possible_points"] == 0 for item in alternate)
        assert client.get(f"/api/evidence/{left[2]}").json()["quote"].startswith("Random seed was 42.")
    with TestClient(create_app(corpus.path), base_url="http://localhost") as client:
        saved = client.post(run + "/inspect", json=scope).json()
        assert saved["items"][0]["evidence"]["passage_id"] == left[2]
        assert saved["items"][0]["review_history"][0]["note"] == "The paper states the seed."
        assert saved["items"][0]["initial_assessment"]["state"] == "partially_reported"
        assert len(client.post(PATH + "/history", json=scope).json()) == 4
        assert client.delete("/api/papers/" + left[0]).status_code == 204
        assert client.post(run + "/inspect", json=scope).status_code == 404
        assert len(client.post(PATH + "/history", json=scope).json()) == 2
    with corpus.connect() as db:
        assert not db.execute("SELECT 1 FROM reproducibility_reviews").fetchall()
        assert not db.execute("PRAGMA foreign_key_check").fetchall()


def test_ocr_fixture_remains_unverifiable_and_changed_claim_review_marks_stale(tmp_path):
    corpus = store.Corpus(tmp_path / "corpus.sqlite3")
    corpus.initialize()
    native = study(corpus, "native", "Uses the reported protocol.")
    ocr = study(corpus, "ocr", "Random seed was 42.", ocr=True)
    scope = {"paper_ids": [native[0], ocr[0]]}
    with TestClient(create_app(corpus.path), base_url="http://localhost") as client:
        response = client.post(PATH, json=scope | {"rubric": {
            "dimensions": [dimension("seed", 1), dimension("protocol", 1)],
        }})
        reports = {run["paper_id"]: run for run in response.json()}
        assert reports[ocr[0]]["items"][0]["state"] == "unverifiable"
        assert reports[ocr[0]]["items"][0]["evidence"]["extraction"] == "ocr"
        initial = reports[native[0]]
        assert initial["items"][1]["state"] == "partially_reported"
        assert client.post(f"/api/research/claims/{native[1]}/reviews", json=scope | {
            "decision": "rejected", "note": "Incorrect interpretation.",
        }).status_code == 201
        result = client.post(f"{PATH}/{initial['id']}/inspect", json=scope).json()
        assert result["stale_dimensions"] == ["protocol"]
        assert result["items"][1]["state"] == "unverifiable"
        assert result["items"][1]["evidence"] is None
        assert result["items"][1]["initial_assessment"]["evidence"]["claim_id"] == native[1]


def test_schema_nine_migrates_without_remapping_sources(tmp_path):
    corpus = store.Corpus(tmp_path / "nine.sqlite3")
    with corpus.connect() as db:
        for statement in (*store.SCHEMA, *store.OCR_MIGRATION, store.LAYOUT_MIGRATION,
                          *store.JOB_MIGRATION, *store.RETRIEVAL_MIGRATION, *store.CLAIM_MIGRATION,
                          *store.COMPARISON_MIGRATION, *store.DISCOVERY_MIGRATION, *store.GAP_MIGRATION):
            db.execute(statement)
        db.execute("PRAGMA user_version=9")
    paper, claim, passage = study(corpus, "existing", "Original report.")
    with corpus.connect() as db:
        db.execute("INSERT INTO claim_reviews(claim_id,decision,note) VALUES(?,'confirmed','original review')", (claim,))
        db.execute("INSERT INTO research_gaps(id,claim_id,passage_id,algorithm,hypothesis) VALUES('g',?,?,?,'{}')",
                   (claim, passage, "legacy"))
        db.execute("INSERT INTO research_gap_scope VALUES('g',?)", (paper,))
    corpus.initialize()
    corpus.initialize()
    assert corpus.get_passage(passage)["quote"].startswith("Original report.")
    with corpus.connect() as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 16
        assert db.execute("SELECT note FROM claim_reviews").fetchone()[0] == "original review"
        assert db.execute("SELECT passage_id FROM research_gaps").fetchone()[0] == passage
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
