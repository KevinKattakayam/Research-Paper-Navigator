"""Contract tests using fake external embeddings. No provider calls leave the process."""

import pytest
from fastapi.testclient import TestClient

from navigator.api import create_app
from navigator.providers import EmbeddingSettings, OpenAIEmbeddings, ProviderBudgetExceeded, ProviderBusy, ProviderFailure, WorkflowBudget
from navigator.orchestration import RetrievalOptions, orchestrate
from navigator.pdf import Paper, Passage
from navigator.store import Corpus, fingerprint
from test_workspace import paper_bytes

SETTINGS = EmbeddingSettings("fixture-embed-model", "fixture-revision", "unit-test-placeholder",
                             1_000_000, 12000, 4000, 30)


def test_ranked_inline_reference_recovers_its_adjacent_caption(tmp_path):
    corpus = Corpus(tmp_path / "callouts.sqlite3")
    corpus.initialize()
    paper_id = fingerprint(b"fixture")
    passages = [
        Passage(1, (0., 10., 100., 20.), "Analysis", "text",
                "The example that describes how to mount the sensor is shown in Listing 7."),
        Passage(1, (0., 23., 100., 32.), "Analysis", "text", "Listing 7. Assembly"),
        Passage(2, (0., 10., 100., 20.), "Analysis", "text",
                "The next example shows how to mount the sensor in Listing 8."),
        Passage(2, (0., 23., 100., 32.), "Analysis", "text", "Listing 9. Unrelated example"),
    ]
    corpus.save(paper_id, "fixture.pdf", b"fixture", Paper(None, None, 2, [], passages, [], {}))
    result = orchestrate(corpus, None, question="Where is the example for mounting the sensor?",
                         paper_ids=[paper_id], section="Analysis", limit=4, options=RetrievalOptions())
    caption = next(row for row in result["matches"] if row["quote"] == "Listing 7. Assembly")
    anchor = corpus.get_passage(f"{paper_id}.1.1")
    assert caption["id"] == f"{paper_id}.1.2"
    step, = caption["selection"]
    assert step["stage"] == "explicit_callout" and step["anchor_id"] == anchor["id"]
    assert result["matches"][step["rank"] - 2]["id"] == anchor["id"]
    assert not any(step["stage"] == "explicit_callout" for row in result["matches"]
                   if row["quote"] == "Listing 9. Unrelated example" for step in row["selection"])
    assert corpus.search("sensor", [], None, 4) == []


class FakeTransport:
    def __init__(self):
        self.requests = []

    def __call__(self, key, payload):
        assert key == "unit-test-placeholder"
        assert payload["encoding_format"] == "float"
        assert payload["model"] == SETTINGS.model
        self.requests.append(payload)
        values = payload["input"]
        rows = []
        for index, text in enumerate(values):
            lower = text.lower()
            if "carbon" in lower or "atmosphere" in lower:
                vector = [1.0, 0.0]
            elif "forest" in lower:
                vector = [0.75, 0.25]
            else:
                vector = [0.0, 1.0]
            rows.append({"index": index, "embedding": vector})
        return {"model": SETTINGS.model, "data": list(reversed(rows)),
                "usage": {"total_tokens": sum(len(value.split()) for value in values)}}


def upload(client, text):
    data = paper_bytes(text)
    response = client.post("/api/papers", files={"files": ("paper.pdf", data, "application/pdf")})
    assert response.json()[0]["status"] == "imported", response.text
    return fingerprint(data)


def lookup(client, query, *, mode, papers=None, consent=True):
    response = client.post("/api/retrieval/search", json={
        "query": query, "mode": mode, "paper_ids": papers, "allow_external": consent,
        "section": "1. Methods",
    })
    assert response.status_code == 200, response.text
    return response.json()


def make_index(client, papers):
    return client.post("/api/retrieval/index", json={"paper_ids": papers, "allow_external": True})


def test_no_credentials_uses_lexical_and_reports_configuration_required(tmp_path, monkeypatch):
    monkeypatch.delenv("RPN_EMBEDDING_MODEL", raising=False)
    transport = FakeTransport()
    with TestClient(create_app(tmp_path / "corpus.sqlite3", embedding_transport=transport),
                    base_url="http://localhost") as client:
        paper = upload(client, "The quartz benchmark uses 32 samples.")
        assert client.get("/api/retrieval/status").json()["embedding_status"] == "configuration_required"
        result = lookup(client, "quartz", mode="hybrid", papers=[paper], consent=False)
        assert result["reason"] == "configuration_required"
        assert result["effective_mode"] == "lexical" and result["matches"]
        assert lookup(client, "quartz", mode="dense", papers=[paper])["matches"] == []
        assert make_index(client, [paper]).status_code == 503
        assert not transport.requests


