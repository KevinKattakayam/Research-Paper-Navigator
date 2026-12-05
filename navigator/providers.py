"""External embedding capability with a conservative persistent request budget."""

import json
import math
import os
from collections.abc import Callable
from dataclasses import dataclass, field
from http.client import HTTPException
from time import monotonic, sleep
from typing import Protocol
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from navigator.store import Corpus, fingerprint

MAX_RESPONSE_BYTES = 3 * 1024 * 1024
MAX_INPUT_BYTES = 6000
MAX_BATCH = 16


class ProviderFailure(RuntimeError):
    def __init__(self, message: str, *, code: str = "provider_error"):
        super().__init__(message)
        self.code = code


class ProviderBudgetExceeded(ProviderFailure):
    pass


class ProviderBusy(ProviderFailure):
    def __init__(self, message: str, retry_after: float = 0.0, *, code: str = "provider_error"):
        super().__init__(message, code=code)
        self.retry_after = retry_after


@dataclass(frozen=True)
class EmbeddingSettings:
    model: str
    revision: str
    key: str = field(repr=False)
    price_microusd_per_million: int
    daily_microusd: int
    workflow_microusd: int
    daily_requests: int

    @property
    def profile(self) -> str:
        return fingerprint(f"openai\0{self.model}\0{self.revision}".encode())

    @classmethod
    def from_environment(cls, prefix="RPN_"):
        model = os.environ.get(prefix + "EMBEDDING_MODEL", "").strip()
        if not model:
            return None
        if os.environ.get(prefix + "EMBEDDING_PROVIDER", "openai") != "openai":
            raise ValueError("The selected embedding provider is unavailable.")
        revision = os.environ.get(prefix + "EMBEDDING_REVISION", "").strip()
        key = os.environ.get(prefix + "OPENAI_API_KEY", "").strip()
        if not revision or not key or len(revision) > 100 or len(model) > 100:
            raise ValueError("Set the embedding model, revision, and server-side API key.")
        values = []
        for name in ("PRICE_MICROUSD_PER_MILLION", "DAILY_MICROUSD", "WORKFLOW_MICROUSD", "DAILY_REQUESTS"):
            try:
                value = int(os.environ[f"{prefix}EMBEDDING_{name}"])
            except (KeyError, ValueError) as exc:
                raise ValueError("Set all embedding price and budget controls to positive integers.") from exc
            if not 1 <= value <= 1_000_000_000:
                raise ValueError("Embedding budget controls are outside their supported range.")
            values.append(value)
        return cls(model, revision, key, *values)


@dataclass
class WorkflowBudget:
    remaining_microusd: int
    remaining_requests: int = 8


class EmbeddingProvider(Protocol):
    settings: EmbeddingSettings

    def embed(self, texts: list[str], budget: WorkflowBudget) -> list[tuple[float, ...]]: ...

    def usage(self) -> dict: ...


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, new_url):
        return None


def openai_transport(key: str, payload: dict) -> dict:
    return openai_json("embeddings", key, payload)


def openai_json(resource: str, key: str, payload: dict) -> dict:
    if resource not in {"embeddings", "responses"}:
        raise ValueError("Unknown OpenAI resource")
    request = Request(f"https://api.openai.com/v1/{resource}", data=json.dumps(payload).encode(), headers={
        "Authorization": f"Bearer {key}", "Content-Type": "application/json",
    })
    return bounded_json(request)


def bounded_json(request: Request, *, classify_bad_request=None, classify_forbidden=None) -> dict:
    opener = build_opener(ProxyHandler({}), NoRedirect())
    try:
        deadline = monotonic() + 10
        content = bytearray()
        with opener.open(request, timeout=10) as response:
            while len(content) <= MAX_RESPONSE_BYTES:
                if monotonic() >= deadline:
                    raise ProviderBusy("The provider timed out.", code="provider_timeout")
                block = response.read1(min(65536, MAX_RESPONSE_BYTES + 1 - len(content)))
                if not block:
                    break
                content.extend(block)
    except HTTPError as exc:
        retry_after = exc.headers.get("Retry-After", "")
        code = {400: "provider_invalid_request", 401: "provider_authentication",
                403: "provider_permission", 404: "provider_model_unavailable"}.get(exc.code, "provider_error")
        classify = {400: classify_bad_request, 403: classify_forbidden}.get(exc.code)
        with exc:
            if classify is not None:
                try:
                    code = classify(exc.read(8192)) or code
                except (OSError, HTTPException):
                    pass
        if exc.code == 429 or 500 <= exc.code < 600:
            delay = min(int(retry_after), 60) if retry_after.isascii() and retry_after.isdecimal() and len(retry_after) < 6 else 0
            code = {429: "provider_rate_or_quota", 504: "provider_timeout"}.get(exc.code, "provider_service_error")
            raise ProviderBusy("The provider is temporarily unavailable.", delay, code=code) from None
        raise ProviderFailure("The provider rejected the request.", code=code) from None
    except TimeoutError:
        raise ProviderBusy("The provider timed out.", code="provider_timeout") from None
    except URLError as exc:
        code = "provider_timeout" if isinstance(exc.reason, TimeoutError) else "provider_network_error"
        raise ProviderBusy("The provider could not be reached.", code=code) from None
    except (OSError, HTTPException):
        raise ProviderBusy("The provider could not be reached.", code="provider_network_error") from None
    if len(content) > MAX_RESPONSE_BYTES:
        raise ProviderFailure("The response exceeded the accepted size.", code="provider_malformed_response")
    try:
        return json.loads(content)
    except (ValueError, RecursionError):
        raise ProviderFailure("The provider returned invalid JSON.", code="provider_malformed_response") from None


