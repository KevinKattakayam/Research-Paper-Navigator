"""Manually annotated, generated academic layout fixtures."""

import pymupdf
from fastapi.testclient import TestClient

from navigator.api import create_app
from navigator.pdf import parse_pdf
from navigator.store import Corpus, fingerprint
from navigator.structure import build_structure


def draw_grid(page, top, texts):
    for x in (60, 180, 300):
        page.draw_line((x, top), (x, top + 72))
    for y in (top, top + 24, top + 48, top + 72):
        page.draw_line((60, y), (300, y))
    for index, row in enumerate(texts):
        for x, value in zip((70, 190), row, strict=True):
            if value:
                page.insert_text((x, top + 16 + index * 24), value)


def draw_unverified_table(page):
    page.insert_text((64, 106), "Table 1. Collection constraints")
    page.draw_line((60, 120), (360, 120), width=0.5)
    page.insert_text((64, 144), "The laboratory reported 40 eligible samples.")
    page.insert_text((64, 169), "Count only if the original protocol applies.")
    page.draw_line((60, 181), (360, 181), width=0.5)
    page.insert_text((61, 219), "Unrelated text follows.")


def test_overlapping_native_image_placements_are_visible_candidates(tmp_path):
    from navigator.layout import Layout, PageLayout

    with pymupdf.open() as doc:
        page = doc.new_page(width=500, height=600)
        page.insert_text((80, 210), "Figure 2. Composite responses")
        pdf = doc.tobytes(no_new_id=True)
    corpus = Corpus(tmp_path / "figures.sqlite3")
    corpus.initialize()
    paper = parse_pdf(pdf)
    first, second = (80, 60, 330, 182), (98, 62, 352, 188)
    layout = Layout(pages=[PageLayout(page=1, bounds=(0, 0, 500, 600), images=[first, second])],
                    grids=[], grid_uninspected_pages=[], grid_incomplete_pages=[], image_incomplete_pages=[])
    paper_id = fingerprint(pdf)
    from dataclasses import replace
    corpus.save(paper_id, "figure.pdf", pdf, replace(paper, layout=layout))
    with TestClient(create_app(corpus.path), base_url="http://localhost") as client:
        figure, = client.get(f"/api/papers/{paper_id}/structure").json()["figures"]
        assert figure["status"] == "overlapping_candidates" and figure["image"] is None
        assert [region["bbox"] for region in figure["regions"]] == [list(first), list(second)]
        assert all(region["extraction"] == "native" and region["page"] == 1 for region in figure["regions"])
        uri = f"/api/papers/{paper_id}/images/1"
        assert client.get(f"{uri}/1/page.png").headers["content-type"] == "image/png"
        assert client.get(f"{uri}/3/page.png").status_code == 404


def academic_pdf(*, include_partial=False):
    with pymupdf.open() as doc:
        doc.set_metadata({"title": "Annotated academic fixture", "author": "Example Author"})
        one = doc.new_page(width=480, height=640)
        for position, quote in [
            ((48, 20), "Fixture Journal"),
            ((48, 70), "Abstract"),
            ((48, 104), "We measured an optical response [1, 3]."),
            ((48, 144), "1. Methods"),
            ((48, 176), "1.1 Instruments"),
            ((48, 210), "Measurements used the calibration method."),
            ((48, 242), "y = x + 2 (1)"),
            ((48, 555), "The temperature was adjusted"),
            ((48, 622), "Page 1"),
        ]:
            one.insert_text(position, quote)
        two = doc.new_page(width=480, height=640)
        for position, quote in [
            ((48, 20), "Fixture Journal"),
            ((48, 75), "until the optical response stabilized."),
            ((48, 120), "2. Results"),
            ((60, 162), "Table 1. Optical response"),
            ((48, 420), "References"),
            ((48, 455), "[1] Example author. doi:10.5555/example."),
            ((48, 622), "Page 2"),
        ]:
            two.insert_text(position, quote)
        draw_grid(two, 180, [("Metric", "Reading"), ("Elapsed time (s)", "1.25"), ("Noise", "")])
        if include_partial:
            three = doc.new_page(width=480, height=640)
            draw_unverified_table(three)
            with pymupdf.open() as drawing:
                chart = drawing.new_page(width=120, height=80)
                chart.draw_line((15, 65), (105, 18), color=(0, 0, 1), width=2)
                three.insert_image(pymupdf.Rect(60, 300, 230, 414), pixmap=chart.get_pixmap())
            three.insert_text((60, 434), "Figure 1. Fixture measurement chart")
        return doc.tobytes(no_new_id=True)


