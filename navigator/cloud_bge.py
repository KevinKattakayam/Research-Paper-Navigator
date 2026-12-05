"""Bounded stateless Cloudflare inference for the hosted document index."""

import json
import re
from urllib.request import Request

from navigator.providers import ProviderBudgetExceeded, ProviderFailure, bounded_json, normalize

MODEL = "@cf/baai/bge-base-en-v1.5"
DIMENSIONS = 768
MAX_CHUNKS = 48
MAX_BYTES = 480
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


def bounded_excerpt(text):
    clean = " ".join(text.split())
    data = clean.encode()
    if len(data) <= MAX_BYTES:
        return clean
    excerpt = data[:MAX_BYTES].decode(errors="ignore")
    return excerpt.rsplit(" ", 1)[0] if " " in excerpt else excerpt


class CloudBge:
    def __init__(self, account, token, reserve, *, send=bounded_json):
        if not re.fullmatch(r"[a-f0-9]{32}", account) or not token:
            raise ValueError("Configure an account-bound Workers AI credential.")
        self._url = f"https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/{MODEL}"
        self._token = token
        self._reserve = reserve
        self._send = send

    def embed(self, actor, workspace, texts, *, purpose, consent):
        if consent is not True or purpose not in {"query", "document"}:
            raise ValueError("Explicit Cloudflare consent is required for embedding.")
        prefix = QUERY_PREFIX if purpose == "query" else ""
        # The byte ceiling includes the query prefix and leaves room for tokenizer framing.
        chunks = [bounded_excerpt(prefix + text) for text in texts]
        if not 1 <= len(chunks) <= (1 if purpose == "query" else MAX_CHUNKS) or any(not text for text in chunks):
            raise ValueError("Provide bounded nonempty embedding inputs.")
        if not self._reserve(actor, workspace, sum(len(chunk.encode()) + 20 for chunk in chunks)):
            raise ProviderBudgetExceeded("The document embedding allowance was reached.")
        response = self._send(Request(self._url,
            data=json.dumps({"text": chunks, "pooling": "cls"}, ensure_ascii=False).encode(),
            headers={"Authorization": f"Bearer {self._token}", "Content-Type": "application/json"}))
        try:
            result = response["result"]
            vectors = result["data"]
            if (response["success"] is not True or result["shape"] != [len(chunks), DIMENSIONS]
                    or result.get("pooling", "cls") != "cls" or len(vectors) != len(chunks)
                    or any(not isinstance(row, list) or len(row) != DIMENSIONS for row in vectors)):
                raise ValueError()
            return [normalize(row) for row in vectors]
        except (KeyError, TypeError, ValueError):
            raise ProviderFailure("Workers AI returned an invalid embedding response.",
                                  code="provider_malformed_response") from None
