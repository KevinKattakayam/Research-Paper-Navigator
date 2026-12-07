"""Same-origin staging web application for hosted workspaces and private PDF viewing."""

import logging
import os
import re
from asyncio import Event, Semaphore, create_task, gather, wait_for
from base64 import urlsafe_b64encode
from collections import deque
from contextlib import asynccontextmanager
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from secrets import compare_digest, token_urlsafe
from threading import Lock
from time import monotonic
from urllib.parse import urlsplit
from typing import Annotated, Literal
from uuid import UUID

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StrictBool, StringConstraints
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware

from navigator.cloud_auth import OAUTH_PROVIDERS, OPAQUE_TOKEN, CloudAuthUnavailable, CloudSession, SupabaseAuth
from navigator.cloud_bge import CloudBge
from navigator.cloud_claims import (
    CloudClaimChallengeSearch, CloudClaimEdge, CloudClaimPair, CloudClaimReview, CloudClaimSave, CloudTablePage,
    CloudComparisonReview, CloudSemanticAssessment, CloudSemanticReview,
    claim_candidates, compare_cloud_claims,
)
from navigator.table_provenance import table_association, table_result_candidates
from navigator.cloud_scientific_records import (GapCreate, GapReview, GapScreen, challenge_passages,
                                                cloud_gap_proposal, gap_evidence_dependencies,
                                                scientific_evidence_dependencies)
from navigator.cloud_synthesis import SynthesisCreate, SynthesisReview, build_cloud_synthesis
from navigator.cloud_stress import CloudStressCreate, CloudStressReview, stress_lane_candidates
from navigator.cloud_experiment import CloudPlanCreate, CloudPlanReview, build_cloud_plan
from navigator.cloud_literature import (CloudReviewCreate, CloudReviewRevision, CloudReviewScreen,
                                        CloudReviewExtract, suspected_duplicates, review_progress, review_synthesis)
from navigator.cloud_workflows import (WorkflowCreate, Checkpoint, WorkflowDecision,
                                       OPERATIONS as WORKFLOW_OPERATIONS, LIST_KEYS as WORKFLOW_LIST_KEYS,
                                       artifact_sources, definition as workflow_definition, visible_steps)
from navigator.cloud_reports import (ScientificReportDraft, ScientificReportReview, Kind as ScientificReportKind,
                                     artifact_citations, compose_report, export_report, report_sections)
from navigator.reports import Format as ScientificReportFormat
from navigator.cloud_discovery import CloudDiscovery
from navigator.cloud_gemini import CloudGemini
from navigator.cloud_groq import CloudGroq, MODEL as DEFAULT_GROQ_MODEL
from navigator.cloud_numerical import CloudCalculation, verify_calculation
from navigator.cloud_research import CloudBudgetExceeded, allows_external_evidence
from navigator.cloud_ingestion import (
    ConfinedExtractionFailed, process_ingestion_job, render_document_page, render_stored_citation,
)
from navigator.cloud_workspaces import (
    CITATION_ID,
    SupabaseWorkspaces, Theme, WorkspaceNotEmpty, WorkspaceQuotaReached, WorkspaceSessionRequired, WorkspaceUnavailable,
)
from navigator.private_pdf_delivery import (
    DeliveryUnavailable, MAX_PDF_BYTES, NO_CACHE, QUALIFIED_PDF_BYTES, PrivatePdfRepository, private_pdf_router,
)
from navigator.providers import ProviderBudgetExceeded, ProviderFailure
from navigator.discovery import SearchFilters
from navigator.discovery_http import DiscoveryError
from navigator.evidence_text import DIRECTIVE, reported_numbers
from navigator.retrieval import fuse
from navigator.reproducibility import default_rubric, inspect_reporting_sources, rubric_snapshot

STATIC = Path(__file__).parent / "web"
COOKIE = "__Host-rpn-cloud-session"
OAUTH_COOKIE = "__Host-rpn-oauth"
OAUTH_START = "/api/cloud/oauth/start"
OAUTH_CALLBACK = "/auth/callback"
OAUTH_SECONDS = 300
SESSION_SECONDS = 900
MAX_SESSIONS = 128
MAX_JSON_BYTES = 8192
PDF_UPLOAD_PATH = re.compile(r"/api/cloud/workspaces/[a-fA-F0-9-]{36}/pdfs")
LOGGER = logging.getLogger(__name__)


class Credentials(BaseModel):
    email: str = Field(min_length=1, max_length=254)
    password: str = Field(min_length=1, max_length=1024, repr=False)


class OAuthStart(BaseModel):
    provider: Literal["google", "github"]


class WorkspaceChange(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    theme: Theme = "system"


class DiscoveryQuery(BaseModel):
    filters: SearchFilters
    allow_external: StrictBool


class EvidenceQuery(BaseModel):
    query: str = Field(min_length=1, max_length=300)


class ResearchQuestion(EvidenceQuery):
    allow_external: StrictBool
    external_provider: Literal["gemini", "groq"] | None = None
    embedding_provider: Literal["cloudflare"] | None = None
    retrieval: Literal["lexical", "dense", "hybrid", "adaptive"] = "lexical"
    document_ids: list[UUID] = Field(default_factory=list, max_length=16)
    save_turn: StrictBool = False
    thread_id: UUID | None = None


class ReportingSelection(BaseModel):
    paper_ids: list[Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]] = Field(min_length=1, max_length=4)


class EvidenceReportRequest(EvidenceQuery):
    title: str = Field(min_length=1, max_length=100)


class EmbeddingRequest(BaseModel):
    citation_id: str = Field(min_length=68, max_length=80)
    allow_external: StrictBool


class DocumentEmbeddingRequest(BaseModel):
    embedding_provider: Literal["cloudflare"]
    allow_external: StrictBool


def research_question_intents(query: str) -> tuple[str, ...]:
    """Return a bounded lexical expansion for common document-level questions."""
    text = " ".join(re.findall(r"[a-z]+", query.lower()))
    groups = (
        ("novelty", ("novelty", "novel", "contribution", "contributions", "innovative"),
         "novel OR novelty OR contribution OR contributions OR propose OR abstract OR introduction OR \"related work\" OR discussion"),
        ("summary", ("summarize", "summarise", "summary", "motive", "motivation", "objective", "purpose", "aim", "goal", "about"),
         "abstract OR introduction OR objective OR purpose OR motivation OR aim OR rationale OR goal"),
        ("methods", ("method", "methods", "methodology", "approach", "procedure", "design", "experiment",
                     "algorithm", "algorithms", "architecture", "dataset", "datasets", "reproducibility", "reproduce"),
         'method OR methods OR methodology OR approach OR procedure OR design OR architecture OR algorithm OR dataset OR experiment OR protocol OR "data availability" OR "code availability"'),
        ("findings", ("finding", "findings", "result", "results", "outcome", "outcomes", "conclusion", "conclusions",
                      "compare", "compared", "comparison", "versus", "difference", "differences", "evaluation",
                      "baseline", "baselines", "quantitative", "metric", "metrics", "benchmark", "benchmarks"),
         "result OR results OR finding OR outcome OR evaluation OR benchmark OR metrics OR baseline OR conclusion"),
        ("limitations", ("limitation", "limitations", "weakness", "weaknesses", "caveat", "bias"),
         "limitation OR limitations OR weakness OR caveat OR bias OR constraint"),
        ("gaps", ("gap", "gaps", "future", "unanswered", "unaddressed", "remaining"),
         "future OR limitation OR gap OR unanswered OR unaddressed OR further research"),
    )
    tokens = set(text.split())
    return tuple(query_text for intent, words, query_text in groups
                 if tokens.intersection(words) or (intent == "summary" and "paper" in tokens
                                                    and tokens.intersection({"main", "explain", "describe"})))[:3]


def research_question_intent(query: str) -> str | None:
    return next(iter(research_question_intents(query)), None)


LEXICAL_STOPWORDS = frozenset({
    "about", "after", "also", "and", "are", "can", "could", "does", "doesnt", "explain", "find",
    "for", "from", "give", "how", "into", "its", "main", "much", "paper", "please", "show", "tell",
    "that", "the", "their", "them", "these", "this", "those", "through", "under", "using", "was",
    "value", "what", "when", "where", "which", "while", "who", "with", "work", "works", "would", "you",
})


def research_lexical_expansion(query: str) -> str | None:
    """Build a bounded OR query so one exact scientific term can retrieve a passage."""
    terms = []
    for token in re.findall(r"[a-z][a-z0-9-]{2,}", query.lower()):
        token = token.strip("-")
        if len(token) >= 3 and token not in LEXICAL_STOPWORDS and token not in terms:
            terms.append(token)
    if not terms:
        return None
    chosen = set(sorted(terms, key=lambda term: (-len(term), terms.index(term)))[:8])
    return " OR ".join(f'"{term}"' for term in terms if term in chosen)[:300]


FOLLOW_UP_REFERENCE = re.compile(
    r"\b(?:it|its|they|their|these|those|(?:that|this) (?:finding|method|result|value))\b"
    r"|^\s*(?:and|what about|how about)\b", re.IGNORECASE,
)
COMPARE_QUESTIONS = re.compile(r"\b(?:compare|comparison|compared|versus|vs|differences?|similarities)\b", re.IGNORECASE)
NOVELTY_QUESTIONS = re.compile(r"\b(?:novelty|novel|contributions?|innovative)\b|\bwhat(?: is|'s) new\b", re.IGNORECASE)
BIBLIOGRAPHY = re.compile(r"\b(?:references|bibliography|works cited)\b", re.IGNORECASE)
PAGE_DECORATION = re.compile(
    r"^\s*(?:(?:page|p\.?)[ \t]*)?(?:[0-9]{1,4}|[ivxlcdm]{1,8})"
    r"(?:[ \t]*(?:of|/)[ \t]*(?:[0-9]{1,4}|[ivxlcdm]{1,8}))?\s*$", re.IGNORECASE,
)


def page_furniture_ids(groups):
    """Identify standalone page numbers and repeated lines at stable page edges.

    The stored passage IDs are returned unchanged: this only gates retrieval and
    embedding, so PDF coordinates and citation provenance remain intact. Never
    infer page dimensions from the text extents: sparse pages can make body text
    look like a footer when the last extracted paragraph is used as page height.
    """
    explicit = set()
    candidates = {}
    for rows in groups:
        for row in rows:
            quote = " ".join(row.quote.split())
            if (PAGE_DECORATION.fullmatch(quote) or
                    re.search(r"\b(?:running\s+header|page\s+header|page\s+footer)\b", row.section or "", re.I)):
                explicit.add(row.id)
                continue
            if (row.kind != "text" or not 5 <= len(quote) <= 120 or len(quote.split()) > 14
                    or re.search(r"[.!?;:]\s*$", quote)):
                continue
            try:
                y0, y1 = float(row.bbox[1]), float(row.bbox[3])
            except (AttributeError, IndexError, TypeError, ValueError):
                continue
            normalized = re.sub(r"\d+", "#", quote.casefold())
            normalized = re.sub(r"[^\w#]+", " ", normalized).strip()
            if normalized:
                candidates.setdefault((row.paper_id, normalized), []).append((row, y0, y1))
    repeated = set()
    for occurrences in candidates.values():
        if len({row.page for row, _, _ in occurrences}) < 3:
            continue
        top_header = all(y0 <= 72 and y1 <= 96 for _, y0, y1 in occurrences)
        bottom_footer = all(y1 >= 720 for _, _, y1 in occurrences)
        if top_header or bottom_footer:
            repeated.update(row.id for row, _, _ in occurrences)
    return explicit | repeated


def contextual_bge_sources(candidates, passages, excluded_ids):
    """Rebuild indexed context from exact stored passages, skipping page furniture."""
    by_id = {row.id: row for row in passages}

    def ordinal(identity):
        try:
            return int(identity.rsplit(".", 1)[1])
        except (AttributeError, IndexError, ValueError):
            return None

    ordered = {}
    for row in passages:
        number = ordinal(row.id)
        if number is not None:
            ordered.setdefault((row.paper_id, row.page, row.section), []).append((number, row))
    for values in ordered.values():
        values.sort(key=lambda item: item[0])

    result = []
    for candidate in candidates:
        anchor = by_id.get(candidate.get("id"))
        if anchor is None or anchor.id in excluded_ids or not substantive_evidence("", [anchor]):
            continue
        sequence = ordered.get((anchor.paper_id, anchor.page, anchor.section), ())
        number = ordinal(anchor.id)
        neighbor = next((row for position, row in sequence
                         if number is not None and position == number + 1 and row.id not in excluded_ids), None)
        parts = [anchor.section[:100] if anchor.section else None,
                 anchor.quote[:480], neighbor.quote[:220] if neighbor else None]
        result.append({"id": anchor.id, "text": "\n".join(part for part in parts if part)})
    return result


def bge_manifest_indexed_ids(manifest):
    values = manifest.get("indexed_ids") if isinstance(manifest, dict) else None
    if (not isinstance(values, list) or len(values) > 48
            or any(not isinstance(identity, str) or CITATION_ID.fullmatch(identity) is None for identity in values)
            or len(set(values)) != len(values)):
        raise DeliveryUnavailable()
    return set(values)


def substantive_evidence(query, rows, excluded_ids=()):
    include_bibliography = BIBLIOGRAPHY.search(query)
    excluded_ids = set(excluded_ids)
    return [row for row in rows if row.id not in excluded_ids and not PAGE_DECORATION.fullmatch(row.quote.strip())
            and row.kind != "heading" and
            (include_bibliography or not BIBLIOGRAPHY.search(row.section or ""))]


def rank_selected_evidence(query, direct, expanded, intent_query):
    """Preserve direct matches and use stored headings to order expansion results."""
    section_terms = set(re.findall(r"[a-z]+", (intent_query or "").lower())) - {"or"}
    expanded = sorted(substantive_evidence(query, expanded), key=lambda row:
                      not section_terms.intersection(re.findall(r"[a-z]+", (row.section or "").lower())))
    by_id = {}
    for row in [*substantive_evidence(query, direct), *expanded]:
        by_id.setdefault(row.id, row)
    if COMPARE_QUESTIONS.search(query):
        first_by_paper = {}
        for row in by_id.values():
            first_by_paper.setdefault(row.paper_id, row)
        first_ids = {row.id for row in first_by_paper.values()}
        return [*first_by_paper.values(),
                *(row for identity, row in by_id.items() if identity not in first_ids)][:8]
    return list(by_id.values())[:8]


@dataclass(frozen=True)
class BrowserSession:
    provider: CloudSession
    csrf: str
    expires: float