def test_structured_document_matches_annotation_and_preserves_citations(tmp_path):
    path = tmp_path / "corpus.sqlite3"
    pdf = academic_pdf()
    paper_id = fingerprint(pdf)
    original = parse_pdf(pdf)
    with TestClient(create_app(path), base_url="http://localhost") as client:
        assert client.post("/api/papers", files={"files": ("fixture.pdf", pdf, "application/pdf")}).status_code == 200
        response = client.get(f"/api/papers/{paper_id}/structure")
        assert response.status_code == 200, response.text
        result = response.json()
        assert result["schema_version"] == 1
        assert result["quality"]["native_layout"] == "available"
        abstract, methods, instruments, results, references = result["sections"]
        assert [(item["title"], item["role"]) for item in result["sections"]] == [
            ("Abstract", "abstract"), ("1. Methods", "methods"), ("1.1 Instruments", "section"),
            ("2. Results", "results"), ("References", "references"),
        ]
        assert instruments["parent_id"] == methods["id"]
        assert all(item["parent_id"] is None for item in (abstract, methods, results, references))
        by_quote = {item["quote"]: item for item in result["elements"]}
        assert [(item["page"], item["quote"], item["bbox"]) for item in result["elements"]] == [
            (item.page, item.quote, list(item.bbox)) for item in original.passages
        ]
        assert [item["role"] for item in result["elements"] if item["quote"].startswith("Fixture Journal")] == ["header"] * 2
        assert by_quote["Page 2"]["role"] == "footer"
        assert by_quote["y = x + 2 (1)"]["role"] == "equation_candidate"
        assert result["continuations"] == [{
            "from_id": by_quote["The temperature was adjusted"]["id"],
            "to_id": by_quote["until the optical response stabilized."]["id"], "status": "candidate",
        }]
        assert result["doi_candidates"][0]["value"] == "10.5555/example"
        assert result["doi_candidates"][0]["in_references"] is True
        marker, = result["citation_markers"]
        assert marker["text"] == "[1, 3]"
        exact = client.get(f"/api/evidence/{marker['evidence_id']}").json()
        assert exact["quote"][marker["offset"]:] == "[1, 3]."
        table, = result["tables"]
        assert table["caption_id"] == by_quote["Table 1. Optical response"]["id"]
        assert [(cell["row"], cell["column"], cell["text"]) for cell in table["cells"]] == [
            (1, 1, "Metric"), (1, 2, "Reading"), (2, 1, "Elapsed time (s)"), (2, 2, "1.25"), (3, 1, "Noise"), (3, 2, ""),
        ]
        assert table["cells"][3]["bbox"] == [180, 204, 300, 228]
        assert client.get(f"/api/papers/{paper_id}/tables/1/page.png").content.startswith(b"\x89PNG")
        assert client.get(f"/api/papers/{paper_id}/tables/2/page.png").status_code == 404
        assert client.get(f"/api/papers/{paper_id}/tables/0/page.png").status_code == 422
        assert client.delete(f"/api/papers/{paper_id}").status_code == 204
        assert client.get(f"/api/papers/{paper_id}/structure").status_code == 404
        assert client.get(f"/api/papers/{paper_id}/tables/1/page.png").status_code == 404


def test_structure_handles_existing_index_without_native_layout(tmp_path):
    corpus = Corpus(tmp_path / "corpus.sqlite3")
    corpus.initialize()
    pdf = academic_pdf()
    paper_id = fingerprint(pdf)
    corpus.save(paper_id, "fixture.pdf", pdf, parse_pdf(pdf))
    with TestClient(create_app(corpus.path), base_url="http://localhost") as client:
        data = client.get(f"/api/papers/{paper_id}/structure").json()
        assert data["quality"]["native_layout"] == "not_recorded"
        assert [section["id"] for section in data["sections"]][:1] == [f"{paper_id}.1.2"]
        assert not data["tables"]
        assert data["quality"]["unresolved_table_caption_ids"]


