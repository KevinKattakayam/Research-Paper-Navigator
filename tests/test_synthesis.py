import csv
import io

from fastapi.testclient import TestClient

from navigator.api import create_app
from navigator.store import Corpus
from test_comparisons import study

PATH = "/api/research/synthesis"


def test_evidence_matrix_scopes_filters_reviews_and_exports(tmp_path):
    corpus = Corpus(tmp_path / "matrix.sqlite3")
    corpus.initialize()
    first = study(corpus, "first", "=A reported score 40%.", {"numerical_result": "40%", "limitation": "Small sample."})
    second = study(corpus, "second", "A reported score 50%.", {"numerical_result": "50%"})
    outside = study(corpus, "outside", "Another dataset has a private score.", {"dataset": "Private corpus"})
    scope = {"paper_ids": [first[0], second[0]]}
    with TestClient(create_app(corpus.path), base_url="http://localhost") as client:
        gap = client.post("/api/research/gaps/generate", json=scope).json()["created"][0]
        comparison = client.post("/api/research/comparisons", json=scope | {
            "left_id": first[1], "right_id": second[1],
        }).json()
        assert client.post(f"/api/research/comparisons/{comparison['id']}/reviews", json=scope | {
            "decision": "corrected", "relationship": "partial_agreement", "note": "Checked the two passages.",
        }).status_code == 201
        assert client.post("/api/research/reproducibility", json=scope).status_code == 201
        numeric = client.post("/api/research/numerical", json=scope | {
            "claim_ids": [first[1], second[1]], "operation": "percentage_points",
            "operands": [{"source_id": first[2], "original": "40%", "unit": "%"},
                         {"source_id": second[2], "original": "50%", "unit": "%"}],
        })
        assert numeric.status_code == 201, numeric.text
        result = client.post(PATH, json=scope)
        assert result.status_code == 200, result.text
        matrix = result.json()
        assert [paper["id"] for paper in matrix["papers"]] == scope["paper_ids"]
        assert outside[2] not in result.text
        rows = {row["key"]: row["cells"] for row in matrix["rows"]}
        assert rows["gaps"][0]["entries"][0]["provenance"]["gap_id"] == gap
        assert rows["gaps"][1]["state"] == "unavailable"
        assert rows["comparisons"][1]["entries"][0]["text"] == "partial agreement"
        assert len(rows["comparisons"][1]["entries"][0]["citations"]) == 2
        assert rows["reproducibility"][0]["entries"][0]["provenance"]["rubric_version"]
        assert rows["calculations"][0]["entries"][0]["provenance"]["calculation_id"] == numeric.json()["id"]
        for cells in rows.values():
            for cell in cells:
                for entry in cell["entries"]:
                    if entry["kind"] in {"document_metadata", "unavailable"}:
                        continue
                    assert entry["citations"]
                    for citation in entry["citations"]:
                        stored = client.get(f"/api/evidence/{citation['id']}")
                        assert citation["quote"] in stored.json()["quote"]
                        assert stored.json()["page"] == citation["page"]
        filtered = client.post(PATH, json={"paper_ids": [first[0], outside[0]], "dataset": " GrowthBench ",
                                           "metric": "growth response", "dimensions": ["datasets"]}).json()
        assert filtered["filtered_out"] == [outside[0]]
        assert [row["key"] for row in filtered["rows"]] == ["datasets"]
        csv_result = client.post(PATH + "?format=csv", json=scope | {"dimensions": ["claims"]})
        exported = list(csv.DictReader(io.StringIO(csv_result.text)))
        assert exported[0]["text"].startswith("'=A reported score")
        assert exported[0]["citation_ids"] == first[2]
        assert csv_result.headers["content-disposition"].endswith('matrix.csv"')
        assert client.post(f"/api/research/claims/{first[1]}/reviews", json=scope | {
            "decision": "rejected", "note": "Correction withdrawn.",
        }).status_code == 201
        revised = client.post(PATH, json=scope | {"dimensions": ["claims", "comparisons", "calculations"]}).json()
        assert revised["rows"][0]["cells"][0]["state"] == "unavailable"
        assert revised["rows"][1]["cells"][1]["state"] == "unavailable"
        assert revised["rows"][2]["cells"][1]["state"] == "unavailable"
        assert client.delete("/api/papers/" + first[0]).status_code == 204
        assert client.post(PATH, json=scope).status_code == 404
