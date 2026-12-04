"""HTTP interface for the single-user local workspace."""

import os
import sqlite3
from contextlib import asynccontextmanager
from ipaddress import ip_address
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Literal

from fastapi import FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StringConstraints
from starlette.middleware.trustedhost import TrustedHostMiddleware

from navigator.answers import Support, answer_question
from navigator.auth import ACTOR, WorkspacePermission
from navigator.claims import Relationship, ReviewDecision, extract_claims, get_graph, relate_claims, review_claim
from navigator.comparisons import Classification, ComparisonDecision, PairMissing, candidates, compare, get_comparison, history, review
from navigator.discovery import SearchFilters
from navigator.discovery_http import DiscoveryError
from navigator.gaps import GapConflict, GapMissing, GapReview, Verdict, challenge, challenge_samples, generate, get_gap, list_gaps, review_candidate, review_gap
from navigator.literature_api import domain_error, router as literature_router
from navigator.pdf_types import BBox, ElementKind, ExtractionMethod, MAX_PDF_BYTES, OCRIssue
from navigator.providers import EmbeddingSettings, OpenAIEmbeddings, ProviderBudgetExceeded, ProviderFailure, openai_transport
from navigator.retrieval import RetrievalEngine
from navigator.orchestration import RetrievalOptions, orchestrate
from navigator.research_provider import ResearchProvider, ResearchSettings, responses_transport
from navigator import experiment, impact, literature, numerical, reports, reproducibility, stress, synthesis
from navigator.reports_api import router as report_router
from navigator.store import Corpus, fingerprint, preview_key
from navigator.structure import build_structure
from navigator.workflows import MissingWorkflow, WorkflowConflict, WorkflowQueue
from navigator.workflows_api import router as workflow_router

if TYPE_CHECKING:
    from navigator.pdf import OCRConfig

WEB = Path(__file__).with_name("web")
MAX_BATCH_BYTES = 32 * 1024 * 1024
MAX_BATCH_FILES = 4
PaperID = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]
PassageID = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}\.[0-9]{1,6}\.[1-9][0-9]{0,5}$")]
JobID = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{32}$")]


class OCRStatus(BaseModel):
    pages: list[int]
    issues: dict[int, OCRIssue]


class PaperMetadata(BaseModel):
    id: PaperID
    filename: str
    title: str | None
    authors: str | None
    page_count: int
    pages_without_text: list[int]
    parser_version: str
    created_at: str
    ocr: OCRStatus


class ImportResult(BaseModel):
    filename: str
    status: Literal["imported", "duplicate", "rejected"]
    paper: PaperMetadata | None = None
    error: str | None = None


class JobStatus(BaseModel):
    id: JobID
    paper_id: PaperID
    filename: str
    status: Literal["queued", "processing", "completed", "partially_completed", "failed", "cancelled"]
    attempts: int
    error: str | None
    created_at: str
    updated_at: str


class JobSubmission(BaseModel):
    filename: str
    job: JobStatus | None = None
    error: str | None = None