def test_page_grid_fragments_and_raster_caption_with_partial_scan():
    with pymupdf.open() as drawing, pymupdf.open() as doc:
        figure = drawing.new_page(width=160, height=80)
        figure.draw_line((10, 60), (110, 18), color=(0, 0, 1), width=2)
        image = figure.get_pixmap()
        page = doc.new_page(width=480, height=640)
        page.insert_image(pymupdf.Rect(60, 48, 220, 128), pixmap=image)
        page.insert_text((60, 150), "Figure 1. Example measured response")
        page.insert_text((60, 205), "Table 2. Fragmented observations")
        draw_grid(page, 224, [("Method", "Signal"), ("A", "-1.00"), ("B", "2.25")])
        page = doc.new_page(width=480, height=640)
        page.insert_text((60, 80), "Table 2. Continued")
        draw_grid(page, 96, [("Method", "Signal"), ("C", "3.50"), ("D", "0.00")])
        page = doc.new_page(width=480, height=640)
        page.insert_image(pymupdf.Rect(60, 48, 220, 128), pixmap=image)
        pdf = doc.tobytes(no_new_id=True)
    paper = parse_pdf(pdf, structured=True)
    assert paper.pages_without_text == [3]
    paper_id = fingerprint(pdf)
    passages = [{"id": f"{paper_id}.1.{index}", "paper_id": paper_id, "quote": item.quote,
                 "page": item.page, "bbox": item.bbox, "kind": item.kind, "extraction": item.extraction}
                for index, item in enumerate(paper.passages, 1)]
    data = build_structure({"id": paper_id}, passages, paper.layout.model_dump_json())
    figure, = data["figures"]
    assert figure["status"] == "candidate"
    assert figure["image"]["bbox"] == (60, 48, 220, 128)
    assert [table["page"] for table in data["tables"]] == [1, 2]
    assert [table["cells"][-1]["text"] for table in data["tables"]] == ["2.25", "0.00"]
    assert data["tables"][0]["caption_id"] != data["tables"][1]["caption_id"]


def test_three_column_projection_orders_original_citations(tmp_path):
    with pymupdf.open() as doc:
        page = doc.new_page(width=600, height=720)
        for y in (100, 220, 360):
            for index, x in enumerate((45, 222, 401), 1):
                page.insert_text((x, y + (index - 1) * 18), f"Column {index} original statement at {y}.", fontsize=10)
        pdf = doc.tobytes(no_new_id=True)
    paper = parse_pdf(pdf, structured=True)
    corpus = Corpus(tmp_path / "three-columns.sqlite3")
    corpus.initialize()
    paper_id = fingerprint(pdf)
    corpus.save(paper_id, "three-columns.pdf", pdf, paper)
    inputs = corpus.structure_inputs(paper_id)
    structure = build_structure(*inputs)
    assert structure["quality"]["three_column_order_pages"] == [1]
    assert [item["quote"].split()[1] for item in structure["elements"]] == ["1"] * 3 + ["2"] * 3 + ["3"] * 3
    assert [item["id"] for item in structure["elements"]] != [item["id"] for item in inputs[1]]
    assert {item["id"]: (item["quote"], item["bbox"]) for item in structure["elements"]} == {
        item["id"]: (item["quote"], item["bbox"]) for item in inputs[1]
    }


def test_captioned_horizontal_rules_preserve_unverified_table_source(tmp_path):
    with pymupdf.open() as doc:
        page = doc.new_page(width=480, height=640)
        draw_unverified_table(page)
        pdf = doc.tobytes(no_new_id=True)
    corpus = Corpus(tmp_path / "partial-table.sqlite3")
    corpus.initialize()
    paper_id = fingerprint(pdf)
    corpus.save(paper_id, "partial-table.pdf", pdf, parse_pdf(pdf, structured=True))
    data = build_structure(*corpus.structure_inputs(paper_id))
    assert data["tables"] == []
    region, = data["table_regions"]
    assert region["status"] == "unverified_region"
    assert region["page"] == 1 and region["bbox"] == (60, 120, 360, 181)
    assert len(region["fragment_ids"]) == 2
    assert all(corpus.source_for_passage(item)[1] == 1 for item in region["fragment_ids"])
    assert data["quality"]["unresolved_table_caption_ids"] == [region["caption_id"]]
