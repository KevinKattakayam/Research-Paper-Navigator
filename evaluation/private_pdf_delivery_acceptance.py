"""Exercise the backend-only PDF pilot against disposable Supabase Auth accounts."""

import argparse
import getpass
import hashlib
import json
import os
import re
import secrets
import sys
from contextlib import ExitStack
from pathlib import Path
from time import monotonic, sleep
from urllib.error import HTTPError
from urllib.request import Request
from uuid import UUID

import httpx2
from fastapi import FastAPI
from fastapi.testclient import TestClient

from evaluation.staging_diagnostics import AcceptanceFailure, failure_reports, operation
from evaluation.supabase_acceptance import AuthAdmin, ORIGIN, sign_out, delete_user
from evaluation.supabase_migrations import query, token_from_file
from evaluation.supabase_staging import synthetic_pdf
from navigator.cloud_auth import SupabaseAuth
from navigator.cloud_ingestion import publish_staged_pdf
from navigator.cloud_web import create_cloud_app
from navigator.cloud_pdf_storage import BUCKET
from navigator.cloud_workspaces import SupabaseWorkspaces
from navigator.private_pdf_delivery import PrivatePdfRepository, private_pdf_router


def require(condition, label):
    if not condition:
        raise AcceptanceFailure(label, "Hosted acceptance assertion failed.")


def disposable_render_origin(value):
    if re.fullmatch(r"https://rpn-cloud-staging-[a-z0-9][a-z0-9-]{0,42}\.onrender\.com", value) is None:
        raise argparse.ArgumentTypeError("Use the exact HTTPS origin of a disposable rpn-cloud-staging service.")
    return value


def _web_sign_in(client, origin, account):
    email, password = account
    login = client.post("/api/cloud/sign-in", json={"email": email, "password": password},
                        headers={"Origin": origin})
    require(login.status_code == 200, "Browser session sign-in")
    client.headers.update({"Origin": origin, "X-RPN-CSRF": login.json()["csrf"]})


