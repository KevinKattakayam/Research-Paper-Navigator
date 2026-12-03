import io
import json
from uuid import UUID

import pytest

from evaluation.supabase_acceptance import AuthAdmin, ORIGIN, verify_storage_limits
from navigator.cloud_pdf_storage import MAX_PDF_BYTES, PdfStorageError


def test_admin_uses_only_project_auth_endpoint_for_disposable_accounts():
    user = UUID(int=1)
    calls = []

    def send(request, *, timeout):
        assert timeout == 10
        assert request.get_header("Apikey") == "sb_secret_synthetic_fixture_only"
        assert request.get_header("Authorization") is None
        calls.append((request.get_method(), request.full_url, request.data))
        return io.BytesIO(json.dumps({"id": str(user)}).encode())

    admin = AuthAdmin("sb_secret_synthetic_fixture_only", open_response=send)
    assert admin.create("fixture@example.com", "synthetic password") == user
    admin.delete(user)
    create, delete = calls
    assert create[:2] == ("POST", f"{ORIGIN}/auth/v1/admin/users")
    assert json.loads(create[2])["email_confirm"] is True
    assert delete == ("DELETE", f"{ORIGIN}/auth/v1/admin/users/{user}", None)


def test_storage_limit_probe_sends_one_bad_mime_and_one_over_limit_request():
    class Storage:
        def __init__(self):
            self.calls = []

        def _send(self, token, path, *, method, body, content_type):
            self.calls.append((token, path, method, len(body), content_type))
            raise PdfStorageError(413 if len(body) > MAX_PDF_BYTES else 415)

    workspace = UUID(int=2)
    storage = Storage()
    verify_storage_limits(storage, "fixture", workspace)
    assert [call[-1] for call in storage.calls] == ["text/plain", "application/pdf"]
    assert storage.calls[1][3] == MAX_PDF_BYTES + 1
    assert all(call[1].endswith(f"/{workspace}/slot-2.pdf") for call in storage.calls)


def test_storage_limit_probe_does_not_treat_provider_failure_as_policy_success():
    class Storage:
        def _send(self, *args, **kwargs):
            raise PdfStorageError(503)

    with pytest.raises(PdfStorageError):
        verify_storage_limits(Storage(), "fixture", UUID(int=2))


def test_storage_reports_public_probe_status_and_retains_cleanup_failure():
    from urllib.error import HTTPError

    from evaluation.staging_diagnostics import AcceptanceFailure, failure_reports
    from evaluation.supabase_staging import synthetic_pdf, verify_storage

    class Storage:
        _origin = ORIGIN
        _key = "sb_publishable_synthetic_fixture"
        saved = False

        def download(self, token, workspace, slot):
            if self.saved and token == "owner":
                return synthetic_pdf()
            raise PdfStorageError(404)

        def upload(self, token, workspace, slot, data):
            if token != "owner":
                raise PdfStorageError(403)
            self.saved = True

        def _open(self, request, *, timeout):
            if request.get_header("Apikey"):
                raise HTTPError(request.full_url, 503, "secret response", {},
                                io.BytesIO(b'{"error":"DatabaseError","message":"sensitive text"}'))
            raise HTTPError(request.full_url, 404, "missing", {}, io.BytesIO(b"{}"))

        def delete(self, token, workspace, slot, **kwargs):
            raise PdfStorageError(500)

    with pytest.raises(AcceptanceFailure) as failure:
        verify_storage(Storage(), "owner", "other", UUID(int=2))
    assert failure_reports(failure.value) == [
        "Storage public URL before deletion (publishable key) / HTTP 503 / DatabaseError: Could not establish anonymous denial.",
        "Storage owner deletion / HTTP 500: PdfStorageError",
    ]


def test_denial_does_not_treat_conflict_as_access_control():
    from evaluation.staging_diagnostics import AcceptanceFailure
    from evaluation.supabase_staging import expect_storage_denial

    def conflict():
        raise PdfStorageError(409)

    with pytest.raises(AcceptanceFailure, match="PdfStorageError") as failure:
        expect_storage_denial("Storage cross-account upload", conflict)
    assert failure.value.status == 409


def test_auth_admin_never_displays_unrecognized_provider_code_or_message():
    from urllib.error import HTTPError

    from evaluation.staging_diagnostics import AcceptanceFailure

    def send(request, *, timeout):
        body = b'{"error_code":"sensitive-key-value","msg":"private fixture email"}'
        raise HTTPError(request.full_url, 401, "raw details", {}, io.BytesIO(body))

    admin = AuthAdmin("sb_secret_synthetic_fixture_only", open_response=send)
    with pytest.raises(AcceptanceFailure) as failure:
        admin.create("fixture@example.com", "synthetic password")
    assert failure.value.report() == "Auth Admin fixture creation / HTTP 401: Supabase rejected the request."


@pytest.mark.parametrize("serve_stale", [False, True])
def test_post_delete_distinguishes_cache_hit_from_absent_metadata(serve_stale):
    from urllib.error import HTTPError

    from evaluation.staging_diagnostics import AcceptanceFailure, failure_reports
    from evaluation.supabase_staging import verify_post_delete

    calls = []

    class Storage:
        _origin = ORIGIN
        _key = "sb_publishable_synthetic_fixture"

        def download(self, token, workspace, slot, *, fresh=False, observe=None):
            calls.append(("download", token, fresh))
            if serve_stale and token == "owner" and not fresh:
                observe(200, "HIT")
                return b"%PDF-1.4"
            raise PdfStorageError(404)

        def _open(self, request, *, timeout):
            calls.append(("public", bool(request.get_header("Apikey"))))
            raise HTTPError(request.full_url, 404, "not found", {}, io.BytesIO(b"{}"))

        def delete(self, token, workspace, slot, *, missing_ok=False):
            calls.append(("delete", missing_ok))
            return False

    def check_object(workspace, slot, *, present):
        calls.append(("metadata", present))

    def run():
        verify_post_delete(Storage(), "owner", "other", UUID(int=2), 4, check_object=check_object)

    expected = [
        ("download", "owner", False), ("download", "owner", True), ("download", "other", False),
        ("public", False), ("public", True), ("metadata", False),
    ]
    if serve_stale:
        with pytest.raises(AcceptanceFailure) as failure:
            run()
        assert failure_reports(failure.value) == [
            "Storage owner read after deletion (previously read URL) / HTTP 200: "
            "Deleted PDF bytes were served. CDN status: HIT."
        ]
    else:
        run()
        expected += [("delete", True), ("metadata", False)]
    assert calls == expected


def test_management_check_queries_the_exact_bucket_and_key():
    from evaluation.supabase_acceptance import check_storage_object

    workspace = UUID(int=2)

    def query(sql, *, read_only):
        assert read_only
        assert "bucket_id = 'rpn-staging-pdfs'" in sql
        assert f"name = '{workspace}/slot-4.pdf'" in sql
        return [{"object_present": False}]

    check_storage_object(query, workspace, 4, present=False)
