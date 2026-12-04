"""Opt-in Gemini Developer API transport for tool-free structured research."""

import json
from urllib.request import Request

from navigator.providers import ProviderFailure, bounded_json

MODEL = "gemini-3.1-flash-lite"
ENDPOINT = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
SCHEMA_KEYS = {"$defs", "$ref", "type", "description", "properties", "required", "additionalProperties",
               "items", "prefixItems", "enum", "minimum", "maximum", "minItems", "maxItems", "anyOf", "oneOf"}

REQUEST_FIELDS = {
    "responsejsonschema": "provider_schema_rejected",
    "responseschema": "provider_schema_rejected",
    "responsemimetype": "provider_schema_rejected",
    "thinkingconfig": "provider_thinking_rejected",
    "thinkinglevel": "provider_thinking_rejected",
    "maxoutputtokens": "provider_token_limit_rejected",
    "systeminstruction": "provider_content_shape_rejected",
    "contents": "provider_content_shape_rejected",
}


def gemini_bad_request(body: bytes) -> str:
    """Map typed Google errors to fixed codes without forwarding provider text."""
    try:
        error = json.loads(body)["error"]
        message = error.get("message", "")
        if isinstance(message, str) and message.strip().rstrip(".").casefold() == (
            "user location is not supported for the api use"
        ):
            return "provider_location_unsupported"
        for detail in error.get("details", []):
            kind = detail.get("@type")
            if kind == "type.googleapis.com/google.rpc.ErrorInfo":
                reason = detail.get("reason")
                if reason in ("API_KEY_INVALID", "API_KEY_EXPIRED", "API_KEY_BLOCKED"):
                    return "provider_authentication"
                if reason in ("API_KEY_SERVICE_BLOCKED", "API_KEY_IP_ADDRESS_BLOCKED",
                              "API_KEY_HTTP_REFERRER_BLOCKED", "SERVICE_DISABLED"):
                    return "provider_permission"
                if reason == "LOCATION_POLICY_VIOLATED":
                    return "provider_location_unsupported"
            if kind == "type.googleapis.com/google.rpc.BadRequest":
                for violation in detail.get("fieldViolations", []):
                    parts = violation.get("field", "").split(".")
                    for part in parts:
                        normalized = part.split("[", 1)[0].replace("_", "").lower()
                        if normalized in REQUEST_FIELDS:
                            return REQUEST_FIELDS[normalized]
    except (AttributeError, KeyError, TypeError, ValueError, RecursionError):
        pass
    return "provider_invalid_request"


def gemini_json(request: Request) -> dict:
    return bounded_json(request, classify_bad_request=gemini_bad_request)


def supported_schema(schema):
    result = {}
    for key, value in schema.items():
        if key == "const":
            result["enum"] = [value]
        elif key in {"properties", "$defs"}:
            result[key] = {name: supported_schema(content) for name, content in value.items()}
        elif key in {"anyOf", "oneOf", "prefixItems"}:
            result[key] = [supported_schema(content) for content in value]
        elif key in SCHEMA_KEYS:
            result[key] = supported_schema(value) if isinstance(value, dict) else value
    return result


def gemini_transport(key, payload, *, send=gemini_json):
    if payload["model"] != MODEL or payload["tools"] or payload["store"]:
        raise ProviderFailure("The Gemini profile permits only the configured model and tool-free calls.")
    output_cap = payload["max_output_tokens"]
    if type(output_cap) is not int or not 1 <= output_cap <= 2400:
        raise ProviderFailure("The requested output exceeds the Gemini profile limit.")
    body = {
        "systemInstruction": {"parts": [{"text": payload["instructions"]}]},
        "contents": [{"role": "user", "parts": [{"text": payload["input"]}]}],
        "generationConfig": {
            "candidateCount": 1, "maxOutputTokens": output_cap, "responseMimeType": "application/json",
            "responseJsonSchema": supported_schema(payload["text"]["format"]["schema"]),
            "thinkingConfig": {"thinkingLevel": "minimal"},
        },
    }
    encoded = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode()
    if len(encoded) > 16_000:
        raise ProviderFailure("The Gemini request exceeded its input limit.", code="provider_input_limit")
    response = send(Request(ENDPOINT, data=encoded, headers={"Content-Type": "application/json", "x-goog-api-key": key}))
    try:
        if response.get("promptFeedback", {}).get("blockReason"):
            raise ProviderFailure("Gemini blocked the request.", code="provider_content_blocked")
        candidate, = response["candidates"]
        reason = candidate["finishReason"]
        if reason == "MAX_TOKENS":
            raise ProviderFailure("Gemini reached the response token cap.", code="provider_output_limit")
        if reason in {"SAFETY", "RECITATION", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII"}:
            raise ProviderFailure("Gemini blocked the response.", code="provider_content_blocked")
        model = response["modelVersion"]
        if reason != "STOP" or candidate["content"]["role"] != "model" or model != MODEL:
            raise ValueError("incomplete response")
        segments = []
        for part in candidate["content"]["parts"]:
            if part.keys() - {"text", "thought", "thoughtSignature"} or not isinstance(part.get("text"), str):
                raise ValueError("invalid text part")
            if part.get("thought") is not True:
                segments.append(part["text"])
        if not "".join(segments).strip():
            raise ValueError("missing response text")
        usage = response["usageMetadata"]
        prompt, generated, thoughts = (usage["promptTokenCount"], usage["candidatesTokenCount"], usage.get("thoughtsTokenCount", 0))
        if any(type(value) is not int or value < 0 for value in (prompt, generated, thoughts)):
            raise ValueError("invalid token accounting")
        return {"status": "completed", "model": model,
                "usage": {"input_tokens": prompt, "output_tokens": generated + thoughts},
                "output": [{"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": "".join(segments)}]}]}
    except (AttributeError, KeyError, TypeError, ValueError):
        raise ProviderFailure("Gemini returned an incomplete or invalid structured response.",
                              code="provider_malformed_response") from None
