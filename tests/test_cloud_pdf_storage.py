import io
import json
from urllib.error import HTTPError
from uuid import UUID

import pytest

from navigator.cloud_pdf_storage import BUCKET, MAX_PDF_BYTES, PdfStorageError, SupabaseStagingPdfs
from navigator.cloud_workspaces import WorkspaceSessionRequired

ORIGIN = "https://abcdefghijklmnopqrst.supabase.co"
KEY = "sb_publishable_synthetic_fixture"
TOKEN = "head.eyJyb2xlIjoiYXV0aGVudGljYXRlZCJ9.signature"
WORKSPACE = UUID("a0ac30e1-cabb-4349-ab5b-12d432ddac85")
FIXTURE = b"%PDF-1.4\nfixture only"


def test_storage_uses_private_routes_and_never_upserts():
    seen = []

    def send(request, *, timeout):
        assert timeout == 5
        assert request.get_header("Authorization") == "Bearer " + TOKEN
        seen.append(request)
        if request.method == "DELETE":
            return io.BytesIO(json.dumps([{"name": f"{WORKSPACE}/slot-2.pdf"}]).encode())
        return io.BytesIO(FIXTURE if request.method == "GET" else b"{}")

    store = SupabaseStagingPdfs(ORIGIN, KEY, open_response=send)
    store.upload(TOKEN, WORKSPACE, 2, FIXTURE)
    assert store.download(TOKEN, WORKSPACE, 2) == FIXTURE
    store.delete(TOKEN, WORKSPACE, 2)
    upload, read, remove = seen
    assert upload.full_url == f"{ORIGIN}/storage/v1/object/{BUCKET}/{WORKSPACE}/slot-2.pdf"
    assert upload.get_header("X-upsert") == "false"
    assert read.full_url == f"{ORIGIN}/storage/v1/object/authenticated/{BUCKET}/{WORKSPACE}/slot-2.pdf"
    assert remove.method == "DELETE"
    assert json.loads(remove.data) == {"prefixes": [f"{WORKSPACE}/slot-2.pdf"]}


def test_storage_rejects_invalid_files_slots_and_tokens_before_transport():
    def send(*args, **kwargs):
        pytest.fail("Invalid request reached Storage.")

    store = SupabaseStagingPdfs(ORIGIN, KEY, open_response=send)
    with pytest.raises(ValueError):
        store.upload(TOKEN, WORKSPACE, 1, b"invalid PDF")
    with pytest.raises(ValueError):
        store.upload(TOKEN, WORKSPACE, 1, FIXTURE + b"x" * MAX_PDF_BYTES)
    with pytest.raises(ValueError):
        store.download(TOKEN, WORKSPACE, 5)
    with pytest.raises(WorkspaceSessionRequired):
        store.download("", WORKSPACE, 1)


def test_storage_caps_download_and_suppresses_upstream_error_details():
    store = SupabaseStagingPdfs(ORIGIN, KEY, open_response=lambda *a, **kw: io.BytesIO(b"x" * (MAX_PDF_BYTES + 1)))
    with pytest.raises(PdfStorageError):
        store.download(TOKEN, WORKSPACE, 1)

    def refused(request, **kwargs):
        raise HTTPError(request.full_url, 403, "upstream reason", {}, io.BytesIO(b"upstream body"))

    store = SupabaseStagingPdfs(ORIGIN, KEY, open_response=refused)
    with pytest.raises(PdfStorageError) as error:
        store.delete(TOKEN, WORKSPACE, 1)
    assert error.value.status == 403
    assert "upstream" not in str(error.value)


def test_storage_requires_confirmation_that_exact_object_was_deleted():
    store = SupabaseStagingPdfs(ORIGIN, KEY, open_response=lambda *a, **kw: io.BytesIO(b"[]"))
    with pytest.raises(PdfStorageError):
        store.delete(TOKEN, WORKSPACE, 1)
