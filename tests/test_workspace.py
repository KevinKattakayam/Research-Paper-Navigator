import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pymupdf
import pytest
from fastapi.testclient import TestClient

from navigator.api import MAX_BATCH_BYTES, create_app
from navigator.pdf import InvalidPDF, parse_pdf
from navigator.store import Corpus, fingerprint


def paper_bytes(text="The quartz benchmark uses 32 samples."):
    with pymupdf.open() as doc:
        doc.set_metadata({"title": "Fixture paper", "author": "Fixture author"})
        page = doc.new_page()
        page.insert_text((72, 72), "1. Methods")
        page.insert_text((72, 112), text)
        page = doc.new_page()
        page.insert_text((72, 72), "Table 2. Validation outcome")
        page.insert_text((72, 112), "Figure 3. Comparison of the validation results")
        doc.new_page()
        return doc.tobytes(no_new_id=True)


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path / "corpus.sqlite3"), base_url="http://localhost") as test_client:
        yield test_client


def import_batch(client, *items):
    response = client.post("/api/papers", files=[
        ("files", (name, content, "application/pdf")) for name, content in items
    ])
    assert response.status_code == 200, response.text
    return response.json()


def query(client, phrase, **filters):
    response = client.post("/api/evidence/search", json={"query": phrase, **filters})
    assert response.status_code == 200, response.text
    return response.json()


def test_parser_preserves_text_and_source_geometry():
    paper = parse_pdf(paper_bytes())
    assert (paper.title, paper.authors, paper.page_count) == ("Fixture paper", "Fixture author", 3)
    assert paper.pages_without_text == [3]
    heading, paragraph, table, figure = paper.passages
    assert heading.kind == "heading"
    assert paragraph.section == heading.quote == "1. Methods"
    assert paragraph.page == 1 and paragraph.quote == "The quartz benchmark uses 32 samples."
    assert paragraph.bbox[0] == 72 and paragraph.bbox[1] < 112 < paragraph.bbox[3]
    assert table.kind == "table_caption" and figure.kind == "figure_caption"
    assert table.page == figure.page == 2


def test_parser_orders_separated_columns_and_handles_rotation():
    with pymupdf.open() as doc:
        page = doc.new_page(width=600, height=600)
        for x, y, text in [(340, 50, "Right first"), (65, 90, "Left second"),
                           (340, 90, "Right second"), (65, 50, "Left first")]:
            page.insert_text((x, y), text)
        page.set_rotation(90)
        data = doc.tobytes()
    assert [p.quote for p in parse_pdf(data).passages] == [
        "Left first", "Left second", "Right first", "Right second"
    ]


def test_parser_rejects_encrypted_pdf():
    with pymupdf.open() as doc:
        doc.new_page()
        data = doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256,
                           user_pw="test-only", owner_pw="fixture-owner")
    with pytest.raises(InvalidPDF, match="Encrypted"):
        parse_pdf(data)


def test_batch_scoped_retrieval_and_exact_citation(client):
    assert client.get("/healthz").json() == {"status": "ok"}
    assert client.get("/readyz").json() == {"status": "ready"}
    first = paper_bytes()
    second = paper_bytes("The amber benchmark uses 48 samples.")
    imported, other, rejected = import_batch(
        client, ("../quartz.pdf", first), ("amber.pdf", second), ("corrupt.pdf", b"%PDF-broken"),
    )
    assert [result["status"] for result in [imported, other, rejected]] == ["imported", "imported", "rejected"]
    assert imported["paper"]["filename"] == "quartz.pdf"
    assert imported["paper"]["id"] == fingerprint(first)
    assert import_batch(client, ("same.pdf", first))[0]["status"] == "duplicate"
    assert len(client.get("/api/papers").json()) == 2
    assert len(query(client, "benchmark")["matches"]) == 2

    match, = query(client, "benchmark", paper_ids=[fingerprint(first)], section="1. methods")["matches"]
    assert match["quote"] == "The quartz benchmark uses 32 samples."
    citation = client.get(f"/api/evidence/{match['id']}").json()
    assert citation == {key: value for key, value in match.items() if key != "filename"}
    preview = client.get(f"/api/evidence/{match['id']}/page.png")
    assert preview.status_code == 200
    assert preview.content.startswith(b"\x89PNG\r\n\x1a\n")
    assert preview.headers["Cache-Control"] == "no-store"
    pixmap = pymupdf.Pixmap(preview.content)
    assert pixmap.width > 200 and pixmap.height > 200
    assert query(client, "amber", paper_ids=[fingerprint(first)])["status"] == "insufficient_evidence"
    assert query(client, "benchmark", paper_ids=[])["matches"] == []
    assert query(client, '""*')["matches"] == []
    assert query(client, '"quartz" AND (')["matches"][0]["id"] == match["id"]