def web_pipeline(auth, workspaces, repo, accounts, fixture, interpreter, render_origin=None, *, restart=None,
                 hardened=False, saved_reports=False, qualified=False):
    origin = render_origin or "https://localhost"
    if restart is not None and render_origin is None:
        raise ValueError("A hosted restart requires a disposable Render origin.")
    digest = hashlib.sha256(fixture).hexdigest()
    with ExitStack() as clients:
        if render_origin:
            owner, other = (
                clients.enter_context(httpx2.Client(base_url=origin, follow_redirects=False,
                                                  trust_env=False, timeout=15)) for _ in range(2)
            )
            ready = owner.get("/readyz")
            require(ready.status_code == 200 and ready.json() == {"status": "ready"}, "Render staging readiness")
        else:
            app = create_cloud_app(auth, workspaces, repo, origin=origin, lexical_enabled=True,
                                   ingestion_enabled=True, allowed_upload_hashes={digest}, preview_interpreter=interpreter)
            observer = create_cloud_app(auth, workspaces, repo, origin=origin, preview_interpreter=interpreter)
            owner = clients.enter_context(TestClient(app, base_url=origin))
            other = clients.enter_context(TestClient(observer, base_url=origin))
        for browser, account in zip((owner, other), accounts, strict=True):
            _web_sign_in(browser, origin, account)
        if qualified:
            capabilities = owner.get("/api/cloud/capabilities")
            require(capabilities.status_code == 200 and capabilities.json().get("pdf_upload") == {
                "max_bytes": 10 * 1024 * 1024, "max_pages": 24, "approved_files_only": False,
            }, "Qualified PDF profile")
        if hardened:
            oversized = owner.post("/api/cloud/workspaces", content=b" " * 8193,
                                   headers={"Content-Type": "application/json"})
            require(oversized.status_code == 413, "Hosted authenticated JSON body limit")
        response = owner.post("/api/cloud/workspaces", json={"title": "Durable pipeline acceptance fixture"})
        require(response.status_code == 201, "Persistent web workspace creation")
        workspace = UUID(response.json()["id"])
        base = f"/api/cloud/workspaces/{workspace}"
        pdf_headers = {"Content-Type": "application/pdf"}
        require(other.get(f"{base}/pdfs").status_code == 404, "Cross-account PDF catalogue denied")
        if not qualified:
            require(owner.post(f"{base}/pdfs", content=fixture + b"\n", headers=pdf_headers).status_code == 403,
                    "Unapproved fixture denied")
        first = owner.post(f"{base}/pdfs", content=fixture, headers=pdf_headers)
        require(first.status_code == 202, "Approved fixture queued")
        document = UUID(first.json()["id"])
        again = owner.post(f"{base}/pdfs", content=fixture, headers=pdf_headers)
        require(again.status_code == 202 and again.json() == {"id": str(document)}, "Duplicate fixture reused")
        url = f"{base}/pdfs/{document}"
        pdf = owner.get(url)
        require(pdf.status_code == 200 and pdf.content == fixture and pdf.headers.get("cache-control") == "private, no-store",
                "Application PDF delivers exact bytes with no-store")
        partial = owner.get(url, headers={"Range": "bytes=0-4"})
        require(partial.status_code == 206 and partial.content == b"%PDF-", "Application PDF byte range")
        if hardened:
            require(partial.headers.get("cross-origin-resource-policy") == "same-origin",
                    "Hosted PDF same-origin resource policy")
            require(partial.headers.get("content-disposition") == 'inline; filename="document.pdf"',
                    "Reviewed startup fixture remains available inline")
        require(other.get(url).status_code == 404, "Cross-account application PDF denied")
        if render_origin:
            with httpx2.Client(base_url=origin, follow_redirects=False, trust_env=False, timeout=15) as anonymous:
                require(anonymous.get(url).status_code == 401, "Anonymous application PDF denied")
        deadline = monotonic() + 35
        while True:
            response = owner.get(f"{base}/pdfs/ingestion")
            require(response.status_code == 200, "Private ingestion status")
            job = next((job for job in response.json()["jobs"] if job["document"] == str(document)), None)
            require(job is not None and job["state"] != "failed", "Durable ingestion completed")
            if job["state"] == "ready":
                break
            require(monotonic() < deadline, "Durable ingestion completed before the timeout")
            sleep(1)
        path = f"{base}/evidence-search"
        evidence = owner.post(path, json={"query": "staging fixture"})
        require(evidence.status_code == 200 and len(evidence.json()) == 1, "Indexed evidence search")
        item = evidence.json()[0]
        require(item["quote"] == "RPN staging fixture" and item["document_id"] == str(document),
                "Exact evidence and document binding")
        preview = f"{base}/pdfs/{document}/citations/{item['id']}/preview"
        highlight = owner.get(preview)
        require(highlight.status_code == 200 and highlight.content.startswith(b"\x89PNG\r\n\x1a\n"),
                "Confined exact citation preview")
        require(other.get(preview).status_code == 404, "Cross-account preview denied")
        if qualified:
            page = owner.get(f"{url}/pages/1/preview")
            require(page.status_code == 200 and page.content.startswith(b"\x89PNG\r\n\x1a\n"),
                    "Original page renders in the integrated reader")
            second_pdf = synthetic_pdf(label="Replication staging fixture", padding_bytes=2_100_000)
            response = owner.post(f"{base}/pdfs", content=second_pdf, headers=pdf_headers)
            if response.status_code != 202:
                raise AcceptanceFailure("Qualified PDF upload", "Application rejected the generated PDF above 2 MiB.",
                                        status=response.status_code)
            second = UUID(response.json()["id"])
            deadline = monotonic() + 45
            while True:
                response = owner.get(f"{base}/pdfs/ingestion")
                require(response.status_code == 200, "Second PDF ingestion status")
                job = next((row for row in response.json()["jobs"] if row["document"] == str(second)), None)
                require(job is not None and job["state"] != "failed", "Second PDF ingestion succeeded")
                if job["state"] == "ready":
                    break
                require(monotonic() < deadline, "Second PDF ingestion finished within the deadline")
                sleep(1)
            response = owner.post(path, json={"query": "staging fixture"})
            require(response.status_code == 200 and {row["document_id"] for row in response.json()} ==
                    {str(document), str(second)}, "Multi-paper retrieval resolves both originals")
            second_url = f"{base}/pdfs/{second}"
            original = owner.get(second_url)
            require(original.status_code == 200 and original.content == second_pdf
                    and original.headers.get("content-disposition") == 'attachment; filename="document.pdf"',
                    "Second PDF bytes preserved with download-only delivery")
            require(other.get(second_url).status_code == 404, "Second PDF denied across accounts")
            require(owner.delete(second_url).status_code == 204 and owner.get(second_url).status_code == 404,
                    "Second PDF access revoked after deletion")
        report_url = None
        if saved_reports:
            collection = f"{base}/evidence-reports"
            report_fields = {"title": "Durable evidence acceptance fixture", "query": "staging fixture"}
            require(other.post(collection, json=report_fields).status_code == 404, "Cross-account report creation denied")
            created_report = owner.post(collection, json=report_fields)
            require(created_report.status_code == 201, "Evidence report saved")
            report_url = f"{collection}/{UUID(created_report.json()['id'])}"
            saved = owner.get(report_url)
            require(saved.status_code == 200 and saved.json()["evidence"] == [item],
                    "Saved report resolves exact evidence")
            require(other.get(report_url).status_code == 404, "Cross-account report retrieval denied")
            require(other.delete(report_url).status_code == 404, "Cross-account report deletion denied")
        if restart is not None:
            restart()
            deadline = monotonic() + 120
            while monotonic() < deadline:
                try:
                    if owner.get(url, timeout=5).status_code == 401:
                        break
                except httpx2.TransportError:
                    pass
                sleep(3)
            else:
                raise AcceptanceFailure("Render restart", "The replacement instance did not invalidate the old session.")
            require(owner.get("/readyz").status_code == 200, "Render readiness after restart")
            for browser, account in zip((owner, other), accounts, strict=True):
                _web_sign_in(browser, origin, account)
            listed = owner.get("/api/cloud/workspaces")
            require(listed.status_code == 200 and any(row["id"] == str(workspace) for row in listed.json()),
                    "Workspace persisted across Render restart")
            after = owner.get(url, headers={"Range": "bytes=0-4"})
            require(after.status_code == 206 and after.content == b"%PDF-", "PDF persisted across Render restart")
            evidence_after = owner.post(path, json={"query": "staging fixture"})
            require(evidence_after.status_code == 200 and evidence_after.json() == evidence.json(),
                    "Exact evidence persisted across Render restart")
            require(other.get(preview).status_code == 404, "Cross-account access denied after restart")
            if report_url:
                saved_after_restart = owner.get(report_url)
                require(saved_after_restart.status_code == 200 and saved_after_restart.json()["evidence"] == [item],
                        "Saved report persisted across Render restart")
        require(owner.delete(f"{base}/pdfs/{document}").status_code == 204, "Delete indexed PDF")
        require(owner.get(url).status_code == 404, "Previously obtained application PDF URL denied")
        require(owner.get(preview).status_code == 404 and owner.post(path, json={"query": "staging fixture"}).json() == [],
                "Deleted evidence and highlights are inaccessible")
        if report_url:
            report = owner.get(report_url)
            require(report.status_code == 200 and report.json()["source_count"] == 1 and report.json()["evidence"] == [],
                    "Saved report unlinks deleted source")
            require(owner.delete(report_url).status_code == 204, "Saved report cleanup")
        require(owner.delete(base).status_code == 204, "Pipeline workspace cleanup")
        for browser in (owner, other):
            require(browser.post("/api/cloud/sign-out").status_code == 204, "Web session logout")
    return workspace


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


