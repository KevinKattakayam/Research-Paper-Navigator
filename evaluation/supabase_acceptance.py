"""Run the hosted Supabase acceptance checks with disposable Auth users and generated data."""

import getpass
import json
import re
import secrets
import sys
from functools import partial
from contextlib import ExitStack
from datetime import datetime, timezone
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener
from uuid import UUID

from evaluation.staging_diagnostics import AcceptanceFailure, failure_reports, operation
from evaluation.supabase_migrations import (
    PRESENT, PROJECT, VERSIONS, NoRedirect, StagingError, migrate, migration_state, query, token_from_file,
)
from evaluation.supabase_staging import synthetic_pdf, verify_storage
from navigator.cloud_errors import http_diagnostic
from navigator.cloud_auth import SupabaseAuth
from navigator.cloud_pdf_storage import BUCKET, MAX_PDF_BYTES, PdfStorageError, SupabaseStagingPdfs
from navigator.cloud_workspaces import SupabaseWorkspaces

ORIGIN = f"https://{PROJECT}.supabase.co"
PAPER = "a" * 64
CITATION = f"{PAPER}.1.1"
QUOTE = "Exact authored staging citation."


class AuthAdmin:
    def __init__(self, key, *, open_response=None):
        if not re.fullmatch(r"sb_secret_[A-Za-z0-9_-]{12,1024}", key):
            raise StagingError("Enter the temporary staging secret key.")
        self.key = key
        self.open_response = open_response or build_opener(ProxyHandler({}), NoRedirect()).open

    def _request(self, method, suffix="", payload=None):
        request = Request(
            f"{ORIGIN}/auth/v1/admin/users{suffix}",
            method=method,
            data=json.dumps(payload).encode() if payload is not None else None,
            headers={"apikey": self.key, "Content-Type": "application/json"},
        )
        try:
            with self.open_response(request, timeout=10) as response:
                body = response.read(32769)
            if len(body) > 32768:
                raise StagingError("Auth Admin response exceeded the size limit.")
            return json.loads(body) if body else None
        except HTTPError as error:
            status, code = http_diagnostic(error)
            action = "creation" if method == "POST" else "deletion"
            raise AcceptanceFailure(f"Auth Admin fixture {action}", "Supabase rejected the request.",
                                    status=status, provider_code=code) from None
        except (OSError, HTTPException, ValueError):
            raise StagingError("Could not confirm Auth Admin result. Check the disposable accounts in the dashboard.") from None

    def create(self, email, password):
        data = self._request("POST", payload={"email": email, "password": password, "email_confirm": True})
        try:
            return UUID(data["id"])
        except (TypeError, KeyError, ValueError):
            raise StagingError("Auth Admin did not return the fixture ID. Check the dashboard.") from None

    def delete(self, user_id):
        self._request("DELETE", f"/{user_id}")


def seed_fixture(sql, workspace):
    sql(f"""
begin;
insert into rpn_cloud.papers
    (workspace_id, id, filename, parser_version, page_count, provenance)
values ('{workspace}', '{PAPER}', 'generated.pdf', '1', 2, 'authored_fixture');
insert into rpn_cloud.passages
    (workspace_id, paper_id, parser_version, page_count, ordinal, page, bbox, kind, quote)
values ('{workspace}', '{PAPER}', '1', 2, 1, 2, array[10,20,30,40], 'text', '{QUOTE}');
insert into rpn_cloud.pdf_staging_enrollments (workspace_id, enrollment_slot, uploads_enabled)
values ('{workspace}', 1, true);
commit;
""", read_only=False)


def check_storage_object(sql, workspace, slot, *, present):
    with operation("Management API exact Storage metadata check"):
        name = SupabaseStagingPdfs._key_for(workspace, slot)
        rows = sql(f"""
select exists (
    select 1 from storage.objects where bucket_id = '{BUCKET}' and name = '{name}'
) as object_present;
""", read_only=True)
        if rows != [{"object_present": present}]:
            detail = "Uploaded metadata was not confirmed." if present else "Deleted metadata was not confirmed absent."
            raise AcceptanceFailure("Management API exact Storage metadata check", detail)
        print(f"Storage metadata: exact object {'present after upload' if present else 'absent after deletion'}.")


