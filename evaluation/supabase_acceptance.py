"""Run the hosted Supabase acceptance checks with disposable Auth users and generated data."""

import getpass
import json
import re
import secrets
import sys
from contextlib import ExitStack
from datetime import datetime, timezone
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener
from uuid import UUID

from evaluation.supabase_migrations import (
    PRESENT, PROJECT, VERSIONS, NoRedirect, StagingError, migrate, migration_state, query, token_from_file,
)
from evaluation.supabase_staging import synthetic_pdf, verify_storage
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
            error.close()
            raise StagingError(f"Auth Admin returned HTTP {error.code}.") from None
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
        with error:
            body = error.read(2048)
        # PostgREST may hide an inaccessible function from the anonymous schema cache.
        if error.code in (401, 403):
            return
        if error.code == 404:
            try:
                if json.loads(body).get("code") == "PGRST202":
                    return
            except (AttributeError, ValueError):
                pass
        raise StagingError(f"Could not verify anonymous RPC denial (HTTP {error.code}).") from None


def verify_evidence(store, a, b, workspace):
    entries = store.papers(a, workspace)
    citation = store.citation(a, workspace, CITATION)
    if (
        [entry.id for entry in entries] != [PAPER]
        or citation is None
        or (citation.quote, citation.page, citation.bbox, citation.provenance)
            != (QUOTE, 2, (10, 20, 30, 40), "authored_fixture")
    ):
        raise StagingError("Exact citation or paper metadata did not round-trip.")
    if store.papers(b, workspace) or store.citation(b, workspace, CITATION) is not None:
        raise StagingError("Another account could read the fixture evidence.")


def verify_storage_limits(store, token, workspace):
    fixture = synthetic_pdf()
    for body, mime, expected in (
        (fixture, "text/plain", (400, 415)),
        (fixture + b" " * (MAX_PDF_BYTES - len(fixture) + 1), "application/pdf", (400, 413)),
    ):
        try:
            store._send(token, f"{BUCKET}/{workspace}/slot-2.pdf", method="POST", body=body, content_type=mime)
        except PdfStorageError as error:
            if error.status not in expected:
                raise
        else:
            store.delete(token, workspace, 2)
            raise StagingError("Private Storage accepted a fixture outside the configured MIME or size limits.")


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
                user_id = admin.create(email, password)
                users.append(user_id)
                session = [auth.sign_in(email, password)]
                sessions.callback(lambda session=session: auth.sign_out(session[0].access_token))
                if session[0].user_id != user_id:
                    raise StagingError("Auth did not return the provisioned fixture identity.")
                signed_in.append(session)
            first, second = signed_in
            a, b = first[0].access_token, second[0].access_token
            workspace = store.create(a, "Hosted acceptance fixture").id
            other = store.create(b, "Independent hosted fixture").id
            if workspace in {row.id for row in store.list(b)} or other in {row.id for row in store.list(a)}:
                raise StagingError("A workspace appeared in the wrong account.")
            if store.update(b, workspace, "Unauthorized change", "dark") is not None or store.delete(b, workspace):
                raise StagingError("Cross-account workspace write succeeded.")
            update = store.update(a, workspace, "Hosted acceptance fixture", "dark")
            if update is None or update.theme != "dark":
                raise StagingError("The owner preference did not persist.")
            confirm_anonymous_denial(store)
            seeded = True
            seed_fixture(sql, workspace)
            verify_evidence(store, a, b, workspace)
            verify_storage(storage, a, b, workspace)
            verify_storage_limits(storage, a, workspace)
            first[0] = auth.refresh(first[0].refresh_token)
            a = first[0].access_token
            if first[0].user_id != users[0] or not any(
                row.id == workspace and row.theme == "dark" for row in store.list(a)
            ):
                raise StagingError("Workspace or preference was lost after session renewal.")
            verify_evidence(store, a, b, workspace)
            cleanup_fixture(sql, workspace)
            seeded = False
            if store.citation(a, workspace, CITATION) is not None or store.papers(a, workspace):
                raise StagingError("Deleted source evidence remains visible.")
            if not store.delete(a, workspace) or not store.delete(b, other):
                raise StagingError("The owner could not delete an empty workspace.")
    finally:
        if seeded:
            cleanup_fixture(sql, workspace)
        # Keep an account available for operator cleanup if the fixture's objects still exist.
        with ExitStack() as accounts:
            for user_id in users:
                accounts.callback(admin.delete, user_id)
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

        migrate(ready, apply=False)
        key = getpass.getpass("Staging publishable key: ").strip()
        auth = SupabaseAuth(ORIGIN, key)
        store = SupabaseWorkspaces(ORIGIN, key)
        storage = SupabaseStagingPdfs(ORIGIN, key)
        admin = AuthAdmin(getpass.getpass("Temporary staging secret key: ").strip())
        accept(admin, auth, store, storage, sql)
    except Exception as error:
        # Do not display HTTP response bodies, credentials, or fixture account details.
        if isinstance(error, StagingError):
            raise SystemExit(str(error)) from None
        if isinstance(error, PdfStorageError):
            raise SystemExit(f"Storage acceptance failed (HTTP {error.status}).") from None
        raise SystemExit(f"Hosted acceptance stopped ({type(error).__name__}).") from None


if __name__ == "__main__":
    main()