def cleanup_fixture_workspaces(auth, workspaces, repo, user, email, password):
    with operation("Remove remaining disposable workspaces and PDFs"):
        session = auth.sign_in(email, password)
        try:
            require(session.user_id == user, "Disposable cleanup session identity")
            principal = repo.identity(session.access_token)
            require(principal is not None, "Disposable cleanup PDF identity")
            for workspace in workspaces.list(session.access_token):
                documents = repo.list_documents(principal, workspace.id)
                require(documents is not None, "Disposable cleanup PDF catalogue")
                for document in documents:
                    require(repo.delete(principal, workspace.id, document), "Remove remaining disposable PDF")
                require(workspaces.delete(session.access_token, workspace.id), "Remove remaining disposable workspace")
        finally:
            sign_out(auth, [session])


def run(key, secret, sql, *, interpreter=None, render_origin=None, restart=None, hardened=False, saved_reports=False,
        qualified=False):
    repo = PrivatePdfRepository(ORIGIN, key, secret)
    app = FastAPI()
    app.include_router(private_pdf_router(repo))
    admin, auth, workspaces = AuthAdmin(secret), SupabaseAuth(ORIGIN, key), SupabaseWorkspaces(ORIGIN, key)
    with ExitStack() as stack:
        sessions = []
        accounts = []
        for _ in range(2):
            email = f"rpn-private-pdf-{secrets.token_hex(12)}@example.com"
            password = secrets.token_urlsafe(32)
            with operation("Provision disposable Auth user"):
                user = admin.create(email, password)
                stack.callback(delete_user, admin, user)
                session = [auth.sign_in(email, password)]
                if session[0].user_id != user:
                    raise AcceptanceFailure("Hosted sign-in", "Identity did not match the created test account.")
                if render_origin or interpreter:
                    stack.callback(cleanup_fixture_workspaces, auth, workspaces, repo, user, email, password)
                stack.callback(lambda holder=session: sign_out(auth, holder) if holder else None)
                sessions.append(session)
                accounts.append((email, password))
        owner, other = (session[0].access_token for session in sessions)
        owner_headers = {"Authorization": f"Bearer {owner}"}
        other_headers = {"Authorization": f"Bearer {other}"}
        with operation("Create persistent workspace"):
            workspace = workspaces.create(owner, "Backend-only PDF acceptance fixture").id
        base = f"/api/cloud/workspaces/{workspace}/pdfs"
        fixture = synthetic_pdf()
        pipeline_workspace = None
        if render_origin or interpreter:
            pipeline_workspace = web_pipeline(auth, workspaces, repo, accounts, fixture, interpreter, render_origin,
                                              restart=restart, hardened=hardened, saved_reports=saved_reports,
                                              qualified=qualified)
        with TestClient(app) as browser:
            with operation("Owner upload and range viewing"):
                created = browser.post(base, headers=owner_headers | {"Content-Type": "application/pdf"}, content=fixture)
                if created.status_code != 201:
                    raise AcceptanceFailure("Owner upload", "Application rejected the fixture.", status=created.status_code)
                url = f"{base}/{created.json()['id']}"
                complete = browser.get(url, headers=owner_headers)
                if complete.status_code != 200:
                    raise AcceptanceFailure("Exact PDF download", "Application did not return the fixture.",
                                            status=complete.status_code)
                require(complete.content == fixture, "Exact PDF download byte equality")
                require(complete.headers.get("Cache-Control") == "private, no-store", "Exact PDF download cache policy")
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
    if pipeline_workspace is not None:
        rows = sql(f"""
select not exists (select 1 from rpn_cloud.private_pdf_jobs where workspace_id = '{pipeline_workspace}') as cleaned;
""", read_only=True)
        require(rows == [{"cleaned": True}], "Durable pipeline cleanup postflight")
        print("Hosted Auth, durable fixture ingestion, exact searchable evidence and citation preview passed.")
        if restart is not None:
            print("Render restart preserved workspace, PDF and exact evidence with fresh sign-in and isolation.")
        if saved_reports:
            print("Saved evidence reports passed exact citation, isolation and source deletion checks.")
    print("Hosted backend PDF delivery, exact bytes, range, authorization, deletion and cleanup passed.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--render-origin", type=disposable_render_origin)
    parser.add_argument("--hardened", action="store_true", help="Require the bounded cloud request and PDF headers.")
    parser.add_argument("--saved-reports", action="store_true", help="Check saved evidence reports and isolation.")
    parser.add_argument("--qualified", action="store_true", help="Check the hosted 10 MiB profile with two generated PDFs.")
    options = parser.parse_args()
    if options.qualified and not options.render_origin:
        parser.error("--qualified requires --render-origin")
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
        run(key, secret, sql, interpreter=Path(worker) if worker else None, render_origin=options.render_origin,
            hardened=options.hardened, saved_reports=options.saved_reports, qualified=options.qualified)
    except Exception as error:
        raise SystemExit("\n".join(failure_reports(error)) or f"Hosted acceptance stopped ({type(error).__name__}).") from None


if __name__ == "__main__":
    main()
