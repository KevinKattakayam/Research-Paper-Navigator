"""Exercise the backend-only PDF pilot against disposable Supabase Auth accounts."""

import getpass
import json
import os
import secrets
import sys
from contextlib import ExitStack
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request
from uuid import UUID

from fastapi import FastAPI
from fastapi.testclient import TestClient

from evaluation.staging_diagnostics import AcceptanceFailure, failure_reports, operation
from evaluation.supabase_acceptance import AuthAdmin, ORIGIN, sign_out, delete_user
from evaluation.supabase_migrations import query, token_from_file
from evaluation.supabase_staging import synthetic_pdf
from navigator.cloud_auth import SupabaseAuth
from navigator.cloud_ingestion import publish_staged_pdf
from navigator.cloud_pdf_storage import BUCKET
from navigator.cloud_workspaces import SupabaseWorkspaces
from navigator.private_pdf_delivery import PrivatePdfRepository, private_pdf_router


def require(condition, label):
    if not condition:
        raise AcceptanceFailure(label, "Hosted acceptance assertion failed.")


def direct_storage_denied(repository, bearer, workspace):
    for route in (f"object/authenticated/{BUCKET}/{workspace}/slot-4.pdf",
                  f"object/public/{BUCKET}/{workspace}/slot-4.pdf"):
        request = Request(f"{ORIGIN}/storage/v1/{route}", headers={
            "apikey": repository._key, "Authorization": bearer, "Cache-Control": "no-store",
        })
        try:
            with repository._open(request, timeout=5) as response:
                raise AcceptanceFailure("Legacy direct Storage access", "Unexpected success.", status=response.status)
        except HTTPError as error:
            error.close()
            require(error.code in (400, 401, 403, 404), "Legacy direct Storage access")


def direct_rpc_denied(repository, bearer, principal, workspace, document):
    request = Request(f"{ORIGIN}/rest/v1/rpc/rpn_private_pdf_read", headers={
        "apikey": repository._key, "Authorization": bearer, "Content-Type": "application/json",
    }, data=json.dumps({
        "actor_id": str(principal.user_id), "actor_session": str(principal.session_id),
        "corpus_id": str(workspace), "document_id": document,
    }).encode())
    try:
        with repository._open(request, timeout=5) as response:
            raise AcceptanceFailure("Direct byte RPC access", "Unexpected success.", status=response.status)
    except HTTPError as error:
        error.close()
        require(error.code in (401, 403, 404), "Direct byte RPC access")


