"""Compare the published Groq Python SDK and HTTP adapter without network access."""

import json
from types import SimpleNamespace
from uuid import UUID

from navigator.cloud_groq import ENDPOINT, MODELS, CloudGroq

FIXTURE = SimpleNamespace(id="synthetic.1", provenance="authored_fixture",
                          quote="The generated calibration example recorded 23 °C.")
ACTOR = SimpleNamespace(user_id=UUID(int=1))
WORKSPACE = UUID(int=2)
QUESTION = "What final temperature did the calibration example record?"
EXPECTED = {"answer": "23 °C", "citations": [FIXTURE.id]}


def main():
    from groq import APIStatusError, Groq
    from httpx import Client, MockTransport, Response

    for model in MODELS:
        completion = {"id": "fixture-completion", "created": 1, "model": model, "object": "chat.completion",
                      "choices": [{"index": 0, "finish_reason": "stop", "message": {
                          "role": "assistant", "content": json.dumps(EXPECTED),
                      }}]}
        sent = []

        def record_http(request):
            assert request.full_url == ENDPOINT and request.get_method() == "POST"
            sent.append(json.loads(request.data))
            return completion

        adapter = CloudGroq("fixture-key", lambda *_: True, model=model, send=record_http)
        assert adapter.answer(ACTOR, WORKSPACE, QUESTION, [FIXTURE], consent=True) == EXPECTED
        payload, = sent

        for status in (200, 307, 403, 429, 503):
            requests = []

            def respond(request):
                requests.append(request)
                assert str(request.url) == ENDPOINT and request.method == "POST"
                assert request.headers["Authorization"] == "Bearer fixture-key"
                assert json.loads(request.content) == payload
                if status == 200:
                    return Response(200, json=completion)
                headers = {"Location": "https://invalid.example/"} if status == 307 else None
                return Response(status, text="error code: 1010" if status == 403 else "fixture", headers=headers)

            with Groq(api_key="fixture-key", base_url="https://api.groq.com", max_retries=0, timeout=10,
                      http_client=Client(transport=MockTransport(respond), follow_redirects=False,
                                         trust_env=False)) as sdk:
                try:
                    result = sdk.chat.completions.create(**payload)
                except APIStatusError as error:
                    assert status != 200 and error.status_code == status
                    if status == 403:
                        assert error.response.text == "error code: 1010"
                else:
                    assert status == 200
                    assert json.loads(result.choices[0].message.content) == EXPECTED
            assert len(requests) == 1
        print(f"{model}: payload parity, fixture decoding and four single-attempt error cases passed.")


if __name__ == "__main__":
    main()
