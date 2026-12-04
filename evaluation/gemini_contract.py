"""Offline compatibility fixture for a future private Gemini research transport.

This module has no HTTP transport or credential configuration.
"""

import json

from navigator.providers import ProviderFailure
from navigator.research_provider import MAX_REQUEST_BYTES, QueryRefinement

MODEL = "gemini-3.1-flash-lite"


def request_body(instructions, prompt, schema, max_output_tokens):
    body = {
        "systemInstruction": {"parts": [{"text": instructions}]},
        "contents": [{"role": "user", "parts": [{"text": json.dumps(prompt, ensure_ascii=False)}]}],
        "generationConfig": {
            "candidateCount": 1,
            "maxOutputTokens": max_output_tokens,
            "responseMimeType": "application/json",
            "responseJsonSchema": schema.model_json_schema(),
            "thinkingConfig": {"thinkingLevel": "minimal"},
        },
    }
    if len(json.dumps(body).encode()) + 128 > MAX_REQUEST_BYTES or not 1 <= max_output_tokens <= 320:
        raise ProviderFailure("The Gemini compatibility request exceeded its size limit.")
    return body


def decode(response, schema, *, input_bound, output_bound):
    try:
        candidate, = response["candidates"]
        if candidate["finishReason"] != "STOP" or candidate["content"]["role"] != "model":
            raise ValueError("incomplete candidate")
        part, = candidate["content"]["parts"]
        if not isinstance(part.get("text"), str) or part.keys() - {"text", "thoughtSignature"}:
            raise ValueError("unexpected candidate part")
        usage = response["usageMetadata"]
        prompt = usage["promptTokenCount"]
        generated = usage["candidatesTokenCount"]
        thoughts = usage.get("thoughtsTokenCount", 0)
        if (any(type(value) is not int or value < 0 for value in (prompt, generated, thoughts))
                or prompt > input_bound or generated + thoughts > output_bound):
            raise ValueError("invalid token usage")
        version = response["modelVersion"]
        if version != MODEL:
            raise ValueError("unexpected model")
        return schema.model_validate_json(part["text"]), {
            "model": version, "input_tokens": prompt, "output_tokens": generated + thoughts,
        }
    except (AttributeError, KeyError, TypeError, ValueError):
        raise ProviderFailure("Gemini returned an incomplete or invalid fixture response.") from None


def main():
    request = request_body("Return one short search query based on the supplied question.",
                           {"question": "Does calibration affect optical drift?"}, QueryRefinement, 64)
    fixture = {
        "modelVersion": MODEL,
        "candidates": [{"finishReason": "STOP", "content": {"role": "model",
                        "parts": [{"text": '{"queries":["calibration optical drift"]}'}]}}],
        "usageMetadata": {"promptTokenCount": 42, "candidatesTokenCount": 12, "thoughtsTokenCount": 3},
    }
    result, usage = decode(fixture, QueryRefinement, input_bound=MAX_REQUEST_BYTES, output_bound=64)
    assert result.queries == ["calibration optical drift"]
    assert usage["output_tokens"] == 15
    assert "tools" not in request
    for invalid in (fixture | {"candidates": []}, fixture | {"usageMetadata": {"promptTokenCount": -1}}):
        try:
            decode(invalid, QueryRefinement, input_bound=MAX_REQUEST_BYTES, output_bound=64)
        except ProviderFailure:
            continue
        raise AssertionError("Invalid fixture response was accepted.")
    print(json.dumps({"fixture": "passed", "model": MODEL, "live_requests": 0}))


if __name__ == "__main__":
    main()
