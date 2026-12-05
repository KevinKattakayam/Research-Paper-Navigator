"""Free-tier Gemini generation and model-specific semantic retrieval."""

import json
from urllib.request import Request

from navigator.cloud_research import ANSWER_INSTRUCTIONS, ANSWER_SCHEMA, MAX_OUTPUT, CloudResearchProvider
from navigator.gemini_provider import MODEL, gemini_json, gemini_transport
from navigator.providers import ProviderFailure, normalize

EMBEDDING_MODEL = "gemini-embedding-2"
EMBEDDING_DIMENSIONS = 768
EMBEDDING_PROFILE = "gemini-embedding-2:768:retrieval-v1"
EMBEDDING_ENDPOINT = f"https://generativelanguage.googleapis.com/v1beta/models/{EMBEDDING_MODEL}:embedContent"
MAX_TEXT_BYTES = 4000


class CloudGemini(CloudResearchProvider):
    model = MODEL

    def __init__(self, key, reserve, *, send=gemini_json):
        super().__init__(key, reserve, send=send)

    def answer_payload(self, question, selected):
        return {
            "model": self.model, "tools": [], "store": False, "max_output_tokens": MAX_OUTPUT,
            "instructions": ANSWER_INSTRUCTIONS,
            "input": json.dumps({"question": question, "evidence": selected}, ensure_ascii=False, separators=(",", ":")),
            "text": {"format": {"schema": ANSWER_SCHEMA}},
        }

    def generate_text(self, payload, report_usage):
        response = gemini_transport(self._key, payload, send=self.send)
        return response["output"][0]["content"][0]["text"]

    def embed(self, actor, workspace, text, *, purpose, consent):
        if consent is not True or purpose not in ("query", "document"):
            raise ValueError("Explicit consent and a retrieval purpose are required.")
        if not isinstance(text, str) or not text.strip() or len(text.encode()) > MAX_TEXT_BYTES:
            raise ValueError("Use bounded, non-sensitive text for external embeddings.")
        prompt = f"task: search result | query: {text}" if purpose == "query" else f"title: none | text: {text}"
        body = {"content": {"parts": [{"text": prompt}]}, "outputDimensionality": EMBEDDING_DIMENSIONS}

        def send(report_usage):
            response = self.send(Request(EMBEDDING_ENDPOINT, data=json.dumps(body, ensure_ascii=False).encode(),
                                         headers={"Content-Type": "application/json", "x-goog-api-key": self._key}))
            try:
                vector = normalize(response["embedding"]["values"])
                if len(vector) == EMBEDDING_DIMENSIONS:
                    return vector
            except (KeyError, TypeError, ValueError):
                pass
            raise ProviderFailure("Gemini returned an invalid embedding.", code="provider_malformed_response")

        return self._call(actor, workspace, EMBEDDING_PROFILE, body, 0, send)
