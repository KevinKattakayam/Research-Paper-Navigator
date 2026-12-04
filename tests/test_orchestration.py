import json

from fastapi.testclient import TestClient

from navigator.api import create_app
from navigator.pdf import Paper, Passage
from navigator.research_provider import ResearchSettings
from navigator.store import Corpus

SETTINGS = ResearchSettings("fixture-research-model", "placeholder-only", 1_000_000, 1_000_000,
                            100000, 40000, 20)
FIRST = "a" * 64
SECOND = "b" * 64
BOX = (12.0, 20.0, 100.0, 60.0)


def row(text, section="Methods", kind="text", page=1):
    return Passage(page=page, bbox=BOX, quote=text, section=section, kind=kind, extraction="native")


def add_corpus(path):
    corpus = Corpus(path)
    corpus.initialize()
    corpus.save(FIRST, "carbon.pdf", b"fixture-a", Paper(
        title="Carbon methods", authors="Taylor", page_count=3, pages_without_text=[], ocr_pages=[], ocr_issues={},
        passages=[row("Methods", kind="heading"), row("Carbon was measured with spectroscopy."),
                  row("The chamber was calibrated before collection.", page=2),
                  row("Results", section="Results", kind="heading", page=2),
                  row("The data were disclosed.", section="Results", page=2),
                  row("Methods repeated", kind="heading", page=3),
                  row("An unrelated protocol was used.", page=3)],
    ))
    corpus.save(SECOND, "controls.pdf", b"fixture-b", Paper(
        title="Carbon controls", authors="Reed", page_count=1, pages_without_text=[], ocr_pages=[], ocr_issues={},
        passages=[row("Methods", kind="heading"), row("Carbon controls had an optical detector."),
                  row("Carbon was measured with spectroscopy.")],
    ))
    return corpus


def envelope(result):
    return {"status": "completed", "model": SETTINGS.model,
            "usage": {"input_tokens": 50, "output_tokens": 10},
            "output": [{"type": "message", "role": "assistant",
                        "content": [{"type": "output_text", "text": json.dumps(result)}]}]}


def search(client, **kwargs):
    data = {"query": "What method measured carbon?", "options": {}, **kwargs}
    response = client.post("/api/retrieval/orchestrate", json=data)
    assert response.status_code == 200, response.text
    return response.json()


def test_expansion_preserves_page_document_and_heading_instance(tmp_path):
    corpus = add_corpus(tmp_path / "scope.sqlite3")
    with TestClient(create_app(corpus.path), base_url="http://localhost") as client:
        result = search(client, author="Taylor", paper_ids=[FIRST, SECOND], section="Methods", limit=1,
                        options={"adaptive": True, "neighbors": 2, "parent": True, "section_priority": True})
        item, = result["matches"]
        assert item["id"] == FIRST + ".1.2"
        assert result["intent"] == "methodology"
        assert {part["stage"] for part in item["selection"]} >= {"bm25", "preferred_section"}
        assert {(entry["id"], entry["page"]) for entry in result["context"]} == {(FIRST + ".1.1", 1), (FIRST + ".1.3", 2)}
        assert all(entry["selection"][0]["anchor_id"] == item["id"] for entry in result["context"])
        assert all(entry["bbox"] == list(BOX) and entry["extraction"] == "native"
                   for entry in result["matches"] + result["context"])


def test_adaptive_abstention_and_balancing(tmp_path):
    corpus = add_corpus(tmp_path / "scope.sqlite3")
    with TestClient(create_app(corpus.path), base_url="http://localhost") as client:
        no_evidence = search(client, query="What method was used for photosynthesis?", options={"adaptive": True})
        assert no_evidence["sufficiency"] == "insufficient"
        assert not no_evidence["matches"] and not no_evidence["context"]
        result = search(client, query="Compare carbon controls and measurements", limit=2,
                        options={"adaptive": True, "deduplicate": True, "balanced": True})
        assert result["intent"] == "comparison"
        assert {row["paper_id"] for row in result["matches"]} == {FIRST, SECOND}
        partial = search(client, query="Compare carbon controls and measurements", paper_ids=[FIRST],
                         options={"adaptive": True})
        assert partial["sufficiency"] == "partial"


def test_optional_external_stages_consented_minimal_and_bounded(tmp_path):
    corpus = add_corpus(tmp_path / "scope.sqlite3")
    seen = []

    def transport(key, payload):
        assert key == "placeholder-only"
        assert payload["store"] is False and payload["tools"] == []
        value = json.loads(payload["input"])
        seen.append(payload["text"]["format"]["name"])
        if seen[-1] == "query_refinement":
            assert set(value) == {"question"}
            return envelope({"queries": ["spectroscopy"]})
        assert all("detector" not in item["excerpt"] for item in value["passages"])
        # Out-of-scope index, deliberately rejected by the adapter.
        return envelope({"order": [99]})

    with TestClient(create_app(corpus.path, research_settings=SETTINGS, research_transport=transport),
                    base_url="http://localhost") as client:
        options = {"decompose": True, "rerank": True}
        search(client, allow_external=True, options=options)
        search(client, paper_ids=[FIRST], allow_external=False, options=options)
        assert seen == []
        result = search(client, paper_ids=[FIRST], allow_external=True, options=options)
        assert seen == ["query_refinement", "passage_reranking"]
        assert {"stage": "external_rerank", "state": "unavailable"} in result["stages"]
        assert all(item["paper_id"] == FIRST for item in result["matches"])
        assert client.get("/api/research/status").json()["daily_usage"]["requests"] == 2
        assert "placeholder-only" not in client.get("/api/research/status").text
