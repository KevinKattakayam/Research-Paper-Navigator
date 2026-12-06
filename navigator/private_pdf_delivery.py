"""Opt-in backend-only private PDF pilot, with no object/CDN URL in its contract."""

import base64
import hashlib
import json
import os
import re
from asyncio import Semaphore, wait_for, timeout
from dataclasses import dataclass
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.request import Request
from uuid import UUID

from fastapi import APIRouter, FastAPI, Request as WebRequest
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware

from navigator.cloud_errors import http_diagnostic
from navigator.cloud_pdf_storage import MAX_PDF_BYTES
from navigator.cloud_workspaces import SEARCH_CITATIONS, SupabaseProject, _user_jwt

NO_CACHE = {"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"}
PDF_HEADERS = NO_CACHE | {"Accept-Ranges": "bytes", "Cross-Origin-Resource-Policy": "same-origin"}
MAX_RPC_BYTES = 3 * MAX_PDF_BYTES // 2
QUALIFIED_PDF_BYTES = 10 * 1024 * 1024


class DeliveryUnavailable(RuntimeError):
    pass


class DeliveryQuotaReached(RuntimeError):
    pass


@dataclass(frozen=True)
class PdfPrincipal:
    user_id: UUID
    session_id: UUID


class PrivatePdfRepository(SupabaseProject):
    """Verify user identity via Auth. Only server-held credentials can invoke byte RPCs."""

    def __init__(self, origin, publishable_key, secret_key, *, open_response=None, max_pdf_bytes=MAX_PDF_BYTES):
        super().__init__(origin, publishable_key, open_response=open_response)
        if not re.fullmatch(r"sb_secret_[A-Za-z0-9_-]{12,1024}", secret_key):
            raise ValueError("Configure the dedicated Supabase backend key.")
        self._secret_key = secret_key
        if max_pdf_bytes not in {MAX_PDF_BYTES, QUALIFIED_PDF_BYTES}:
            raise ValueError("Unsupported PDF capacity profile.")
        self.max_pdf_bytes = max_pdf_bytes

    def _json(self, request, *, failure_statuses=()):
        limit = 3 * self.max_pdf_bytes // 2 if request.full_url.endswith("/rpn_private_pdf_read") else MAX_RPC_BYTES
        try:
            with self._open(request, timeout=8) as response:
                raw = response.read(limit + 1)
            if len(raw) <= limit:
                return json.loads(raw)
        except HTTPError as error:
            status, code = http_diagnostic(error)
            if status in failure_statuses:
                return None
            if code == "P0001":
                raise DeliveryQuotaReached() from None
        except (OSError, HTTPException, ValueError):
            pass
        raise DeliveryUnavailable()

    def identity(self, access_token):
        if not _user_jwt(access_token):
            return None
        request = Request(f"{self._origin}/auth/v1/user", headers={
            "apikey": self._key, "Authorization": f"Bearer {access_token}", "Cache-Control": "no-store",
        })
        data = self._json(request, failure_statuses=(401, 403))
        if data is None:
            return None
        try:
            subject = UUID(data["id"])
            if data.get("is_anonymous") is not True and _user_jwt(access_token, subject=subject):
                claims = access_token.split(".")[1]
                decoded = json.loads(base64.urlsafe_b64decode(claims + "=" * (-len(claims) % 4)))
                return PdfPrincipal(subject, UUID(decoded["session_id"]))
        except (ValueError, TypeError, KeyError):
            pass
        return None

    def _rpc(self, operation, actor, workspace, **params):
        return self._server_rpc(f"rpn_private_pdf_{operation}", {
            "actor_id": str(actor.user_id), "actor_session": str(actor.session_id), "corpus_id": str(workspace), **params,
        })

    def _server_rpc(self, function, payload):
        request = Request(f"{self._origin}/rest/v1/rpc/{function}", data=json.dumps(payload).encode(), headers={
            "apikey": self._secret_key, "Content-Type": "application/json", "Cache-Control": "no-store",
        })
        return self._json(request)

    def active_web_session(self, access_token):
        actor = self.identity(access_token)
        if actor is None:
            return False
        active = self._server_rpc("rpn_cloud_web_session_active", {
            "actor_id": str(actor.user_id), "actor_session": str(actor.session_id),
        })
        if type(active) is not bool:
            raise DeliveryUnavailable()
        return active

    def reserve_cloud_ai(self, actor, workspace, units):
        result = self._server_rpc("rpn_reserve_gemini_ai", {
            "actor_id": str(actor.user_id), "actor_session": str(actor.session_id),
            "corpus_id": str(workspace), "units": units,
        })
        if type(result) is not bool:
            raise DeliveryUnavailable()
        return result

    def groq_budget(self, actor, workspace, units=None):
        result = self._server_rpc("rpn_groq_budget", {
            "actor_id": str(actor.user_id), "actor_session": str(actor.session_id),
            "corpus_id": str(workspace), "units": units,
        })
        if not isinstance(result, dict) or "reason" not in result:
            raise DeliveryUnavailable()
        return result

    def settle_groq_budget(self, actor, workspace, reservation, usage):
        prompt, completion, reasoning = usage if usage is not None else (None, None, None)
        result = self._server_rpc("rpn_settle_groq_budget", {
            "actor_id": str(actor.user_id), "actor_session": str(actor.session_id),
            "corpus_id": str(workspace), "reservation_id": reservation,
            "prompt_units": prompt, "completion_units": completion, "reasoning_units": reasoning,
        })
        if result is not True:
            raise DeliveryUnavailable()

    def research_conversation(self, operation, actor, workspace, **params):
        function = {
            "history": "rpn_cloud_research_history",
            "save": "rpn_cloud_save_research_turn",
            "delete": "rpn_cloud_delete_research_thread",
        }[operation]
        return self._server_rpc(function, {
            "actor_id": str(actor.user_id), "actor_session": str(actor.session_id),
            "corpus_id": str(workspace), **params,
        })

    def store_workspace_vector(self, actor, workspace, citation_id, vector, *, consent):
        result = self._server_rpc("rpn_store_workspace_vector", {
            "actor_id": str(actor.user_id), "actor_session": str(actor.session_id),
            "corpus_id": str(workspace), "source_id": citation_id, "vector": vector,
            "external_consent": consent,
        })
        if type(result) is not bool:
            raise DeliveryUnavailable()
        return result

    def search_workspace_vectors(self, actor, workspace, vector, document_ids):
        result = self._server_rpc("rpn_search_workspace_vectors", {
            "actor_id": str(actor.user_id), "actor_session": str(actor.session_id),
            "corpus_id": str(workspace), "vector": vector,
            "source_documents": [str(item) for item in document_ids],
        })
        try:
            return SEARCH_CITATIONS.validate_python(result)
        except ValidationError:
            raise DeliveryUnavailable() from None

    def bge_call(self, actor, workspace, operation, **params):
        function = {
            "reserve": "rpn_bge_reserve", "sources": "rpn_bge_document_sources", "store": "rpn_bge_store",
            "index_state": "rpn_bge_index_state", "remove": "rpn_bge_remove", "search": "rpn_bge_search",
        }[operation]
        result = self._server_rpc(function, {"actor_id": str(actor.user_id),
            "actor_session": str(actor.session_id), "corpus_id": str(workspace), **params})
        if operation == "search":
            try:
                return SEARCH_CITATIONS.validate_python(result)
            except ValidationError:
                raise DeliveryUnavailable() from None
        return result

    def numerical_records(self, actor, workspace, **params):
        return self._server_rpc("rpn_cloud_numerical_records", {"actor_id": str(actor.user_id),
            "actor_session": str(actor.session_id), "corpus_id": str(workspace), **params})

    def claim_graph(self, actor, workspace, operation, options):
        return self._server_rpc("rpn_cloud_claim_graph", {"actor_id": str(actor.user_id),
            "actor_session": str(actor.session_id), "corpus_id": str(workspace),
            "operation": operation, "options": options})

    def scientific_records(self, actor, workspace, operation, options):
        if operation in {"list_challenges", "challenge_gap", "screen_gap"}:
            function = "rpn_gap_challenges"
        elif operation in {"list_comparisons", "save_comparison", "review_comparison"}:
            function = "rpn_claim_comparisons"
        elif operation in {"list_syntheses", "get_synthesis", "save_synthesis", "review_synthesis", "remove_synthesis"}:
            function = "rpn_synthesis_records"
        elif operation in {"list_stress", "get_stress", "save_stress", "review_stress", "remove_stress"}:
            function = "rpn_stress_records"
        elif operation in {"list_semantic", "save_semantic", "review_semantic"}:
            function = "rpn_semantic_comparisons"
        elif operation in {"list_plans", "get_plan", "save_plan", "review_plan", "remove_plan"}:
            function = "rpn_experiment_plans"
        elif operation in {"list_reviews", "get_review", "create_review", "revise_review", "screen_paper",
                           "extract_paper", "save_review_synthesis", "remove_review"}:
            function = "rpn_literature_records"
        elif operation in {"list_workflows", "get_workflow", "create_workflow", "checkpoint_workflow",
                           "decide_workflow", "cancel_workflow"}:
            function = "rpn_research_workflows"
            operation = {"list_workflows": "list", "get_workflow": "get", "create_workflow": "create",
                         "checkpoint_workflow": "checkpoint", "decide_workflow": "decide",
                         "cancel_workflow": "cancel"}[operation]
        else:
            function = "rpn_scientific_records"
        return self._server_rpc(function, {"actor_id": str(actor.user_id),
            "actor_session": str(actor.session_id), "corpus_id": str(workspace),
            "operation": operation, "options": options})

    def scientific_reports(self, actor, workspace, operation, options):
        return self._server_rpc("rpn_scientific_reports", {"actor_id": str(actor.user_id),
            "actor_session": str(actor.session_id), "corpus_id": str(workspace),
            "operation": operation, "options": options})

    def put(self, actor, workspace, data):
        result = self._rpc("put", actor, workspace, payload=base64.b64encode(data).decode())
        try:
            return UUID(result) if result is not None else None
        except (ValueError, AttributeError, TypeError):
            raise DeliveryUnavailable() from None

    def read(self, actor, workspace, document):
        result = self._rpc("read", actor, workspace, document_id=str(document))
        if result is None:
            return None
        try:
            raw = base64.b64decode(result.replace("\n", ""), validate=True)
        except (AttributeError, ValueError):
            raise DeliveryUnavailable() from None
        if not raw.startswith(b"%PDF-") or len(raw) > self.max_pdf_bytes:
            raise DeliveryUnavailable()
        return raw

    def delete(self, actor, workspace, document):
        result = self._rpc("delete", actor, workspace, document_id=str(document))
        if type(result) is not bool:
            raise DeliveryUnavailable()
        return result

    def list_documents(self, actor, workspace):
        result = self._rpc("list", actor, workspace)
        if result is None:
            return None
        try:
            if isinstance(result, list) and len(result) <= 16:
                return [UUID(value) for value in result]
        except (ValueError, AttributeError, TypeError):
            pass
        raise DeliveryUnavailable()

    def publish_evidence(self, actor, workspace, document, manifest):
        result = self._server_rpc("rpn_publish_private_pdf_evidence", {
            "actor_id": str(actor.user_id), "actor_session": str(actor.session_id),
            "corpus_id": str(workspace), "document_id": str(document), "manifest": manifest,
        })
        if result is not None and (not isinstance(result, str) or re.fullmatch(r"[a-f0-9]{64}", result) is None):
            raise DeliveryUnavailable()
        return result

    def enqueue_ingestion(self, actor, workspace, data):
        result = self._server_rpc("rpn_enqueue_private_pdf", {
            "actor_id": str(actor.user_id), "actor_session": str(actor.session_id),
            "corpus_id": str(workspace), "payload": base64.b64encode(data).decode(),
        })
        try:
            return UUID(result) if result is not None else None
        except (ValueError, AttributeError, TypeError):
            raise DeliveryUnavailable() from None

    def claim_ingestion(self):
        return self._server_rpc("rpn_claim_private_pdf_ingestion", {})

    def finish_ingestion(self, document, lease, manifest):
        return self._server_rpc("rpn_finish_private_pdf_ingestion", {
            "target": str(document), "lease": str(lease), "evidence": manifest,
        })

    def ingestion_status(self, actor, workspace):
        return self._server_rpc("rpn_private_pdf_ingestion_status", {
            "actor_id": str(actor.user_id), "actor_session": str(actor.session_id), "corpus_id": str(workspace),
        })


