"""Opt-in Gemini Developer API transport for tool-free structured research."""

import json
from urllib.request import Request

from navigator.providers import ProviderFailure, bounded_json

MODEL = "gemini-3.1-flash-lite"
ENDPOINT = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
SCHEMA_KEYS = {"$defs", "$ref", "type", "description", "properties", "required", "additionalProperties",
               "items", "prefixItems", "enum", "minimum", "maximum", "minItems", "maxItems", "anyOf", "oneOf"}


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


def gemini_transport(key, payload, *, send=bounded_json):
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
    encoded = json.dumps(body).encode()
    if len(encoded) > 16_000:
        raise ProviderFailure("The Gemini request exceeded its input limit.")
    response = send(Request(ENDPOINT, data=encoded, headers={"Content-Type": "application/json", "x-goog-api-key": key}))
    try:
        candidate, = response["candidates"]
        part, = candidate["content"]["parts"]
        model = response["modelVersion"]
        if (candidate["finishReason"] != "STOP" or candidate["content"]["role"] != "model"
                or model != MODEL or part.keys() - {"text", "thoughtSignature"} or not isinstance(part["text"], str)):
            raise ValueError("incomplete response")
        usage = response["usageMetadata"]
        prompt, generated, thoughts = (usage["promptTokenCount"], usage["candidatesTokenCount"], usage.get("thoughtsTokenCount", 0))
        if any(type(value) is not int or value < 0 for value in (prompt, generated, thoughts)):
            raise ValueError("invalid token accounting")
        return {"status": "completed", "model": model,
                "usage": {"input_tokens": prompt, "output_tokens": generated + thoughts},
                "output": [{"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": part["text"]}]}]}
    except (AttributeError, KeyError, TypeError, ValueError):
        raise ProviderFailure("Gemini returned an incomplete or invalid structured response.") from None
