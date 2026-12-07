"""Opt-in server-side client for the persistent Supabase workspace catalogue."""

import json
import re
from base64 import urlsafe_b64decode
from binascii import Error as Base64Error
from datetime import datetime
from typing import Annotated, Literal
from urllib.error import HTTPError, URLError
from http.client import HTTPException
from urllib.request import ProxyHandler, Request, build_opener
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from navigator.cloud_errors import http_diagnostic, with_http_diagnostic
from navigator.providers import NoRedirect

PROJECT_ORIGIN = re.compile(r"https://[a-z0-9]{20}\.supabase\.co", re.ASCII)
JWT = re.compile(r"[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+", re.ASCII)
MAX_RESPONSE = 16 * 1024
MAX_CORPUS_RESPONSE = 256 * 1024
CITATION_ID = re.compile(r"[a-f0-9]{64}\.[0-9]{1,6}\.[1-9][0-9]{0,4}")
Theme = Literal["system", "light", "dark"]
Provenance = Literal["authored_fixture", "server_verified", "client_extracted"]


class WorkspaceUnavailable(RuntimeError):
    pass


class WorkspaceSessionRequired(PermissionError):
    pass


class WorkspaceQuotaReached(ValueError):
    pass


class WorkspaceNotEmpty(ValueError):
    pass