def interval(raw, size):
    match = re.fullmatch(r"bytes=([0-9]{0,10})-([0-9]{0,10})", raw)
    if match is None:
        return None
    first, last = match.groups()
    if not first:
        return (max(0, size - int(last)), size - 1) if last and int(last) else None
    start, end = int(first), min(size - 1, int(last)) if last else size - 1
    return (start, end) if start <= end else None


def private_pdf_router(repository, *, browser_session=None, uploads_enabled=True, catalogue_enabled=False,
                       ingestion_enabled=False, allowed_upload_hashes=None, inline_pdf_hashes=None,
                       max_pdf_bytes=MAX_PDF_BYTES):
    """Mount only after the private PDF schema and isolated acceptance checks pass."""
    router = APIRouter(prefix="/api/cloud/workspaces/{workspace}/pdfs")
    slots = Semaphore(4)
    uploads = Semaphore(2)

    async def call(function, *args):
        try:
            await wait_for(slots.acquire(), timeout=1)
        except TimeoutError:
            raise DeliveryUnavailable() from None
        try:
            return await run_in_threadpool(function, *args)
        finally:
            slots.release()

    async def actor(request):
        if browser_session is not None:
            token = browser_session(request)
            return await call(repository.identity, token) if token else None
        scheme, _, token = request.headers.get("authorization", "").partition(" ")
        return await call(repository.identity, token) if scheme.lower() == "bearer" else None

    def empty(status):
        return Response(status_code=status, headers=NO_CACHE)

    def upload_error(status, code, detail, **context):
        return JSONResponse({"error": detail, "code": code, **context}, status_code=status, headers=NO_CACHE)

    if catalogue_enabled:
        @router.get("")
        async def list_documents(request: WebRequest, workspace: UUID):
            try:
                principal = await actor(request)
                if principal is None:
                    return empty(401)
                documents = await call(repository.list_documents, principal, workspace)
                if documents is None:
                    return empty(404)
                return JSONResponse({"documents": [str(document) for document in documents]}, headers=NO_CACHE)
            except DeliveryUnavailable:
                return empty(503)

    if ingestion_enabled:
        @router.get("/ingestion")
        async def ingestion_status(request: WebRequest, workspace: UUID):
            try:
                principal = await actor(request)
                if principal is None:
                    return empty(401)
                jobs = await call(repository.ingestion_status, principal, workspace)
                if jobs is None:
                    return empty(404)
                return JSONResponse({"jobs": jobs}, headers=NO_CACHE)
            except DeliveryUnavailable:
                return empty(503)

    @router.post("")
    async def upload(request: WebRequest, workspace: UUID):
        try:
            principal = await actor(request)
            if principal is None:
                return empty(401)
            if not uploads_enabled:
                return upload_error(403, "uploads_disabled", "PDF uploads are unavailable in this workspace.")
            if request.headers.get("content-type") != "application/pdf":
                return upload_error(415, "unsupported_type", "Select a PDF document.")
            size_limit = f"PDFs must be {max_pdf_bytes // (1024 * 1024)} MiB or smaller."
            length = request.headers.get("content-length", "")
            if length and (not length.isascii() or not length.isdecimal() or len(length) > 20):
                return upload_error(400, "invalid_content_length", "The upload has an invalid length.")
            if length and int(length) > max_pdf_bytes:
                return upload_error(413, "pdf_too_large", size_limit, max_bytes=max_pdf_bytes)
            try:
                await wait_for(uploads.acquire(), timeout=1)
            except TimeoutError:
                return empty(503)
            try:
                body = bytearray()
                async with timeout(10):
                    async for chunk in request.stream():
                        if len(body) + len(chunk) > max_pdf_bytes:
                            return upload_error(413, "pdf_too_large", size_limit, max_bytes=max_pdf_bytes)
                        body.extend(chunk)
                if not body.startswith(b"%PDF-"):
                    return upload_error(422, "invalid_pdf", "The selected file does not have a valid PDF header.")
                if allowed_upload_hashes is not None and hashlib.sha256(body).hexdigest() not in allowed_upload_hashes:
                    return upload_error(403, "pdf_not_qualified", "This deployment currently accepts only approved PDFs.")
                submit = repository.enqueue_ingestion if ingestion_enabled else repository.put
                document = await call(submit, principal, workspace, bytes(body))
            finally:
                uploads.release()
            return JSONResponse({"id": str(document)}, status_code=202 if ingestion_enabled else 201,
                                headers=NO_CACHE) if document else empty(404)
        except TimeoutError:
            return upload_error(408, "upload_timeout", "The upload timed out. Try again on a stable connection.")
        except DeliveryQuotaReached:
            return upload_error(429, "storage_quota", "An account or service storage limit was reached. Remove an unused PDF or try again later.")
        except DeliveryUnavailable:
            return upload_error(503, "storage_unavailable", "PDF storage is temporarily unavailable. Try again shortly.")

    @router.get("/{document}")
    async def download(request: WebRequest, workspace: UUID, document: UUID):
        try:
            principal = await actor(request)
            if principal is None:
                return empty(401)
            data = await call(repository.read, principal, workspace, document)
        except DeliveryUnavailable:
            return empty(503)
        if data is None:
            return empty(404)
        start, end = 0, len(data) - 1
        headers = PDF_HEADERS.copy()
        drawable_hashes = inline_pdf_hashes if inline_pdf_hashes is not None else allowed_upload_hashes
        inline = bool(drawable_hashes and hashlib.sha256(data).hexdigest() in drawable_hashes)
        headers["Content-Disposition"] = f'{"inline" if inline else "attachment"}; filename="document.pdf"'
        status = 200
        if "range" in request.headers:
            bounds = interval(request.headers["range"], len(data))
            if bounds is None:
                return Response(status_code=416, headers=headers | {"Content-Range": f"bytes */{len(data)}"})
            start, end = bounds
            headers["Content-Range"] = f"bytes {start}-{end}/{len(data)}"
            status = 206
        headers["Content-Length"] = str(end - start + 1)
        chunks = (data[offset:min(offset + 65536, end + 1)] for offset in range(start, end + 1, 65536))
        return StreamingResponse(chunks, status_code=status, media_type="application/pdf", headers=headers)

    @router.delete("/{document}")
    async def delete(request: WebRequest, workspace: UUID, document: UUID):
        try:
            principal = await actor(request)
            if principal is None:
                return empty(401)
            return empty(204 if await call(repository.delete, principal, workspace, document) else 404)
        except DeliveryUnavailable:
            return empty(503)

    return router


def staging_app():
    """Local staging entry point. The production application does not mount this router."""
    settings = [os.environ[name] for name in (
        "RPN_STAGING_SUPABASE_URL", "RPN_STAGING_SUPABASE_PUBLISHABLE_KEY", "RPN_STAGING_SUPABASE_SECRET_KEY",
    )]
    app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
    app.include_router(private_pdf_router(PrivatePdfRepository(*settings)))
    return app
