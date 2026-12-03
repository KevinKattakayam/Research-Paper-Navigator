"""Verify opt-in gates and budget accounting without a real provider."""

import json

import pytest

from evaluation import live_contracts
from navigator.providers import ProviderBudgetExceeded
from navigator.store import Corpus
from test_orchestration import SETTINGS as RESEARCH, envelope
from test_retrieval import SETTINGS as EMBEDDING, FakeTransport


def test_cli_rejects_missing_authorization_before_settings(monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["live_contracts", "inference", "--requests", "1"])
    with pytest.raises(SystemExit, match="2"):
        live_contracts.main()
    assert "Explicit live authorization" in capsys.readouterr().err


def test_transport_budget_is_shared_and_never_spends_over_cap():
    account = live_contracts.Boundary(1, 1000, 10, 1000)
    with pytest.raises(ProviderBudgetExceeded):
        account.reserve({"max_output_tokens": 11}, 1)
    assert account.attempted == 0
    account.reserve({"input": "generated", "max_output_tokens": 10}, 1)
    with pytest.raises(ProviderBudgetExceeded):
        account.reserve({"input": "generated"}, 1)
    assert account.attempted == 1 and account.accounted_output == 10


def test_embeddings_smoke_checks_one_capability_with_no_research_setting(tmp_path):
    corpus = Corpus(tmp_path / "smoke.sqlite3")
    corpus.initialize()
    report = live_contracts.inference(corpus, live_contracts.Boundary(1, 1000, 0, 10_000),
                                      EMBEDDING, None, embed_send=FakeTransport())
    assert report["checks"] == {"embeddings": "passed"}
    assert report["attempts"] == 1 and len(report["reported_usage"]) == 1


def test_inference_runner_checks_contracts_and_redacts_raw_responses(tmp_path):
    from dataclasses import replace

    corpus = Corpus(tmp_path / "contracts.sqlite3")
    corpus.initialize()
    settings = replace(RESEARCH, verifier_model="fixture-verifier")

    def transport(_key, payload):
        kind = payload["text"]["format"]["name"]
        inputs = json.loads(payload["input"])
        if kind == "support_verification":
            return envelope({"assessments": [{"claim_index": 0, "status": "directly_supported", "contradictory_ids": []}]})
        if kind == "query_refinement":
            return envelope({"queries": ["quartz calibration"]})
        if kind == "passage_reranking":
            return envelope({"order": list(range(len(inputs["passages"])))})
        item = next(ref for ref in inputs["evidence"] if "32 quartz samples" in ref["excerpt"])
        reference = {field: item[field] for field in ("paper_id", "passage_id", "page")}
        reference["quotation"] = item["excerpt"]
        claim = {"statement": item["excerpt"], "supporting": [reference], "contradictory": []}
        if kind == "scientific_claims":
            claim["context"] = []
        return envelope({"claims": [claim]})

    report = live_contracts.inference(corpus, live_contracts.Boundary(6, 25_000, 8_000, 40_000),
                                      EMBEDDING, settings, embed_send=FakeTransport(), research_send=transport)
    assert set(report["checks"].values()) == {"passed"}, report
    assert report["attempts"] == 6
    assert len(report["reported_usage"]) == 6
    assert live_contracts.SOURCE not in json.dumps(report) and RESEARCH.key not in json.dumps(report)


def test_metadata_request_limit_applies_at_transport_boundary(monkeypatch):
    from navigator.discovery_http import DiscoveryError, DiscoveryHTTP

    calls = []

    def rejected(_self, host, path, _limit, _media):
        calls.append((host, path))
        raise DiscoveryError("provider_rejected")

    monkeypatch.setattr(DiscoveryHTTP, "_get", rejected)
    transport = live_contracts.MetadataTransport(1)
    with pytest.raises(DiscoveryError, match="provider_rejected"):
        transport("crossref", "/works")
    with pytest.raises(DiscoveryError, match="validation_request_limit"):
        transport("crossref", "/works")
    assert calls == [("api.crossref.org", "/works")]
