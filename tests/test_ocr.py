import os
from pathlib import Path

import pymupdf
import pytest
from fastapi.testclient import TestClient

from navigator.api import create_app
from navigator.pdf import OCRConfig, parse_pdf
from navigator.store import SCHEMA, Corpus, fingerprint


SCAN_TEXT = "The quartz scan uses 32 samples."


def scanned_pdf():
    """Make two upright-looking scan pages, one with PDF rotation metadata."""
    with pymupdf.open() as source, pymupdf.open() as rotated, pymupdf.open() as scan:
        page = source.new_page(width=400, height=250)
        page.insert_text((40, 60), SCAN_TEXT, fontsize=18)
        sideways = rotated.new_page(width=250, height=400)
        sideways.show_pdf_page(sideways.rect, source, 0, rotate=90)
        for image, rotation in [(page, 0), (sideways, 90)]:
            target = scan.new_page(width=image.rect.width, height=image.rect.height)
            target.insert_image(target.rect, pixmap=image.get_pixmap(dpi=144))
            target.set_rotation(rotation)
        return scan.tobytes(no_new_id=True)


@pytest.fixture
def config():
    folder = os.environ.get("RPN_TEST_TESSDATA")
    if not folder:
        pytest.skip("Set RPN_TEST_TESSDATA to exercise the local Tesseract model.")
    config = OCRConfig("eng", Path(folder))
    config.validate()
    return config


def test_scan_without_ocr_reports_unread_pages():
    paper = parse_pdf(scanned_pdf())
    assert paper.passages == []
    assert paper.pages_without_text == [1, 2]
    assert not paper.ocr_pages and not paper.ocr_issues


def test_unavailable_language_fails_with_actionable_startup_error(tmp_path, monkeypatch):
    monkeypatch.setenv("RPN_OCR_LANGUAGE", "eng")
    monkeypatch.setenv("TESSDATA_PREFIX", str(tmp_path))
    path = tmp_path / "not-created.sqlite3"
    with pytest.raises(RuntimeError, match="OCR language data are missing"):
        with TestClient(create_app(path), base_url="http://localhost"):
            pass
    assert not path.exists()


def test_scan_ocr_quotes_and_geometry(config, tmp_path):
    data = scanned_pdf()
    with TestClient(create_app(tmp_path / "scan.sqlite3", config), base_url="http://localhost") as client:
        response = client.post("/api/papers", files={"files": ("scan.pdf", data, "application/pdf")})
        paper = response.json()[0]["paper"]
        assert paper["ocr"] == {"pages": [1, 2], "issues": {}}
        assert paper["pages_without_text"] == []
        response = client.post("/api/evidence/search", json={"query": "quartz"})
        matches = sorted(response.json()["matches"], key=lambda row: row["page"])
        assert [(row["page"], row["quote"], row["extraction"]) for row in matches] == [
            (1, SCAN_TEXT, "ocr"), (2, SCAN_TEXT, "ocr"),
        ]
        with pymupdf.open(stream=data, filetype="pdf") as source:
            for row in matches:
                page = source[row["page"] - 1]
                displayed = pymupdf.Rect(row["bbox"]) * page.rotation_matrix
                assert displayed.x0 == pytest.approx(40, abs=4)
                assert displayed.y0 < 60 < displayed.y1
                assert displayed.x1 >= 295
                preview = client.get(f"/api/evidence/{row['id']}/page.png")
                assert preview.status_code == 200
                pixmap = pymupdf.Pixmap(preview.content)
                assert pixmap.pixel(round(displayed.x0 * 2), round(displayed.y0 * 2))[0] > 110
                assert pixmap.pixel(round(displayed.x0 * 2), round(displayed.y0 * 2))[1] < 100


def test_ocr_page_budget_reports_partial_result(config, monkeypatch):
    monkeypatch.setattr("navigator.pdf.MAX_OCR_PAGES", 1)
    paper = parse_pdf(scanned_pdf(), config)
    assert paper.pages_without_text == [2]
    assert paper.ocr_pages == [1]
    assert paper.ocr_issues == {2: "page_budget"}


def test_migrate_v1_corpus_without_changing_passage_ids(tmp_path):
    corpus = Corpus(tmp_path / "corpus.sqlite3")
    quote = "Native fixture passage"
    data = b"fixture storage bytes"
    paper_id = fingerprint(data)
    passage_id = f"{paper_id}.1.1"
    with corpus.connect() as db:
        for statement in SCHEMA:
            db.execute(statement)
        db.execute("PRAGMA user_version = 1")
        db.execute("""INSERT INTO papers (id, filename, page_count, pages_without_text, parser_version, pdf)
                      VALUES (?, 'paper.pdf', 1, '[]', '1', ?)""", (paper_id, data))
        db.execute("""INSERT INTO passages (id, paper_id, ordinal, page, bbox, kind, quote)
                      VALUES (?, ?, 1, 1, '[0,0,10,10]', 'text', ?)""", (passage_id, paper_id, quote))
    corpus.initialize()
    match, = corpus.search("native", None, None, 5)
    assert match["id"] == passage_id
    assert match["extraction"] == "native"
    assert corpus.get_paper(paper_id)["ocr"] == {"pages": [], "issues": {}}