class CloudWorkspace(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    title: str = Field(min_length=1, max_length=100)
    theme: Theme
    created_at: datetime


class CloudPaper(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^[a-f0-9]{64}$")
    filename: str
    title: str | None
    authors: str | None
    doi: str | None
    page_count: int = Field(ge=1, le=250)
    provenance: Provenance
    created_at: datetime


class ResearchPaper(CloudPaper):
    document_id: UUID | None


class CloudCitation(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    id: str = Field(pattern=r"^[a-f0-9]{64}\.[0-9]{1,6}\.[1-9][0-9]{0,4}$")
    paper_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    page: int = Field(ge=1, le=250)
    bbox: tuple[float, float, float, float]
    section: str | None
    kind: Literal["text", "heading", "figure_caption", "table_caption"]
    quote: str = Field(min_length=1, max_length=16000)
    provenance: Provenance


PAPERS = TypeAdapter(Annotated[list[CloudPaper], Field(max_length=25)])
RESEARCH_PAPERS = TypeAdapter(Annotated[list[ResearchPaper], Field(max_length=25)])
CITATIONS = TypeAdapter(Annotated[list[CloudCitation], Field(max_length=1)])


class SearchCitation(CloudCitation):
    document_id: UUID | None


class EvidenceReportSummary(BaseModel):
    id: UUID
    title: str = Field(min_length=1, max_length=100)
    query: str = Field(min_length=1, max_length=300)
    source_count: int = Field(ge=1, le=8)
    created_at: datetime


class EvidenceReport(EvidenceReportSummary):
    evidence: list[SearchCitation] = Field(max_length=8)


EVIDENCE_REPORTS = TypeAdapter(Annotated[list[EvidenceReportSummary], Field(max_length=12)])
EVIDENCE_REPORT = TypeAdapter(EvidenceReport | None)
CREATED_REPORT = TypeAdapter(UUID | None)
SEARCH_CITATIONS = TypeAdapter(Annotated[list[SearchCitation], Field(max_length=12)])
REPORTING_SOURCES = TypeAdapter(Annotated[list[SearchCitation], Field(max_length=241)])
TABLE_PAGE_SOURCES = TypeAdapter(Annotated[list[SearchCitation], Field(max_length=500)])
TABLE_CONTEXT_SOURCES = TypeAdapter(Annotated[list[SearchCitation], Field(max_length=160)])
WORKSPACES = TypeAdapter(Annotated[list[CloudWorkspace], Field(max_length=3)])


def _user_jwt(token, *, subject=None):
    if not isinstance(token, str) or len(token) > 8192 or not JWT.fullmatch(token):
        return False
    claims = token.split(".")[1]
    try:
        data = json.loads(urlsafe_b64decode(claims + "=" * (-len(claims) % 4)))
    except (ValueError, UnicodeError, Base64Error):
        return False
    # This rejects service/admin-shaped credentials before transport. The Data API verifies the JWT signature.
    return (
        isinstance(data, dict) and data.get("role") == "authenticated"
        and data.get("is_anonymous") is not True
        and (subject is None or data.get("sub") == str(subject))
    )


class SupabaseProject:
    """Canonical, redirect-free Supabase connection using a publishable key."""

    def __init__(self, project_origin, publishable_key, *, open_response=None):
        if not PROJECT_ORIGIN.fullmatch(project_origin):
            raise ValueError("Use the canonical Supabase project HTTPS origin.")
        if not re.fullmatch(r"sb_publishable_[A-Za-z0-9_-]{12,}", publishable_key):
            raise ValueError("Use a Supabase publishable key.")
        self._origin = project_origin
        self._key = publishable_key
        self._open = open_response or build_opener(ProxyHandler({}), NoRedirect()).open


class SupabaseWorkspaces(SupabaseProject):
    """One user access token per call, with ownership enforced by PostgreSQL RLS."""

    def _call(self, function, access_token, payload, *, limit=MAX_RESPONSE):
        if not _user_jwt(access_token):
            raise WorkspaceSessionRequired("Sign in to use persistent workspaces.")
        request = Request(f"{self._origin}/rest/v1/rpc/{function}", data=json.dumps(payload).encode(),
                          headers={"apikey": self._key, "Authorization": f"Bearer {access_token}",
                                   "Content-Type": "application/json", "Accept": "application/json"})
        try:
            with self._open(request, timeout=5) as response:
                body = response.read(limit + 1)
        except HTTPError as error:
            with error:
                code = error.code
                data = error.read(2048)
                diagnostic = http_diagnostic(error, body=data)
            if code in (401, 403):
                raise with_http_diagnostic(WorkspaceSessionRequired("Sign in again to use persistent workspaces."), diagnostic) from None
            if code in (400, 409):
                try:
                    detail = json.loads(data)
                except (ValueError, UnicodeError):
                    detail = None
                if isinstance(detail, dict):
                    if detail.get("code") == "P0001":
                        if function == "rpn_create_workspace" and detail.get("message") == "Workspace quota reached.":
                            raise WorkspaceQuotaReached("The three-workspace limit has been reached.") from None
                        if function == "rpn_save_evidence_report" and detail.get("message") == "Evidence report quota reached.":
                            raise WorkspaceQuotaReached("This workspace already has twelve saved evidence reports.") from None
                    if function == "rpn_delete_workspace" and detail.get("code") == "23503":
                        raise WorkspaceNotEmpty("Export this workspace and remove its source records before deleting it.") from None
            raise with_http_diagnostic(WorkspaceUnavailable("Persistent workspace storage is unavailable."), diagnostic) from None
        except (OSError, URLError, HTTPException):
            raise WorkspaceUnavailable("Persistent workspace storage is unavailable.") from None
        if len(body) > limit:
            raise WorkspaceUnavailable("Persistent workspace storage returned an oversized response.")
        return body

    def _rows(self, function, token, payload, *, adapter=WORKSPACES, limit=MAX_RESPONSE):
        try:
            return adapter.validate_json(self._call(function, token, payload, limit=limit))
        except ValidationError:
            raise WorkspaceUnavailable("Persistent workspace storage returned invalid data.") from None

    def list(self, token):
        return self._rows("rpn_list_workspaces", token, {})

    def active_web_session(self, token):
        result = self._call("rpn_current_workspace_session_active", token, {}, limit=64).strip()
        if result not in {b"true", b"false"}:
            raise WorkspaceUnavailable("The current session could not be verified.")
        return result == b"true"

    def ensure_personal_workspace(self, token):
        result = self._call("rpn_ensure_personal_workspace", token, {})
        if result.strip() != b"true":
            raise WorkspaceUnavailable("Personal workspace setup could not be confirmed.")

    def save_report(self, token, workspace, title, query):
        return self._rows("rpn_save_evidence_report", token, {
            "corpus_id": str(workspace), "report_title": _title(title), "query_text": query.strip(),
        }, adapter=CREATED_REPORT)

    def reports(self, token, workspace):
        return self._rows("rpn_list_evidence_reports", token, {"corpus_id": str(workspace)}, adapter=EVIDENCE_REPORTS)

    def report(self, token, workspace, report):
        return self._rows("rpn_get_evidence_report", token, {
            "corpus_id": str(workspace), "target_id": str(report),
        }, adapter=EVIDENCE_REPORT, limit=MAX_CORPUS_RESPONSE)

    def delete_report(self, token, workspace, report):
        result = self._call("rpn_delete_evidence_report", token, {
            "corpus_id": str(workspace), "target_id": str(report),
        }).strip()
        if result not in (b"true", b"false"):
            raise WorkspaceUnavailable("Persistent storage did not confirm report deletion.")
        return result == b"true"

    def create(self, token, title):
        rows = self._rows("rpn_create_workspace", token, {"workspace_title": _title(title)})
        if len(rows) != 1:
            raise WorkspaceUnavailable("Persistent workspace storage did not confirm creation.")
        return rows[0]

    def update(self, token, workspace_id: UUID, title, theme: Theme):
        if theme not in ("system", "light", "dark"):
            raise ValueError("Choose system, light or dark theme.")
        rows = self._rows("rpn_update_workspace", token, {"workspace_id": str(workspace_id),
                          "workspace_title": _title(title), "workspace_theme": theme})
        if len(rows) > 1:
            raise WorkspaceUnavailable("Persistent workspace storage returned invalid data.")
        return rows[0] if rows else None

    def delete(self, token, workspace_id: UUID):
        result = self._call("rpn_delete_workspace", token, {"workspace_id": str(workspace_id)})
        if result.strip() not in (b"true", b"false"):
            raise WorkspaceUnavailable("Persistent workspace storage did not confirm deletion.")
        return result.strip() == b"true"

    def papers(self, token, workspace_id: UUID, *, offset=0):
        if type(offset) is not int or not 0 <= offset <= 1000:
            raise ValueError("Paper catalogue offset is outside the supported range.")
        return self._rows("rpn_list_papers", token, {"corpus_id": str(workspace_id), "page_offset": offset},
                          adapter=PAPERS, limit=MAX_CORPUS_RESPONSE)

    def research_papers(self, token, workspace_id):
        return self._rows("rpn_cloud_research_catalogue", token, {"corpus_id": str(workspace_id)},
                          adapter=RESEARCH_PAPERS, limit=MAX_CORPUS_RESPONSE)

    def reporting_sources(self, token, workspace_id, paper_id):
        return self._rows("rpn_cloud_reporting_sources", token, {"corpus_id": str(workspace_id), "source_id": paper_id},
                          adapter=REPORTING_SOURCES, limit=512 * 1024)

    def table_page(self, token, workspace_id, paper_id, page):
        if not isinstance(paper_id, str) or not re.fullmatch(r"[a-f0-9]{64}", paper_id):
            raise ValueError("Select a verified paper.")
        if type(page) is not int or not 1 <= page <= 24:
            raise ValueError("Select a PDF page between 1 and 24.")
        return self._rows("rpn_cloud_table_page", token, {"corpus_id": str(workspace_id),
                          "source_id": paper_id, "pdf_page": page}, adapter=TABLE_PAGE_SOURCES,
                          limit=512 * 1024)

    def table_context(self, token, workspace_id, paper_id):
        if not isinstance(paper_id, str) or not re.fullmatch(r"[a-f0-9]{64}", paper_id):
            raise ValueError("Select a verified paper.")
        return self._rows("rpn_cloud_table_context", token, {"corpus_id": str(workspace_id),
                          "source_id": paper_id}, adapter=TABLE_CONTEXT_SOURCES, limit=256 * 1024)

    def search_selected_evidence(self, token, workspace_id, query, document_ids):
        return self._rows("rpn_search_selected_evidence", token, {"corpus_id": str(workspace_id),
                          "query_text": query, "source_ids": [str(item) for item in document_ids]},
                          adapter=SEARCH_CITATIONS, limit=MAX_CORPUS_RESPONSE)

    def passage_context(self, token, workspace_id, anchors, document_ids):
        return self._rows("rpn_cloud_passage_context", token, {"corpus_id": str(workspace_id),
                          "anchors": anchors, "source_ids": [str(item) for item in document_ids]},
                          adapter=SEARCH_CITATIONS, limit=MAX_CORPUS_RESPONSE)

    def novelty_evidence(self, token, workspace_id, document_ids):
        return self._rows("rpn_cloud_novelty_evidence", token, {"corpus_id": str(workspace_id),
                          "source_ids": [str(item) for item in document_ids]},
                          adapter=SEARCH_CITATIONS, limit=MAX_CORPUS_RESPONSE)

    def search_evidence(self, token, workspace_id: UUID, query):
        if not isinstance(query, str) or not 1 <= len(query.strip()) <= 300:
            raise ValueError("Enter a search of 1 to 300 characters.")
        return self._rows("rpn_search_workspace_evidence", token, {"corpus_id": str(workspace_id),
                          "query_text": query.strip(), "result_limit": 8}, adapter=SEARCH_CITATIONS,
                          limit=MAX_CORPUS_RESPONSE)

    def citation(self, token, workspace_id: UUID, citation_id: str):
        if not isinstance(citation_id, str) or not CITATION_ID.fullmatch(citation_id):
            raise ValueError("Use a valid exact citation identifier.")
        rows = self._rows("rpn_read_citation", token, {"corpus_id": str(workspace_id), "citation_id": citation_id},
                          adapter=CITATIONS, limit=MAX_CORPUS_RESPONSE)
        if not rows:
            return None
        row = rows[0]
        if row.id != citation_id or row.paper_id != citation_id.split(".", 1)[0]:
            raise WorkspaceUnavailable("Persistent workspace storage did not return the requested citation.")
        return row


def _title(title):
    if not isinstance(title, str) or not 1 <= len(title := title.strip()) <= 100:
        raise ValueError("Use a workspace title of 1 to 100 characters.")
    return title