def create_cloud_app(auth, workspaces, pdf_repository, *, origin, discovery=None, lexical_enabled=False,
                     ingestion_enabled=False, allowed_upload_hashes=frozenset(), preview_interpreter=None,
                     research_provider=None, saved_reports_enabled=False, inline_pdf_hashes=None,
                     oauth_providers=(), guest_snapshot=None, account_entry=False, qualified_uploads=False,
                     research_desk=False, research_test_users=None, conversations_enabled=False,
                     research_provider_unavailable_reason=None, research_provider_name="gemini", document_embedder=None,
                     numerical_enabled=False, claim_graph_enabled=False, research_gaps_enabled=False):
    address = urlsplit(origin)
    if address.scheme != "https" or not address.hostname or origin != f"https://{address.netloc}" or address.username:
        raise ValueError("Set the exact HTTPS application origin.")
    if research_provider_name not in {"gemini", "groq"}:
        raise ValueError("Choose gemini or groq for the staging research provider.")
    provider_label = {"gemini": "Gemini", "groq": "Groq"}[research_provider_name]
    provider_code = research_provider_name.upper()
    embeddings_enabled = research_provider is not None and research_provider_name == "gemini"
    uploads_enabled = bool(allowed_upload_hashes) or qualified_uploads
    if uploads_enabled and (not ingestion_enabled or preview_interpreter is None or not preview_interpreter.is_absolute()):
        raise ValueError("PDF uploads require a configured absolute PDFium worker path.")
    if qualified_uploads and allowed_upload_hashes:
        raise ValueError("Choose either the qualified upload policy or a fixed fixture allowlist.")
    upload_hashes = None if qualified_uploads else allowed_upload_hashes
    max_pdf_bytes = QUALIFIED_PDF_BYTES if qualified_uploads else MAX_PDF_BYTES
    if pdf_repository is None and (ingestion_enabled or preview_interpreter is not None
                                   or research_provider is not None or document_embedder is not None
                                   or numerical_enabled or claim_graph_enabled or research_gaps_enabled):
        raise ValueError("PDF ingestion, previews and external inference require an approved backend repository.")
    if conversations_enabled and (pdf_repository is None or not lexical_enabled):
        raise ValueError("Research conversations require the private research backend.")
    check_session = (pdf_repository if pdf_repository is not None else workspaces).active_web_session
    parser_lock = Lock()
    if not set(oauth_providers).issubset(OAUTH_PROVIDERS):
        raise ValueError("Only the configured Google and GitHub sign-in providers are supported.")
    if account_entry and (tuple(oauth_providers) != ("google",) or guest_snapshot is not None):
        raise ValueError("Public accounts require Google and a private workspace.")
    guest_app = None
    if guest_snapshot is not None:
        from navigator.render_demo import sample_app

        guest_app = sample_app(host=address.hostname, snapshot=guest_snapshot, page_path=STATIC / "cloud_guest.html")
    guest_available = guest_app is not None
    @asynccontextmanager
    async def lifespan(app):
        if guest_app is None:
            async with ingestion_lifespan():
                yield
        else:
            async with guest_app.router.lifespan_context(guest_app), ingestion_lifespan():
                yield

    @asynccontextmanager
    async def ingestion_lifespan():
        if not uploads_enabled:
            yield
            return
        stopped = Event()

        async def drain():
            while not stopped.is_set():
                try:
                    processed = await run_in_threadpool(lambda: process_ingestion_job(
                        pdf_repository, interpreter=preview_interpreter, approved_hashes=upload_hashes,
                        parser_lock=parser_lock, max_pdf_bytes=max_pdf_bytes,
                    ))
                except DeliveryUnavailable:
                    LOGGER.warning("Staging PDF worker could not reach the queue.")
                    processed = False
                try:
                    await wait_for(stopped.wait(), timeout=0.5 if processed else 5)
                except TimeoutError:
                    pass

        worker = create_task(drain())
        try:
            yield
        finally:
            stopped.set()
            await worker

    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None, lifespan=lifespan)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=[address.hostname])
    app.mount("/cloud-assets", StaticFiles(directory=STATIC / "cloud_assets"), name="cloud-assets")
    app.mount("/cloud-app-assets", StaticFiles(directory=STATIC / "cloud_app"), name="cloud-app-assets")
    if guest_app is not None:
        @app.get("/guest/data.js", include_in_schema=False)
        async def guest_script():
            return FileResponse(STATIC / "assets" / "demo.js", media_type="text/javascript")

        app.mount("/guest", guest_app, name="guest")
    sessions = {}
    oauth_pending = {}
    oauth_starts = deque()
    logins = Semaphore(2)
    workspace_requests = Semaphore(4)
    previews = Semaphore(1)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request, error):
        return JSONResponse({"error": "Check the submitted fields."}, 422, headers=NO_CACHE)

    @app.middleware("http")
    async def protect(request, call_next):
        if request.method not in ("GET", "HEAD"):
            if request.headers.get("origin") != origin:
                return JSONResponse({"error": "Request origin not accepted."}, 403, headers=NO_CACHE)
            path = request.url.path
            if path not in ("/api/cloud/sign-in", OAUTH_START):
                session = current(request)
                if not session:
                    return JSONResponse({"error": "Sign in to continue."}, 401, headers=NO_CACHE)
                supplied = request.headers.get("x-rpn-csrf", "")
                if not supplied.isascii() or not compare_digest(supplied, session.csrf):
                    return JSONResponse({"error": "Request verification failed."}, 403, headers=NO_CACHE)
            if (request.method in ("POST", "PATCH") and path != "/api/cloud/sign-out"
                    and PDF_UPLOAD_PATH.fullmatch(path) is None):
                content_type = request.headers.get("content-type", "").partition(";")[0].strip().lower()
                if content_type != "application/json":
                    return Response(status_code=415, headers=NO_CACHE)
                size = request.headers.get("content-length", "")
                if not size.isascii() or not size.isdecimal() or len(size) > 5 or int(size) > MAX_JSON_BYTES:
                    return Response(status_code=413, headers=NO_CACHE)
        response = await call_next(request)
        response.headers.update(NO_CACHE)
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        )
        if address.hostname.endswith(".onrender.com"):
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        return response

    def current(request):
        key = request.cookies.get(COOKIE)
        session = sessions.get(key)
        if session and session.expires <= monotonic():
            sessions.pop(key, None)
            return None
        return session

    def token(request):
        session = current(request)
        return session.provider.access_token if session else None

    def research_provider_status(request):
        if research_provider is None:
            return research_provider_unavailable_reason or "provider_not_configured"
        session = current(request)
        if session is None:
            return "sign_in_required"
        if research_test_users is not None and session.provider.user_id not in research_test_users:
            return "account_not_eligible"
        return "available"

    def can_use_research_provider(request):
        return research_provider_status(request) == "available"

    @app.get("/")
    async def index():
        return FileResponse(STATIC / "cloud_app" / "index.html", headers={"Cache-Control": "no-store"})

    @app.get("/workspace")
    async def workspace_page(request: Request):
        if account_entry and current(request) is None:
            return RedirectResponse("/sign-in", status_code=303)
        return FileResponse(STATIC / "cloud_app" / "index.html", headers={"Cache-Control": "no-store"})

    @app.get("/sign-in")
    async def sign_in_page(request: Request):
        if current(request) is not None or "google" not in oauth_providers:
            return RedirectResponse("/workspace", status_code=303)
        return FileResponse(STATIC / "cloud_app" / "index.html", headers={"Cache-Control": "no-store"})

    @app.get("/create-account")
    async def create_account_page(request: Request):
        if current(request) is not None:
            return RedirectResponse("/workspace", status_code=303)
        return FileResponse(STATIC / "cloud_app" / "index.html", headers={"Cache-Control": "no-store"})

    @app.get("/account-recovery")
    async def account_recovery_page(request: Request):
        if current(request) is not None or "google" not in oauth_providers:
            return RedirectResponse("/workspace", status_code=303)
        return FileResponse(STATIC / "cloud_app" / "index.html", headers={"Cache-Control": "no-store"})

    @app.get("/readyz")
    async def ready():
        return {"status": "ready"}

    @app.post("/api/cloud/sign-in")
    async def sign_in(request: Request, credentials: Credentials):
        if account_entry:
            raise HTTPException(404, "Use Google to sign in.")
        try:
            await wait_for(logins.acquire(), timeout=1)
        except TimeoutError:
            return JSONResponse({"error": "Sign-in is busy. Try again."}, 429)
        try:
            provider = await run_in_threadpool(auth.sign_in, credentials.email, credentials.password)
        except (WorkspaceSessionRequired, ValueError):
            return JSONResponse({"error": "Sign-in was not accepted."}, 401)
        except CloudAuthUnavailable:
            return JSONResponse({"error": "Sign-in is temporarily unavailable."}, 503)
        finally:
            logins.release()
        return await begin_session(request, provider, JSONResponse({}))

    async def begin_session(request, provider, response):
        for key, session in tuple(sessions.items()):
            if session.expires <= monotonic():
                sessions.pop(key, None)
        previous = sessions.pop(request.cookies.get(COOKIE), None)
        if previous is not None:
            await revoke(previous)
        if len(sessions) >= MAX_SESSIONS:
            await revoke(BrowserSession(provider, "", 0))
            return JSONResponse({"error": "Session capacity reached. Try again later."}, 503)
        key, csrf = token_urlsafe(32), token_urlsafe(32)
        sessions[key] = BrowserSession(provider, csrf, monotonic() + SESSION_SECONDS)
        if isinstance(response, JSONResponse):
            response = JSONResponse({"csrf": csrf})
        response.set_cookie(COOKIE, key, secure=True, httponly=True, samesite="strict", max_age=SESSION_SECONDS)
        return response

    @app.post(OAUTH_START)
    async def start_oauth(request: Request, data: OAuthStart):
        if data.provider not in oauth_providers:
            raise HTTPException(404, "This sign-in option is unavailable.")
        now = monotonic()
        while oauth_starts and oauth_starts[0] <= now - 60:
            oauth_starts.popleft()
        for handle, (_, expiry) in tuple(oauth_pending.items()):
            if expiry <= now:
                del oauth_pending[handle]
        if len(oauth_starts) >= 24 or len(oauth_pending) >= 96:
            return JSONResponse({"error": "Sign-in is busy. Try again in a minute."}, 429, headers={"Retry-After": "60"})
        oauth_starts.append(now)
        oauth_pending.pop(request.cookies.get(OAUTH_COOKIE), None)
        verifier = token_urlsafe(48)
        challenge = urlsafe_b64encode(sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        handle = token_urlsafe(32)
        oauth_pending[handle] = verifier, now + OAUTH_SECONDS
        response = JSONResponse({"url": auth.oauth_url(data.provider, origin + OAUTH_CALLBACK, challenge)})
        response.set_cookie(OAUTH_COOKIE, handle, max_age=OAUTH_SECONDS, secure=True, httponly=True, samesite="lax")
        return response

    @app.get(OAUTH_CALLBACK)
    async def finish_oauth(request: Request):
        pending = oauth_pending.pop(request.cookies.get(OAUTH_COOKIE), None)
        code = request.query_params.get("code", "")
        retry_path = "/sign-in" if account_entry else "/workspace"
        response = RedirectResponse(f"{retry_path}?auth=retry", status_code=303)
        if (pending and pending[1] > monotonic() and "error" not in request.query_params
               and len(request.query_params.getlist("code")) == 1 and OPAQUE_TOKEN.fullmatch(code)):
            provider = None
            try:
                await wait_for(logins.acquire(), timeout=1)
                try:
                    provider = await run_in_threadpool(auth.exchange_oauth_code, code, pending[0])
                    if not await run_in_threadpool(check_session, provider.access_token):
                        raise WorkspaceSessionRequired()
                    await run_in_threadpool(workspaces.ensure_personal_workspace, provider.access_token)
                finally:
                    logins.release()
            except (WorkspaceSessionRequired, WorkspaceUnavailable, DeliveryUnavailable, CloudAuthUnavailable, TimeoutError):
                if provider is not None:
                    await revoke(BrowserSession(provider, "", 0))
            else:
                response = await begin_session(request, provider, RedirectResponse("/workspace", status_code=303))
        response.delete_cookie(OAUTH_COOKIE, secure=True, httponly=True, samesite="lax")
        return response

    async def revoke(session):
        try:
            await run_in_threadpool(auth.sign_out, session.provider.access_token)
            return True
        except WorkspaceSessionRequired:
            return True
        except CloudAuthUnavailable:
            return False

    @app.get("/api/cloud/session")
    async def session_status(request: Request):
        session = current(request)
        return JSONResponse({"csrf": session.csrf} if session else {"csrf": None})

    @app.get("/api/cloud/capabilities")
    async def capabilities(request: Request):
        return {"discovery": discovery is not None, "lexical": lexical_enabled, "ingestion": ingestion_enabled,
                "fixture_uploads": ingestion_enabled and bool(allowed_upload_hashes),
                "pdf_upload": {"max_bytes": max_pdf_bytes, "max_pages": 24 if qualified_uploads else 12,
                               "approved_files_only": not qualified_uploads}
                if uploads_enabled else None,
                "citation_preview": preview_interpreter is not None,
                "gemini": research_provider_name == "gemini" and can_use_research_provider(request),
                "gemini_status": research_provider_status(request) if research_provider_name == "gemini" else "provider_not_configured",
                "research_ai": {"provider": research_provider_name, "status": research_provider_status(request),
                                "embeddings": (embeddings_enabled or document_embedder is not None)
                                and can_use_research_provider(request)},
                "document_embeddings": "cloudflare" if document_embedder is not None
                and can_use_research_provider(request) else None,
                "numerical_records": numerical_enabled and current(request) is not None,
                "claim_graph": claim_graph_enabled and current(request) is not None,
                "research_gaps": research_gaps_enabled and claim_graph_enabled and current(request) is not None,
                "scientific_synthesis": research_gaps_enabled and claim_graph_enabled and current(request) is not None,
                "scientific_stress": research_gaps_enabled and claim_graph_enabled and current(request) is not None,
                "experiment_plans": research_gaps_enabled and claim_graph_enabled and current(request) is not None,
                "literature_reviews": research_gaps_enabled and claim_graph_enabled and current(request) is not None,
                "research_workflows": research_gaps_enabled and claim_graph_enabled and current(request) is not None,
                "scientific_reports": research_gaps_enabled and claim_graph_enabled and current(request) is not None,
                "pdf_reader": preview_interpreter is not None, "research_desk": research_desk,
                "saved_reports": saved_reports_enabled, "oauth_providers": oauth_providers,
                "guest_available": guest_available, "paper_library": pdf_repository is not None,
                "account_entry": account_entry, "research_conversations": conversations_enabled}

    @app.post("/api/cloud/sign-out")
    async def sign_out(request: Request):
        session = sessions.pop(request.cookies.get(COOKIE), None)
        response = Response(status_code=204)
        if session and not await revoke(session):
            response = JSONResponse({"error": "Signed out here. The identity service could not confirm remote sign-out."}, 503)
        response.delete_cookie(COOKIE, secure=True, httponly=True, samesite="strict")
        return response

    async def workspace_call(request, method, *args):
        bearer = token(request)
        if not bearer:
            raise HTTPException(401, "Sign in to continue.")
        try:
            await wait_for(workspace_requests.acquire(), timeout=1)
            try:
                if not await run_in_threadpool(check_session, bearer):
                    raise WorkspaceSessionRequired()
                return await run_in_threadpool(method, bearer, *args)
            finally:
                workspace_requests.release()
        except WorkspaceSessionRequired:
            sessions.pop(request.cookies.get(COOKIE), None)
            raise HTTPException(401, "Your session has ended. Sign in again.") from None
        except (WorkspaceNotEmpty, WorkspaceQuotaReached) as error:
            raise HTTPException(409, str(error)) from None
        except ValueError:
            raise HTTPException(422, "Use a workspace name of 1 to 100 characters.") from None
        except (WorkspaceUnavailable, DeliveryUnavailable, TimeoutError):
            raise HTTPException(503, "Workspace storage is temporarily unavailable.") from None

    async def page_furniture_for(request, workspace, rows, cache):
        paper_ids = list(dict.fromkeys(row.paper_id for row in rows if row.provenance == "server_verified"))
        missing = [identity for identity in paper_ids if identity not in cache]
        if missing:
            groups = await gather(*(workspace_call(request, workspaces.reporting_sources, workspace, paper_id)
                                    for paper_id in missing))
            for identity, group in zip(missing, groups, strict=True):
                cache[identity] = page_furniture_ids([group])
        return set().union(*(cache[identity] for identity in paper_ids)) if paper_ids else set()

    async def document_passages(request, workspace, document):
        papers = await workspace_call(request, workspaces.research_papers, workspace)
        paper = next((row for row in papers if str(row.document_id) == str(document)
                      and row.provenance == "server_verified"), None)
        if paper is None:
            return None, [], set()
        rows = await workspace_call(request, workspaces.reporting_sources, workspace, paper.id)
        return paper, rows, page_furniture_ids([rows])

    @app.get("/api/cloud/workspaces")
    async def list_workspaces(request: Request):
        return await workspace_call(request, workspaces.list)

    @app.post("/api/cloud/workspaces", status_code=201)
    async def create_workspace(request: Request, data: WorkspaceChange):
        return await workspace_call(request, workspaces.create, data.title)

    @app.patch("/api/cloud/workspaces/{workspace}")
    async def update_workspace(request: Request, workspace: UUID, data: WorkspaceChange):
        result = await workspace_call(request, workspaces.update, workspace, data.title, data.theme)
        if result is None:
            raise HTTPException(404, "Workspace not found.")
        return result

    @app.delete("/api/cloud/workspaces/{workspace}", status_code=204)
    async def delete_workspace(request: Request, workspace: UUID):
        if not await workspace_call(request, workspaces.delete, workspace):
            raise HTTPException(404, "Workspace not found.")
        return Response(status_code=204)

    if discovery is not None:
        @app.post("/api/cloud/workspaces/{workspace}/discovery")
        async def discover(request: Request, workspace: UUID, data: DiscoveryQuery):
            session = current(request)
            if not data.allow_external:
                raise HTTPException(422, "Confirm that the search terms can be sent to the selected providers.")
            owned = await workspace_call(request, workspaces.list)
            if str(workspace) not in {str(item.id if hasattr(item, "id") else item["id"]) for item in owned}:
                raise HTTPException(404, "Workspace not found.")
            try:
                return await run_in_threadpool(discovery.search, session.provider.user_id, workspace, data.filters)
            except DiscoveryError:
                raise HTTPException(429, "Discovery is busy or its request limit has been reached.") from None

    if research_desk:
        @app.get("/api/cloud/workspaces/{workspace}/research-papers")
        async def research_papers(request: Request, workspace: UUID):
            return await workspace_call(request, workspaces.research_papers, workspace)

        @app.post("/api/cloud/workspaces/{workspace}/reporting-comparison")
        async def reporting_comparison(request: Request, workspace: UUID, data: ReportingSelection):
            papers = await workspace_call(request, workspaces.research_papers, workspace)
            by_id = {paper.id: paper for paper in papers if paper.provenance == "server_verified"}
            requested = list(dict.fromkeys(data.paper_ids))
            if any(identity not in by_id for identity in requested):
                raise HTTPException(404, "A selected paper is unavailable.")
            rubric = rubric_snapshot(default_rubric())
            comparisons = []
            for identity in requested:
                paper = by_id[identity]
                sources = await workspace_call(request, workspaces.reporting_sources, workspace, identity)
                native = [row.model_dump() | {"extraction": "native"} for row in sources
                          if row.paper_id == identity and row.provenance == "server_verified"]
                coverage, items = inspect_reporting_sources(paper.model_dump(), rubric, native, passage_limit=240)
                comparisons.append({"paper": paper, "coverage": coverage, "items": items})
            return {"rubric_version": rubric["version"], "comparisons": comparisons}

    if lexical_enabled:
        @app.post("/api/cloud/workspaces/{workspace}/evidence-search")
        async def search_evidence(request: Request, workspace: UUID, data: EvidenceQuery):
            if not data.query.strip():
                raise HTTPException(422, "Enter text to find in this workspace.")
            return await workspace_call(request, workspaces.search_evidence, workspace, data.query)

        @app.get("/api/cloud/workspaces/{workspace}/evidence/{citation_id}/numbers")
        async def inspect_reported_numbers(request: Request, workspace: UUID, citation_id: str):
            if CITATION_ID.fullmatch(citation_id) is None:
                raise HTTPException(404, "Citation not found.")
            source = await workspace_call(request, workspaces.citation, workspace, citation_id)
            if source is None:
                raise HTTPException(404, "Citation not found.")
            if source.provenance != "server_verified" or DIRECTIVE.search(source.quote):
                raise HTTPException(422, "Number inspection requires a verified source passage.")
            values = reported_numbers(source.quote)
            return {
                "citation_id": source.id,
                "page": source.page,
                "tokens": [token for token, _, _ in values[:30]],
                "truncated": len(values) > 30,
            }

        @app.get("/api/cloud/workspaces/{workspace}/citations/{citation_id}")
        async def read_citation(request: Request, workspace: UUID, citation_id: str):
            if CITATION_ID.fullmatch(citation_id) is None:
                raise HTTPException(404, "Citation not found.")
            source = await workspace_call(request, workspaces.citation, workspace, citation_id)
            if source is None:
                raise HTTPException(404, "Citation not found.")
            return source

    if claim_graph_enabled:
        async def claim_call(request, workspace, operation, **options):
            try:
                actor = await run_in_threadpool(pdf_repository.identity, token(request))
                if actor is None:
                    raise HTTPException(401, "Sign in to continue.")
                result = await run_in_threadpool(pdf_repository.claim_graph, actor, workspace, operation, options)
                if operation == "list" and result is None:
                    raise HTTPException(404, "Workspace not found.")
                return result
            except DeliveryUnavailable:
                raise HTTPException(503, "The claim graph is temporarily unavailable.") from None

        @app.post("/api/cloud/workspaces/{workspace}/claim-candidates")
        async def extract_claim_candidates(request: Request, workspace: UUID, data: ReportingSelection):
            await claim_call(request, workspace, "list")
            papers = {row.id for row in await workspace_call(request, workspaces.research_papers, workspace)
                      if row.provenance == "server_verified"}
            requested = list(dict.fromkeys(data.paper_ids))
            if any(identity not in papers for identity in requested):
                raise HTTPException(404, "A selected paper is unavailable.")
            groups = await gather(*(workspace_call(request, workspaces.reporting_sources, workspace, paper)
                                    for paper in requested))
            return {"candidates": [candidate for group in groups for candidate in claim_candidates(group)],
                    "method": "extractive_candidates"}

        @app.post("/api/cloud/workspaces/{workspace}/table-result-candidates")
        async def extract_table_results(request: Request, workspace: UUID, data: CloudTablePage):
            await claim_call(request, workspace, "list")
            papers = {row.id for row in await workspace_call(request, workspaces.research_papers, workspace)
                      if row.provenance == "server_verified"}
            if data.paper_id not in papers:
                raise HTTPException(404, "A selected paper is unavailable.")
            sources, context_sources = await gather(
                workspace_call(request, workspaces.table_page, workspace, data.paper_id, data.page),
                workspace_call(request, workspaces.table_context, workspace, data.paper_id))
            return {"candidates": table_result_candidates(sources, context_passages=context_sources),
                    "method": "exact_table_geometry",
                    "limitation": "Only uniquely associated native cells are suggested. Review all study context before comparison."}

        if research_gaps_enabled:
            async def gap_call(request, workspace, operation, **options):
                try:
                    actor = await run_in_threadpool(pdf_repository.identity, token(request))
                    if actor is None:
                        raise HTTPException(401, "Sign in to continue.")
                    result = await run_in_threadpool(pdf_repository.scientific_records,
                                                      actor, workspace, operation, options)
                    if result is None and operation in {"list_gaps", "list_challenges", "list_syntheses", "list_stress", "list_semantic", "list_plans", "list_reviews", "list_workflows"}:
                        raise HTTPException(404, "Workspace not found.")
                    return result
                except DeliveryUnavailable:
                    raise HTTPException(503, "Scientific records are temporarily unavailable.") from None

            @app.get("/api/cloud/workspaces/{workspace}/scientific-stress")
            async def list_scientific_stress(request: Request, workspace: UUID):
                return await gap_call(request, workspace, "list_stress")

            @app.get("/api/cloud/workspaces/{workspace}/scientific-stress/{run}")
            async def read_scientific_stress(request: Request, workspace: UUID, run: UUID):
                result = await gap_call(request, workspace, "get_stress", run_id=str(run))
                if result is None:
                    raise HTTPException(404, "Stress run unavailable in this workspace.")
                return result

            @app.post("/api/cloud/workspaces/{workspace}/scientific-stress", status_code=201)
            async def save_scientific_stress(request: Request, workspace: UUID, data: CloudStressCreate):
                graph = await claim_call(request, workspace, "list")
                claim = next((row for row in graph["claims"] if row["id"] == str(data.claim_id)), None)
                if claim is None or claim.get("reviews") and claim["reviews"][0]["decision"] == "rejected":
                    raise HTTPException(404, "Select an available saved claim in this workspace.")
                papers = {paper.id: paper for paper in await workspace_call(
                    request, workspaces.research_papers, workspace) if paper.provenance == "server_verified"}
                if claim["paper_id"] not in data.paper_ids or any(identity not in papers for identity in data.paper_ids):
                    raise HTTPException(404, "Select the claim's verified source paper in this scope.")
                anchor = await workspace_call(request, workspaces.citation, workspace, claim["citation_id"])
                if anchor is None or anchor.provenance != "server_verified" or claim["statement"] not in anchor.quote:
                    raise HTTPException(409, "The claim's exact source changed. Refresh the graph.")
                groups = await gather(*(workspace_call(request, workspaces.reporting_sources, workspace, identity)
                                        for identity in data.paper_ids))
                eligible = [row for rows in groups for row in substantive_evidence(
                    claim["statement"], rows, page_furniture_ids([rows]))]
                payload = stress_lane_candidates(claim, anchor, eligible)
                payload["scope"] = data.paper_ids
                saved = await gap_call(request, workspace, "save_stress", claim_id=str(data.claim_id),
                                       citation_id=anchor.id, scope=data.paper_ids,
                                       source_ids=payload["source_ids"], payload=payload)
                if not saved:
                    raise HTTPException(409, "Sources changed or this workspace reached its stress-run limit.")
                return saved | {"payload": payload}

            @app.post("/api/cloud/workspaces/{workspace}/scientific-stress/{run}/reviews", status_code=204)
            async def review_scientific_stress(request: Request, workspace: UUID, run: UUID, data: CloudStressReview):
                if not await gap_call(request, workspace, "review_stress", run_id=str(run), **data.model_dump()):
                    raise HTTPException(409, "Stress run or selected evidence is unavailable.")
                return Response(status_code=204)

            @app.delete("/api/cloud/workspaces/{workspace}/scientific-stress/{run}", status_code=204)
            async def remove_scientific_stress(request: Request, workspace: UUID, run: UUID):
                if not await gap_call(request, workspace, "remove_stress", run_id=str(run)):
                    raise HTTPException(404, "Stress run unavailable in this workspace.")
                return Response(status_code=204)

            @app.get("/api/cloud/workspaces/{workspace}/experiment-plans")
            async def list_experiment_plans(request: Request, workspace: UUID):
                return await gap_call(request, workspace, "list_plans")

            @app.get("/api/cloud/workspaces/{workspace}/experiment-plans/{plan}")
            async def read_experiment_plan(request: Request, workspace: UUID, plan: UUID):
                saved = await gap_call(request, workspace, "get_plan", plan_id=str(plan))
                if saved is None:
                    raise HTTPException(404, "Experiment plan unavailable in this workspace.")
                return saved

            @app.post("/api/cloud/workspaces/{workspace}/experiment-plans", status_code=201)
            async def save_experiment_plan(request: Request, workspace: UUID, data: CloudPlanCreate):
                scope = sorted(data.paper_ids)
                selected = data.model_copy(update={"paper_ids": scope})
                papers = {paper.id for paper in await workspace_call(
                    request, workspaces.research_papers, workspace) if paper.provenance == "server_verified"}
                if any(identity not in papers for identity in scope):
                    raise HTTPException(404, "Select available verified papers in this workspace.")
                previous = None
                if data.previous_id:
                    previous = await gap_call(request, workspace, "get_plan", plan_id=str(data.previous_id))
                    if previous is None:
                        raise HTTPException(404, "Previous plan unavailable in this workspace.")
                gap_id = str(data.gap_id) if data.gap_id else (
                    previous["snapshot"]["origin"].get("gap_id") if previous else None)
                gap = None
                if gap_id:
                    gaps = await gap_call(request, workspace, "list_gaps")
                    gap = next((row for row in gaps if row["id"] == gap_id), None)
                    if gap is None:
                        raise HTTPException(404, "Source gap unavailable in this workspace.")
                ids = list(dict.fromkeys(
                    ([gap["citation_id"]] if gap else [])
                    + (previous["snapshot"]["source_ids"] if previous else []) + data.premise_ids))
                if not ids or len(ids) > 8 or any(CITATION_ID.fullmatch(identity) is None for identity in ids):
                    raise HTTPException(422, "Select one to eight exact premise citations.")
                sources = await gather(*(workspace_call(request, workspaces.citation, workspace, identity)
                                         for identity in ids))
                if any(row is None for row in sources):
                    raise HTTPException(404, "A premise citation is unavailable in this workspace.")
                try:
                    snapshot = build_cloud_plan(selected, gap, previous, sources)
                except ValueError as error:
                    raise HTTPException(422, str(error)) from None
                saved = await gap_call(request, workspace, "save_plan", gap_id=gap_id,
                                       previous_id=str(data.previous_id) if data.previous_id else None,
                                       scope=scope, source_ids=snapshot["source_ids"], snapshot=snapshot)
                if not saved:
                    raise HTTPException(409, "Source or gap changed, or this workspace reached its plan limit.")
                return saved | {"snapshot": snapshot}

            @app.post("/api/cloud/workspaces/{workspace}/experiment-plans/{plan}/reviews", status_code=204)
            async def review_experiment_plan(request: Request, workspace: UUID, plan: UUID,
                                             data: CloudPlanReview):
                if not await gap_call(request, workspace, "review_plan", plan_id=str(plan), **data.model_dump()):
                    raise HTTPException(409, "Plan changed, lacks required design fields or reached its review limit.")
                return Response(status_code=204)

            @app.delete("/api/cloud/workspaces/{workspace}/experiment-plans/{plan}", status_code=204)
            async def remove_experiment_plan(request: Request, workspace: UUID, plan: UUID):
                if not await gap_call(request, workspace, "remove_plan", plan_id=str(plan)):
                    raise HTTPException(404, "Experiment plan unavailable in this workspace.")
                return Response(status_code=204)

            async def workflow_artifact(request, workspace, stage, identity):
                if stage == "claim":
                    graph = await claim_call(request, workspace, "list")
                    rows = graph[WORKFLOW_LIST_KEYS[stage]]
                else:
                    rows = await gap_call(request, workspace, WORKFLOW_OPERATIONS[stage])
                return next((row for row in rows if row["id"] == identity), None)

            async def report_call(request, workspace, operation, **options):
                try:
                    actor = await run_in_threadpool(pdf_repository.identity, token(request))
                    if actor is None:
                        raise HTTPException(401, "Sign in to continue.")
                    result = await run_in_threadpool(pdf_repository.scientific_reports,
                                                      actor, workspace, operation, options)
                    if result is None and operation == "list":
                        raise HTTPException(404, "Workspace not found.")
                    return result
                except DeliveryUnavailable:
                    raise HTTPException(503, "Scientific reports are temporarily unavailable.") from None

            @app.get("/api/cloud/workspaces/{workspace}/research-workflows")
            async def list_research_workflows(request: Request, workspace: UUID):
                return await gap_call(request, workspace, "list_workflows")

            @app.get("/api/cloud/workspaces/{workspace}/research-workflows/{workflow}")
            async def read_research_workflow(request: Request, workspace: UUID, workflow: UUID):
                saved = await gap_call(request, workspace, "get_workflow", workflow_id=str(workflow))
                if saved is None:
                    raise HTTPException(404, "Research workflow unavailable in this workspace.")
                return saved | {"progress": visible_steps(saved)}

            @app.post("/api/cloud/workspaces/{workspace}/research-workflows", status_code=201)
            async def create_research_workflow(request: Request, workspace: UUID, data: WorkflowCreate):
                available = {paper.id for paper in await workspace_call(
                    request, workspaces.research_papers, workspace) if paper.provenance == "server_verified"}
                if any(identity not in available for identity in data.paper_ids):
                    raise HTTPException(404, "Select verified papers in this workspace.")
                saved = await gap_call(request, workspace, "create_workflow", definition=workflow_definition(data))
                if not saved:
                    raise HTTPException(409, "Workspace papers changed or workflow capacity was reached.")
                return saved

            @app.post("/api/cloud/workspaces/{workspace}/research-workflows/{workflow}/checkpoints")
            async def checkpoint_research_workflow(request: Request, workspace: UUID, workflow: UUID,
                                                   data: Checkpoint):
                saved = await gap_call(request, workspace, "get_workflow", workflow_id=str(workflow))
                if saved is None:
                    raise HTTPException(404, "Research workflow unavailable in this workspace.")
                if saved["revision"] != data.expected_revision:
                    raise HTTPException(409, "Workflow changed. Reload its progress.")
                artifact = await workflow_artifact(request, workspace, data.stage, str(data.artifact_id))
                if artifact is None:
                    raise HTTPException(404, "Select a current artifact in this workspace.")
                try:
                    source_ids = artifact_sources(data.stage, artifact, saved["definition"]["paper_ids"])
                except ValueError as error:
                    raise HTTPException(422, str(error)) from None
                sources = await gather(*(workspace_call(request, workspaces.citation, workspace, identity)
                                         for identity in source_ids))
                if any(row is None or row.provenance != "server_verified" or row.kind != "text"
                       or row.paper_id not in saved["definition"]["paper_ids"] for row in sources):
                    raise HTTPException(409, "Checkpoint evidence changed or left the workflow scope.")
                result = await gap_call(request, workspace, "checkpoint_workflow", workflow_id=str(workflow),
                                        stage=data.stage, artifact_id=str(data.artifact_id),
                                        expected_revision=data.expected_revision, source_ids=source_ids)
                if not result:
                    raise HTTPException(409, "Dependencies, sources, retry limit or workflow state changed.")
                return await read_research_workflow(request, workspace, workflow)

            @app.post("/api/cloud/workspaces/{workspace}/research-workflows/{workflow}/decisions")
            async def decide_research_workflow(request: Request, workspace: UUID, workflow: UUID,
                                               data: WorkflowDecision):
                saved = await gap_call(request, workspace, "get_workflow", workflow_id=str(workflow))
                if saved is None:
                    raise HTTPException(404, "Research workflow unavailable in this workspace.")
                step = next((row for row in saved["steps"] if row["stage"] == data.stage), None)
                if saved["revision"] != data.expected_revision or step is None or not step["artifact_id"]:
                    raise HTTPException(409, "Workflow checkpoint changed. Reload it.")
                artifact = await workflow_artifact(request, workspace, data.stage, step["artifact_id"])
                if artifact is None or artifact_sources(data.stage, artifact, saved["definition"]["paper_ids"]) != step["source_ids"]:
                    raise HTTPException(409, "The checkpoint artifact or evidence changed.")
                result = await gap_call(request, workspace, "decide_workflow", workflow_id=str(workflow),
                                        **data.model_dump())
                if not result:
                    raise HTTPException(409, "Workflow checkpoint changed. Reload it.")
                return await read_research_workflow(request, workspace, workflow)

            @app.post("/api/cloud/workspaces/{workspace}/research-workflows/{workflow}/cancel")
            async def cancel_research_workflow(request: Request, workspace: UUID, workflow: UUID,
                                               expected_revision: int):
                result = await gap_call(request, workspace, "cancel_workflow", workflow_id=str(workflow),
                                        expected_revision=expected_revision)
                if not result:
                    raise HTTPException(409, "Workflow unavailable or changed.")
                return result

            async def report_artifact(request, workspace, kind: ScientificReportKind, identity: str):
                if kind == "claim":
                    graph = await claim_call(request, workspace, "list")
                    return next((row for row in graph["claims"] if row["id"] == identity), None)
                if kind == "literature":
                    reviews = await gap_call(request, workspace, "list_reviews")
                    for summary in reviews[:20]:
                        review = await gap_call(request, workspace, "get_review", review_id=summary["id"])
                        selected = next((row for row in review["syntheses"] if row["id"] == identity), None)
                        if selected:
                            return selected | {"scope": [paper["id"] for paper in review["papers"]]}
                    return None
                if kind == "workflow":
                    record = await gap_call(request, workspace, "get_workflow", workflow_id=identity)
                    return record | {"progress": visible_steps(record)} if record and record["status"] == "completed" else None
                operation = {"comparison": "list_comparisons", "gap": "list_gaps",
                             "challenge": "list_challenges", "synthesis": "list_syntheses",
                             "stress": "list_stress", "experiment": "list_plans"}[kind]
                rows = await gap_call(request, workspace, operation)
                selected = next((row for row in rows if row["id"] == identity), None)
                if selected and kind == "synthesis":
                    detail = await gap_call(request, workspace, "get_synthesis", run_id=identity)
                    return selected | {"payload": detail["payload"]} if detail else None
                if selected and kind == "experiment":
                    detail = await gap_call(request, workspace, "get_plan", plan_id=identity)
                    return selected | {"snapshot": detail["snapshot"]} if detail and not detail["stale"] else None
                return selected

            async def report_is_stale(request, workspace, saved):
                for cited in saved["snapshot"]["citations"]:
                    source = await workspace_call(request, workspaces.citation, workspace, cited["id"])
                    if (source is None or source.provenance != "server_verified" or
                            source.paper_id != cited["paper_id"] or source.page != cited["page"] or
                            source.quote[:700] != cited["quote"]):
                        return True
                for expected in saved["snapshot"]["sections"]:
                    artifact = await report_artifact(request, workspace, expected["kind"], expected["id"])
                    if artifact is None:
                        return True
                    current_section = report_sections([(expected["kind"], artifact)])[0]
                    if any(current_section[key] != expected[key] for key in
                           ("summary", "citation_ids", "review_state", "record")):
                        return True
                return False

            @app.get("/api/cloud/workspaces/{workspace}/scientific-reports")
            async def list_scientific_reports(request: Request, workspace: UUID):
                return await report_call(request, workspace, "list")

            @app.get("/api/cloud/workspaces/{workspace}/scientific-reports/{report}")
            async def read_scientific_report(request: Request, workspace: UUID, report: UUID):
                saved = await report_call(request, workspace, "get", report_id=str(report))
                if saved is None:
                    raise HTTPException(404, "Scientific report unavailable in this workspace.")
                return saved | {"stale": await report_is_stale(request, workspace, saved)}

            @app.post("/api/cloud/workspaces/{workspace}/scientific-reports", status_code=201)
            async def create_scientific_report(request: Request, workspace: UUID, data: ScientificReportDraft):
                available = {paper.id: paper for paper in await workspace_call(
                    request, workspaces.research_papers, workspace) if paper.provenance == "server_verified"}
                if any(identity not in available for identity in data.paper_ids):
                    raise HTTPException(404, "A selected report paper is unavailable in this workspace.")
                previous = None
                if data.previous_id:
                    previous = await report_call(request, workspace, "get", report_id=str(data.previous_id))
                    if previous is None or previous["paper_ids"] != data.paper_ids:
                        raise HTTPException(409, "A revision must retain its current paper scope.")
                artifacts = []
                for item in data.inputs:
                    saved = await report_artifact(request, workspace, item.kind, str(item.id))
                    if saved is None:
                        raise HTTPException(404, "A selected scientific artifact is unavailable.")
                    if saved.get("scope") and not set(saved["scope"]).issubset(data.paper_ids):
                        raise HTTPException(422, "An artifact extends beyond the report paper scope.")
                    artifacts.append((item.kind, saved))
                sections = report_sections(artifacts)
                source_ids = list(dict.fromkeys(identity for section in sections
                                                 for identity in section["citation_ids"]))
                if not source_ids or len(source_ids) > 24 or any(
                        CITATION_ID.fullmatch(identity) is None for identity in source_ids):
                    raise HTTPException(422, "Select artifacts with at most 24 exact source citations.")
                sources = await gather(*(workspace_call(request, workspaces.citation, workspace, identity)
                                         for identity in source_ids))
                if any(row is None for row in sources):
                    raise HTTPException(409, "A source citation changed during report composition.")
                try:
                    snapshot = compose_report(data, artifacts, [available[identity] for identity in data.paper_ids],
                                              sources)
                except ValueError as error:
                    raise HTTPException(422, str(error)) from None
                created = await report_call(request, workspace, "save", paper_ids=data.paper_ids,
                                            inputs=[item.model_dump(mode="json") for item in data.inputs],
                                            source_ids=source_ids, snapshot=snapshot,
                                            previous_id=str(data.previous_id) if data.previous_id else None)
                if not created:
                    raise HTTPException(409, "Scientific sources changed or report capacity was reached.")
                return created | {"snapshot": snapshot}

            @app.post("/api/cloud/workspaces/{workspace}/scientific-reports/{report}/reviews", status_code=204)
            async def review_scientific_report(request: Request, workspace: UUID, report: UUID,
                                               data: ScientificReportReview):
                if not await report_call(request, workspace, "review", report_id=str(report), **data.model_dump()):
                    raise HTTPException(409, "Report unavailable or review capacity reached.")
                return Response(status_code=204)

            @app.get("/api/cloud/workspaces/{workspace}/scientific-reports/{report}/exports/{format}")
            async def export_scientific_report(request: Request, workspace: UUID, report: UUID,
                                               format: ScientificReportFormat):
                saved = await report_call(request, workspace, "get", report_id=str(report))
                if saved is None:
                    raise HTTPException(404, "Report or exact source evidence unavailable.")
                if await report_is_stale(request, workspace, saved):
                    raise HTTPException(409, "A scientific artifact or review changed. Create a fresh report revision.")
                # Database erasure triggers remove a report when its sources or inputs disappear.
                content_type, body = export_report(saved["snapshot"], format)
                return Response(body, media_type=content_type, headers={
                    "Content-Disposition": f'attachment; filename="scientific-report.{format}"',
                    "Cache-Control": "private, no-store"})

            @app.delete("/api/cloud/workspaces/{workspace}/scientific-reports/{report}", status_code=204)
            async def remove_scientific_report(request: Request, workspace: UUID, report: UUID):
                if not await report_call(request, workspace, "remove", report_id=str(report)):
                    raise HTTPException(404, "Scientific report unavailable in this workspace.")
                return Response(status_code=204)

            @app.get("/api/cloud/workspaces/{workspace}/literature-reviews")
            async def list_literature_reviews(request: Request, workspace: UUID):
                return await gap_call(request, workspace, "list_reviews")

            @app.get("/api/cloud/workspaces/{workspace}/literature-reviews/{review}")
            async def read_literature_review(request: Request, workspace: UUID, review: UUID):
                saved = await gap_call(request, workspace, "get_review", review_id=str(review))
                if saved is None:
                    raise HTTPException(404, "Literature review unavailable in this workspace.")
                return saved | {"progress": review_progress(saved)}

            @app.get("/api/cloud/workspaces/{workspace}/literature-reviews/{review}/papers/{paper}/sources")
            async def literature_review_sources(request: Request, workspace: UUID, review: UUID, paper: str):
                saved = await gap_call(request, workspace, "get_review", review_id=str(review))
                if saved is None or paper not in {item["id"] for item in saved["papers"]}:
                    raise HTTPException(404, "Selected review paper unavailable in this workspace.")
                rows = await workspace_call(request, workspaces.reporting_sources, workspace, paper)
                excluded = page_furniture_ids([rows])
                return [{"id": row.id, "paper_id": row.paper_id, "page": row.page,
                         "section": row.section, "quote": row.quote, "bbox": row.bbox}
                        for row in rows if row.paper_id == paper and row.provenance == "server_verified"
                        and row.kind == "text" and row.id not in excluded][:80]

            @app.post("/api/cloud/workspaces/{workspace}/literature-reviews", status_code=201)
            async def create_literature_review(request: Request, workspace: UUID, data: CloudReviewCreate):
                available = {paper.id: paper for paper in await workspace_call(
                    request, workspaces.research_papers, workspace) if paper.provenance == "server_verified"}
                if any(identity not in available for identity in data.paper_ids):
                    raise HTTPException(404, "Select verified workspace papers for this review.")
                papers = [available[identity] for identity in data.paper_ids]
                saved = await gap_call(request, workspace, "create_review", protocol=data.protocol.model_dump(),
                                       paper_ids=data.paper_ids, duplicates=suspected_duplicates(papers))
                if not saved:
                    raise HTTPException(409, "Selected papers changed or review capacity was reached.")
                return saved

            @app.post("/api/cloud/workspaces/{workspace}/literature-reviews/{review}/revisions", status_code=201)
            async def revise_literature_review(request: Request, workspace: UUID, review: UUID,
                                               data: CloudReviewRevision):
                saved = await gap_call(request, workspace, "revise_review", review_id=str(review),
                                       expected_revision=data.expected_revision, protocol=data.protocol.model_dump())
                if not saved:
                    raise HTTPException(409, "Protocol revision changed or reached its revision limit.")
                return saved

            @app.post("/api/cloud/workspaces/{workspace}/literature-reviews/{review}/screenings", status_code=204)
            async def screen_literature_paper(request: Request, workspace: UUID, review: UUID,
                                              data: CloudReviewScreen):
                if data.citation_id:
                    source = await workspace_call(request, workspaces.citation, workspace, data.citation_id)
                    if source is None or source.paper_id != data.paper_id or source.provenance != "server_verified":
                        raise HTTPException(404, "Exact screening citation unavailable in this workspace.")
                if not await gap_call(request, workspace, "screen_paper", review_id=str(review), **data.model_dump()):
                    raise HTTPException(409, "Review, paper or cited evidence changed.")
                return Response(status_code=204)

            @app.post("/api/cloud/workspaces/{workspace}/literature-reviews/{review}/extractions", status_code=204)
            async def extract_literature_evidence(request: Request, workspace: UUID, review: UUID,
                                                  data: CloudReviewExtract):
                if data.citation_id:
                    source = await workspace_call(request, workspaces.citation, workspace, data.citation_id)
                    if (source is None or source.paper_id != data.paper_id or source.provenance != "server_verified"
                            or data.quote not in source.quote):
                        raise HTTPException(404, "Exact extraction quotation unavailable in this workspace.")
                if not await gap_call(request, workspace, "extract_paper", review_id=str(review), **data.model_dump()):
                    raise HTTPException(409, "Review, field or cited evidence changed.")
                return Response(status_code=204)

            @app.post("/api/cloud/workspaces/{workspace}/literature-reviews/{review}/syntheses", status_code=201)
            async def synthesize_literature_review(request: Request, workspace: UUID, review: UUID):
                saved = await gap_call(request, workspace, "get_review", review_id=str(review))
                if saved is None:
                    raise HTTPException(404, "Literature review unavailable in this workspace.")
                snapshot = review_synthesis(saved)
                if not snapshot["reported_extractions"] or not snapshot["citation_ids"]:
                    raise HTTPException(422, "Include and extract cited full-text evidence before synthesis.")
                created = await gap_call(request, workspace, "save_review_synthesis", review_id=str(review),
                                         snapshot=snapshot, source_ids=snapshot["citation_ids"])
                if not created:
                    raise HTTPException(409, "Review evidence changed or synthesis capacity was reached.")
                return created | {"snapshot": snapshot}

            @app.delete("/api/cloud/workspaces/{workspace}/literature-reviews/{review}", status_code=204)
            async def remove_literature_review(request: Request, workspace: UUID, review: UUID):
                if not await gap_call(request, workspace, "remove_review", review_id=str(review)):
                    raise HTTPException(404, "Literature review unavailable in this workspace.")
                return Response(status_code=204)

            @app.get("/api/cloud/workspaces/{workspace}/scientific-syntheses")
            async def list_scientific_syntheses(request: Request, workspace: UUID):
                return await gap_call(request, workspace, "list_syntheses")

            @app.get("/api/cloud/workspaces/{workspace}/scientific-syntheses/{run}")
            async def read_scientific_synthesis(request: Request, workspace: UUID, run: UUID):
                result = await gap_call(request, workspace, "get_synthesis", run_id=str(run))
                if result is None:
                    raise HTTPException(404, "Synthesis unavailable in this workspace.")
                return result

            @app.post("/api/cloud/workspaces/{workspace}/scientific-syntheses", status_code=201)
            async def save_scientific_synthesis(request: Request, workspace: UUID, data: SynthesisCreate):
                selected = {paper.id: paper for paper in await workspace_call(
                    request, workspaces.research_papers, workspace) if paper.provenance == "server_verified"}
                if any(identity not in selected for identity in data.paper_ids):
                    raise HTTPException(404, "Select verified papers in this workspace.")
                papers = [selected[identity] for identity in data.paper_ids]
                groups = await gather(*(workspace_call(request, workspaces.reporting_sources, workspace, paper.id)
                                        for paper in papers))
                passages = {paper.id: substantive_evidence("synthesis", rows, page_furniture_ids([rows]))
                            for paper, rows in zip(papers, groups, strict=True)}
                graph = await claim_call(request, workspace, "list")
                payload = build_cloud_synthesis(papers, passages, graph, data.dimensions)
                if not payload["source_ids"]:
                    raise HTTPException(422, "No substantive exact source passages were found in these papers.")
                saved = await gap_call(request, workspace, "save_synthesis", scope=data.paper_ids,
                                       source_ids=payload["source_ids"], payload=payload)
                if not saved:
                    raise HTTPException(409, "Sources changed or this workspace reached its synthesis limit.")
                return saved | {"payload": payload}

            @app.post("/api/cloud/workspaces/{workspace}/scientific-syntheses/{run}/reviews", status_code=204)
            async def review_scientific_synthesis(request: Request, workspace: UUID, run: UUID, data: SynthesisReview):
                if not await gap_call(request, workspace, "review_synthesis", run_id=str(run), **data.model_dump()):
                    raise HTTPException(409, "Synthesis unavailable or its review limit was reached.")
                return Response(status_code=204)

            @app.delete("/api/cloud/workspaces/{workspace}/scientific-syntheses/{run}", status_code=204)
            async def remove_scientific_synthesis(request: Request, workspace: UUID, run: UUID):
                if not await gap_call(request, workspace, "remove_synthesis", run_id=str(run)):
                    raise HTTPException(404, "Synthesis unavailable in this workspace.")
                return Response(status_code=204)

            @app.get("/api/cloud/workspaces/{workspace}/research-gaps")
            async def list_research_gaps(request: Request, workspace: UUID):
                return await gap_call(request, workspace, "list_gaps")

            @app.get("/api/cloud/workspaces/{workspace}/research-gap-challenges")
            async def list_gap_challenges(request: Request, workspace: UUID):
                return await gap_call(request, workspace, "list_challenges")

            @app.get("/api/cloud/workspaces/{workspace}/research-gap-dependencies")
            async def list_gap_dependencies(request: Request, workspace: UUID):
                gaps = await gap_call(request, workspace, "list_gaps")
                runs = await gap_call(request, workspace, "list_challenges")
                graph = await claim_call(request, workspace, "list")
                return gap_evidence_dependencies(gaps, runs, graph["claims"])

            @app.get("/api/cloud/workspaces/{workspace}/scientific-dependencies")
            async def list_scientific_dependencies(request: Request, workspace: UUID):
                gaps = await gap_call(request, workspace, "list_gaps")
                challenges = await gap_call(request, workspace, "list_challenges")
                comparisons = await gap_call(request, workspace, "list_comparisons")
                syntheses = await gap_call(request, workspace, "list_syntheses")
                stress = await gap_call(request, workspace, "list_stress")
                semantic = await gap_call(request, workspace, "list_semantic")
                plans = await gap_call(request, workspace, "list_plans")
                graph = await claim_call(request, workspace, "list")
                if comparisons is None or syntheses is None or stress is None or semantic is None or plans is None:
                    raise HTTPException(404, "Workspace not found.")
                return scientific_evidence_dependencies(gaps, challenges, graph["claims"],
                                                        comparisons, syntheses, stress, semantic, plans)

            @app.post("/api/cloud/workspaces/{workspace}/research-gaps/{record}/challenges", status_code=201)
            async def challenge_research_gap(request: Request, workspace: UUID, record: UUID):
                gaps = await gap_call(request, workspace, "list_gaps")
                gap = next((item for item in gaps if item["id"] == str(record)), None)
                if gap is None:
                    raise HTTPException(404, "Research gap not found.")
                papers = {paper.id: paper for paper in await workspace_call(
                    request, workspaces.research_papers, workspace) if paper.provenance == "server_verified"}
                selected = [papers[identity].document_id for identity in gap["scope"]
                            if identity in papers and identity != gap["source"]["paper_id"]]
                if not selected or any(document is None for document in selected):
                    raise HTTPException(422, "Select another verified paper in this gap's saved scope.")
                terms = gap["proposal"].get("domain_terms", [])[:10]
                query = research_lexical_expansion(" ".join(terms))
                if not query:
                    raise HTTPException(422, "The gap has no searchable scientific terms.")
                matches = await workspace_call(request, workspaces.search_selected_evidence, workspace, query, selected)
                furniture = await page_furniture_for(request, workspace, matches, {})
                candidates = challenge_passages(substantive_evidence(query, matches, furniture),
                                                gap["citation_id"], terms)
                saved = await gap_call(request, workspace, "challenge_gap", gap_id=str(record),
                                       query=query, candidates=candidates)
                if not saved:
                    raise HTTPException(409, "The gap changed or reached its six-run limit.")
                return saved | {"scope": "selected_private_papers",
                                "limitation": "Matching passages require full-text review; no contradiction verdict was inferred."}

            @app.post("/api/cloud/workspaces/{workspace}/research-gap-challenges/{candidate}/screenings", status_code=204)
            async def screen_gap_candidate(request: Request, workspace: UUID, candidate: UUID, data: GapScreen):
                if not await gap_call(request, workspace, "screen_gap", candidate_id=str(candidate), **data.model_dump()):
                    raise HTTPException(409, "Candidate unavailable or its review limit was reached.")
                return Response(status_code=204)

            @app.post("/api/cloud/workspaces/{workspace}/research-gaps", status_code=201)
            async def create_research_gap(request: Request, workspace: UUID, data: GapCreate):
                graph = await claim_call(request, workspace, "list")
                node = next((item for item in graph["claims"] if item["id"] == str(data.claim_id)), None)
                if node is None:
                    raise HTTPException(404, "Select a saved claim from this workspace.")
                papers = {row.id for row in await workspace_call(request, workspaces.research_papers, workspace)
                          if row.provenance == "server_verified"}
                scope = sorted(set(data.paper_ids))
                if len(scope) != len(data.paper_ids) or any(identity not in papers for identity in scope):
                    raise HTTPException(404, "Select verified papers in this workspace.")
                source = await workspace_call(request, workspaces.citation, workspace, node["citation_id"])
                proposal = cloud_gap_proposal(node, source, scope)
                if proposal is None:
                    raise HTTPException(422, "The saved claim needs an exact cited limitation or future-work context.")
                saved = await gap_call(request, workspace, "save_gap", **proposal)
                if not saved:
                    raise HTTPException(409, "The source changed or this workspace reached its gap limit.")
                return saved

            @app.post("/api/cloud/workspaces/{workspace}/research-gaps/{record}/reviews", status_code=204)
            async def review_research_gap(request: Request, workspace: UUID, record: UUID, data: GapReview):
                if not await gap_call(request, workspace, "review_gap", record_id=str(record), **data.model_dump()):
                    raise HTTPException(409, "This gap is unavailable or has reached its review limit.")
                return Response(status_code=204)

            @app.delete("/api/cloud/workspaces/{workspace}/research-gaps/{record}", status_code=204)
            async def remove_research_gap(request: Request, workspace: UUID, record: UUID):
                if not await gap_call(request, workspace, "remove_gap", record_id=str(record)):
                    raise HTTPException(404, "Research gap not found.")
                return Response(status_code=204)

        @app.post("/api/cloud/workspaces/{workspace}/claim-challenge-search")
        async def search_claim_challenges(request: Request, workspace: UUID, data: CloudClaimChallengeSearch):
            graph = await claim_call(request, workspace, "list")
            claim = next((item for item in graph["claims"] if item["id"] == str(data.claim_id)), None)
            if claim is None:
                raise HTTPException(404, "Select a claim from this workspace.")
            if claim.get("reviews") and claim["reviews"][0]["decision"] == "rejected":
                raise HTTPException(409, "Review the source claim before searching for counterevidence.")
            papers = {row.id: row for row in await workspace_call(request, workspaces.research_papers, workspace)
                      if row.provenance == "server_verified"}
            if any(identity not in papers or identity == claim["paper_id"] for identity in data.paper_ids):
                raise HTTPException(404, "Select verified papers in this workspace, excluding the source paper.")
            documents = [papers[identity].document_id for identity in data.paper_ids]
            if any(identity is None for identity in documents):
                raise HTTPException(409, "A selected paper is no longer available. Refresh the library.")
            matches = await workspace_call(
                request, workspaces.search_selected_evidence, workspace, claim["statement"][:300], documents,
            )
            candidates = [item for item in claim_candidates(matches) if item["paper_id"] != claim["paper_id"]]
            return {
                "method": "keyword",
                "candidates": candidates,
                "limitation": "These are source passages matching the claim wording, not verified contradictions. Review their study context before saving a relationship.",
            }

        @app.get("/api/cloud/workspaces/{workspace}/claim-graph")
        async def read_claim_graph(request: Request, workspace: UUID):
            return await claim_call(request, workspace, "list")

        @app.post("/api/cloud/workspaces/{workspace}/claim-graph", status_code=201)
        async def save_claim_node(request: Request, workspace: UUID, data: CloudClaimSave):
            if not CITATION_ID.fullmatch(data.citation_id):
                raise HTTPException(404, "Source passage not found.")
            source = await workspace_call(request, workspaces.citation, workspace, data.citation_id)
            if source is None or source.provenance != "server_verified" or source.kind != "text":
                raise HTTPException(404, "Verified source passage not found.")
            linked_ids = set(data.context_sources.values()) | set(data.table_links.values())
            linked = {identity: await workspace_call(request, workspaces.citation, workspace, identity)
                      for identity in linked_ids if CITATION_ID.fullmatch(identity)}
            if len(linked) != len(linked_ids) or any(item is None or item.provenance != "server_verified"
                    or item.paper_id != source.paper_id for item in linked.values()):
                raise HTTPException(422, "Every linked passage must be verified in the same paper.")
            if (DIRECTIVE.search(source.quote) or data.statement not in source.quote
                    or any(value not in (linked.get(data.context_sources.get(kind)) or source).quote
                           for kind, value in data.context.items())):
                raise HTTPException(422, "Use a verbatim claim and exact context values from the cited passage.")
            score_id = data.context_sources.get("numerical_result", source.id)
            if score_id != source.id and not data.table_links:
                raise HTTPException(422, "A detached numerical cell needs row, column and caption citations.")
            if data.table_links and not table_association(
                    linked.get(score_id, source), linked[data.table_links["row_label"]],
                    linked[data.table_links["column_heading"]], linked[data.table_links["table_caption"]]):
                raise HTTPException(422, "The table citations do not establish one numerical cell association.")
            stored_context = data.context | {"_provenance": {
                "sources": data.context_sources, "table": data.table_links}} if linked_ids else data.context
            saved = await claim_call(request, workspace, "save", citation_id=data.citation_id,
                                     statement=data.statement, context=stored_context)
            if not saved:
                raise HTTPException(409, "The source changed or this workspace reached its claim limit.")
            return saved

        @app.post("/api/cloud/workspaces/{workspace}/claim-graph/{claim}/reviews", status_code=204)
        async def review_claim_node(request: Request, workspace: UUID, claim: UUID, data: CloudClaimReview):
            if not await claim_call(request, workspace, "review", claim_id=str(claim), **data.model_dump()):
                raise HTTPException(409, "This claim is unavailable or has reached its review limit.")
            return Response(status_code=204)

        @app.delete("/api/cloud/workspaces/{workspace}/claim-graph/{claim}", status_code=204)
        async def delete_claim_node(request: Request, workspace: UUID, claim: UUID):
            if not await claim_call(request, workspace, "remove", claim_id=str(claim)):
                raise HTTPException(404, "Claim not found.")
            return Response(status_code=204)

        async def comparison_inputs(request, workspace, data):
            graph = await claim_call(request, workspace, "list")
            nodes = {node["id"]: node for node in graph["claims"]}
            identities = [str(data.source_id), str(data.target_id)]
            if len(set(identities)) != 2 or any(identity not in nodes for identity in identities):
                raise HTTPException(404, "Select two distinct claims from this workspace.")
            selected = [nodes[identity] for identity in identities]
            sources = await gather(*(workspace_call(request, workspaces.citation, workspace, node["citation_id"])
                                     for node in selected))
            if any(source is None or source.provenance != "server_verified" for source in sources):
                raise HTTPException(409, "A claim source changed. Refresh the graph before comparing.")
            linked_sources = []
            for node, root in zip(selected, sources, strict=True):
                provenance = node["context"].get("_provenance", {})
                ids = set(provenance.get("sources", {}).values()) | set(provenance.get("table", {}).values())
                linked = {identity: await workspace_call(request, workspaces.citation, workspace, identity)
                          for identity in ids if CITATION_ID.fullmatch(identity)}
                linked_sources.append({identity: item for identity, item in linked.items()
                                       if item is not None and item.provenance == "server_verified"
                                       and item.paper_id == root.paper_id})
            return selected, sources, linked_sources

        @app.post("/api/cloud/workspaces/{workspace}/claim-comparison")
        async def compare_claim_nodes(request: Request, workspace: UUID, data: CloudClaimPair):
            selected, sources, linked = await comparison_inputs(request, workspace, data)
            return compare_cloud_claims(zip(selected, sources, linked, strict=True))

        @app.get("/api/cloud/workspaces/{workspace}/claim-comparison-runs")
        async def list_claim_comparisons(request: Request, workspace: UUID):
            result = await gap_call(request, workspace, "list_comparisons")
            if result is None:
                raise HTTPException(404, "Workspace not found.")
            return result

        @app.post("/api/cloud/workspaces/{workspace}/claim-comparison-runs", status_code=201)
        async def save_claim_comparison(request: Request, workspace: UUID, data: CloudClaimPair):
            selected, sources, linked = await comparison_inputs(request, workspace, data)
            result = compare_cloud_claims(zip(selected, sources, linked, strict=True))
            saved = await gap_call(request, workspace, "save_comparison", left_id=str(data.source_id),
                                   right_id=str(data.target_id), left_citation_id=sources[0].id,
                                   right_citation_id=sources[1].id, algorithm=result["algorithm"], result=result)
            if not saved:
                raise HTTPException(409, "Claims changed or the comparison limit was reached.")
            return saved | {"result": result}

        @app.post("/api/cloud/workspaces/{workspace}/claim-comparison-runs/{run}/reviews", status_code=204)
        async def review_claim_comparison(request: Request, workspace: UUID, run: UUID, data: CloudComparisonReview):
            if not await gap_call(request, workspace, "review_comparison", run_id=str(run), **data.model_dump()):
                raise HTTPException(409, "Comparison unavailable or its review limit was reached.")
            return Response(status_code=204)

        if research_gaps_enabled:
            @app.get("/api/cloud/workspaces/{workspace}/semantic-comparisons")
            async def list_semantic_comparisons(request: Request, workspace: UUID):
                return await gap_call(request, workspace, "list_semantic")

            @app.post("/api/cloud/workspaces/{workspace}/semantic-comparisons", status_code=201)
            async def assess_semantic_comparison(request: Request, workspace: UUID, data: CloudSemanticAssessment):
                if data.allow_external is not True or data.external_provider != research_provider_name:
                    raise HTTPException(403, "Explicit consent for the configured research provider is required.")
                if not can_use_research_provider(request):
                    raise HTTPException(403, research_provider_status(request))
                selected, sources, linked = await comparison_inputs(request, workspace, data)
                if sources[0].paper_id == sources[1].paper_id or sources[0].id == sources[1].id:
                    raise HTTPException(422, "Select claims supported by two distinct papers.")
                baseline = compare_cloud_claims(zip(selected, sources, linked, strict=True))
                question = ("Assess whether these two reported scientific claims are substantively compatible, "
                            "in tension, or indeterminate. Explain population, method, metric, protocol and "
                            "uncertainty only where supported. Compare both sources and cite both. "
                            "Never infer that different results alone prove a contradiction. "
                            f"Claim A: {selected[0]['statement'][:340]} Claim B: {selected[1]['statement'][:340]}")
                try:
                    actor = await run_in_threadpool(pdf_repository.identity, token(request))
                    if actor is None:
                        raise HTTPException(401, "Sign in to continue.")
                    answer = await run_in_threadpool(lambda: research_provider.answer(
                        actor, workspace, question, sources, consent=True))
                except CloudBudgetExceeded as error:
                    if error.allowance and error.allowance.get("reason") == "workspace_unavailable":
                        raise HTTPException(404, "Workspace or session no longer available.") from None
                    raise HTTPException(429, "Research request allowance reached: budget_exhausted") from None
                except ProviderBudgetExceeded:
                    raise HTTPException(429, "Research provider request allowance reached: budget_exhausted") from None
                except ProviderFailure as error:
                    LOGGER.warning("cloud_%s stage=semantic_assessment code=%s", research_provider_name, error.code)
                    raise HTTPException(503, error.code) from None
                except (DeliveryUnavailable, ValueError):
                    raise HTTPException(503, "semantic_assessment_unavailable") from None
                citations = list(dict.fromkeys(answer["citations"]))
                if (not answer["answer"].strip() or len(answer["answer"]) > 4500
                        or set(citations) != {sources[0].id, sources[1].id}):
                    raise HTTPException(422, "model_abstained_or_missing_both_sources")
                payload = {"left_id": str(data.source_id), "right_id": str(data.target_id),
                           "left_citation_id": sources[0].id, "right_citation_id": sources[1].id,
                           "provider": research_provider_name, "model": research_provider.model,
                           "assessment": answer["answer"],
                           "citation_ids": [sources[0].id, sources[1].id], "deterministic": baseline}
                saved = await gap_call(request, workspace, "save_semantic", **payload)
                if not saved:
                    raise HTTPException(409, "Claims changed or the assessment limit was reached.")
                return saved | payload | {"review_status": "needs_review"}

            @app.post("/api/cloud/workspaces/{workspace}/semantic-comparisons/{run}/reviews", status_code=204)
            async def review_semantic_comparison(request: Request, workspace: UUID, run: UUID,
                                                  data: CloudSemanticReview):
                if not await gap_call(request, workspace, "review_semantic", run_id=str(run), **data.model_dump()):
                    raise HTTPException(409, "Assessment unavailable or review limit reached.")
                return Response(status_code=204)

        @app.post("/api/cloud/workspaces/{workspace}/claim-graph/{source}/{target}/relationships", status_code=204)
        async def link_claim_nodes(request: Request, workspace: UUID, source: UUID, target: UUID, data: CloudClaimEdge):
            if not await claim_call(request, workspace, "link", source_id=str(source), target_id=str(target), **data.model_dump()):
                raise HTTPException(409, "Select distinct claims and a relationship that has not already been saved.")
            return Response(status_code=204)

    if numerical_enabled:
        async def numerical_call(request, workspace, **params):
            try:
                actor = await run_in_threadpool(pdf_repository.identity, token(request))
                if actor is None:
                    raise HTTPException(401, "Sign in to continue.")
                return await run_in_threadpool(pdf_repository.numerical_records, actor, workspace, **params)
            except DeliveryUnavailable:
                raise HTTPException(503, "Numerical verification records are unavailable.") from None

        @app.get("/api/cloud/workspaces/{workspace}/numerical-records")
        async def list_numerical_records(request: Request, workspace: UUID):
            result = await numerical_call(request, workspace)
            if result is None:
                raise HTTPException(404, "Workspace not found.")
            return result

        @app.post("/api/cloud/workspaces/{workspace}/numerical-records", status_code=201)
        async def create_numerical_record(request: Request, workspace: UUID, data: CloudCalculation):
            evidence = []
            for operand in data.operands:
                if not CITATION_ID.fullmatch(operand.source_id):
                    raise HTTPException(404, "Source passage not found.")
                row = await workspace_call(request, workspaces.citation, workspace, operand.source_id)
                if row is None:
                    raise HTTPException(404, "Source passage not found.")
                evidence.append(row)
            try:
                calculation = verify_calculation(data, evidence)
            except ValueError as error:
                raise HTTPException(422, str(error)) from None
            saved = await numerical_call(request, workspace, snapshot=calculation, sources=[row.id for row in evidence])
            if saved is None:
                raise HTTPException(409, "The source changed or the saved calculation limit was reached.")
            return calculation | saved

        @app.delete("/api/cloud/workspaces/{workspace}/numerical-records/{record}", status_code=204)
        async def delete_numerical_record(request: Request, workspace: UUID, record: UUID):
            if not await numerical_call(request, workspace, remove_id=str(record)):
                raise HTTPException(404, "Saved calculation not found.")
            return Response(status_code=204)

    if saved_reports_enabled:
        @app.post("/api/cloud/workspaces/{workspace}/evidence-reports", status_code=201)
        async def save_report(request: Request, workspace: UUID, data: EvidenceReportRequest):
            if not data.title.strip() or not data.query.strip():
                raise HTTPException(422, "Enter a report title and an evidence query.")
            report = await workspace_call(request, workspaces.save_report, workspace, data.title, data.query)
            if report is None:
                raise HTTPException(404, "Workspace or matching evidence not found.")
            return {"id": report}

        @app.get("/api/cloud/workspaces/{workspace}/evidence-reports")
        async def reports(request: Request, workspace: UUID):
            return await workspace_call(request, workspaces.reports, workspace)

        @app.get("/api/cloud/workspaces/{workspace}/evidence-reports/{report}")
        async def read_report(request: Request, workspace: UUID, report: UUID):
            result = await workspace_call(request, workspaces.report, workspace, report)
            if result is None:
                raise HTTPException(404, "Evidence report not found.")
            return result

        @app.delete("/api/cloud/workspaces/{workspace}/evidence-reports/{report}", status_code=204)
        async def delete_report(request: Request, workspace: UUID, report: UUID):
            if not await workspace_call(request, workspaces.delete_report, workspace, report):
                raise HTTPException(404, "Evidence report not found.")
            return Response(status_code=204)

    if lexical_enabled:
        def evidence_state(rows):
            # Retrieval relevance is not a scientific support judgment. The hosted
            # surface has no independent claim verifier or human-review record yet.
            return "candidates_available" if rows else "insufficient"

        @app.get("/api/cloud/workspaces/{workspace}/research-budget")
        async def research_budget(request: Request, workspace: UUID):
            if not token(request):
                raise HTTPException(401, "Sign in to continue.")
            if research_provider_name != "groq" or not can_use_research_provider(request):
                raise HTTPException(403, "Groq is unavailable for this session.")
            try:
                actor = await run_in_threadpool(pdf_repository.identity, token(request))
                if actor is None:
                    raise HTTPException(401, "Sign in to continue.")
                allowance = await run_in_threadpool(pdf_repository.groq_budget, actor, workspace)
            except DeliveryUnavailable:
                raise HTTPException(503, "Research allowance is temporarily unavailable.") from None
            if allowance.get("reason") == "workspace_unavailable":
                raise HTTPException(404, "Workspace not found.")
            return {name: value for name, value in allowance.items() if name != "reservation"}

        @app.post("/api/cloud/workspaces/{workspace}/research-assistant")
        async def research_assistant(request: Request, workspace: UUID, data: ResearchQuestion):
            if not data.query.strip():
                raise HTTPException(422, "Enter a research question.")
            if (data.save_turn or data.thread_id is not None) and not conversations_enabled:
                raise HTTPException(422, "Saved conversations are unavailable.")
            previous = []
            if data.thread_id is not None:
                history = await conversation_call(request, workspace, "history")
                previous_turns = [turn for turn in history if turn["thread_id"] == str(data.thread_id)]
                if not previous_turns:
                    raise HTTPException(404, "Conversation not found.")
                previous_turns.sort(key=lambda turn: (turn.get("created_at", ""), turn.get("id", "")))
                previous = [turn["question"] for turn in previous_turns[-4:]]
            if data.allow_external:
                status = research_provider_status(request)
                if status == "sign_in_required":
                    raise HTTPException(401, f"{provider_code}_SIGN_IN_REQUIRED: Sign in again before requesting external research assistance.")
                if status == "account_not_eligible":
                    raise HTTPException(403, f"{provider_code}_ACCOUNT_NOT_ELIGIBLE: This signed-in account is not enabled for the controlled staging trial.")
                if status == "free_tier_not_confirmed":
                    raise HTTPException(503, f"{provider_code}_FREE_TIER_NOT_CONFIRMED: The operator has not enabled the verified unpaid-provider profile on this service.")
                if status == "tester_allowlist_not_configured":
                    raise HTTPException(503, f"{provider_code}_TESTER_ALLOWLIST_NOT_CONFIGURED: The staging trial has no eligible tester configured.")
                if status == "provider_key_missing":
                    raise HTTPException(503, f"{provider_code}_PROVIDER_KEY_MISSING: The {provider_label} server credential is not configured.")
                if status == "provider_not_configured":
                    raise HTTPException(503, f"{provider_code}_PROVIDER_NOT_CONFIGURED: {provider_label} is not configured on this service.")
                # A stale or legacy Gemini client cannot opt into a different recipient.
                consent_provider = data.external_provider or "gemini"
                if consent_provider != research_provider_name:
                    raise HTTPException(409, "The research provider differs from your consent. Reload and review the provider notice.")
                if data.embedding_provider and document_embedder is None:
                    raise HTTPException(422, "Cloudflare document embeddings are unavailable.")
                if data.retrieval in {"dense", "hybrid"} and not (embeddings_enabled or data.embedding_provider):
                    raise HTTPException(422, "Enable the configured embedding provider and approve query processing.")
            result = await answer_research_question(request, workspace, data, previous)
            if data.save_turn and (not data.allow_external or result["mode"] == "external"):
                try:
                    saved = await conversation_call(
                        request, workspace, "save", parent_thread=str(data.thread_id) if data.thread_id else None,
                        question_text=data.query.strip(), answer_text=result["answer"],
                        sources=[row.id for row in result["evidence"][:8]],
                    )
                    if not saved:
                        raise HTTPException(409, "Conversation or source changed.")
                except HTTPException as error:
                    if error.status_code == 401:
                        raise
                    return result | {"history_unavailable": True}
                return result | {"thread_id": saved}
            return result

        async def answer_research_question(request, workspace, data, previous):
            external = data.allow_external and can_use_research_provider(request)
            question = data.query
            if previous:
                suffix = f"\nCurrent follow-up: {data.query}"
                fitting = []
                for prior in reversed(previous):
                    context = "\n".join([prior, *fitting])
                    candidate = f"Prior questions in this conversation:\n{context}{suffix}"
                    if len(candidate.encode()) > 1200:
                        break
                    fitting.insert(0, prior)
                    question = candidate
            if external and not data.document_ids:
                raise HTTPException(422, f"Select the papers whose non-confidential excerpts may be sent to {provider_label}.")
            if data.document_ids:
                if not research_desk:
                    raise HTTPException(422, "Source selection is unavailable.")
                intents = research_question_intents(data.query)
                direct = await workspace_call(request, workspaces.search_selected_evidence,
                                              workspace, data.query.strip(), data.document_ids)
                term_query = research_lexical_expansion(data.query)
                term_matches = (await workspace_call(request, workspaces.search_selected_evidence,
                                workspace, term_query, data.document_ids)
                                if term_query and term_query != data.query.strip() else [])
                expansions = await gather(*(workspace_call(request, workspaces.search_selected_evidence,
                    workspace, intent, data.document_ids) for intent in intents))
                intent_query = intents[0] if intents else None
                keyword_candidates = [*direct, *term_matches, *(row for group in expansions for row in group)]
                evidence = rank_selected_evidence(data.query, [*direct, *term_matches],
                                                  expansions[0] if expansions else [], intent_query)
                if len(intents) > 1:
                    used_sections = {(row.paper_id, row.section) for row in evidence[:2]}
                    supplemental = []
                    for intent, rows in zip(intents[1:], expansions[1:], strict=True):
                        candidates = rank_selected_evidence(data.query, [], rows, intent)
                        candidate = next((row for row in candidates if (row.paper_id,row.section) not in used_sections), None)
                        if candidate is not None:
                            supplemental.append(candidate)
                            used_sections.add((candidate.paper_id,candidate.section))
                    evidence = list({row.id: row for row in [*evidence[:2], *supplemental, *evidence[2:]]}.values())[:8]
                if NOVELTY_QUESTIONS.search(data.query):
                    focus = await workspace_call(request, workspaces.novelty_evidence, workspace, data.document_ids)
                    ordered = {}
                    for row in [*focus[:4], *evidence, *focus[4:]]:
                        ordered.setdefault(row.id, row)
                    evidence = list(ordered.values())[:8]
            else:
                evidence = await workspace_call(request, workspaces.search_evidence, workspace, data.query)
                keyword_candidates = evidence
            if not evidence and previous and FOLLOW_UP_REFERENCE.search(data.query):
                antecedent = next((prior for prior in reversed(previous) if not FOLLOW_UP_REFERENCE.search(prior)),
                                  previous[-1])
                if data.document_ids:
                    evidence = await workspace_call(request, workspaces.search_selected_evidence,
                                                    workspace, antecedent, data.document_ids)
                else:
                    evidence = await workspace_call(request, workspaces.search_evidence, workspace, antecedent)
                evidence = evidence[:8]
                keyword_candidates = evidence
            furniture_cache = {}
            furniture = await page_furniture_for(request, workspace, evidence, furniture_cache) if data.document_ids else set()
            evidence = substantive_evidence(data.query, evidence, furniture)
            keyword_candidates = substantive_evidence(data.query, keyword_candidates, furniture)
            keyword_results = len({row.id for row in keyword_candidates})
            if data.document_ids and evidence:
                anchors = [row.id for row in evidence[:3]]
                neighbors = await workspace_call(request, workspaces.passage_context,
                                                 workspace, anchors, data.document_ids)
                furniture.update(await page_furniture_for(request, workspace, neighbors, furniture_cache))
                seen = {row.id for row in evidence}
                contextual = []
                for row in substantive_evidence(data.query, neighbors, furniture):
                    if row.id not in seen:
                        contextual.append(row)
                        seen.add(row.id)
                # Reserve two slots for context without burying the strongest matches.
                evidence = [*evidence[:4], *contextual[:2], *evidence[4:]][:8]
            if not external:
                return {"mode": "evidence", "answer": "", "evidence": evidence,
                        "evidence_state": evidence_state(evidence), "ai_state": "not_requested"}
            retrieval = "adaptive_lexical" if data.retrieval == "adaptive" else "lexical"
            semantic_results = 0
            fallback_reason = None
            actor = None
            cloudflare = document_embedder is not None and data.embedding_provider == "cloudflare"
            covered = len(evidence) >= 3
            if cloudflare:
                covered = (covered and len({row.section for row in evidence if row.section}) >= 2
                           and len({row.document_id for row in evidence}) >= min(2, len(data.document_ids)))
            needs_dense = data.retrieval in {"dense", "hybrid"} or (data.retrieval == "adaptive" and not covered)
            if data.retrieval == "lexical":
                fallback_reason = "keyword_only_selected"
            elif not needs_dense:
                fallback_reason = "keyword_coverage_sufficient"
            elif not (embeddings_enabled or cloudflare):
                fallback_reason = "semantic_provider_unavailable"
            if (embeddings_enabled or cloudflare) and needs_dense:
                try:
                    actor = await run_in_threadpool(pdf_repository.identity, token(request))
                    if actor is None:
                        raise HTTPException(401, "Sign in to continue.")
                    if cloudflare:
                        documents = [str(identity) for identity in data.document_ids]
                        indexed = await run_in_threadpool(pdf_repository.bge_call, actor, workspace, "index_state",
                                                          source_documents=documents)
                        rows = []
                        if indexed:
                            vector, = await run_in_threadpool(lambda: document_embedder.embed(
                                actor, workspace, [question], purpose="query", consent=True))
                            rows = await run_in_threadpool(pdf_repository.bge_call, actor, workspace, "search",
                                                           vector=vector, source_documents=documents)
                        else:
                            fallback_reason = "no_indexed_passages"
                    else:
                        vector = await run_in_threadpool(lambda: research_provider.embed(
                            actor, workspace, question, purpose="query", consent=data.allow_external))
                        rows = await run_in_threadpool(
                            pdf_repository.search_workspace_vectors, actor, workspace, vector, data.document_ids)
                    if data.document_ids:
                        furniture.update(await page_furniture_for(request, workspace, rows, furniture_cache))
                        evidence = substantive_evidence(data.query, evidence, furniture)
                        rows = substantive_evidence(data.query, rows, furniture)
                    dense = [row for row in rows if allows_external_evidence(row, consent=data.allow_external)]
                    semantic_results = len(dense)
                    if data.retrieval == "dense":
                        evidence = dense
                        retrieval = "dense"
                        if not dense and fallback_reason is None:
                            fallback_reason = "no_semantic_matches"
                    elif dense:
                        rows_by_id = {row.id: row for row in [*evidence, *dense]}
                        ranked = fuse([row.model_dump() for row in evidence],
                                      [row.model_dump() for row in dense], limit=8)
                        evidence = [rows_by_id[item["id"]] for item in ranked]
                        retrieval = "hybrid"
                    elif data.retrieval == "adaptive":
                        retrieval = "adaptive_lexical"
                        fallback_reason = "no_semantic_matches"
                    elif data.retrieval == "hybrid":
                        retrieval = "hybrid_lexical_fallback"
                        fallback_reason = fallback_reason or "no_semantic_matches"
                except ProviderBudgetExceeded:
                    return {"mode": "evidence", "answer": "", "evidence": evidence,
                            "external_unavailable": True, "retrieval": "hybrid_lexical_fallback"
                            if data.retrieval == "hybrid" else "lexical",
                            "keyword_results": keyword_results, "semantic_results": semantic_results,
                            "retrieval_fallback_reason": "semantic_budget_exhausted",
                            "ai_state": "budget_exhausted",
                            "evidence_state": evidence_state(evidence)}
                except ProviderFailure as error:
                    LOGGER.warning("cloud_%s stage=query_embedding code=%s", "cloudflare" if cloudflare else research_provider_name, error.code)
                    return {"mode": "evidence", "answer": "", "evidence": evidence,
                            "external_unavailable": True,
                            "retrieval": "hybrid_lexical_fallback" if data.retrieval == "hybrid" else "lexical",
                            "keyword_results": keyword_results, "semantic_results": semantic_results,
                            "retrieval_fallback_reason": error.code, "ai_stage": "query_embedding",
                            "ai_state": error.code, "evidence_state": evidence_state(evidence)}
                except (DeliveryUnavailable, ValueError):
                    return {"mode": "evidence", "answer": "", "evidence": evidence,
                            "external_unavailable": True,
                            "retrieval": "hybrid_lexical_fallback" if data.retrieval == "hybrid" else "lexical",
                            "keyword_results": keyword_results, "semantic_results": semantic_results,
                            "retrieval_fallback_reason": "semantic_search_unavailable",
                            "ai_state": "provider_error",
                            "evidence_state": evidence_state(evidence)}
            answer_sources = [row for row in evidence if allows_external_evidence(row, consent=data.allow_external)][:6]
            result = {"mode": "evidence", "answer": "", "evidence": evidence,
                      "retrieval": retrieval, "keyword_results": keyword_results,
                      "semantic_results": semantic_results, "retrieval_fallback_reason": fallback_reason,
                      "evidence_state": evidence_state(evidence),
                      "ai_state": "insufficient_evidence" if not answer_sources else "pending"}
            LOGGER.info("cloud_retrieval method=%s keyword_results=%d semantic_results=%d fallback=%s",
                        retrieval, keyword_results, semantic_results, fallback_reason or "none")
            if not answer_sources:
                return result
            try:
                if actor is None:
                    actor = await run_in_threadpool(pdf_repository.identity, token(request))
                if actor is None:
                    raise HTTPException(401, "Sign in to continue.")
                answer = await run_in_threadpool(lambda: research_provider.answer(
                    actor, workspace, question, answer_sources, consent=data.allow_external,
                ))
            except CloudBudgetExceeded as error:
                if error.allowance and error.allowance.get("reason") == "workspace_unavailable":
                    raise HTTPException(404, "Workspace or session no longer available.") from None
                allowance = {name: value for name, value in (error.allowance or {}).items() if name != "reservation"}
                return result | {"external_unavailable": True, "ai_state": "budget_exhausted", "budget": allowance}
            except ProviderBudgetExceeded:
                return result | {"external_unavailable": True, "ai_state": "budget_exhausted"}
            except ProviderFailure as error:
                LOGGER.warning("cloud_%s stage=answer_generation code=%s", research_provider_name, error.code)
                return result | {"external_unavailable": True, "ai_stage": "answer_generation", "ai_state": error.code}
            except (DeliveryUnavailable, ValueError):
                return result | {"external_unavailable": True, "ai_state": "provider_error"}
            cited = list(dict.fromkeys(answer["citations"]))
            if not answer["answer"].strip() or not cited:
                return result | {"ai_state": "model_abstained"}
            sources_by_id = {row.id: row for row in answer_sources}
            if not all(identity in sources_by_id for identity in cited):
                return result | {"ai_state": "citation_validation_failed"}
            return result | {"mode": "external", "provider": research_provider_name, "answer": answer["answer"],
                             "evidence": [sources_by_id[identity] for identity in cited],
                             "evidence_state": "support_unverified", "ai_state": "answer_ready"}

        if conversations_enabled:
            async def conversation_call(request, workspace, operation, **params):
                authorized = await workspace_call(request, workspaces.list)
                if str(workspace) not in {str(row.id if hasattr(row, "id") else row["id"]) for row in authorized}:
                    raise HTTPException(404, "Workspace not found.")
                try:
                    actor = await run_in_threadpool(pdf_repository.identity, token(request))
                    if actor is None:
                        raise HTTPException(401, "Sign in to continue.")
                    return await run_in_threadpool(
                        pdf_repository.research_conversation, operation, actor, workspace, **params,
                    )
                except DeliveryUnavailable:
                    raise HTTPException(503, "Research history is unavailable.") from None

            @app.get("/api/cloud/workspaces/{workspace}/research-history")
            async def research_history(request: Request, workspace: UUID):
                return await conversation_call(request, workspace, "history")

            @app.delete("/api/cloud/workspaces/{workspace}/research-history/{thread}")
            async def delete_research_history(request: Request, workspace: UUID, thread: UUID):
                if not await conversation_call(request, workspace, "delete", target=str(thread)):
                    raise HTTPException(404, "Conversation not found.")
                return Response(status_code=204)

        @app.post("/api/cloud/workspaces/{workspace}/pdfs/{document}/semantic-index")
        async def index_document(request: Request, workspace: UUID, document: UUID, data: DocumentEmbeddingRequest):
            if document_embedder is None or not can_use_research_provider(request):
                raise HTTPException(404, "Document indexing is unavailable.")
            if not data.allow_external:
                raise HTTPException(422, "Approve sending representative paper passages to Cloudflare.")
            try:
                actor = await run_in_threadpool(pdf_repository.identity, token(request))
                if actor is None:
                    raise HTTPException(401, "Sign in to continue.")
                manifest = await run_in_threadpool(pdf_repository.bge_call, actor, workspace, "sources", target=str(document))
                if manifest is None:
                    raise HTTPException(404, "Verified paper not found in this workspace.")
                paper, passages, furniture = await document_passages(request, workspace, document)
                if paper is None:
                    raise HTTPException(404, "Verified paper not found in this workspace.")
                sources = contextual_bge_sources(manifest["sources"], passages, furniture)
                candidates = {row["id"] for row in sources}
                manifest_indexed = manifest.get("indexed")
                indexed_ids = bge_manifest_indexed_ids(manifest)
                searchable_indexed = await run_in_threadpool(
                    pdf_repository.bge_call, actor, workspace, "index_state", source_documents=[str(document)])
                if (type(manifest_indexed) is not int or not 0 <= manifest_indexed <= 48
                        or type(searchable_indexed) is not int or not 0 <= searchable_indexed <= 48
                        or len(manifest["sources"]) > 48):
                    raise DeliveryUnavailable()
                if (manifest_indexed != len(indexed_ids) or searchable_indexed != len(indexed_ids)):
                    raise HTTPException(409, "The index count is inconsistent with searchable vectors. Remove it before reindexing.")
                if indexed_ids:
                    if indexed_ids != candidates or len(sources) < len(manifest["sources"]):
                        raise HTTPException(409, "The existing index has stale or incomplete sources. Remove it before reindexing.")
                    return {"indexed_chunks": len(indexed_ids), "provider": "cloudflare"}
                if not sources:
                    raise HTTPException(409, "This paper has no eligible text passages to index.")
                vectors = await run_in_threadpool(lambda: document_embedder.embed(
                    actor, workspace, [row["text"] for row in sources], purpose="document", consent=True))
                stored = await run_in_threadpool(pdf_repository.bge_call, actor, workspace, "store", target=str(document),
                    vectors={row["id"]: vector for row, vector in zip(sources, vectors, strict=True)},
                    started_at=manifest["started_at"], external_consent=True)
                if stored is True:
                    verified_manifest = await run_in_threadpool(
                        pdf_repository.bge_call, actor, workspace, "sources", target=str(document))
                    verified_ids = bge_manifest_indexed_ids(verified_manifest)
                    searchable_indexed = await run_in_threadpool(
                        pdf_repository.bge_call, actor, workspace, "index_state", source_documents=[str(document)])
                    if (type(searchable_indexed) is not int or verified_manifest.get("indexed") != len(verified_ids)
                            or searchable_indexed != len(verified_ids) or verified_ids != candidates):
                        raise HTTPException(409, "The index write does not match its verified citation IDs. Remove it before retrying.")
            except ProviderBudgetExceeded:
                raise HTTPException(429, "The application’s embedding allowance is temporarily exhausted.") from None
            except ProviderFailure as error:
                raise HTTPException(503, f"Document indexing failed [{error.code}].") from None
            except (DeliveryUnavailable, ValueError, KeyError, TypeError):
                raise HTTPException(503, "Could not complete the document index. Try again after refreshing.") from None
            if stored is not True:
                raise HTTPException(409, "The paper changed or the semantic index reached its capacity.")
            return {"indexed_chunks": len(sources), "excluded_page_furniture": len(manifest["sources"]) - len(sources),
                    "provider": "cloudflare"}

        @app.get("/api/cloud/workspaces/{workspace}/pdfs/{document}/semantic-index")
        async def document_index_status(request: Request, workspace: UUID, document: UUID):
            if document_embedder is None:
                raise HTTPException(404, "Document indexing is unavailable.")
            try:
                actor = await run_in_threadpool(pdf_repository.identity, token(request))
                if actor is None:
                    raise HTTPException(401, "Sign in to continue.")
                manifest = await run_in_threadpool(pdf_repository.bge_call, actor, workspace, "sources",
                                                   target=str(document))
                if not isinstance(manifest, dict) or not isinstance(manifest.get("sources"), list):
                    raise HTTPException(404, "Verified paper not found in this workspace.")
                paper, passages, furniture = await document_passages(request, workspace, document)
                if paper is None:
                    raise HTTPException(404, "Verified paper not found in this workspace.")
                eligible = contextual_bge_sources(manifest["sources"], passages, furniture)
                candidate_ids = {row["id"] for row in eligible}
                candidates = len(candidate_ids)
                manifest_indexed = manifest.get("indexed")
                indexed_ids = bge_manifest_indexed_ids(manifest)
                indexed = await run_in_threadpool(
                    pdf_repository.bge_call, actor, workspace, "index_state", source_documents=[str(document)])
                if (type(manifest_indexed) is not int or not 0 <= manifest_indexed <= 48
                        or type(indexed) is not int or not 0 <= indexed <= 48 or candidates > 48
                        or len(manifest["sources"]) > 48):
                    raise DeliveryUnavailable()
                excluded = len(manifest["sources"]) - candidates
                verified_ids = indexed_ids & candidate_ids
                stale_ids = indexed_ids - candidate_ids
                consistent = manifest_indexed == len(indexed_ids) == indexed
                # Decorations in the source manifest are expected when indexing
                # correctly filters page furniture. Reindex only if stored vector
                # IDs are no longer eligible; the excluded count alone is not stale.
                needs_reindex = bool(stale_ids)
                state = ("inconsistent" if not consistent else "reindex_required" if needs_reindex else
                         "not_indexed" if not indexed_ids else "indexed" if len(verified_ids) == candidates else "partial")
                diagnostic = ("index_state_mismatch" if not consistent else
                              "stale_vector_sources" if stale_ids else
                              "page_furniture_requires_reindex" if needs_reindex else None)
                return {"status": state, "indexed_chunks": len(verified_ids), "candidate_chunks": candidates,
                        "searchable_indexed_chunks": indexed, "stale_indexed_chunks": len(stale_ids),
                        "coverage_percent": None if needs_reindex or not consistent else round(len(verified_ids) * 100 / candidates) if candidates else 0,
                        "excluded_page_furniture": excluded, "reindex_required": needs_reindex,
                        "manifest_indexed_chunks": manifest_indexed, "counts_consistent": consistent and not stale_ids,
                        "diagnostic_code": diagnostic,
                        "provider": "cloudflare"}
            except HTTPException:
                raise
            except (DeliveryUnavailable, ValueError, KeyError, TypeError):
                raise HTTPException(503, "Could not load semantic index status.") from None

        @app.delete("/api/cloud/workspaces/{workspace}/pdfs/{document}/semantic-index")
        async def remove_document_index(request: Request, workspace: UUID, document: UUID):
            try:
                actor = await run_in_threadpool(pdf_repository.identity, token(request))
                if actor is None:
                    raise HTTPException(401, "Sign in to continue.")
                if not await run_in_threadpool(pdf_repository.bge_call, actor, workspace, "remove", target=str(document)):
                    raise HTTPException(404, "Paper not found in this workspace.")
            except DeliveryUnavailable:
                raise HTTPException(503, "Could not remove the document index.") from None
            return Response(status_code=204)

        if embeddings_enabled:
            @app.post("/api/cloud/workspaces/{workspace}/embeddings")
            async def index_evidence(request: Request, workspace: UUID, data: EmbeddingRequest):
                if not can_use_research_provider(request):
                    raise HTTPException(404, "External indexing is unavailable.")
                if not data.allow_external or CITATION_ID.fullmatch(data.citation_id) is None:
                    raise HTTPException(422, "Explicitly approve external processing of a valid citation.")
                citation = await workspace_call(request, workspaces.citation, workspace, data.citation_id)
                if citation is None or not allows_external_evidence(citation, consent=data.allow_external):
                    raise HTTPException(404, "A verified citation in this workspace was not found.")
                try:
                    actor = await run_in_threadpool(pdf_repository.identity, token(request))
                    if actor is None:
                        raise HTTPException(401, "Sign in to continue.")
                    vector = await run_in_threadpool(lambda: research_provider.embed(
                        actor, workspace, citation.quote, purpose="document", consent=data.allow_external,
                    ))
                    stored = await run_in_threadpool(
                        lambda: pdf_repository.store_workspace_vector(
                            actor, workspace, citation.id, vector, consent=data.allow_external,
                        )
                    )
                except ProviderBudgetExceeded:
                    raise HTTPException(429, "External embedding budget is exhausted or cooling down.") from None
                except (DeliveryUnavailable, ProviderFailure, ValueError):
                    raise HTTPException(503, "External embedding is temporarily unavailable.") from None
                if not stored:
                    raise HTTPException(409, "The citation changed or this workspace's semantic index is full.")
                return Response(status_code=204)

    if preview_interpreter is not None:
        @app.get("/api/cloud/workspaces/{workspace}/pdfs/{document}/pages/{page}/preview")
        async def pdf_page_preview(request: Request, workspace: UUID, document: UUID, page: int):
            if not 1 <= page <= (24 if qualified_uploads else 12):
                raise HTTPException(404, "Page not found.")
            if not token(request):
                raise HTTPException(401, "Sign in to continue.")
            try:
                await wait_for(previews.acquire(), timeout=1)
            except TimeoutError:
                raise HTTPException(429, "The reader is busy. Try again shortly.") from None
            try:
                principal = await run_in_threadpool(pdf_repository.identity, token(request))
                if principal is None:
                    raise HTTPException(401, "Sign in to continue.")
                source = await run_in_threadpool(pdf_repository.read, principal, workspace, document)
                if source is None:
                    raise HTTPException(404, "PDF not found.")
                preview = await run_in_threadpool(
                    lambda: render_document_page(source, page, interpreter=preview_interpreter,
                                                 parser_lock=parser_lock, max_pdf_bytes=max_pdf_bytes)
                )
                if not await run_in_threadpool(check_session, token(request)):
                    raise HTTPException(401, "Sign in to continue.")
            except ConfinedExtractionFailed:
                raise HTTPException(422, "This page could not be rendered. Check the page number or download the original PDF.") from None
            except DeliveryUnavailable:
                raise HTTPException(503, "The reader is temporarily unavailable.") from None
            finally:
                previews.release()
            return Response(preview, media_type="image/png", headers=NO_CACHE)

        @app.get("/api/cloud/workspaces/{workspace}/pdfs/{document}/citations/{citation_id}/preview")
        async def citation_preview(request: Request, workspace: UUID, document: UUID, citation_id: str):
            if CITATION_ID.fullmatch(citation_id) is None:
                raise HTTPException(404, "Citation not found.")
            citation = await workspace_call(request, workspaces.citation, workspace, citation_id)
            if citation is None:
                raise HTTPException(404, "Citation not found.")
            try:
                await wait_for(previews.acquire(), timeout=1)
            except TimeoutError:
                raise HTTPException(429, "Citation preview is busy.") from None
            try:
                principal = await run_in_threadpool(pdf_repository.identity, token(request))
                source = await run_in_threadpool(pdf_repository.read, principal, workspace, document) if principal else None
                preview = await run_in_threadpool(
                    lambda: render_stored_citation(source, citation, interpreter=preview_interpreter,
                                                    parser_lock=parser_lock, max_pdf_bytes=max_pdf_bytes)
                ) if source else None
            except (DeliveryUnavailable, ConfinedExtractionFailed):
                raise HTTPException(503, "Citation preview is unavailable.") from None
            finally:
                previews.release()
            if preview is None:
                raise HTTPException(404, "The cited source PDF was not found.")
            return Response(preview, media_type="image/png", headers=NO_CACHE)

    if pdf_repository is not None:
        app.include_router(private_pdf_router(
            pdf_repository, browser_session=token, uploads_enabled=uploads_enabled,
            catalogue_enabled=True, ingestion_enabled=ingestion_enabled, allowed_upload_hashes=upload_hashes,
            inline_pdf_hashes=inline_pdf_hashes, max_pdf_bytes=max_pdf_bytes,
        ))
    return app


def staging_app():
    origin, publishable, secret = (os.environ[name] for name in (
        "RPN_STAGING_SUPABASE_URL", "RPN_STAGING_SUPABASE_PUBLISHABLE_KEY", "RPN_STAGING_SUPABASE_SECRET_KEY",
    ))
    discovery = CloudDiscovery() if os.environ.get("RPN_CLOUD_DISCOVERY_ENABLED") == "1" else None
    staging_hash = os.environ.get("RPN_STAGING_APPROVED_PDF_SHA256", "")
    reviewed_hash = os.environ.get("RPN_STAGING_REVIEWED_PDF_SHA256", "")
    allowed_hashes = frozenset(value for value in (staging_hash, reviewed_hash) if value)
    if any(not re.fullmatch(r"[0-9a-f]{64}", value) for value in allowed_hashes):
        raise ValueError("Configure exact SHA-256 hashes for approved staging PDFs.")
    if reviewed_hash and not staging_hash:
        raise ValueError("A reviewed staging PDF requires the primary synthetic fixture.")
    renderer = os.environ.get("RPN_STAGING_PDFIUM_INTERPRETER", "")
    qualified_uploads = os.environ.get("RPN_CLOUD_QUALIFIED_UPLOADS") == "1"
    pdfs = PrivatePdfRepository(origin, publishable, secret,
                                max_pdf_bytes=QUALIFIED_PDF_BYTES if qualified_uploads else MAX_PDF_BYTES)
    research = None
    research_test_users = None
    research_provider_unavailable_reason = None
    research_provider_name = os.environ.get("RPN_CLOUD_RESEARCH_PROVIDER", "gemini")
    if research_provider_name not in {"gemini", "groq"}:
        raise ValueError("Choose gemini or groq for the staging research provider.")
    provider_prefix = research_provider_name.upper()
    if os.environ.get(f"RPN_CLOUD_{provider_prefix}_FREE_CONFIRMED") == "1":
        try:
            research_test_users = frozenset(
                UUID(value.strip()) for value in os.environ.get(f"RPN_STAGING_{provider_prefix}_TEST_USER_IDS", "").split(",")
            )
        except ValueError:
            raise ValueError("Configure verified staging research test identities.") from None
        if len(research_test_users) > 4:
            raise ValueError("The hosted research trial supports at most four verified test identities.")
        key = os.environ.get(f"RPN_STAGING_{provider_prefix}_KEY")
        if research_provider_name == "gemini":
            key = key or os.environ.get("GEMINI_API_KEY")
        if not research_test_users:
            research_provider_unavailable_reason = "tester_allowlist_not_configured"
        elif not key:
            research_provider_unavailable_reason = "provider_key_missing"
        else:
            if research_provider_name == "groq":
                from navigator.cloud_groq_sdk import sdk_json

                def settle_groq(actor, workspace, reservation, usage):
                    try:
                        pdfs.settle_groq_budget(actor, workspace, reservation, usage)
                    except DeliveryUnavailable:
                        LOGGER.warning("cloud_groq: usage reconciliation unavailable; keeping reserved units")

                research = CloudGroq(key, pdfs.groq_budget,
                                     model=os.environ.get("RPN_CLOUD_GROQ_MODEL", DEFAULT_GROQ_MODEL),
                                     send=sdk_json, settle=settle_groq)
            else:
                research = CloudGemini(key, pdfs.reserve_cloud_ai)
    else:
        research_provider_unavailable_reason = "free_tier_not_confirmed"
    document_embedder = None
    account = os.environ.get("RPN_STAGING_CLOUDFLARE_ACCOUNT_ID")
    embedding_key = os.environ.get("RPN_STAGING_CLOUDFLARE_AI_TOKEN")
    if research is not None and os.environ.get("RPN_CLOUD_BGE_FREE_CONFIRMED") == "1" and account and embedding_key:
        document_embedder = CloudBge(account, embedding_key,
            lambda actor, workspace, units: pdfs.bge_call(actor, workspace, "reserve", units=units) is True)
    return create_cloud_app(SupabaseAuth(origin, publishable), SupabaseWorkspaces(origin, publishable),
                            pdfs, origin=os.environ["RPN_CLOUD_WEB_ORIGIN"],
                            discovery=discovery, lexical_enabled=os.environ.get("RPN_CLOUD_LEXICAL_ENABLED") == "1",
                            ingestion_enabled=os.environ.get("RPN_CLOUD_INGESTION_STATUS_ENABLED") == "1",
                            allowed_upload_hashes=frozenset() if qualified_uploads else allowed_hashes,
                            inline_pdf_hashes=frozenset({staging_hash}) if staging_hash else frozenset(),
                            preview_interpreter=Path(renderer) if renderer else None, research_provider=research,
                            saved_reports_enabled=os.environ.get("RPN_CLOUD_SAVED_REPORTS_ENABLED") == "1",
                            oauth_providers=tuple(filter(None, os.environ.get("RPN_CLOUD_OAUTH_PROVIDERS", "").split(","))),
                            guest_snapshot=Path("/guest-snapshot")
                            if os.environ.get("RPN_CLOUD_GUEST_LINK_ENABLED") == "1" else None,
                            qualified_uploads=qualified_uploads, research_desk=os.environ.get("RPN_RESEARCH_DESK") == "1",
                            research_test_users=research_test_users,
                            conversations_enabled=os.environ.get("RPN_CLOUD_CONVERSATIONS_ENABLED") == "1",
                            research_provider_unavailable_reason=research_provider_unavailable_reason,
                            research_provider_name=research_provider_name, document_embedder=document_embedder,
                            numerical_enabled=os.environ.get("RPN_CLOUD_NUMERICAL_RECORDS", "1") == "1",
                            claim_graph_enabled=os.environ.get("RPN_CLOUD_CLAIM_GRAPH") == "1",
                            research_gaps_enabled=os.environ.get(
                                "RPN_CLOUD_RESEARCH_GAPS", os.environ.get("RPN_CLOUD_CLAIM_GRAPH", "0")) == "1")


def workspace_release_app():
    """Cloud workspace release with a publishable key and signed user sessions only."""
    project = os.environ["RPN_CLOUD_SUPABASE_URL"]
    publishable = os.environ["RPN_CLOUD_SUPABASE_PUBLISHABLE_KEY"]
    return create_cloud_app(
        SupabaseAuth(project, publishable),
        SupabaseWorkspaces(project, publishable),
        None,
        origin=os.environ["RPN_CLOUD_WEB_ORIGIN"],
        discovery=CloudDiscovery() if os.environ.get("RPN_CLOUD_DISCOVERY_ENABLED") == "1" else None,
        oauth_providers=("google",),
        account_entry=True,
    )
