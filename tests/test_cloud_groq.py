import json
from io import BytesIO
from types import SimpleNamespace
from urllib.error import HTTPError
from uuid import UUID

import pytest

from navigator.cloud_groq import ENDPOINT, GROQ_MAX_RESERVATION, LIGHTWEIGHT_MODEL, MODEL, CloudGroq
from navigator import providers
from navigator.providers import ProviderBudgetExceeded, ProviderFailure


ACTOR = SimpleNamespace(user_id=UUID(int=1))
WORKSPACE = UUID(int=2)
SOURCE = SimpleNamespace(id="fixture.1", quote="The generated control measured 23 C.", provenance="server_verified")


@pytest.mark.parametrize("model", (MODEL, LIGHTWEIGHT_MODEL))
def test_groq_reserves_before_generation_and_checks_exact_citations(model):
    reservations = []

    def reserve(actor, workspace, units):
        assert (actor, workspace) == (ACTOR, WORKSPACE)
        assert 0 < units <= GROQ_MAX_RESERVATION
        reservations.append(units)
        return True

    def send(request):
        assert reservations
        assert request.full_url == ENDPOINT
        body = json.loads(request.data)
        assert body["model"] == model
        assert body["response_format"]["json_schema"]["strict"] is True
        assert "tools" not in body
        evidence = json.loads(body["messages"][1]["content"])["evidence"]
        assert evidence == {"S1": SOURCE.quote}
        return {"choices": [{"finish_reason": "stop", "message": {
            "role": "assistant", "content": json.dumps({"blocks": [{"text": "23 C.", "source_labels": ["S1"]}]}),
        }}]}

    provider = CloudGroq("fixture-key", reserve, model=model, send=send)
    with pytest.raises(ValueError):
        provider.answer(ACTOR, WORKSPACE, "What was measured?", [SOURCE], consent=False)
    unverified = SimpleNamespace(id="fixture.2", quote="Unverified", provenance="client_extracted")
    answer = provider.answer(ACTOR, WORKSPACE, "What was measured?", [SOURCE, unverified], consent=True)
    assert answer == {"answer": "23 C. [1]", "citations": [SOURCE.id]}
    assert len(reservations) == 1


def test_groq_never_sends_when_budget_is_denied_and_refuses_invented_citation():
    def send(request):
        return {"choices": [{"finish_reason": "stop", "message": {
            "role": "assistant", "content": '{"blocks":[{"text":"23 C.","source_labels":["S9"]}]}',
        }}]}
    blocked = CloudGroq("fixture-key", lambda *args: False, send=lambda _: pytest.fail("unexpected request"))
    with pytest.raises(ProviderBudgetExceeded):
        blocked.answer(ACTOR, WORKSPACE, "Temperature?", [SOURCE], consent=True)
    provider = CloudGroq("fixture-key", lambda *args: True, send=send)
    with pytest.raises(ProviderFailure) as caught:
        provider.answer(ACTOR, WORKSPACE, "Temperature?", [SOURCE], consent=True)
    assert caught.value.code == "citation_source_not_supplied"


@pytest.mark.parametrize(("body", "expected"), [
    (b'{"error":{"type":"permissions_error","code":"model_permission_blocked_org",'
     b'"message":"provider detail"}}', "provider_model_blocked_org"),
    (b'{"error":{"type":"permissions_error","code":"model_permission_blocked_project"}}',
     "provider_model_blocked_project"),
    (b'{"error":{"type":"permissions_error","code":"unexpected value"}}', "provider_permission"),
    (b'<html>provider detail</html>', "provider_permission"),
    (b'error code: 1010', "provider_client_signature_denied"),
])
def test_groq_only_exposes_allowlisted_permission_diagnostics(monkeypatch, body, expected):
    def reject(request, timeout):
        raise HTTPError(request.full_url, 403, "Forbidden", {}, BytesIO(body))

    monkeypatch.setattr(providers, "build_opener", lambda *args: SimpleNamespace(open=reject))
    provider = CloudGroq("fixture-key", lambda *args: True)
    with pytest.raises(ProviderFailure) as caught:
        provider.answer(ACTOR, WORKSPACE, "Temperature?", [SOURCE], consent=True)
    assert caught.value.code == expected
    assert str(caught.value) == "The provider rejected the request."


def test_groq_defaults_to_preferred_model_and_rejects_unknown_models():
    assert CloudGroq("fixture-key", lambda *args: False).model == "openai/gpt-oss-120b"
    with pytest.raises(ValueError, match="supported Groq research model"):
        CloudGroq("fixture-key", lambda *args: False, model="unknown-model")


def test_groq_settles_reported_usage_once_even_if_output_is_truncated():
    reservations, settlements = [], []

    def reserve(actor, workspace, units):
        reservations.append(units)
        return {"reservation": "fixture"}

    def send(request):
        assert json.loads(request.data)["max_completion_tokens"] == 1152
        return {"choices": [{"finish_reason": "length"}], "usage": {
            "prompt_tokens": 111, "completion_tokens": 1152, "total_tokens": 1263,
            "completion_tokens_details": {"reasoning_tokens": 900},
        }}

    provider = CloudGroq("fixture-key", reserve, send=send, settle=lambda *args: settlements.append(args))
    with pytest.raises(ProviderFailure) as caught:
        provider.answer(ACTOR, WORKSPACE, "Temperature?", [SOURCE], consent=True)
    assert caught.value.code == "provider_output_limit"
    assert len(reservations) == 1 and settlements == [(ACTOR, WORKSPACE, "fixture", (111, 1152, 900))]


def test_answer_budgets_and_inline_sources_follow_the_current_question():
    provider = CloudGroq("fixture-key", lambda *args: True)
    selected = {SOURCE.id: SOURCE.quote}
    short = provider.answer_payload("Prior questions in this conversation:\nExplain the novelty.\nCurrent follow-up: What temperature?", selected)
    detailed = provider.answer_payload("Explain the novelty, mechanisms and evaluation.", selected)
    assert (short["max_completion_tokens"], short["reasoning_effort"]) == (640, "low")
    assert (detailed["max_completion_tokens"], detailed["reasoning_effort"]) == (1792, "medium")
    second = SimpleNamespace(id="fixture.2", quote="A separate exact source.", provenance="server_verified")
    provider.send = lambda request: {"choices": [{"finish_reason": "stop", "message": {"role": "assistant",
        "content": '{"blocks":[{"text":"A claim.","source_labels":["S3"]}]}'}}]}
    with pytest.raises(ProviderFailure) as caught:
        provider.answer(ACTOR, WORKSPACE, "Which results?", [SOURCE, second], consent=True)
    assert caught.value.code == "citation_source_not_supplied"
    assert provider.parse_answer({"blocks": [
        {"text": "First [8].", "source_labels": ["S2"]},
        {"text": "Second.", "source_labels": ["S1", "S2"]},
    ]}, {SOURCE.id: SOURCE.quote, second.id: second.quote}) == {
        "answer": "First . [1]\n\nSecond. [2] [1]", "citations": [second.id, SOURCE.id],
    }
    with pytest.raises(ProviderFailure, match="omitted a grounded passage label"):
        provider.parse_answer({"blocks": [{"text": "This is unbound [2].", "source_labels": []}]}, selected)
    options = detailed["response_format"]["json_schema"]["schema"]
    assert options["properties"]["blocks"]["items"]["properties"]["source_labels"]["items"]["enum"] == ["S1"]
