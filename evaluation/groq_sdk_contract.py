"""Compare the published Groq Python SDK and HTTP adapter without network access."""

import json
from types import SimpleNamespace
from unittest.mock import patch
from uuid import UUID

from navigator.cloud_groq import ENDPOINT, MODELS, CloudGroq
from navigator.providers import ProviderFailure

FIXTURE = SimpleNamespace(id="synthetic.1", provenance="authored_fixture",
                          quote="The generated calibration example recorded 23 °C.")
ACTOR = SimpleNamespace(user_id=UUID(int=1))
WORKSPACE = UUID(int=2)
QUESTION = "What final temperature did the calibration example record?"
EXPECTED = {"answer": "23 °C [1]", "citations": [FIXTURE.id]}


def main():
    from httpx import MockTransport, Response

    from navigator.cloud_groq_sdk import sdk_json

    cases = {200: None, 307: "provider_error", 400: "provider_json_validate_failed", 403: "provider_client_signature_denied",
             429: "provider_rate_or_quota", 503: "provider_service_error"}

    for model in MODELS:
        completion = {"id": "fixture-completion", "created": 1, "model": model, "object": "chat.completion",
                      "choices": [{"index": 0, "finish_reason": "stop", "message": {
                          "role": "assistant", "content": json.dumps({"blocks": [{"text": "23 °C", "source_labels": ["S1"]}]}),
                      }}]}
        sent = []

        def record_http(request):
            assert request.full_url == ENDPOINT and request.get_method() == "POST"
            sent.append(json.loads(request.data))
            return completion

        adapter = CloudGroq("fixture-key", lambda *_: True, model=model, send=record_http)
        assert adapter.answer(ACTOR, WORKSPACE, QUESTION, [FIXTURE], consent=True) == EXPECTED
        payload, = sent

        for status, expected_code in cases.items():
            requests = []

            def respond(request):
                requests.append(request)
                assert str(request.url) == ENDPOINT and request.method == "POST"
                assert request.headers["Authorization"] == "Bearer fixture-key"
                assert json.loads(request.content) == payload
                if status == 200:
                    return Response(200, json=completion)
                if status == 400:
                    return Response(400, json={"error": {"code": "json_validate_failed",
                                                          "failed_generation": "private fixture"}})
                headers = {"Location": "https://invalid.example/"} if status == 307 else None
                return Response(status, text="error code: 1010" if status == 403 else "fixture", headers=headers)

            with patch("navigator.cloud_groq_sdk.BoundedGroqTransport", return_value=MockTransport(respond)):
                candidate = CloudGroq("fixture-key", lambda *_: True, model=model, send=sdk_json)
                try:
                    result = candidate.answer(ACTOR, WORKSPACE, QUESTION, [FIXTURE], consent=True)
                except ProviderFailure as error:
                    assert expected_code and error.code == expected_code
                    assert "private fixture" not in str(error)
                else:
                    assert expected_code is None and result == EXPECTED
            assert len(requests) == 1
        print(f"{model}: payload parity, fixture decoding and five single-attempt error cases passed.")


if __name__ == "__main__":
    main()
