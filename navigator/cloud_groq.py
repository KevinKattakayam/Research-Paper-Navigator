"""Optional, tester-only Groq generation over the shared grounded answer contract."""

import json
from urllib.request import Request

from navigator.cloud_research import ANSWER_INSTRUCTIONS, ANSWER_SCHEMA, MAX_OUTPUT, CloudResearchProvider
from navigator.providers import ProviderFailure, bounded_json

MODEL = "openai/gpt-oss-20b"
ENDPOINT = "https://api.groq.com/openai/v1/chat/completions"


def groq_forbidden(body: bytes) -> str | None:
    try:
        error = json.loads(body)["error"]
        if error["type"] == "permissions_error":
            return {
                "model_permission_blocked_org": "provider_model_blocked_org",
                "model_permission_blocked_project": "provider_model_blocked_project",
            }.get(error["code"])
    except (KeyError, TypeError, ValueError, RecursionError):
        pass
    return None


def groq_json(request):
    return bounded_json(request, classify_forbidden=groq_forbidden)


class CloudGroq(CloudResearchProvider):
    model = MODEL
    # Shared rolling limiter permits two calls per minute. Keep each reservation
    # within half the published 8K TPM, with room for chat framing.
    reservation_margin = 128
    max_input_bytes = 4000 - MAX_OUTPUT - reservation_margin
    max_excerpt_bytes = 280

    def __init__(self, key, reserve, *, send=groq_json):
        super().__init__(key, reserve, send=send)

    def answer_payload(self, question, selected):
        return {
            "model": self.model,
            "max_completion_tokens": MAX_OUTPUT,
            "messages": [
                {"role": "system", "content": ANSWER_INSTRUCTIONS},
                {"role": "user", "content": json.dumps(
                    {"question": question, "evidence": selected},
                    ensure_ascii=False, separators=(",", ":"),
                )},
            ],
            "response_format": {"type": "json_schema", "json_schema": {
                "name": "grounded_answer", "strict": True, "schema": ANSWER_SCHEMA,
            }},
        }

    def generate_text(self, payload):
        request = Request(ENDPOINT, data=json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode(),
                          headers={"Content-Type": "application/json", "Authorization": f"Bearer {self._key}"})
        response = self.send(request)
        try:
            choice, = response["choices"]
            if choice["finish_reason"] == "length":
                raise ProviderFailure("Groq reached the output token cap.", code="provider_output_limit")
            message = choice["message"]
            if choice["finish_reason"] != "stop" or message["role"] != "assistant" or not isinstance(message["content"], str):
                raise ValueError()
            return message["content"]
        except (KeyError, TypeError, ValueError):
            raise ProviderFailure("Groq returned an invalid response.", code="provider_malformed_response") from None
