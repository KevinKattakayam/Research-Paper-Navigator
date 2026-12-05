"""Bounded, single-attempt transport using Groq's supported Python SDK."""

import json
from time import monotonic

import groq
import httpx

from navigator.cloud_groq import ENDPOINT, groq_bad_request, groq_forbidden
from navigator.providers import MAX_RESPONSE_BYTES, ProviderBusy, ProviderFailure


class BoundedGroqStream(httpx.SyncByteStream):
    def __init__(self, stream, deadline):
        self.stream = stream
        self.deadline = deadline

    def __iter__(self):
        remaining = MAX_RESPONSE_BYTES
        for block in self.stream:
            remaining -= len(block)
            if remaining < 0:
                raise ProviderFailure("Groq response exceeded its size limit.", code="provider_malformed_response")
            if monotonic() >= self.deadline:
                raise ProviderBusy("Groq timed out.", code="provider_timeout")
            yield block

    def close(self):
        self.stream.close()


class BoundedGroqTransport(httpx.HTTPTransport):
    def __init__(self, deadline):
        super().__init__(retries=0, trust_env=False)
        self.deadline = deadline

    def handle_request(self, request):
        response = super().handle_request(request)
        if response.headers.get("Content-Encoding", "identity").lower() != "identity":
            response.close()
            raise ProviderFailure("Groq returned unexpected content encoding.", code="provider_malformed_response")
        response.stream = BoundedGroqStream(response.stream, self.deadline)
        return response


def sdk_json(request):
    if request.full_url != ENDPOINT or request.get_method() != "POST":
        raise ValueError("Unsupported Groq endpoint.")
    scheme, _, api_key = request.get_header("Authorization", "").partition(" ")
    if scheme != "Bearer" or not api_key:
        raise ValueError("A Groq API key is required.")

    transport = BoundedGroqTransport(monotonic() + 10)
    http_client = httpx.Client(transport=transport, follow_redirects=False, trust_env=False,
                               headers={"Accept-Encoding": "identity"})
    with groq.Groq(api_key=api_key, base_url="https://api.groq.com", max_retries=0, timeout=10,
                   http_client=http_client) as client:
        try:
            response = client.chat.completions.create(**json.loads(request.data))
        except groq.APIStatusError as error:
            status = error.status_code
            if status == 429 or status >= 500:
                code = {429: "provider_rate_or_quota", 504: "provider_timeout"}.get(status, "provider_service_error")
                raise ProviderBusy("Groq is temporarily unavailable.", code=code) from None
            code = {400: "provider_invalid_request", 401: "provider_authentication",
                    403: "provider_permission", 404: "provider_model_unavailable"}.get(status, "provider_error")
            classify = {400: groq_bad_request, 403: groq_forbidden}.get(status)
            if classify is not None:
                code = classify(error.response.content[:8192]) or code
            raise ProviderFailure("Groq rejected the request.", code=code) from None
        except (groq.APITimeoutError, httpx.TimeoutException):
            raise ProviderBusy("Groq timed out.", code="provider_timeout") from None
        except (groq.APIConnectionError, httpx.TransportError) as error:
            if isinstance(error.__cause__, ProviderFailure):
                raise error.__cause__ from None
            raise ProviderBusy("Groq could not be reached.", code="provider_network_error") from None
        except (groq.APIResponseValidationError, ValueError):
            raise ProviderFailure("Groq returned an invalid response.", code="provider_malformed_response") from None
        return response.model_dump()