def cleanup_fixture(sql, workspace):
    sql(f"""
begin;
do $$
begin
    if exists (
        select 1 from storage.objects
        where bucket_id = 'rpn-staging-pdfs' and starts_with(name, '{workspace}/')
    ) then
        raise exception 'Fixture objects remain. Clean up through the Storage API first.';
    end if;
end
$$;
delete from rpn_cloud.pdf_staging_enrollments where workspace_id = '{workspace}';
delete from rpn_cloud.papers where workspace_id = '{workspace}' and id = '{PAPER}';
commit;
""", read_only=False)


def confirm_anonymous_denial(store):
    request = Request(
        f"{ORIGIN}/rest/v1/rpc/rpn_list_workspaces", data=b"{}",
        headers={"apikey": store._key, "Content-Type": "application/json"},
    )
    try:
        with store._open(request, timeout=5):
            raise StagingError("Anonymous catalogue access succeeded.")
    except HTTPError as error:
        status, code = http_diagnostic(error)
        # PostgREST may hide an inaccessible function from the anonymous schema cache.
        if status in (401, 403):
            return
        if status == 404 and code == "PGRST202":
            return
        raise AcceptanceFailure("Anonymous workspace RPC", "Could not establish anonymous denial.",
                                status=status, provider_code=code) from None


def verify_evidence(store, a, b, workspace):
    entries = store.papers(a, workspace)
    citation = store.citation(a, workspace, CITATION)
    if (
        [entry.id for entry in entries] != [PAPER]
        or citation is None
        or (citation.quote, citation.page, citation.bbox, citation.provenance)
            != (QUOTE, 2, (10, 20, 30, 40), "authored_fixture")
    ):
        raise AcceptanceFailure("Evidence catalogue and citation RPCs", "Exact citation or paper metadata did not round-trip.")
    if store.papers(b, workspace) or store.citation(b, workspace, CITATION) is not None:
        raise AcceptanceFailure("Evidence cross-account read", "Another account could read the fixture evidence.")


def verify_storage_limits(store, token, workspace):
    fixture = synthetic_pdf()
    for body, mime, expected_status, expected_code in (
        (fixture, "text/plain", 415, "InvalidMimeType"),
        (fixture + b" " * (MAX_PDF_BYTES - len(fixture) + 1), "application/pdf", 413, "EntityTooLarge"),
    ):
        try:
            store._send(token, f"{BUCKET}/{workspace}/slot-2.pdf", method="POST", body=body, content_type=mime)
        except PdfStorageError as error:
            if error.status != expected_status and not (
                error.status == 400 and getattr(error, "provider_code", None) == expected_code
            ):
                raise
        else:
            store.delete(token, workspace, 2)
            raise AcceptanceFailure("Storage MIME and size checks", "Storage accepted an out-of-policy fixture.")


def sign_out(auth, session):
    with operation("Auth local sign-out"):
        auth.sign_out(session[0].access_token)


def delete_user(admin, user_id):
    with operation("Auth Admin fixture deletion"):
        admin.delete(user_id)


