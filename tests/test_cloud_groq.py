import json
from io import BytesIO
from types import SimpleNamespace
from urllib.error import HTTPError
from uuid import UUID

import pytest

from navigator.cloud_groq import ENDPOINT, MODEL, CloudGroq
from navigator import providers
from navigator.providers import ProviderBudgetExceeded, ProviderFailure


ACTOR = SimpleNamespace(user_id=UUID(int=1))
WORKSPACE = UUID(int=2)
SOURCE = SimpleNamespace(id="fixture.1", quote="The generated control measured 23 C.", provenance="server_verified")


def test_groq_reserves_before_generation_and_checks_exact_citations():
    reservations = []

    def reserve(actor, workspace, units):
        assert (actor, workspace) == (ACTOR, WORKSPACE)
        assert 0 < units <= 4000
        reservations.append(units)
        return True

    def send(request):
        assert reservations
        assert request.full_url == ENDPOINT
        body = json.loads(request.data)
        assert body["model"] == MODEL
        assert body["response_format"]["json_schema"]["strict"] is True
        assert "tools" not in body
        evidence = json.loads(body["messages"][1]["content"])["evidence"]
        assert evidence == {SOURCE.id: SOURCE.quote}
        return {"choices": [{"finish_reason": "stop", "message": {
            "role": "assistant", "content": json.dumps({"answer": "23 C.", "citations": [SOURCE.id]}),
        }}]}

    provider = CloudGroq("fixture-key", reserve, send=send)
    with pytest.raises(ValueError):
        provider.answer(ACTOR, WORKSPACE, "What was measured?", [SOURCE], consent=False)
    unverified = SimpleNamespace(id="fixture.2", quote="Unverified", provenance="client_extracted")
    answer = provider.answer(ACTOR, WORKSPACE, "What was measured?", [SOURCE, unverified], consent=True)
    assert answer == {"answer": "23 C.", "citations": [SOURCE.id]}
    assert len(reservations) == 1


def test_groq_never_sends_when_budget_is_denied_and_refuses_invented_citation():
    def send(request):
        return {"choices": [{"finish_reason": "stop", "message": {
            "role": "assistant", "content": '{"answer":"23 C.","citations":["invented"]}',
        }}]}
    blocked = CloudGroq("fixture-key", lambda *args: False, send=lambda _: pytest.fail("unexpected request"))
    with pytest.raises(ProviderBudgetExceeded):
        blocked.answer(ACTOR, WORKSPACE, "Temperature?", [SOURCE], consent=True)
    provider = CloudGroq("fixture-key", lambda *args: True, send=send)
    with pytest.raises(ProviderFailure) as caught:
        provider.answer(ACTOR, WORKSPACE, "Temperature?", [SOURCE], consent=True)
    assert caught.value.code == "citation_validation_failed"


@pytest.mark.parametrize(("body", "expected"), [
    (b'{"error":{"type":"permissions_error","code":"model_permission_blocked_org",'
     b'"message":"provider detail"}}', "provider_model_blocked_org"),
    (b'{"error":{"type":"permissions_error","code":"model_permission_blocked_project"}}',
     "provider_model_blocked_project"),
    (b'{"error":{"type":"permissions_error","code":"unexpected value"}}', "provider_permission"),
    (b'<html>provider detail</html>', "provider_permission"),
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