def run(key, secret, sql, *, interpreter=None):
    repo = PrivatePdfRepository(ORIGIN, key, secret)
    app = FastAPI()
    app.include_router(private_pdf_router(repo))
    admin, auth, workspaces = AuthAdmin(secret), SupabaseAuth(ORIGIN, key), SupabaseWorkspaces(ORIGIN, key)
    with ExitStack() as stack:
        sessions = []
        for _ in range(2):
            email = f"rpn-private-pdf-{secrets.token_hex(12)}@example.com"
            password = secrets.token_urlsafe(32)
            with operation("Provision disposable Auth user"):
                user = admin.create(email, password)
                stack.callback(delete_user, admin, user)
                session = [auth.sign_in(email, password)]
                if session[0].user_id != user:
                    raise AcceptanceFailure("Hosted sign-in", "Identity did not match the created test account.")
                stack.callback(lambda holder=session: sign_out(auth, holder) if holder else None)
                sessions.append(session)
        owner, other = (session[0].access_token for session in sessions)
        owner_headers = {"Authorization": f"Bearer {owner}"}
        other_headers = {"Authorization": f"Bearer {other}"}
        with operation("Create persistent workspace"):
            workspace = workspaces.create(owner, "Backend-only PDF acceptance fixture").id
        base = f"/api/cloud/workspaces/{workspace}/pdfs"
        fixture = synthetic_pdf()
        with TestClient(app) as browser:
            with operation("Owner upload and range viewing"):
                created = browser.post(base, headers=owner_headers | {"Content-Type": "application/pdf"}, content=fixture)
                if created.status_code != 201:
                    raise AcceptanceFailure("Owner upload", "Application rejected the fixture.", status=created.status_code)
                url = f"{base}/{created.json()['id']}"
                complete = browser.get(url, headers=owner_headers)
                require(complete.status_code == 200 and complete.content == fixture
                        and complete.headers["Cache-Control"] == "private, no-store", "Exact PDF download")
                partial = browser.get(url, headers=owner_headers | {"Range": "bytes=0-4"})
                require(partial.status_code == 206 and partial.content == b"%PDF-", "PDF reader byte range")
            if interpreter is not None:
                with operation("Confined PDFium extraction and hosted evidence publication"):
                    principal = repo.identity(owner)
                    require(principal is not None, "Owner identity for evidence publication")
                    document = UUID(created.json()["id"])
                    paper = publish_staged_pdf(repo, principal, workspace, document, interpreter=interpreter)
                    require(paper is not None, "Evidence source bound to PDF")
                    require(repo.list_documents(principal, workspace) == [document], "Private PDF catalogue")
                    citation = f"{paper}.100.1"
                    result = workspaces.citation(owner, workspace, citation)
                    require(result is not None and result.page == 1 and result.quote == "RPN staging fixture",
                            "Exact hosted citation lookup")
                    require(workspaces.citation(other, workspace, citation) is None, "Cross-account citation denial")
            require(browser.get(url).status_code == 401, "Anonymous application access")
            require(browser.get(url, headers=other_headers).status_code == 404, "Cross-account application access")
            with operation("Direct Storage bypass probes"):
                direct_storage_denied(repo, owner_headers["Authorization"], workspace)
                principal = repo.identity(owner)
                require(principal is not None, "Verify live owner session before direct RPC probe")
                direct_rpc_denied(repo, owner_headers["Authorization"], principal, workspace, created.json()["id"])
            require(browser.delete(url, headers=owner_headers).status_code == 204, "Initial application deletion")
            require(browser.get(url, headers=owner_headers).status_code == 404, "Previously obtained application URL")
            require(browser.delete(url, headers=owner_headers).status_code == 204, "Repeated application deletion")
            if interpreter is not None:
                require(workspaces.citation(owner, workspace, citation) is None, "Deleted citation no longer resolves")
            require(workspaces.delete(owner, workspace), "Workspace and tombstone cleanup")
            revocation_workspace = workspaces.create(owner, "Backend-only PDF revocation fixture").id
            revocation_base = f"/api/cloud/workspaces/{revocation_workspace}/pdfs"
            still_live = browser.post(revocation_base, headers=owner_headers | {"Content-Type": "application/pdf"}, content=fixture)
            require(still_live.status_code == 201, "Prepare a live PDF for session revocation")
            revocation_url = f"{revocation_base}/{still_live.json()['id']}"
            require(browser.get(revocation_url, headers=owner_headers).content == fixture, "PDF before revocation")
            sign_out(auth, sessions[0])
            sessions[0].clear()
            require(browser.get(revocation_url, headers=owner_headers).status_code in (401, 404),
                    "Live PDF access after session revocation")
    rows = sql(f"""
select not exists (select 1 from rpn_cloud.workspaces where id in ('{workspace}', '{revocation_workspace}'))
   and not exists (select 1 from rpn_cloud.private_pdfs where workspace_id in ('{workspace}', '{revocation_workspace}')) as cleaned;
""", read_only=True)
    require(rows == [{"cleaned": True}], "Account and PDF cleanup postflight")
    print("Hosted backend PDF delivery, exact bytes, range, authorization, deletion and cleanup passed.")


def main():
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        raise SystemExit("Run in your terminal for hidden key prompts.")
    try:
        token = token_from_file()

        def sql(body, *, read_only):
            return query(token, body, read_only=read_only)

        with operation("Backend PDF proposal preflight"):
            rows = sql("""
select to_regclass('rpn_cloud.private_pdfs') is not null
   and to_regprocedure('public.rpn_private_pdf_read(uuid,uuid,uuid,uuid)') is not null
   and exists (select 1 from pg_policies where schemaname='storage' and tablename='objects'
               and policyname='rpn_staging_backend_only' and permissive='RESTRICTIVE') as backend_pdf_ready;
""", read_only=True)
            require(rows == [{"backend_pdf_ready": True}], "Backend PDF schema and policy readiness")
        key = getpass.getpass("Staging publishable key: ").strip()
        secret = getpass.getpass("Temporary staging backend key: ").strip()
        worker = os.environ.get("RPN_STAGING_PDFIUM_INTERPRETER")
        run(key, secret, sql, interpreter=Path(worker) if worker else None)
    except Exception as error:
        raise SystemExit("\n".join(failure_reports(error)) or f"Hosted acceptance stopped ({type(error).__name__}).") from None


if __name__ == "__main__":
    main()
