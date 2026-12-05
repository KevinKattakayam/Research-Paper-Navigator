"""Optional, tester-only Groq generation over the shared grounded answer contract."""

import json
import re
from urllib.request import Request

from navigator.cloud_research import ANSWER_INSTRUCTIONS, ANSWER_SCHEMA, CloudResearchProvider
from navigator.providers import ProviderFailure, bounded_json

MODEL = "openai/gpt-oss-120b"
LIGHTWEIGHT_MODEL = "openai/gpt-oss-20b"
MODELS = (MODEL, LIGHTWEIGHT_MODEL)
ENDPOINT = "https://api.groq.com/openai/v1/chat/completions"
GROQ_MAX_RESERVATION = 5000
GROQ_INSTRUCTIONS = ANSWER_INSTRUCTIONS.replace(
    "Give a coherent explanation in under 180 words.",
    "Answer simple questions briefly. For broad scientific questions, use short paragraphs or a compact list and "
    "explain the relevant methods, results, or limits in up to 300 words. Keep numbers, units and study scope precise.",
)


def groq_forbidden(body: bytes) -> str | None:
    if re.fullmatch(rb"error(?:\s+code)?[\s:]+1010\s*", body, re.IGNORECASE):
        return "provider_client_signature_denied"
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
    output_cap = 1536
    max_answer_chars = 3200
    reservation_margin = 128
    max_input_bytes = GROQ_MAX_RESERVATION - output_cap - reservation_margin
    max_excerpt_bytes = 500

    def __init__(self, key, reserve, *, model=MODEL, send=groq_json, settle=None):
        if model not in MODELS:
            raise ValueError("Choose a supported Groq research model.")
        super().__init__(key, reserve, send=send, settle=settle)
        self.model = model

    def answer_payload(self, question, selected):
        return {
            "model": self.model,
            "max_completion_tokens": self.output_cap,
            "reasoning_effort": "low",
            "include_reasoning": False,
            "messages": [
                {"role": "system", "content": GROQ_INSTRUCTIONS},
                {"role": "user", "content": json.dumps(
                    {"question": question, "evidence": selected},
                    ensure_ascii=False, separators=(",", ":"),
                )},
            ],
            "response_format": {"type": "json_schema", "json_schema": {
                "name": "grounded_answer", "strict": True, "schema": ANSWER_SCHEMA,
            }},
        }

    def generate_text(self, payload, report_usage):
        request = Request(ENDPOINT, data=json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode(),
                          headers={"Content-Type": "application/json", "Authorization": f"Bearer {self._key}"})
        response = self.send(request)
        if isinstance(response, dict):
            report_usage(groq_usage(response.get("usage")))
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


def groq_usage(usage):
    if not isinstance(usage, dict):
        return None
    prompt, completion, total = (usage.get(name) for name in ("prompt_tokens", "completion_tokens", "total_tokens"))
    if any(type(value) is not int for value in (prompt, completion, total)) or not (
        1 <= prompt <= 24000 and 0 <= completion <= 24000 and prompt + completion == total
    ):
        return None
    details = usage.get("completion_tokens_details")
    reasoning = details.get("reasoning_tokens") if isinstance(details, dict) else None
    if type(reasoning) is not int or not 0 <= reasoning <= completion:
        reasoning = None
    return prompt, completion, reasoning