def test_persistent_hybrid_scope_and_opt_in(tmp_path):
    transport = FakeTransport()
    db_path = tmp_path / "corpus.sqlite3"
    with TestClient(create_app(db_path, embedding_settings=SETTINGS, embedding_transport=transport),
                    base_url="http://localhost") as client:
        first = upload(client, "Carbon levels rose in a controlled chamber.")
        second = upload(client, "Forest measurements were collected in the spring.")
        assert not transport.requests
        assert client.post("/api/retrieval/index", json={"paper_ids": [first]}).status_code == 422
        assert client.post("/api/retrieval/search", json={"query": "atmosphere", "mode": "dense"}).status_code == 403
        assert lookup(client, "atmosphere", mode="hybrid", papers=[first])["reason"] == "no_indexed_passages"
        assert not transport.requests
        built = make_index(client, [first])
        assert built.status_code == 200 and built.json()["indexed"] == 4, built.text
        assert len(transport.requests) == 1
        assert all("Forest" not in text for text in transport.requests[0]["input"])
        assert make_index(client, [first]).json()["indexed"] == 0
        assert len(transport.requests) == 1

    with TestClient(create_app(db_path, embedding_settings=SETTINGS, embedding_transport=transport),
                    base_url="http://localhost") as client:
        baseline = lookup(client, "atmosphere", mode="baseline", papers=[first])
        lexical = lookup(client, "atmosphere", mode="lexical", papers=[first])
        assert baseline["matches"] == lexical["matches"] == []
        dense = lookup(client, "atmosphere", mode="dense", papers=[first])
        hybrid = lookup(client, "atmosphere", mode="hybrid", papers=[first])
        assert hybrid["effective_mode"] == "hybrid" and hybrid["matches"] == dense["matches"]
        passage, = hybrid["matches"]
        assert passage["quote"] == "Carbon levels rose in a controlled chamber."
        assert passage["paper_id"] == first
        assert client.get(f"/api/evidence/{passage['id']}").json()["quote"] == passage["quote"]
        assert lookup(client, "atmosphere", mode="dense", papers=[second])["matches"] == []
        assert len(transport.requests) == 2
        assert "unit-test-placeholder" not in client.get("/api/retrieval/status").text
        assert client.delete(f"/api/papers/{first}").status_code == 204
        assert client.get(f"/api/evidence/{passage['id']}").status_code == 404
        assert lookup(client, "atmosphere", mode="dense", papers=[first])["matches"] == []
    with Corpus(db_path).connect() as db:
        assert db.execute("SELECT count(*) FROM passage_embeddings").fetchone()[0] == 0


def test_budget_reserves_ambiguous_failures_and_accounts_reported_tokens(tmp_path):
    corpus = Corpus(tmp_path / "corpus.sqlite3")
    corpus.initialize()
    seen = []

    def transport(key, payload):
        seen.append(payload)
        if len(seen) == 1:
            raise ProviderBusy("HTTP 429 fixture")
        return FakeTransport()(key, payload)

    provider = OpenAIEmbeddings(SETTINGS, corpus, transport)
    with pytest.raises(ProviderBudgetExceeded):
        provider.embed(["atmosphere"], WorkflowBudget(8))
    assert not seen
    assert provider.embed(["atmosphere"], WorkflowBudget(40)) == [(1.0, 0.0)]
    assert provider.usage() == {"requests": 2, "accounted_microusd": 11, "reported_input_tokens": 1}


def test_bad_vectors_are_rejected_and_daily_limit_blocks_next_call(tmp_path):
    corpus = Corpus(tmp_path / "corpus.sqlite3")
    corpus.initialize()
    settings = EmbeddingSettings(SETTINGS.model, SETTINGS.revision, SETTINGS.key, 1_000_000, 100, 100, 1)
    requests = []

    def malformed(_key, payload):
        requests.append(payload)
        return {"model": SETTINGS.model, "usage": {"total_tokens": 1},
                "data": [{"index": 0, "embedding": [float("nan"), 0.0]}]}

    provider = OpenAIEmbeddings(settings, corpus, malformed)
    with pytest.raises(ProviderFailure, match="invalid vector values"):
        provider.embed(["test"], WorkflowBudget(100))
    with pytest.raises(ProviderBudgetExceeded, match="daily embedding budget"):
        provider.embed(["test"], WorkflowBudget(100))
    assert len(requests) == 1


def test_http_transport_builds_official_request_and_caps_rate_limit(monkeypatch):
    import io
    import json
    from email.message import Message
    from urllib.error import HTTPError

    from navigator.providers import openai_transport

    class Stub:
        def open(self, request, timeout):
            assert request.full_url == "https://api.openai.com/v1/embeddings"
            assert request.get_header("Authorization") == "Bearer test-only"
            assert json.loads(request.data) == {"input": ["fixture"], "model": "fixture"}
            assert timeout == 10
            if rate_limited:
                headers = Message()
                headers["Retry-After"] = "3600"
                raise HTTPError(request.full_url, 429, "Fixture quota", headers, io.BytesIO())
            return io.BytesIO(b'{"data": []}')

    rate_limited = False
    monkeypatch.setattr("navigator.providers.build_opener", lambda *_: Stub())
    assert openai_transport("test-only", {"input": ["fixture"], "model": "fixture"}) == {"data": []}
    rate_limited = True
    with pytest.raises(ProviderBusy) as error:
        openai_transport("test-only", {"input": ["fixture"], "model": "fixture"})
    assert error.value.retry_after == 60


def test_rate_limit_cooldown_prevents_additional_outbound_calls(tmp_path):
    corpus = Corpus(tmp_path / "corpus.sqlite3")
    corpus.initialize()
    calls = []

    def transport(_key, payload):
        calls.append(payload)
        raise ProviderBusy("Fixture rate limit.", retry_after=12)

    provider = OpenAIEmbeddings(SETTINGS, corpus, transport)
    with pytest.raises(ProviderBusy, match="Fixture rate limit"):
        provider.embed(["test"], WorkflowBudget(100))
    with pytest.raises(ProviderBusy, match="cooldown"):
        provider.embed(["test"], WorkflowBudget(100))
    assert len(calls) == 1