def normalize(vector) -> tuple[float, ...]:
    if not isinstance(vector, (list, tuple)) or not 1 <= len(vector) <= 4096:
        raise ProviderFailure("The provider returned an invalid vector width.")
    if any(type(value) not in {float, int} or abs(value) > 1e6 or not math.isfinite(value) for value in vector):
        raise ProviderFailure("The provider returned invalid vector values.")
    norm = math.hypot(*vector)
    if not norm:
        raise ProviderFailure("The provider returned an empty vector.")
    return tuple(value / norm for value in vector)


class OpenAIEmbeddings:
    def __init__(self, settings: EmbeddingSettings, corpus: Corpus, transport: Callable = openai_transport, *, authorize=None):
        self.settings = settings
        self.corpus = corpus
        self.transport = transport
        self.authorize = authorize
        self.consecutive_failures = 0
        self.cooldown_until = 0.0

    def usage(self) -> dict:
        with self.corpus.connect() as db:
            row = db.execute(
                """SELECT count(*) AS requests, coalesce(sum(coalesce(charged_microusd, reserved_microusd)), 0)
                      AS accounted_microusd, coalesce(sum(input_tokens), 0) AS reported_input_tokens
                   FROM provider_usage WHERE day = date('now') AND provider = 'openai'"""
            ).fetchone()
            return dict(row)

    def _estimate(self, tokens: int) -> int:
        cost = tokens * self.settings.price_microusd_per_million
        return (cost + 999_999) // 1_000_000

    def _reserve(self, estimate: int, budget: WorkflowBudget) -> int:
        if budget.remaining_requests < 1 or estimate > budget.remaining_microusd:
            raise ProviderBudgetExceeded("The embedding workflow budget was exhausted.")
        with self.corpus.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            calls, cost = db.execute(
                """SELECT count(*), coalesce(sum(coalesce(charged_microusd, reserved_microusd)), 0)
                   FROM provider_usage WHERE day = date('now') AND provider = 'openai'"""
            ).fetchone()
            if calls >= self.settings.daily_requests or cost + estimate > self.settings.daily_microusd:
                raise ProviderBudgetExceeded("The daily embedding budget was exhausted.")
            request_id = db.execute(
                "INSERT INTO provider_usage(provider, profile, reserved_microusd) VALUES ('openai', ?, ?)",
                (self.settings.profile, estimate),
            ).lastrowid
        budget.remaining_requests -= 1
        budget.remaining_microusd -= estimate
        return request_id

    def embed(self, texts: list[str], budget: WorkflowBudget) -> list[tuple[float, ...]]:
        sizes = [len(value.encode()) for value in texts]
        if not 1 <= len(sizes) <= MAX_BATCH or not all(1 <= size <= MAX_INPUT_BYTES for size in sizes):
            raise ProviderFailure("The requested embedding batch exceeds its input limits.")
        if monotonic() < self.cooldown_until:
            raise ProviderBusy("The embedding provider is in a cooldown period.")
        for attempt in range(2):
            if self.authorize:
                self.authorize()
            reserve = self._estimate(sum(sizes))
            request_id = self._reserve(reserve, budget)
            try:
                response = self.transport(self.settings.key, {"model": self.settings.model, "input": texts,
                                                             "encoding_format": "float"})
            except ProviderBusy as exc:
                self.consecutive_failures += 1
                if self.consecutive_failures >= 3 or exc.retry_after > 2:
                    self.cooldown_until = monotonic() + max(30, exc.retry_after)
                    self.consecutive_failures = 0
                    raise
                if attempt:
                    raise
                sleep(max(0.35, exc.retry_after))
                continue
            self.consecutive_failures = 0
            try:
                tokens = response["usage"]["total_tokens"]
                if type(tokens) is not int or not 0 <= tokens <= sum(sizes):
                    raise ValueError("invalid token usage")
                with self.corpus.connect() as db:
                    charge = self._estimate(tokens)
                    db.execute("UPDATE provider_usage SET charged_microusd = ?, input_tokens = ? WHERE id = ?",
                               (charge, tokens, request_id))
                budget.remaining_microusd += reserve - charge
                if response["model"] != self.settings.model:
                    raise ValueError("model mismatch")
                rows = response["data"]
                if not isinstance(rows, list) or len(rows) != len(texts):
                    raise ValueError("unexpected batch size")
                indexes = [row["index"] for row in rows]
                if any(type(index) is not int for index in indexes) or sorted(indexes) != list(range(len(texts))):
                    raise ValueError("invalid output index")
                vectors = [normalize(row["embedding"]) for row in sorted(rows, key=lambda row: row["index"])]
                if len({len(vector) for vector in vectors}) != 1:
                    raise ValueError("inconsistent vector widths")
                return vectors
            except (KeyError, TypeError, ValueError):
                raise ProviderFailure("The embedding response did not match the expected schema.") from None
        raise AssertionError("Embedding retry loop exhausted.")
