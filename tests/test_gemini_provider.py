import json

import pytest

from navigator.gemini_provider import MODEL, gemini_transport
from navigator.providers import ProviderBudgetExceeded
from navigator.research_provider import ResearchProvider, ResearchSettings
from navigator.store import Corpus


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
