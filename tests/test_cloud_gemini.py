import json
from hashlib import sha256
from types import SimpleNamespace
from uuid import UUID

import pytest

from evaluation.synthetic_pdf import synthetic_pdf
from navigator.cloud_gemini import CloudGemini, EMBEDDING_DIMENSIONS, EMBEDDING_ENDPOINT, MODEL
from navigator.providers import ProviderBudgetExceeded, ProviderFailure

ACTOR = SimpleNamespace(user_id=UUID(int=1))
WORKSPACE = UUID(int=2)
EVIDENCE = SimpleNamespace(id="fixture.1", quote="The fixture recorded a 2.5 C change.", provenance="authored_fixture")


def envelope(answer, identities):
    return {"modelVersion": MODEL, "usageMetadata": {"promptTokenCount": 24, "candidatesTokenCount": 12},
            "candidates": [{"finishReason": "STOP", "content": {"role": "model", "parts": [
                {"text": json.dumps({"answer": answer, "citations": identities})},
            ]}}]}


def test_external_answer_requires_consent_and_accepts_verified_sources():
    calls = []
    provider = CloudGemini("test-key", lambda *args: True,
                          send=lambda request: calls.append(request) or envelope("2.5 C.", [EVIDENCE.id]))
    private = SimpleNamespace(id="private", quote="private research unpublished", provenance="server_verified",
                              paper_id="f" * 64)
    with pytest.raises(ValueError):
        provider.answer(ACTOR, WORKSPACE, "What changed?", [EVIDENCE], consent=False)
    private_provider = CloudGemini("test-key", lambda *args: True,
                                   send=lambda request: calls.append(request) or envelope("Published result.", [private.id]))
    result = private_provider.answer(ACTOR, WORKSPACE, "What changed?", [private], consent=True)
    assert result == {"answer": "Published result.", "citations": [private.id]}
    assert b"private research unpublished" in calls[0].data
    private.provenance = "client_extracted"
    assert private_provider.answer(ACTOR, WORKSPACE, "What changed?", [private], consent=True) == {
        "answer": "", "citations": [],
    }
    assert len(calls) == 1


def test_verified_source_is_eligible_without_a_paper_hash_allowlist():
    source_hash = sha256(synthetic_pdf()).hexdigest()
    assert len(source_hash) == 64
    provider = CloudGemini("test-key", lambda *args: True,
                          send=lambda request: envelope("Staging fixture.", ["fixture.1"]))
    parsed = SimpleNamespace(id="fixture.1", quote="RPN staging fixture", provenance="server_verified",
                             paper_id=source_hash)
    assert provider.answer(ACTOR, WORKSPACE, "Which fixture is this?", [parsed], consent=True)["citations"] == [parsed.id]
    parsed.provenance = "client_extracted"
    assert provider.answer(ACTOR, WORKSPACE, "Which fixture is this?", [parsed], consent=True)["citations"] == []


def test_external_answer_refuses_unknown_citations():
    provider = CloudGemini("test-key", lambda *args: True, send=lambda request: envelope("Invalid.", ["invented"]))
    with pytest.raises(ProviderFailure, match="ungrounded"):
        provider.answer(ACTOR, WORKSPACE, "What changed?", [EVIDENCE], consent=True)


def test_embedding_reserves_before_call_and_normalizes_only_expected_model_width():
    seen = []

    def send(request):
        assert request.full_url == EMBEDDING_ENDPOINT
        assert request.get_header("X-goog-api-key") == "test-key"
        assert json.loads(request.data)["content"]["parts"] == [{"text": "task: search result | query: thermal"}]
        seen.append("sent")
        return {"embedding": {"values": [2] + [0] * (EMBEDDING_DIMENSIONS - 1)}}

    def reserve(actor, workspace, units):
        assert (actor, workspace) == (ACTOR, WORKSPACE) and 0 < units < 1000
        seen.append("reserved")
        return True

    provider = CloudGemini("test-key", reserve, send=send)
    assert provider.embed(ACTOR, WORKSPACE, "thermal", purpose="query", consent=True)[0] == 1
    assert seen == ["reserved", "sent"]
    blocked = CloudGemini("test-key", lambda *args: False, send=send)
    with pytest.raises(ProviderBudgetExceeded):
        blocked.embed(ACTOR, WORKSPACE, "thermal", purpose="query", consent=True)
    assert seen == ["reserved", "sent"]


def test_live_acceptance_runner_has_only_three_fixed_fixture_requests():
    from evaluation.cloud_gemini_acceptance import run

    sent = []

    def send(request):
        sent.append(request)
        if request.full_url == EMBEDDING_ENDPOINT:
            return {"embedding": {"values": [1] + [0] * (EMBEDDING_DIMENSIONS - 1)}}
        return envelope("The final reading was 23 C.", ["synthetic.1"])

    run("fixture-key", send=send)
    assert len(sent) == 3
    assert sum(request.full_url == EMBEDDING_ENDPOINT for request in sent) == 2
    assert all(request.get_header("X-goog-api-key") == "fixture-key" for request in sent)
