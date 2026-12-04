from decimal import Decimal

from fastapi.testclient import TestClient

from navigator.api import create_app
from navigator.store import Corpus, fingerprint
from test_comparisons import study
from test_structure import academic_pdf

PATH = "/api/research/numerical"


def value(source, original, unit):
    return {"source_id": source, "original": original, "unit": unit}


def test_percentages_direction_rounding_and_persisted_scope(tmp_path):
    corpus = Corpus(tmp_path / "math.sqlite3")
    corpus.initialize()
    paper, _, source = study(corpus, "rates", "The baseline was 80%, the candidate was 84%, and the relative change was 5.0%.")
    other = study(corpus, "other", "A separate sample.")
    route = {"paper_ids": [paper], "context_note": "Both values use the same dataset, accuracy metric, and evaluation protocol.",
             "operands": [value(source, "80%", "%"), value(source, "84%", "%")]}
    with TestClient(create_app(corpus.path), base_url="http://localhost") as client:
        result = client.post(PATH, json=route | {"operation": "percentage_points"}).json()
        assert Decimal(result["result"]["value"]) == 4 and result["result"]["unit"] == "percentage points"
        assert result["operands"][0]["normalized"] == "0.80"
        assert result["operands"][0]["source"]["id"] == source
        assert client.post(PATH, json=route | {"operation": "percentage_points"}).json()["id"] == result["id"]
        relative = client.post(PATH, json=route | {
            "operation": "relative_change", "direction": "lower", "reported_change": value(source, "5.0%", "%"),
        }).json()
        assert Decimal(relative["result"]["value"]) == 5
        assert relative["reported_change"]["matches_at_reported_precision"]
        assert relative["result"]["direction_outcome"] == "worsened"
        ratio = client.post(PATH, json=route | {"operation": "ratio", "direction": "higher"}).json()
        assert Decimal(ratio["result"]["value"]) == Decimal("1.05")
        assert ratio["result"]["direction_outcome"] == "improved"
        assert client.post(PATH, json=route | {"operation": "percentage_points", "context_note": ""}).status_code == 422
        assert client.post(PATH, json=route | {"operation": "relative_change", "operands": [
            value(source, "80%", "fraction"), value(source, "84%", "%"),
        ]}).status_code == 422
        stored = PATH + "/" + result["id"] + "/inspect"
        assert client.post(stored, json={"paper_ids": [other[0]]}).status_code == 404
        assert client.post(stored, json={"paper_ids": [paper]}).json()["id"] == result["id"]
        assert client.delete("/api/papers/" + paper).status_code == 204
        assert client.post(stored, json={"paper_ids": [paper]}).status_code == 404


def test_context_scope_and_claim_staleness(tmp_path):
    corpus = Corpus(tmp_path / "math.sqlite3")
    corpus.initialize()
    left = study(corpus, "left", "Reported score: 40%.", {"numerical_result": "40%"})
    right = study(corpus, "right", "Reported score: 50%.", {"numerical_result": "50%"})
    unmatched = study(corpus, "unmatched", "Reported score: 55%.", {
        "numerical_result": "55%", "dataset": "Unrelated",
    })
    with TestClient(create_app(corpus.path), base_url="http://localhost") as client:
        scope = {"paper_ids": [left[0], right[0], unmatched[0]]}
        spec = scope | {"operation": "percentage_points", "operands": [value(left[2], "40%", "%"), value(right[2], "50%", "%")]}
        assert client.post(PATH, json=spec).status_code == 422
        verified = client.post(PATH, json=spec | {"claim_ids": [left[1], right[1]]})
        assert verified.status_code == 201, verified.text
        result = verified.json()
        assert result["compatibility"]["status"] == "matching_claim_context"
        assert Decimal(result["result"]["value"]) == 10
        assert client.post(PATH, json=spec | {
            "claim_ids": [left[1], unmatched[1]],
            "operands": [value(left[2], "40%", "%"), value(unmatched[2], "55%", "%")],
        }).status_code == 422
        assert client.post(PATH, json=spec | {"claim_ids": [left[1], right[1]], "paper_ids": [left[0]]}).status_code == 404
        assert client.post(f"/api/research/claims/{left[1]}/reviews", json=scope | {
            "decision": "rejected", "note": "Reviewer rejected this claim.",
        }).status_code == 201
        recovered = client.post(f"{PATH}/{result['id']}/inspect", json=scope).json()
        assert recovered["stale_claim_ids"] == [left[1]]
        assert client.post(PATH, json=spec | {"claim_ids": [left[1], right[1]]}).status_code == 422