class EvidenceQuery(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    paper_ids: list[PaperID] | None = Field(default=None, max_length=100)
    section: str | None = Field(default=None, min_length=1, max_length=160)
    limit: int = Field(default=10, ge=1, le=25)


class EvidencePassage(BaseModel):
    id: PassageID
    paper_id: PaperID
    ordinal: int
    page: int
    bbox: BBox
    section: str | None
    kind: ElementKind
    quote: str
    extraction: ExtractionMethod


class EvidenceMatch(EvidencePassage):
    filename: str


class EvidenceResponse(BaseModel):
    status: Literal["matches", "insufficient_evidence"]
    matches: list[EvidenceMatch]


class EmbeddingIndexRequest(BaseModel):
    paper_ids: list[PaperID] = Field(min_length=1, max_length=20)
    allow_external: Literal[True]


class RetrievalRequest(EvidenceQuery):
    mode: Literal["baseline", "lexical", "dense", "hybrid"] = "lexical"
    allow_external: bool = False


class RetrievalResponse(EvidenceResponse):
    requested_mode: Literal["baseline", "lexical", "dense", "hybrid"]
    effective_mode: Literal["baseline", "lexical", "dense", "hybrid"] | None
    reason: str | None = None
    indexed_candidates: int | None = None
    eligible_passages: int | None = None


class OrchestrationRequest(RetrievalRequest):
    title: str | None = Field(default=None, max_length=160)
    author: str | None = Field(default=None, max_length=160)
    options: RetrievalOptions = Field(default_factory=RetrievalOptions)


class Selection(BaseModel):
    stage: str
    rank: int | None = None
    anchor_id: PassageID | None = None


class TracedMatch(EvidenceMatch):
    selection: list[Selection]


class OrchestrationResponse(BaseModel):
    mode: str
    effective_mode: str | None
    reason: str | None
    intent: str
    sufficiency: Literal["candidate", "partial", "insufficient"]
    matches: list[TracedMatch]
    context: list[TracedMatch]
    stages: list[dict[str, str]]


class AnswerRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    paper_ids: list[PaperID] | None = Field(default=None, max_length=20)
    allow_external: bool = False


class AnswerCitation(BaseModel):
    passage_id: PassageID
    paper_id: PaperID
    page: int
    quotation: str
    bbox: BBox
    extraction: ExtractionMethod


class ReportedNumber(BaseModel):
    original: str
    decimal: str
    percent: bool


class AnswerClaim(BaseModel):
    id: str
    statement: str
    status: Support
    supporting: list[AnswerCitation]
    contradictory: list[AnswerCitation]
    assessment: Literal["model_judgment", "exact_quotation", "integrity_only"]
    reported_numbers: list[ReportedNumber]


class AnswerResponse(BaseModel):
    question: str
    answer: str | None
    claims: list[AnswerClaim]
    evidence: list[TracedMatch]
    intent: str
    evidence_sufficiency: Literal["candidate", "partial", "insufficient"]
    evidence_state: Literal["candidates_available", "insufficient", "support_unverified",
                            "conflict_requires_review", "model_assessed"]
    warnings: list[dict[str, str | None]]
    abstention_reason: str | None
    uncertainty: str
    limitations: list[str]
    provenance: dict[str, str | None]


class ClaimExtractionRequest(BaseModel):
    paper_id: PaperID
    passage_ids: list[PassageID] = Field(min_length=1, max_length=8)
    allow_external: Literal[True]


class GraphScope(BaseModel):
    paper_ids: list[PaperID] = Field(min_length=1, max_length=20)


class GraphQuery(GraphScope):
    claim_id: PaperID | None = None
    match: str | None = Field(default=None, max_length=150)
    limit: int = Field(default=20, ge=1, le=50)
    offset: int = Field(default=0, ge=0, le=10000)


class ClaimReviewRequest(GraphScope):
    decision: ReviewDecision
    note: str = Field(default="", max_length=800)


class ClaimRelationshipRequest(GraphScope):
    source_id: PaperID
    target_id: PaperID
    relationship: Relationship
    rationale: str = Field(min_length=1, max_length=800)


class ComparisonCandidateRequest(GraphScope):
    limit: int = Field(default=12, ge=1, le=30)


class CompareRequest(GraphScope):
    left_id: PaperID
    right_id: PaperID
    semantic: bool = False
    allow_external: bool = False


class ComparisonReviewRequest(GraphScope):
    decision: ComparisonDecision
    relationship: Classification | None = None
    note: str = Field(default="", max_length=800)


class DiscoverySearchRequest(SearchFilters):
    allow_external: Literal[True]


class DoiRequest(BaseModel):
    doi: str = Field(min_length=1, max_length=500)
    allow_external: Literal[True]


class PreprintImportRequest(BaseModel):
    arxiv_id: str = Field(min_length=1, max_length=24)
    confirm_authorized_download: Literal[True]


class SaveStrategyRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)


class GapSearchRequest(GraphScope):
    allow_external: Literal[True]


class GapReviewRequest(GraphScope):
    decision: GapReview
    note: str = Field(min_length=1, max_length=800)


class CounterexampleReviewRequest(GraphScope):
    verdict: Verdict
    note: str = Field(min_length=1, max_length=800)
    passage_id: PassageID | None = None


class ReproducibilityScope(BaseModel):
    paper_ids: list[PaperID] = Field(min_length=1, max_length=5)


class ReproducibilityRequest(ReproducibilityScope):
    rubric: reproducibility.Rubric = Field(default_factory=reproducibility.default_rubric)


class ReproducibilityReviewRequest(ReproducibilityScope):
    dimension: str = Field(min_length=1, max_length=40)
    state: reproducibility.State
    note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=800)]
    passage_id: PassageID | None = None
    quote: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=900)] | None = None


def page_image(source: tuple | None) -> Response:
    from navigator.pdf_process import render_in_worker

    if source is None:
        raise HTTPException(404, "Source region not found.")
    try:
        png = render_in_worker(*source)
    except (RuntimeError, ValueError, OverflowError) as exc:
        raise HTTPException(422, "This page could not be rendered.") from exc
    return Response(png, media_type="image/png")


def upload_name(upload: UploadFile) -> str:
    return (upload.filename or "").replace("\\", "/").rsplit("/", 1)[-1][:255] or "Untitled.pdf"


def read_pdf(upload: UploadFile) -> bytes:
    from navigator.pdf import InvalidPDF, has_pdf_header

    data = upload.file.read(MAX_PDF_BYTES + 1)
    if len(data) > MAX_PDF_BYTES:
        raise InvalidPDF("The PDF exceeds the 12 MiB limit.")
    if not has_pdf_header(data):
        raise InvalidPDF("Expected a PDF file.")
    return data


def discovery_failure(exc: DiscoveryError):
    if exc.code in {"record_not_found", "preprint_not_recently_discovered"}:
        status = 404
    elif exc.code in {"invalid_arxiv_identifier", "invalid_pdf_response", "unexpected_content_type", "redirect_refused"}:
        status = 422
    elif exc.code in {"rate_limited", "daily_request_limit", "saved_strategy_limit"}:
        status = 429
    else:
        status = 503
    return HTTPException(status, exc.code)


