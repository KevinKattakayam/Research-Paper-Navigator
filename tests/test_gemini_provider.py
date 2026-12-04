import json
from io import BytesIO
from urllib.error import HTTPError
from urllib.request import Request

import pytest

from navigator.gemini_provider import ENDPOINT, MODEL, gemini_bad_request, gemini_json, gemini_transport
from navigator.providers import ProviderBudgetExceeded, ProviderFailure
from navigator.research_provider import ResearchProvider, ResearchSettings
from navigator.store import Corpus


def test_google_location_rejection_is_not_a_request_format_error(monkeypatch):
    from navigator import providers

    payload = json.dumps({"error": {
        "code": 400, "message": "User location is not supported for the API use.",
        "status": "FAILED_PRECONDITION",
    }}).encode()
    body = BytesIO(payload)

    class FakeOpener:
        def open(self, request, timeout):
            raise HTTPError(ENDPOINT, 400, "untrusted error text", {}, body)

    monkeypatch.setattr(providers, "build_opener", lambda *_: FakeOpener())
    with pytest.raises(ProviderFailure) as caught:
        gemini_json(Request(ENDPOINT))
    assert caught.value.code == "provider_location_unsupported"
    assert str(caught.value) == "The provider rejected the request."
    assert body.closed


def test_gemini_error_details_map_only_known_field_categories():
    shell = {"error": {"details": [{
        "@type": "type.googleapis.com/google.rpc.BadRequest",
        "fieldViolations": [{"field": "generation_config.response_json_schema", "description": "private"}],
    }]}}
    assert gemini_bad_request(json.dumps(shell).encode()) == "provider_schema_rejected"
    shell["error"]["details"][0]["fieldViolations"][0]["field"] = "untrusted_payload"
    assert gemini_bad_request(json.dumps(shell).encode()) == "provider_invalid_request"


def test_gemini_profile_is_opt_in_and_budgets_real_transport_shape(tmp_path, monkeypatch):
    monkeypatch.setenv("RPN_RESEARCH_PROVIDER", "gemini")
    monkeypatch.setenv("RPN_RESEARCH_GEMINI_API_KEY", "fixture-key")
    with pytest.raises(ValueError, match="billing disabled"):
        ResearchSettings.from_environment()
    monkeypatch.setenv("RPN_GEMINI_FREE_ONLY", "1")
    settings = ResearchSettings.from_environment()
    corpus = Corpus(tmp_path / "provider.sqlite3")
    corpus.initialize()

    def fake(request):
        assert request.full_url.endswith(f"{MODEL}:generateContent")
        assert request.get_header("X-goog-api-key") == "fixture-key"
        body = json.loads(request.data)
        assert "tools" not in body
        assert "queries" in body["generationConfig"]["responseJsonSchema"]["properties"]
        return {"modelVersion": MODEL, "candidates": [{"finishReason": "STOP",
                "content": {"role": "model", "parts": [{"text": '{"queries":["shade cooling"]}'}]}}],
                "usageMetadata": {"promptTokenCount": 43, "candidatesTokenCount": 12, "thoughtsTokenCount": 3}}

    provider = ResearchProvider(corpus, settings, lambda key, body: gemini_transport(key, body, send=fake))
    for _ in range(5):
        assert provider.decompose("Does shade cool pavement?", provider.budget()) == ["shade cooling"]
    assert provider.usage() == {"requests": 5, "accounted_microusd": 0, "reported_input_tokens": 215}
    with pytest.raises(ProviderBudgetExceeded):
        provider.decompose("Does shade cool pavement?", provider.budget())