def test_table_geometry_zero_baseline_missing_cells_and_confidence_interval(tmp_path):
    corpus = Corpus(tmp_path / "math.sqlite3")
    corpus.initialize()
    paper, _, passage = study(corpus, "interval", "0 and 9 samples. 95% CI [0.82, 0.94].")
    ocr = study(corpus, "ocr", "Timing was 14 s.", ocr=True)
    contents = academic_pdf()
    table_paper = fingerprint(contents)
    with TestClient(create_app(corpus.path), base_url="http://localhost") as client:
        assert client.post("/api/papers", files={"files": ("table.pdf", contents, "application/pdf")}).status_code == 200
        cell = f"{table_paper}.layout1.grid.1.2.2"
        spec = {"paper_ids": [table_paper], "operation": "convert", "target_unit": "ms",
                "operands": [value(cell, "1.25", "s")]}
        converted = client.post(PATH, json=spec).json()
        assert Decimal(converted["result"]["value"]) == 1250
        proof = converted["operands"][0]["source"]
        assert proof["page"] == 2 and proof["kind"] == "table_cell" and proof["bbox"]
        assert client.get(proof["preview"]).headers["content-type"] == "image/png"
        report = client.post("/api/reports", json={
            "paper_ids": [table_paper], "title": "Conversion verification", "objective": "Verify the reported timing.",
            "template": "calculation", "artifacts": [{"kind": "calculation", "id": converted["id"]}],
        })
        assert report.status_code == 201, report.text
        assert report.json()["artifacts"][0]["findings"][0]["evidence"] == [cell]
        assert report.json()["citations"][0]["bbox"] == proof["bbox"]
        assert client.post(PATH, json=spec | {"target_unit": "kg"}).status_code == 422
        assert client.post(PATH, json=spec | {"operands": [value(cell, "1", "s")]}).status_code == 422
        assert client.post(PATH, json=spec | {"operands": [value(f"{table_paper}.layout1.grid.1.3.2", "0", "s")]}).status_code == 404
        assert client.post(PATH, json=spec | {"paper_ids": [ocr[0]], "operands": [value(ocr[2], "14", "s")]}).status_code == 422
        zero = {"paper_ids": [paper], "context_note": "These refer to the same sample counting protocol.",
                "operands": [value(passage, "0", "count"), value(passage, "9", "count")]}
        assert client.post(PATH, json=zero | {"operation": "relative_change"}).status_code == 422
        assert client.post(PATH, json=zero | {"operation": "sample_size_difference"}).json()["result"]["value"] == "9"
        interval = client.post(PATH, json={"paper_ids": [paper], "operation": "reported_interval",
                              "operands": [value(passage, "95% CI [0.82, 0.94]", "fraction")]})
        assert interval.status_code == 201, interval.text
        assert interval.json()["result"] == {"confidence_level_percent": "95", "lower": "0.82", "upper": "0.94", "unit": "fraction"}
        with corpus.connect() as db:
            db.execute("DELETE FROM paper_layouts WHERE paper_id=?", (table_paper,))
        assert client.post(f"{PATH}/{converted['id']}/inspect", json={"paper_ids": [table_paper]}).status_code == 404
        assert client.post(f"/api/reports/{report.json()['id']}/export/json",
                           json={"paper_ids": [table_paper]}).status_code == 409
