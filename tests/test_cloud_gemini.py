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
    with pytest.raises(ProviderFailure, match="ungrounded") as error:
        provider.answer(ACTOR, WORKSPACE, "What changed?", [EVIDENCE], consent=True)
    assert error.value.code == "citation_validation_failed"


def test_unicode_excerpts_and_multipart_answer_keep_exact_citations():
    sources = [
        SimpleNamespace(id=f"fixture.{index}", quote="色度 Δ measured. " * 250, provenance="server_verified")
        for index in range(6)
    ]

    def send(request):
        body = json.loads(request.data)
        selected = json.loads(body["contents"][0]["parts"][0]["text"])["evidence"]
        assert b"\\u" not in request.data
        assert set(selected) == {source.id for source in sources}
        assert all(source.quote.startswith(selected[source.id]) for source in sources)
        response = envelope("The authors measured color change.", [sources[0].id])
        parts = response["candidates"][0]["content"]["parts"]
        raw = parts[0]["text"]
        parts[:] = [{"text": "internal notes", "thought": True},
                    {"text": raw[:20]}, {"text": raw[20:], "thoughtSignature": "opaque"}]
        return response

    provider = CloudGemini("test-key", lambda *args: True, send=send)
    assert provider.answer(ACTOR, WORKSPACE, "What is novel?", sources, consent=True)["citations"] == [sources[0].id]


@pytest.mark.parametrize("reason, code", [
    ("MAX_TOKENS", "provider_output_limit"), ("SAFETY", "provider_content_blocked"),
])
def test_provider_stop_reason_is_classified_without_exposing_response(reason, code):
    provider = CloudGemini("test-key", lambda *args: True, send=lambda _: {"candidates": [{"finishReason": reason}]})
    with pytest.raises(ProviderFailure) as error:
        provider.answer(ACTOR, WORKSPACE, "What changed?", [EVIDENCE], consent=True)
    assert error.value.code == code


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


def test_staging_accepts_existing_generic_render_key_but_keeps_tester_gates(monkeypatch):
    import navigator.cloud_web as cloud_web

    supplied = {
        "RPN_STAGING_SUPABASE_URL": "https://abcdefghijklmnopqrst.supabase.co",
        "RPN_STAGING_SUPABASE_PUBLISHABLE_KEY": "sb_publishable_" + "x" * 20,
        "RPN_STAGING_SUPABASE_SECRET_KEY": "sb_secret_" + "y" * 20,
        "RPN_CLOUD_WEB_ORIGIN": "https://staging.example.test",
        "RPN_CLOUD_GEMINI_FREE_CONFIRMED": "1",
        "RPN_STAGING_GEMINI_TEST_USER_IDS": str(UUID(int=3)),
        "GEMINI_API_KEY": "fixture-key",
    }
    for name in (
        "RPN_STAGING_APPROVED_PDF_SHA256", "RPN_STAGING_REVIEWED_PDF_SHA256",
        "RPN_STAGING_PDFIUM_INTERPRETER", "RPN_CLOUD_QUALIFIED_UPLOADS",
        "RPN_CLOUD_DISCOVERY_ENABLED", "RPN_CLOUD_LEXICAL_ENABLED",
        "RPN_CLOUD_INGESTION_STATUS_ENABLED", "RPN_CLOUD_SAVED_REPORTS_ENABLED",
        "RPN_CLOUD_OAUTH_PROVIDERS", "RPN_CLOUD_GUEST_LINK_ENABLED", "RPN_RESEARCH_DESK",
        "RPN_CLOUD_CONVERSATIONS_ENABLED", "RPN_STAGING_GEMINI_KEY",
    ):
        monkeypatch.delenv(name, raising=False)
    for name, value in supplied.items():
        monkeypatch.setenv(name, value)

    observed = {}

    class Provider:
        def __init__(self, key, reserve):
            observed["key"] = key

    def capture(*args, **kwargs):
        observed.update(kwargs)
        return object()

    monkeypatch.setattr(cloud_web, "CloudGemini", Provider)
    monkeypatch.setattr(cloud_web, "create_cloud_app", capture)
    cloud_web.staging_app()
    assert observed["key"] == "fixture-key"
    assert observed["research_test_users"] == frozenset({UUID(int=3)})
    assert observed["research_provider"] is not None


def test_staging_does_not_construct_gemini_without_explicit_free_tier_confirmation(monkeypatch):
    import navigator.cloud_web as cloud_web

    for name in ("RPN_CLOUD_GEMINI_FREE_CONFIRMED", "RPN_STAGING_GEMINI_TEST_USER_IDS",
                 "RPN_STAGING_GEMINI_KEY", "GEMINI_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    for name, value in {
        "RPN_STAGING_SUPABASE_URL": "https://abcdefghijklmnopqrst.supabase.co",
        "RPN_STAGING_SUPABASE_PUBLISHABLE_KEY": "sb_publishable_" + "x" * 20,
        "RPN_STAGING_SUPABASE_SECRET_KEY": "sb_secret_" + "y" * 20,
        "RPN_CLOUD_WEB_ORIGIN": "https://staging.example.test",
    }.items():
        monkeypatch.setenv(name, value)
    observed = {}
    monkeypatch.setattr(cloud_web, "create_cloud_app", lambda *args, **kwargs: observed.update(kwargs))
    cloud_web.staging_app()
    assert observed["research_provider"] is None
