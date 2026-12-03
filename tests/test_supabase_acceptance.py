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