def test_restart_and_removal(tmp_path):
    path = tmp_path / "persistent.sqlite3"
    with TestClient(create_app(path), base_url="http://localhost") as client:
        paper = import_batch(client, ("paper.pdf", paper_bytes()))[0]["paper"]
        passage = query(client, "quartz")["matches"][0]
    with TestClient(create_app(path), base_url="http://localhost") as restarted:
        assert restarted.get("/api/papers").json() == [paper]
        assert query(restarted, "quartz")["matches"] == [passage]
        assert restarted.delete(f"/api/papers/{paper['id']}").status_code == 204
        assert restarted.get(f"/api/evidence/{passage['id']}").status_code == 404
        assert restarted.get(f"/api/evidence/{passage['id']}/page.png").status_code == 404
        assert query(restarted, "quartz")["matches"] == []
        assert restarted.delete(f"/api/papers/{paper['id']}").status_code == 404
    with Corpus(path).connect() as db:
        assert db.execute("SELECT count(*) FROM passages").fetchone()[0] == 0
        db.execute("INSERT INTO passage_fts(passage_fts, rank) VALUES ('integrity-check', 1)")


def test_concurrent_duplicates_and_atomic_failure(tmp_path):
    corpus = Corpus(tmp_path / "corpus.sqlite3")
    corpus.initialize()
    pdf = paper_bytes()
    paper = parse_pdf(pdf)
    paper_id = fingerprint(pdf)
    with ThreadPoolExecutor(max_workers=4) as executor:
        saved = list(executor.map(lambda _: corpus.save(paper_id, "same.pdf", pdf, paper), range(4)))
    assert saved.count(True) == 1
    assert len(corpus.search("quartz", None, None, 10)) == 1
    second = paper_bytes("Unique rollback sentinel")
    with corpus.connect() as db:
        db.execute("""CREATE TRIGGER force_rollback BEFORE INSERT ON passages
                      WHEN new.ordinal = 2 BEGIN SELECT raise(ABORT, 'fixture failure'); END""")
    with pytest.raises(sqlite3.IntegrityError):
        corpus.save(fingerprint(second), "atomic.pdf", second, parse_pdf(second))
    assert corpus.get_paper(fingerprint(second)) is None
    assert corpus.search("sentinel", None, None, 10) == []


def test_origin_host_and_input_limits(client):
    assert client.get("/api/papers", headers={"host": "untrusted.example"}).status_code == 400
    assert client.post("/api/papers", headers={"origin": "https://untrusted.example"}, content=b"").status_code == 403
    assert client.post("/api/papers", headers={"content-length": str(MAX_BATCH_BYTES + 1)},
                       content=b"").status_code == 413
    assert client.post("/api/papers", headers={"transfer-encoding": "chunked"},
                       content=b"").status_code == 411
    assert client.post("/api/evidence/search", json={"query": "quartz", "paper_ids": ["bad"]}).status_code == 422
    assert client.post("/api/evidence/search", json={"query": "quartz", "limit": 26}).status_code == 422
    assert import_batch(client, ("other.pdf", b"not a PDF"))[0]["status"] == "rejected"
    assert client.get("/api/evidence/" + "a" * 64 + ".1.1").status_code == 404


def test_migration_refuses_unknown_version(tmp_path):
    path = tmp_path / "newer.sqlite3"
    corpus = Corpus(path)
    corpus.initialize()
    corpus.initialize()
    with corpus.connect() as db:
        db.execute("PRAGMA user_version = 42")
    with pytest.raises(RuntimeError, match="Unsupported corpus schema version: 42"):
        corpus.initialize()