def accept(admin, auth, store, storage, sql):
    users = []
    workspace = None
    seeded = False
    try:
        with ExitStack() as sessions:
            signed_in = []
            for label in ("a", "b"):
                timestamp = datetime.now(timezone.utc).strftime("%Y%m%d")
                email = f"rpn-stage-{timestamp}-{secrets.token_hex(8)}-{label}@example.com"
                password = secrets.token_urlsafe(36)
                with operation("Auth Admin fixture creation"):
                    user_id = admin.create(email, password)
                users.append(user_id)
                with operation("Auth password sign-in"):
                    session = [auth.sign_in(email, password)]
                sessions.callback(sign_out, auth, session)
                if session[0].user_id != user_id:
                    raise AcceptanceFailure("Auth fixture identity", "Auth did not return the provisioned identity.")
                signed_in.append(session)
            first, second = signed_in
            a, b = first[0].access_token, second[0].access_token
            with operation("Workspace RPC creation"):
                workspace = store.create(a, "Hosted acceptance fixture").id
                other = store.create(b, "Independent hosted fixture").id
            with operation("Workspace RPC ownership"):
                if workspace in {row.id for row in store.list(b)} or other in {row.id for row in store.list(a)}:
                    raise AcceptanceFailure("Workspace RPC list", "A workspace appeared in the wrong account.")
                if store.update(b, workspace, "Unauthorized change", "dark") is not None or store.delete(b, workspace):
                    raise AcceptanceFailure("Workspace RPC write", "A cross-account write succeeded.")
                update = store.update(a, workspace, "Hosted acceptance fixture", "dark")
                if update is None or update.theme != "dark":
                    raise AcceptanceFailure("Workspace RPC update", "The owner preference did not persist.")
            with operation("Anonymous workspace RPC"):
                confirm_anonymous_denial(store)
            seeded = True
            with operation("Management API evidence seed and Storage enrollment"):
                seed_fixture(sql, workspace)
            with operation("Evidence catalogue and citation RPCs"):
                verify_evidence(store, a, b, workspace)
            verify_storage(storage, a, b, workspace, check_object=partial(check_storage_object, sql))
            with operation("Storage MIME and size checks"):
                verify_storage_limits(storage, a, workspace)
            with operation("Auth session renewal"):
                first[0] = auth.refresh(first[0].refresh_token)
            a = first[0].access_token
            with operation("Workspace and evidence after session renewal"):
                if first[0].user_id != users[0] or not any(
                    row.id == workspace and row.theme == "dark" for row in store.list(a)
                ):
                    raise AcceptanceFailure("Workspace after session renewal", "The workspace or preference was lost.")
                verify_evidence(store, a, b, workspace)
            with operation("Fixture database cleanup"):
                cleanup_fixture(sql, workspace)
            seeded = False
            with operation("Deleted fixture verification"):
                if store.citation(a, workspace, CITATION) is not None or store.papers(a, workspace):
                    raise AcceptanceFailure("Deleted evidence", "Deleted source evidence remains visible.")
                if not store.delete(a, workspace) or not store.delete(b, other):
                    raise AcceptanceFailure("Workspace RPC deletion", "The owner could not delete an empty workspace.")
    finally:
        if seeded:
            with operation("Fixture database cleanup"):
                cleanup_fixture(sql, workspace)
        # Keep an account available for operator cleanup if the fixture's objects still exist.
        with ExitStack() as accounts:
            for user_id in users:
                accounts.callback(delete_user, admin, user_id)
    print("Hosted Auth, workspace isolation, exact citations, private Storage and fixture cleanup passed.")


def main():
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        raise SystemExit("Run this command in your own terminal for hidden key prompts.")
    try:
        token = token_from_file()

        def sql(body, *, read_only):
            return query(token, body, read_only=read_only)

        def ready(body, *, read_only):
            rows = sql(body, read_only=read_only)
            if migration_state(rows) != ([PRESENT] * len(VERSIONS), True):
                raise StagingError("Hosted schema or staging bucket was not ready.")
            return rows

        with operation("Management API schema preflight"):
            migrate(ready, apply=False)
        key = getpass.getpass("Staging publishable key: ").strip()
        auth = SupabaseAuth(ORIGIN, key)
        store = SupabaseWorkspaces(ORIGIN, key)
        storage = SupabaseStagingPdfs(ORIGIN, key)
        with operation("Auth publishable key health check"):
            request = Request(f"{ORIGIN}/auth/v1/health", headers={"apikey": key})
            try:
                with auth._open(request, timeout=5):
                    pass
            except HTTPError as error:
                status, code = http_diagnostic(error)
                raise AcceptanceFailure("Auth publishable key health check", "Auth rejected the request.",
                                        status=status, provider_code=code) from None
        admin = AuthAdmin(getpass.getpass("Temporary staging secret key: ").strip())
        accept(admin, auth, store, storage, sql)
    except Exception as error:
        reports = failure_reports(error)
        if reports:
            raise SystemExit("\n".join(reports)) from None
        if isinstance(error, StagingError):
            raise SystemExit(str(error)) from None
        raise SystemExit(f"Hosted acceptance stopped ({type(error).__name__}).") from None


if __name__ == "__main__":
    main()
