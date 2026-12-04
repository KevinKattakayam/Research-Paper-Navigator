import base64
import io
import json
from uuid import UUID, uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from navigator.private_pdf_delivery import MAX_PDF_BYTES, NO_CACHE, PdfPrincipal, PrivatePdfRepository, private_pdf_router

OWNER = UUID(int=1)
OTHER = UUID(int=2)
WORKSPACE = UUID(int=3)
PDF = b"%PDF-1.4\nGenerated example"
BASE = f"/api/cloud/workspaces/{WORKSPACE}/pdfs"


class FixtureRepository:
    def __init__(self):
        self.documents = {}
        self.owner = OWNER

    def identity(self, token):
        return {"a": OWNER, "b": OTHER}.get(token)

    def put(self, actor, workspace, data):
        if actor == self.owner and workspace == WORKSPACE:
            document = uuid4()
            self.documents[document] = data
            return document

    def read(self, actor, workspace, document):
        if actor == self.owner and workspace == WORKSPACE:
            return self.documents.get(document)

    def delete(self, actor, workspace, document):
        if actor != self.owner or workspace != WORKSPACE or document not in self.documents:
            return False
        self.documents[document] = None
        return True


def test_pdf_routes_recheck_access_and_never_cache_bytes():
    repository = FixtureRepository()
    app = FastAPI()
    app.include_router(private_pdf_router(repository))
    owner = {"Authorization": "Bearer a"}
    other = {"Authorization": "Bearer b"}
    with TestClient(app) as client:
        uploaded = client.post(BASE, content=PDF, headers=owner | {"Content-Type": "application/pdf"})
        assert uploaded.status_code == 201
        path = f"{BASE}/{uploaded.json()['id']}"
        assert client.get(path).status_code == 401
        assert client.get(path, headers=other).status_code == 404
        original = client.get(path, headers=owner)
        assert original.content == PDF
        assert original.headers["cache-control"] == NO_CACHE["Cache-Control"]
        assert original.headers["content-disposition"] == 'attachment; filename="document.pdf"'
        assert original.headers["cross-origin-resource-policy"] == "same-origin"
        result = client.get(path, headers=owner | {"Range": "bytes=0-4"})
        assert result.status_code == 206 and result.content == b"%PDF-"
        assert result.headers["content-range"] == f"bytes 0-4/{len(PDF)}"
        assert result.headers["content-disposition"] == original.headers["content-disposition"]
        assert client.get(path, headers=owner | {"Range": "bytes=9999-"}).status_code == 416
        repository.owner = OTHER
        assert client.get(path, headers=owner).status_code == 404
        repository.owner = OWNER
        assert client.delete(path, headers=other).status_code == 404
        assert client.delete(path, headers=owner).status_code == 204
        assert client.delete(path, headers=owner).status_code == 204
        assert client.get(path, headers=owner).status_code == 404


def test_auth_and_byte_rpc_use_distinct_credentials():
    origin = "https://abcdefghijklmnopqrst.supabase.co"
    publishable = "sb_publishable_fixture_key_only"
    secret = "sb_secret_fixture_key_only"
    session = UUID(int=4)
    claims = base64.urlsafe_b64encode(json.dumps({
        "role": "authenticated", "sub": str(OWNER), "session_id": str(session),
    }).encode()).decode().rstrip("=")
    jwt = f"header.{claims}.signature"

    def send(request, *, timeout):
        if request.full_url.endswith("/auth/v1/user"):
            assert request.headers["Apikey"] == publishable
            assert request.headers["Authorization"] == f"Bearer {jwt}"
            return io.BytesIO(json.dumps({"id": str(OWNER)}).encode())
        assert request.full_url.endswith("/rest/v1/rpc/rpn_private_pdf_read")
        assert request.headers["Apikey"] == secret
        assert "Authorization" not in request.headers
        assert json.loads(request.data) == {
            "actor_id": str(OWNER), "actor_session": str(session),
            "corpus_id": str(WORKSPACE), "document_id": str(OTHER),
        }
        return io.BytesIO(json.dumps(base64.encodebytes(PDF).decode()).encode())

    repository = PrivatePdfRepository(origin, publishable, secret, open_response=send)
    principal = repository.identity(jwt)
    assert principal == PdfPrincipal(OWNER, session)
    assert repository.read(principal, WORKSPACE, OTHER) == PDF


def test_pdf_upload_distinguishes_size_and_allowlist_errors():
    repository = FixtureRepository()
    app = FastAPI()
    app.include_router(private_pdf_router(repository, allowed_upload_hashes=frozenset({"approved"})))
    headers = {"Authorization": "Bearer a", "Content-Type": "application/pdf"}
    with TestClient(app) as client:
        oversized = PDF.ljust(MAX_PDF_BYTES + 1, b"0")
        for content in (oversized, iter((oversized[:MAX_PDF_BYTES], oversized[-1:]))):
            response = client.post(BASE, content=content, headers=headers)
            assert response.status_code == 413
            assert response.json()["code"] == "pdf_too_large"
            assert response.json()["max_bytes"] == MAX_PDF_BYTES
        response = client.post(BASE, content=PDF, headers=headers)
        assert response.status_code == 403
        assert response.json()["code"] == "pdf_not_qualified"
        assert not repository.documents
