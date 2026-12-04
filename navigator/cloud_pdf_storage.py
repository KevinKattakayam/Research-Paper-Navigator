"""Authenticated private staging storage. This module never parses uploaded PDFs."""

import json
from http.client import HTTPException
from secrets import token_hex
from time import monotonic
from urllib.error import HTTPError, URLError
from urllib.request import Request
from uuid import UUID

from navigator.cloud_errors import http_diagnostic, with_http_diagnostic
from navigator.cloud_workspaces import SupabaseProject, WorkspaceSessionRequired, _user_jwt

BUCKET = "rpn-staging-pdfs"
MAX_PDF_BYTES = 2 * 1024 * 1024
CACHE_STATES = {"HIT", "MISS", "BYPASS", "DYNAMIC", "EXPIRED", "STALE", "REVALIDATED", "UPDATING"}


class PdfStorageError(RuntimeError):
    def __init__(self, status=None):
        super().__init__("Private staging storage rejected the request or is unavailable.")
        self.status = status


class SupabaseStagingPdfs(SupabaseProject):
    """Stash or verify an opaque file with the requesting user's Storage RLS."""

    @staticmethod
    def _key_for(workspace_id, slot):
        if not isinstance(workspace_id, UUID) or type(slot) is not int or not 1 <= slot <= 4:
            raise ValueError("Use a workspace ID and a PDF slot from 1 through 4.")
        return f"{workspace_id}/slot-{slot}.pdf"

    def _send(self, token, route, *, method="GET", body=None, content_type=None, limit=16_384, observe=None):
        if not _user_jwt(token):
            raise WorkspaceSessionRequired("Sign in to use private staging storage.")
        headers = {"apikey": self._key, "Authorization": f"Bearer {token}", "Cache-Control": "no-store"}
        if method == "GET":
            headers["Cache-Control"] = "no-cache, no-store"
        if content_type:
            headers["Content-Type"] = content_type
        if method == "POST":
            headers["x-upsert"] = "false"
        request = Request(f"{self._origin}/storage/v1/object/{route}", method=method, data=body, headers=headers)
        deadline = monotonic() + 12
        try:
            with self._open(request, timeout=5) as response:
                result = bytearray()
                while len(result) <= limit:
                    if monotonic() >= deadline:
                        raise PdfStorageError()
                    chunk = response.read1(min(65536, limit + 1 - len(result)))
                    if not chunk:
                        if observe is not None:
                            cache = response.headers.get("cf-cache-status")
                            observe(response.status, cache if cache in CACHE_STATES else None)
                        return bytes(result)
                    result.extend(chunk)
        except HTTPError as error:
            diagnostic = http_diagnostic(error)
            raise with_http_diagnostic(PdfStorageError(error.code), diagnostic) from None
        except (OSError, HTTPException, URLError):
            raise PdfStorageError() from None
        raise PdfStorageError()

    def upload(self, token, workspace_id: UUID, slot: int, data: bytes):
        name = self._key_for(workspace_id, slot)
        if not isinstance(data, bytes) or len(data) > MAX_PDF_BYTES or not data.startswith(b"%PDF-"):
            raise ValueError("Supply a PDF fixture of at most 2 MiB.")
        # The signature is admission validation. It does not make the opaque bytes trusted.
        self._send(token, f"{BUCKET}/{name}", method="POST", body=data, content_type="application/pdf")

    def download(self, token, workspace_id: UUID, slot: int, *, fresh=False, observe=None):
        name = self._key_for(workspace_id, slot)
        route = f"authenticated/{BUCKET}/{name}"
        if fresh:
            route += f"?cacheNonce={token_hex(16)}"
        result = self._send(token, route, limit=MAX_PDF_BYTES, observe=observe)
        if not result.startswith(b"%PDF-"):
            raise PdfStorageError()
        return result

    def delete(self, token, workspace_id: UUID, slot: int, *, missing_ok=False, observe=None):
        """Return whether the API reported removing the exact key. Empty results prove no removal."""
        name = self._key_for(workspace_id, slot)
        response = self._send(token, BUCKET, method="DELETE", body=json.dumps({"prefixes": [name]}).encode(),
                              content_type="application/json", observe=observe)
        try:
            removed = json.loads(response)
        except ValueError:
            raise PdfStorageError() from None
        if missing_ok and removed == []:
            return False
        if (not isinstance(removed, list) or len(removed) != 1
                or not isinstance(removed[0], dict) or removed[0].get("name") != name):
            raise PdfStorageError()
        return True