def gap_failure(exc):
    return HTTPException(404 if isinstance(exc, GapMissing) else 409 if isinstance(exc, GapConflict) else 422, str(exc))


def provider_limits(settings):
    return {"daily_microusd": settings.daily_microusd, "daily_requests": settings.daily_requests,
            "workflow_microusd": settings.workflow_microusd}


def create_app(database_path: Path | None = None, ocr: "OCRConfig | None" = None, *,
               embedding_settings: EmbeddingSettings | None = None, embedding_transport=openai_transport,
               research_settings: ResearchSettings | None = None, research_transport=responses_transport,
               discovery_transport=None, workspace=None, allowed_hosts=None,
               hosted_previews=None, hosted_origin=None) -> FastAPI:
    corpus = Corpus(database_path or Path(os.environ.get("RPN_DATABASE_PATH", ".rpn-data/corpus.sqlite3")),
                    max_pages=2048 if hosted_previews is not None else None)
    hosted = hosted_previews is not None
    if not hosted:
        from navigator.discovery_service import DiscoveryService
        from navigator.jobs import IngestionQueue, QueueFull
        from navigator.pdf import InvalidPDF, OCRConfig
        from navigator.pdf_process import WorkerFailure, check_worker_confinement, extract_in_worker

        queue = IngestionQueue(corpus, workspace)
    workflows = WorkflowQueue(corpus, workspace)
    prefix = f"RPN_WORKSPACE_{workspace.workspace_id.upper()}_" if workspace else "RPN_"
    authorize = workspace.require_owner if workspace else None

    def external_permitted():
        return not workspace or workspace.allows(ACTOR.get(), owner=True)

    def sample_preview(source):
        if source is None:
            raise HTTPException(404, "Source region not found.")
        if not hosted:
            return page_image(source)
        # The hosted snapshot stores the paper ID in place of PDF bytes.
        data, page, bbox = source
        key = preview_key(data.decode("ascii"), page, bbox)
        png = hosted_previews.get(key)
        if png is None:
            raise HTTPException(404, "An image for this sample region is unavailable.")
        return Response(png, media_type="image/png")

    def discovery_service():
        if app.state.discovery is None:
            raise HTTPException(503, "Academic discovery is disabled. Enable it in server configuration.")
        return app.state.discovery

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if hosted:
            corpus.ready()
            app.state.retrieval = app.state.research = app.state.discovery = None
            app.state.retrieval_error = "Hosted workspace: adaptive lexical search is available. External embeddings are off."
            app.state.research_error = "Hosted workspace: evidence-only answers. External models are off."
            app.state.discovery_error = "External discovery is off. Add sample papers to a systematic review."
            with workflows.running(None, wait_for_submission=True):
                yield
            return
        check_worker_confinement()
        config = ocr
        if config is None and (language := os.environ.get(prefix + "OCR_LANGUAGE")):
            if not (tessdata := os.environ.get("TESSDATA_PREFIX")):
                raise RuntimeError("Set TESSDATA_PREFIX when enabling OCR with RPN_OCR_LANGUAGE.")
            config = OCRConfig(language, Path(tessdata))
        if config is not None:
            config.validate()
        app.state.ocr = config
        corpus.initialize()
        app.state.retrieval = None
        app.state.retrieval_error = None
        try:
            settings = embedding_settings or EmbeddingSettings.from_environment(prefix)
        except ValueError as exc:
            app.state.retrieval_error = str(exc)
            settings = None
        if settings is not None:
            app.state.retrieval = RetrievalEngine(corpus, OpenAIEmbeddings(settings, corpus, embedding_transport,
                                                                          authorize=authorize))
        app.state.research = None
        app.state.research_error = None
        try:
            research_config = research_settings or ResearchSettings.from_environment(prefix)
        except ValueError as exc:
            app.state.research_error = str(exc)
            research_config = None
        if research_config is not None:
            app.state.research = ResearchProvider(corpus, research_config, research_transport, authorize=authorize)
        app.state.discovery = None
        app.state.discovery_error = None
        if discovery_transport is not None or os.environ.get(prefix + "DISCOVERY_ENABLED") == "1":
            try:
                app.state.discovery = DiscoveryService(corpus, queue, fetch=discovery_transport,
                                                       contact=os.environ.get(prefix + "DISCOVERY_CONTACT", "").strip(),
                                                       authorize=authorize)
            except ValueError as exc:
                app.state.discovery_error = str(exc)
        with queue.running(config), workflows.running(app.state.research):
            yield

    app = FastAPI(title="Research Paper Navigator", version="0.1.0", lifespan=lifespan,
                  docs_url=None, redoc_url=None, openapi_url=None if hosted else "/openapi.json")
    app.add_exception_handler(literature.MissingReview, domain_error(404))
    app.add_exception_handler(literature.ReviewConflict, domain_error(409))
    app.include_router(literature_router(corpus, discovery_service))
    app.add_exception_handler(MissingWorkflow, domain_error(404))
    app.add_exception_handler(WorkflowConflict, domain_error(409))
    app.include_router(workflow_router(workflows, offline_only=hosted))
    app.add_exception_handler(reports.MissingReport, domain_error(404))
    app.add_exception_handler(reports.ReportConflict, domain_error(409))
    app.add_exception_handler(WorkspacePermission, domain_error(403))
    app.include_router(report_router(corpus))

    @app.exception_handler(DiscoveryError)
    async def discovery_exception(_request, exc):
        response = discovery_failure(exc)
        return JSONResponse({"detail": response.detail}, status_code=response.status_code)

    if not hosted:
        @app.exception_handler(QueueFull)
        async def queue_exception(_request, _exc):
            return JSONResponse({"detail": "The ingestion queue is full."}, status_code=429)

    if hosted:
        @app.exception_handler(sqlite3.OperationalError)
        async def hosted_storage_error(_request, exc):
            if exc.sqlite_errorcode == sqlite3.SQLITE_FULL:
                return JSONResponse({"detail": "Temporary workspace storage is full. Export your work and start a new workspace."},
                                    status_code=507)
            raise exc

    @app.middleware("http")
    async def local_request_policy(request: Request, call_next):
        origin = request.headers.get("origin")
        if request.method in {"POST", "DELETE"} and origin and origin != (hosted_origin or f"{request.url.scheme}://{request.url.netloc}"):
            return JSONResponse({"detail": "Request origin is not allowed."}, status_code=403)
        if request.method == "POST":
            length = request.headers.get("content-length")
            if request.headers.get("transfer-encoding") or not length or not length.isascii() or not length.isdecimal():
                return JSONResponse({"detail": "Content-Length is required."}, status_code=411)
            route_path = request.scope["path"].removeprefix(request.scope.get("root_path", ""))
            limit = MAX_BATCH_BYTES if route_path in {"/api/papers", "/api/ingestion/jobs"} else 64 * 1024
            if len(length) > 10 or int(length) > limit:
                return JSONResponse({"detail": "Request body exceeds the size limit."}, status_code=413)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; object-src 'none'; form-action 'self'"
        )
        return response

    app.add_middleware(TrustedHostMiddleware, allowed_hosts=allowed_hosts or ["127.0.0.1", "localhost"])

    @app.get("/", include_in_schema=False)
    def index():
        if hosted:
            return HTMLResponse((WEB / "index.html").read_text(encoding="utf-8").replace(
                '<body>', '<body data-hosted-workspace>'))
        return FileResponse(WEB / "index.html")

    app.mount("/assets", StaticFiles(directory=WEB / "assets"), name="assets")

    @app.get("/healthz")
    def health():
        return {"status": "ok"}

    @app.get("/readyz")
    def ready():
        try:
            corpus.ready()
        except sqlite3.Error as exc:
            raise HTTPException(503, "The corpus is unavailable.") from exc
        return {"status": "ready"}

    @app.get("/api/papers", response_model=list[PaperMetadata])
    def papers(limit: Annotated[int, Query(ge=1, le=100)] = 25,
               offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0):
        return corpus.list_papers(limit, offset)

    if not hosted:
        @app.post("/api/papers", response_model=list[ImportResult])
        def import_papers(files: Annotated[list[UploadFile], File()]):
            if not 1 <= len(files) <= MAX_BATCH_FILES:
                raise HTTPException(422, f"Upload between 1 and {MAX_BATCH_FILES} PDFs per batch.")
            results = []
            for upload in files:
                filename = upload_name(upload)
                try:
                    data = read_pdf(upload)
                    paper_id = fingerprint(data)
                    existing = corpus.get_paper(paper_id)
                    if existing is not None:
                        results.append(ImportResult(filename=filename, status="duplicate", paper=existing))
                        continue
                    inserted = corpus.save(paper_id, filename, data, extract_in_worker(data, app.state.ocr))
                    stored = corpus.get_paper(paper_id)
                    if stored is None:
                        results.append(ImportResult(filename=filename, status="rejected",
                                                    error="Paper was removed during import. Retry the upload."))
                        continue
                    results.append(ImportResult(filename=filename, status="imported" if inserted else "duplicate",
                                                paper=stored))
                except (InvalidPDF, WorkerFailure) as exc:
                    results.append(ImportResult(filename=filename, status="rejected", error=str(exc)))
            return results

        @app.post("/api/ingestion/jobs", response_model=list[JobSubmission], status_code=202)
        def submit_jobs(files: Annotated[list[UploadFile], File()]):
            if not 1 <= len(files) <= MAX_BATCH_FILES:
                raise HTTPException(422, f"Upload between 1 and {MAX_BATCH_FILES} PDFs per batch.")
            results = []
            for upload in files:
                filename = upload_name(upload)
                try:
                    results.append(JobSubmission(filename=filename, job=queue.submit(filename, read_pdf(upload))))
                except (InvalidPDF, QueueFull) as exc:
                    results.append(JobSubmission(filename=filename, error=str(exc)))
            return results

    @app.get("/api/ingestion/jobs", response_model=list[JobStatus])
    def list_jobs(limit: Annotated[int, Query(ge=1, le=100)] = 20,
                  offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0):
        return [] if hosted else queue.list(limit, offset)

    if not hosted:
        @app.get("/api/ingestion/jobs/{job_id}", response_model=JobStatus)
        def job_status(job_id: JobID):
            job = queue.get(job_id)
            if job is None:
                raise HTTPException(404, "Ingestion job not found.")
            return job

        @app.delete("/api/ingestion/jobs/{job_id}", response_model=JobStatus)
        def cancel_job(job_id: JobID):
            job = queue.cancel(job_id)
            if job is None:
                raise HTTPException(404, "Ingestion job not found.")
            if job["status"] != "cancelled":
                raise HTTPException(409, "This ingestion job has already finished.")
            return job

    @app.get("/api/papers/{paper_id}/structure")
    def paper_structure(paper_id: PaperID):
        inputs = corpus.structure_inputs(paper_id)
        if inputs is None:
            raise HTTPException(404, "Paper not found.")
        return build_structure(*inputs)

    @app.get("/api/papers/{paper_id}/tables/{index}/page.png", response_class=Response,
             responses={200: {"content": {"image/png": {}}}})
    def table_preview(paper_id: PaperID, index: Annotated[int, Field(ge=1, le=4000)]):
        return sample_preview(corpus.table_source(paper_id, index))

    @app.get("/api/papers/{paper_id}/images/{page}/{index}/page.png", response_class=Response,
             responses={200: {"content": {"image/png": {}}}})
    def image_preview(paper_id: PaperID, page: Annotated[int, Field(ge=1, le=250)],
                      index: Annotated[int, Field(ge=1, le=500)]):
        return sample_preview(corpus.image_source(paper_id, page, index))

    if not hosted:
        @app.delete("/api/papers/{paper_id}", status_code=204)
        def delete_paper(paper_id: PaperID):
            if not corpus.delete(paper_id):
                raise HTTPException(404, "Paper not found.")

    @app.post("/api/evidence/search", response_model=EvidenceResponse)
    def search(query: EvidenceQuery):
        matches = corpus.search(query.query, query.paper_ids, query.section, query.limit)
        return {"status": "matches" if matches else "insufficient_evidence", "matches": matches}

    @app.get("/api/retrieval/status")
    def retrieval_status():
        if not external_permitted():
            return {"embedding_status": "permission_required", "detail": "External processing requires a workspace owner."}
        engine = app.state.retrieval
        if engine is None:
            return {"embedding_status": "configuration_required", "detail": app.state.retrieval_error}
        provider = engine.provider
        return {"embedding_status": "configured", "provider": "openai", "model": provider.settings.model,
                "revision": provider.settings.revision, "daily_usage": provider.usage(),
                "limits": provider_limits(provider.settings)}

    @app.post("/api/retrieval/index")
    def index_embeddings(request: EmbeddingIndexRequest):
        engine = app.state.retrieval
        if engine is None:
            raise HTTPException(503, "Configure the embedding API before indexing passages.")
        if any(corpus.get_paper(paper_id) is None for paper_id in set(request.paper_ids)):
            raise HTTPException(404, "A selected paper was not found.")
        try:
            return engine.index(request.paper_ids)
        except ProviderBudgetExceeded as exc:
            raise HTTPException(429, str(exc)) from exc
        except ProviderFailure as exc:
            raise HTTPException(503, str(exc)) from exc

    @app.post("/api/retrieval/search", response_model=RetrievalResponse)
    def retrieval_search(request: RetrievalRequest):
        engine = app.state.retrieval
        args = (request.query, request.paper_ids, request.section, request.limit)
        mode = request.mode
        reason = None
        if mode in {"baseline", "lexical"}:
            result = {"requested_mode": mode, "effective_mode": mode, "matches": corpus.search(*args)}
        elif engine is None:
            reason = "configuration_required"
        elif not request.allow_external:
            raise HTTPException(403, "Allow sending the search query to the configured embedding provider.")
        else:
            try:
                result = engine.search(*args, mode)
            except ProviderBudgetExceeded:
                reason = "budget_exhausted"
            except ProviderFailure:
                reason = "provider_unavailable"
        if reason:
            result = {"requested_mode": mode, "effective_mode": "lexical" if mode == "hybrid" else None,
                      "reason": reason, "matches": corpus.search(*args) if mode == "hybrid" else []}
        return result | {"status": "matches" if result["matches"] else "insufficient_evidence"}

    @app.get("/api/evidence/{passage_id}", response_model=EvidencePassage)
    def evidence(passage_id: PassageID):
        passage = corpus.get_passage(passage_id)
        if passage is None:
            raise HTTPException(404, "Passage not found.")
        return passage

    @app.get("/api/research/status")
    def research_status():
        if not external_permitted():
            return {"status": "permission_required", "detail": "External processing requires a workspace owner."}
        provider = app.state.research
        if provider is None:
            return {"status": "configuration_required", "detail": app.state.research_error}
        return {"status": "configured", "provider": provider.settings.provider, "model": provider.settings.model, "daily_usage": provider.usage(),
                "limits": provider_limits(provider.settings)}

    @app.post("/api/retrieval/orchestrate", response_model=OrchestrationResponse)
    def orchestrated_search(request: OrchestrationRequest):
        try:
            return orchestrate(corpus, app.state.retrieval, question=request.query, paper_ids=request.paper_ids,
                               section=request.section, title=request.title, author=request.author, mode=request.mode,
                               limit=request.limit, allow_external=request.allow_external, options=request.options,
                               assistant=app.state.research)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/api/research/answers", response_model=AnswerResponse)
    def research_answer(request: AnswerRequest):
        return answer_question(corpus, app.state.research, request.question, request.paper_ids,
                               request.allow_external)

    @app.post("/api/research/claims/extract")
    def scientific_extraction(request: ClaimExtractionRequest):
        provider = app.state.research
        if provider is None:
            raise HTTPException(503, "Configure the research API before extracting claims.")
        try:
            return extract_claims(corpus, provider, request.paper_id, request.passage_ids)
        except ProviderBudgetExceeded as exc:
            raise HTTPException(429, str(exc)) from exc
        except ProviderFailure as exc:
            raise HTTPException(503, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/api/research/graph")
    def scientific_graph(request: GraphQuery):
        return get_graph(corpus, request.paper_ids, request.match, request.limit, request.offset,
                         claim_ids=[request.claim_id] if request.claim_id else None)

    @app.post("/api/research/claims/{claim_id}/reviews", status_code=201)
    def scientific_claim_review(claim_id: PaperID, request: ClaimReviewRequest):
        review = review_claim(corpus, claim_id, request.paper_ids, request.decision, request.note)
        if review is None:
            raise HTTPException(404, "The claim was not found in the selected papers.")
        return {"review_id": review}

    @app.post("/api/research/relationships", status_code=201)
    def scientific_relationship(request: ClaimRelationshipRequest):
        if request.source_id == request.target_id or not request.rationale.strip():
            raise HTTPException(422, "Select two distinct claims and give a rationale.")
        relation = relate_claims(corpus, request.source_id, request.target_id, request.paper_ids,
                                 request.relationship, request.rationale.strip())
        if relation is None:
            raise HTTPException(404, "Both claims must belong to the selected papers.")
        return {"relationship_id": relation}

    @app.post("/api/research/comparisons/candidates")
    def comparison_candidates(request: ComparisonCandidateRequest):
        return candidates(corpus, request.paper_ids, request.limit)

    @app.post("/api/research/comparisons", status_code=201)
    def run_comparison(request: CompareRequest):
        if request.left_id == request.right_id:
            raise HTTPException(422, "Choose two distinct claims.")
        try:
            return compare(corpus, request.paper_ids, (request.left_id, request.right_id),
                           semantic=request.semantic, allow_external=request.allow_external,
                           provider=app.state.research)
        except PairMissing as exc:
            raise HTTPException(404, str(exc)) from exc

    @app.post("/api/research/comparisons/history")
    def comparison_history(request: ComparisonCandidateRequest):
        return history(corpus, request.paper_ids, request.limit)

    @app.post("/api/research/comparisons/{comparison_id}/inspect")
    def comparison_detail(comparison_id: int, request: GraphScope):
        try:
            return get_comparison(corpus, request.paper_ids, comparison_id)
        except PairMissing as exc:
            raise HTTPException(404, str(exc)) from exc

    @app.post("/api/research/comparisons/{comparison_id}/reviews", status_code=201)
    def comparison_review(comparison_id: int, request: ComparisonReviewRequest):
        if request.decision == "corrected" and (not request.relationship or not request.note.strip()):
            raise HTTPException(422, "A correction requires a classification and review note.")
        if request.decision != "corrected" and request.relationship is not None:
            raise HTTPException(422, "Set a replacement classification only when correcting a comparison.")
        try:
            return review(corpus, request.paper_ids, comparison_id, request.decision,
                          request.relationship, request.note.strip())
        except PairMissing as exc:
            raise HTTPException(404, str(exc)) from exc

    @app.get("/api/discovery/status")
    def discovery_status():
        if not external_permitted():
            return {"enabled": False, "detail": "External discovery requires a workspace owner.", "providers": []}
        return {"enabled": app.state.discovery is not None, "detail": app.state.discovery_error,
                "providers": ["crossref", "arxiv"] if app.state.discovery else []}

    @app.post("/api/discovery/search")
    def discovery_search(request: DiscoverySearchRequest):
        return discovery_service().search(SearchFilters.model_validate(request.model_dump(exclude={"allow_external"})))

    @app.post("/api/discovery/doi")
    def discovery_doi(request: DoiRequest):
        try:
            return discovery_service().resolve(request.doi)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        except DiscoveryError as exc:
            raise discovery_failure(exc) from exc

    @app.post("/api/discovery/related")
    def discovery_related(request: DoiRequest):
        try:
            return discovery_service().related(request.doi)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        except DiscoveryError as exc:
            raise discovery_failure(exc) from exc

    if not hosted:
        @app.post("/api/discovery/import", status_code=202, response_model=JobStatus)
        def discovery_import(request: PreprintImportRequest):
            try:
                return discovery_service().queue_preprint(request.arxiv_id)
            except QueueFull as exc:
                raise HTTPException(429, "The ingestion queue is full.") from exc
            except DiscoveryError as exc:
                raise discovery_failure(exc) from exc

        @app.get("/api/discovery/history")
        def discovery_history(limit: Annotated[int, Query(ge=1, le=30)] = 10, saved: bool = False):
            return DiscoveryService(corpus, queue).history(limit, saved)

        @app.get("/api/discovery/history/{history_id}")
        def discovery_history_entry(history_id: int):
            rows = DiscoveryService(corpus, queue).history(1, history_id=history_id)
            if not rows:
                raise HTTPException(404, "Discovery run not found.")
            return rows[0]

        @app.post("/api/discovery/history/{history_id}/save")
        def discovery_save(history_id: int, request: SaveStrategyRequest):
            if not request.name.strip():
                raise HTTPException(422, "Give the strategy a name.")
            try:
                saved = DiscoveryService(corpus, queue).save_strategy(history_id, request.name.strip())
            except DiscoveryError as exc:
                raise discovery_failure(exc) from exc
            if not saved:
                raise HTTPException(404, "Search run not found.")
            return {"history_id": history_id, "strategy": request.name.strip()}

    if hosted:
        @app.post("/api/research/gaps/{gap_id}/sample-challenge", status_code=201)
        def sample_challenge(gap_id: PaperID, request: GraphScope):
            try:
                return challenge_samples(corpus, gap_id, request.paper_ids)
            except (GapMissing, GapConflict) as exc:
                raise gap_failure(exc) from exc

    @app.post("/api/research/gaps/generate", status_code=201)
    def generate_gap_proposals(request: GraphScope):
        try:
            return generate(corpus, request.paper_ids)
        except GapMissing as exc:
            raise gap_failure(exc) from exc

    @app.post("/api/research/gaps")
    def gap_library(request: GraphScope, limit: Annotated[int, Query(ge=1, le=30)] = 20):
        return list_gaps(corpus, request.paper_ids, limit)

    @app.post("/api/research/gaps/{gap_id}/inspect")
    def gap_details(gap_id: PaperID, request: GraphScope):
        try:
            return get_gap(corpus, gap_id, request.paper_ids)
        except GapMissing as exc:
            raise gap_failure(exc) from exc

    @app.post("/api/research/gaps/{gap_id}/challenge", status_code=201)
    def gap_challenge(gap_id: PaperID, request: GapSearchRequest):
        try:
            return challenge(corpus, app.state.discovery, gap_id, request.paper_ids)
        except (GapMissing, GapConflict) as exc:
            raise gap_failure(exc) from exc

    @app.post("/api/research/gaps/{gap_id}/counterexamples/{candidate_id}/reviews", status_code=201)
    def counterexample_screening(gap_id: PaperID, candidate_id: int, request: CounterexampleReviewRequest):
        try:
            if not request.note.strip():
                raise ValueError("Provide a screening note.")
            return review_candidate(corpus, gap_id, request.paper_ids, candidate_id, request.verdict,
                                    request.note.strip(), request.passage_id)
        except (GapMissing, ValueError) as exc:
            raise gap_failure(exc) from exc

    @app.post("/api/research/gaps/{gap_id}/reviews", status_code=201)
    def hypothesis_review(gap_id: PaperID, request: GapReviewRequest):
        try:
            if not request.note.strip():
                raise ValueError("Provide a hypothesis review note.")
            return review_gap(corpus, gap_id, request.paper_ids, request.decision, request.note.strip())
        except (GapMissing, ValueError) as exc:
            raise gap_failure(exc) from exc

    @app.get("/api/research/reproducibility/rubric")
    def get_reproducibility_rubric():
        return reproducibility.rubric_snapshot(reproducibility.default_rubric())

    @app.post("/api/research/reproducibility", status_code=201)
    def run_reproducibility(request: ReproducibilityRequest):
        try:
            return reproducibility.assess(corpus, request.paper_ids, request.rubric)
        except reproducibility.MissingAssessment as exc:
            raise HTTPException(404, str(exc)) from exc

    @app.post("/api/research/reproducibility/history")
    def reproducibility_history(request: ReproducibilityScope):
        return reproducibility.history(corpus, request.paper_ids)

    @app.post("/api/research/reproducibility/{run_id}/inspect")
    def inspect_reproducibility(run_id: PaperID, request: ReproducibilityScope):
        try:
            return reproducibility.inspect(corpus, run_id, request.paper_ids)
        except reproducibility.MissingAssessment as exc:
            raise HTTPException(404, str(exc)) from exc

    @app.post("/api/research/reproducibility/{run_id}/reviews", status_code=201)
    def review_reproducibility(run_id: PaperID, request: ReproducibilityReviewRequest):
        try:
            return reproducibility.review(corpus, run_id, request.paper_ids, request.dimension,
                                          request.state, request.note, request.passage_id, request.quote)
        except reproducibility.MissingAssessment as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/api/research/numerical", status_code=201)
    def run_calculation(request: numerical.Calculation):
        try:
            return numerical.run(corpus, request)
        except numerical.MissingNumberSource as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/api/research/numerical/{run_id}/inspect")
    def inspect_calculation(run_id: PaperID, request: ReproducibilityScope):
        try:
            return numerical.inspect(corpus, run_id, request.paper_ids)
        except numerical.MissingNumberSource as exc:
            raise HTTPException(404, str(exc)) from exc

    @app.get("/api/research/numerical/cell/{cell_id}/page.png", response_class=Response,
             responses={200: {"content": {"image/png": {}}}})
    def calculation_cell_preview(cell_id: Annotated[str, StringConstraints(max_length=96)]):
        try:
            return sample_preview(numerical.cell_preview(corpus, cell_id))
        except numerical.MissingNumberSource as exc:
            raise HTTPException(404, str(exc)) from exc

    @app.get("/api/research/synthesis/dimensions")
    def synthesis_dimensions():
        return synthesis.LABELS

    @app.post("/api/research/synthesis")
    def research_synthesis(request: synthesis.MatrixRequest, format: Literal["json", "csv"] = "json"):
        try:
            matrix = synthesis.build_matrix(corpus, request, publish=format == "json")
        except synthesis.MatrixScopeError as exc:
            raise HTTPException(404, str(exc)) from exc
        if format == "csv":
            return Response(synthesis.csv_report(matrix), media_type="text/csv",
                            headers={"Content-Disposition": 'attachment; filename="research-evidence-matrix.csv"'})
        return matrix

    @app.post("/api/research/stress", status_code=201)
    def run_stress_test(request: stress.StressRequest):
        try:
            return stress.run(corpus, request, app.state.retrieval, app.state.research)
        except (stress.StressMissing, synthesis.MatrixScopeError) as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/api/research/stress/history")
    def stress_history(request: stress.Scope):
        return stress.history(corpus, request.paper_ids)

    @app.post("/api/research/stress/{run_id}/inspect")
    def inspect_stress(run_id: PaperID, request: stress.Scope):
        try:
            return stress.inspect(corpus, request.paper_ids, run_id)
        except stress.StressMissing as exc:
            raise HTTPException(404, str(exc)) from exc

    @app.post("/api/research/stress/{run_id}/reviews", status_code=201)
    def review_stress(run_id: PaperID, request: stress.StressReview):
        try:
            return stress.review(corpus, run_id, request)
        except stress.StressMissing as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.get("/api/research/experiments/fields")
    def experiment_fields():
        return experiment.Labels

    @app.post("/api/research/experiments", status_code=201)
    def save_experiment(request: experiment.Draft):
        try:
            return experiment.save(corpus, request)
        except experiment.PlanMissing as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/api/research/experiments/history")
    def experiment_history(request: stress.Scope):
        return experiment.history(corpus, request.paper_ids)

    @app.post("/api/research/experiments/{plan_id}/inspect")
    def inspect_experiment(plan_id: PaperID, request: stress.Scope, format: Literal["json", "markdown"] = "json"):
        try:
            plan = experiment.inspect(corpus, request.paper_ids, plan_id)
        except experiment.PlanMissing as exc:
            raise HTTPException(404, str(exc)) from exc
        if format == "markdown":
            return Response(experiment.markdown(plan), media_type="text/markdown",
                            headers={"Content-Disposition": 'attachment; filename="experimental-research-plan.md"'})
        return plan

    @app.post("/api/research/experiments/{plan_id}/reviews", status_code=201)
    def review_experiment(plan_id: PaperID, request: experiment.PlanReview):
        try:
            return experiment.review(corpus, plan_id, request)
        except experiment.PlanMissing as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/api/research/impact/catalogue")
    def impact_catalogue(request: impact.Scope, kind: Annotated[str | None, Query(max_length=30)] = None):
        try:
            return impact.catalogue(corpus, request.paper_ids, kind)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/api/research/impact")
    def impact_graph(request: impact.Query):
        try:
            return impact.inspect(corpus, request)
        except impact.ImpactMissing as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/api/research/impact/review", status_code=201)
    def review_impact(request: impact.Review):
        try:
            return impact.review(corpus, request)
        except impact.ImpactMissing as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.get("/api/evidence/{passage_id}/page.png", response_class=Response,
             responses={200: {"content": {"image/png": {}}}})
    def source_preview(passage_id: PassageID):
        return sample_preview(corpus.source_for_passage(passage_id))

    return app


def deployment_app():
    mode = os.environ.get("RPN_MODE", "local")
    root, origin = os.environ.get("RPN_AUTH_ROOT"), os.environ.get("RPN_AUTH_ORIGIN")
    if mode == "local" and not (root or origin):
        return create_app()
    if mode == "authenticated":
        trusted = os.environ.get("FORWARDED_ALLOW_IPS", "").strip()
        if trusted:
            try:
                for address in trusted.split(","):
                    ip_address(address.strip())
            except ValueError:
                raise RuntimeError("Authenticated mode requires explicit trusted proxy IP addresses.") from None
        from navigator.workspace_app import create_workspace_app
        return create_workspace_app(root, origin, create_app)
    raise RuntimeError("Set RPN_MODE to local or configure authenticated mode explicitly.")


def __getattr__(name):
    if name == "app":
        application = deployment_app()
        globals()[name] = application
        return application
    raise AttributeError(name)
