from types import SimpleNamespace
from uuid import UUID

from fastapi.testclient import TestClient

from navigator.cloud_auth import CloudSession
from navigator.cloud_web import COOKIE, create_cloud_app
from navigator.cloud_workspaces import WorkspaceSessionRequired

ORIGIN = "https://localhost"
PAPER = UUID(int=10)
WORKSPACE = UUID(int=9)


class Auth:
    def sign_in(self, email, password):
        if password != "fixture":
            raise WorkspaceSessionRequired()
        return CloudSession(UUID(int=1), "owner-token" if email.startswith("a@") else "other-token", "refresh-token")

    def sign_out(self, token):
        pass


class Workspaces:
    def __init__(self):
        self.rows = {}

    def list(self, token):
        return [row for (owner, _), row in self.rows.items() if owner == token]

    def create(self, token, title):
        self.rows[token, WORKSPACE] = row = {"id": str(WORKSPACE), "title": title, "theme": "system"}
        return row

    def update(self, token, workspace, title, theme):
        row = self.rows.get((token, workspace))
        if row:
            row.update(title=title, theme=theme)
        return row

    def delete(self, token, workspace):
        return self.rows.pop((token, workspace), None) is not None

    def passage_context(self, token, workspace, anchors, document_ids):
        return []

    def novelty_evidence(self, token, workspace, document_ids):
        return []

    def reporting_sources(self, token, workspace, paper_id):
        return []


class Pdfs:
    def __init__(self):
        self.live = True
        self.revoked = set()

    def active_web_session(self, token):
        return token not in self.revoked

    def identity(self, token):
        return SimpleNamespace(user=token)

    def list_documents(self, actor, workspace):
        if actor.user == "owner-token" and workspace == WORKSPACE:
            return [PAPER] if self.live else []
        return None

    def read(self, actor, workspace, document):
        if document in (self.list_documents(actor, workspace) or []):
            return b"%PDF-1.4"
        return None

    def delete(self, actor, workspace, document):
        if document in (self.list_documents(actor, workspace) or []):
            self.live = False
            return True
        return False


def sign_in(client, email="a@example.test"):
    response = client.post("/api/cloud/sign-in", json={"email": email, "password": "fixture"},
                           headers={"Origin": ORIGIN})
    assert response.status_code == 200
    return response


def test_authenticated_json_routes_require_bounded_content():
    app = create_cloud_app(Auth(), Workspaces(), Pdfs(), origin=ORIGIN, lexical_enabled=True)
    with TestClient(app, base_url=ORIGIN) as client:
        login = sign_in(client)
        headers = {"Origin": ORIGIN, "X-RPN-CSRF": login.json()["csrf"], "Content-Type": "application/json"}
        assert client.post("/api/cloud/workspaces", content=b" " * 8193, headers=headers).status_code == 413
        assert client.post("/api/cloud/workspaces", content=iter((b"{}",)), headers=headers).status_code == 413
        assert client.post("/api/cloud/workspaces", content=b"{}", headers={
            **headers, "Content-Type": "text/plain",
        }).status_code == 415
        assert client.post("/api/cloud/workspaces", json={"title": "Accepted"}, headers=headers).status_code == 201


def test_oauth_requires_browser_bound_single_use_exchange_and_bootstraps_workspace():
    from base64 import urlsafe_b64encode
    from hashlib import sha256

    auth = Auth()
    exchanges = []
    challenges = []
    workspaces = Workspaces()

    def authorize(provider, callback, challenge):
        assert provider == "google" and callback == f"{ORIGIN}/auth/callback"
        challenges.append(challenge)
        return "https://abcdefghijklmnopqrst.supabase.co/auth/v1/authorize"

    def exchange(code, verifier):
        assert code == "first-code"
        assert urlsafe_b64encode(sha256(verifier.encode()).digest()).rstrip(b"=").decode() == challenges[-1]
        exchanges.append(code)
        return auth.sign_in("a@example.test", "fixture")

    auth.oauth_url = authorize
    auth.exchange_oauth_code = exchange
    workspaces.ensure_personal_workspace = lambda token: workspaces.create(token, "Personal research")
    app = create_cloud_app(auth, workspaces, Pdfs(), origin=ORIGIN, oauth_providers=("google",))
    with TestClient(app, base_url=ORIGIN, follow_redirects=False) as client:
        with TestClient(app, base_url=ORIGIN, follow_redirects=False) as other:
            assert client.post("/api/cloud/oauth/start", json={"provider": "google"}).status_code == 403
            assert client.post("/api/cloud/oauth/start", json={"provider": "github"}, headers={"Origin": ORIGIN}).status_code == 404
            started = client.post("/api/cloud/oauth/start", json={"provider": "google"}, headers={"Origin": ORIGIN})
            assert started.status_code == 200
            assert all(flag in started.headers["set-cookie"] for flag in ("HttpOnly", "Secure", "SameSite=lax"))
            assert challenges[-1] not in started.headers["set-cookie"]
            callback = "/auth/callback?code=first-code"
            assert other.get(callback).headers["location"] == "/workspace?auth=retry"
            assert not exchanges
            done = client.get(callback)
            assert done.headers["location"] == "/workspace"
            assert "owner-token" not in done.headers["set-cookie"]
            assert "SameSite=strict" in done.headers["set-cookie"]
            assert client.get("/api/cloud/workspaces").json()[0]["title"] == "Personal research"
            assert client.get(callback).headers["location"] == "/workspace?auth=retry"
            assert exchanges == ["first-code"]


def test_oauth_start_is_bounded_and_disabled_by_default():
    auth = Auth()
    auth.oauth_url = lambda *args: "https://abcdefghijklmnopqrst.supabase.co/auth/v1/authorize"
    path = "/api/cloud/oauth/start"
    kwargs = {"json": {"provider": "google"}, "headers": {"Origin": ORIGIN}}
    app = create_cloud_app(auth, Workspaces(), Pdfs(), origin=ORIGIN, oauth_providers=("google",))
    with TestClient(app, base_url=ORIGIN) as client:
        assert all(client.post(path, **kwargs).status_code == 200 for _ in range(24))
        assert client.post(path, **kwargs).status_code == 429
    disabled = create_cloud_app(auth, Workspaces(), Pdfs(), origin=ORIGIN)
    with TestClient(disabled, base_url=ORIGIN) as client:
        assert client.post(path, **kwargs).status_code == 404


def test_workspace_only_release_uses_user_session_without_pdf_routes():
    auth = Auth()
    workspaces = Workspaces()
    revoked = set()
    workspaces.active_web_session = lambda token: token not in revoked
    workspaces.ensure_personal_workspace = lambda token: workspaces.create(token, "Personal research")
    auth.oauth_url = lambda *args: "https://abcdefghijklmnopqrst.supabase.co/auth/v1/authorize"
    auth.exchange_oauth_code = lambda code, verifier: auth.sign_in(f"{code}@example.test", "fixture")
    app = create_cloud_app(auth, workspaces, None, origin=ORIGIN, oauth_providers=("google",), account_entry=True)
    with TestClient(app, base_url=ORIGIN, follow_redirects=False) as first:
        with TestClient(app, base_url=ORIGIN, follow_redirects=False) as second:
            assert first.get("/api/cloud/workspaces").status_code == 401
            assert first.get("/workspace").headers["location"] == "/sign-in"
            assert first.get("/workspace?next=https://example.test").headers["location"] == "/sign-in"
            assert first.get("/guest/").status_code == 404
            assert "cloud-app-assets/app-" in first.get("/create-account").text
            assert first.get("/auth/callback").headers["location"] == "/sign-in?auth=retry"
            assert first.post("/api/cloud/sign-in", headers={"Origin": ORIGIN},
                              json={"email": "a@example.test", "password": "fixture"}).status_code == 404
            assert first.get("/api/cloud/capabilities").json()["paper_library"] is False
            for client, code in ((first, "a"), (second, "b")):
                assert client.post("/api/cloud/oauth/start", json={"provider": "google"},
                                   headers={"Origin": ORIGIN}).status_code == 200
                assert client.get(f"/auth/callback?code={code}").headers["location"] == "/workspace"
                workspace_page = client.get("/workspace")
                assert workspace_page.status_code == 200
                assert "cloud-app-assets/app-" in workspace_page.text
                assert "Cache-Control" in workspace_page.headers
                import re
                assets = re.findall(r"/cloud-app-assets/(app-[A-Za-z0-9_-]+\.(?:js|css))", workspace_page.text)
                assert len(assets) == 2
                for asset in assets:
                    assert client.get(f"/cloud-app-assets/{asset}").status_code == 200
                assert client.get("/sign-in").headers["location"] == "/workspace"
            assert first.get("/api/cloud/workspaces").json()[0]["title"] == "Personal research"
            assert first.get(f"/api/cloud/workspaces/{WORKSPACE}/pdfs").status_code == 404
            csrf = first.get("/api/cloud/session").json()["csrf"]
            assert first.patch(f"/api/cloud/workspaces/{WORKSPACE}",
                               headers={"Origin": ORIGIN, "X-RPN-CSRF": csrf},
                               json={"title": "Private title", "theme": "dark"}).status_code == 200
            assert second.get("/api/cloud/workspaces").json()[0]["title"] == "Personal research"
            revoked.add("owner-token")
            assert first.get("/api/cloud/workspaces").status_code == 401
            assert second.get("/api/cloud/workspaces").status_code == 200


def test_guest_workspace_search_and_exports_are_read_only_and_separate(tmp_path):
    from navigator.demo_seed import build_snapshot

    snapshot = tmp_path / "snapshot"
    build_snapshot(snapshot)
    app = create_cloud_app(Auth(), Workspaces(), Pdfs(), origin=ORIGIN, guest_snapshot=snapshot)
    with TestClient(app, base_url=ORIGIN) as client:
        assert 'href="/guest/"' not in client.get("/").text
        assert "Guest workspace" in client.get("/guest/?next=https://example.test").text
        hits = client.get("/guest/demo/search", params={"q": "optical drift"}).json()
        assert hits and hits[0]["quote"]
        citation = f"/guest/demo/evidence/{hits[0]['id']}"
        resolved = client.get(citation).json()
        assert (resolved["quote"], resolved["filename"]) == (hits[0]["quote"], hits[0]["filename"])
        assert client.get(f"{citation}/page.png").headers["content-type"] == "image/png"
        assert client.get("/guest/demo/evidence/unknown").status_code == 404
        for kind in ("md", "html", "json", "csv", "bib", "ris"):
            report = client.get(f"/guest/demo/report/{kind}")
            assert report.status_code == 200
            assert report.headers["content-disposition"].startswith("attachment;")
        assert client.post("/guest/demo/sample", headers={"Origin": ORIGIN}).status_code == 401
        assert client.get("/api/cloud/workspaces").status_code == 401
    disabled = create_cloud_app(Auth(), Workspaces(), Pdfs(), origin=ORIGIN)
    with TestClient(disabled, base_url=ORIGIN) as client:
        assert client.get("/guest/").status_code == 404


def test_saved_reports_routes_use_only_the_current_workspace_session():
    workspaces = Workspaces()
    workspaces.save_report = lambda token, workspace, title, query: PAPER if token == "owner-token" else None
    workspaces.report = lambda token, workspace, report: {"id": str(report)} if token == "owner-token" else None
    workspaces.delete_report = lambda token, workspace, report: token == "owner-token"
    app = create_cloud_app(Auth(), workspaces, Pdfs(), origin=ORIGIN, saved_reports_enabled=True)
    route = f"/api/cloud/workspaces/{WORKSPACE}/evidence-reports"
    with TestClient(app, base_url=ORIGIN) as client:
        assert client.get(f"{route}/{PAPER}").status_code == 401
        login = sign_in(client)
        headers = {"Origin": ORIGIN, "X-RPN-CSRF": login.json()["csrf"]}
        created = client.post(route, json={"query": "quartz", "title": "Quartz report"}, headers=headers)
        assert created.status_code == 201 and created.json() == {"id": str(PAPER)}
        assert client.get(f"{route}/{PAPER}").status_code == 200
        login = sign_in(client, "b@example.test")
        headers = {"Origin": ORIGIN, "X-RPN-CSRF": login.json()["csrf"]}
        assert client.get(f"{route}/{PAPER}").status_code == 404
        assert client.delete(f"{route}/{PAPER}", headers=headers).status_code == 404


def test_workspace_routes_require_cookie_origin_and_csrf_and_do_not_return_tokens():
    app = create_cloud_app(Auth(), Workspaces(), Pdfs(), origin=ORIGIN)
    with TestClient(app, base_url=ORIGIN) as client:
        landing = client.get("/")
        assert landing.status_code == 200
        assert "cloud-app-assets/app-" in landing.text
        assert client.get("/sign-in", follow_redirects=False).headers["location"] == "/workspace"
        assert 'id="sign-in-form"' not in landing.text
        workspace = client.get("/workspace")
        assert workspace.status_code == 200 and "cloud-app-assets/app-" in workspace.text
        assert "no-store" in workspace.headers.get("Cache-Control", "")
        assert client.get("/api/cloud/workspaces").status_code == 401
        login = sign_in(client)
        assert set(login.json()) == {"csrf"}
        cookie = login.headers["set-cookie"]
        assert COOKIE in cookie and all(flag in cookie for flag in ("HttpOnly", "Secure", "SameSite=strict"))
        assert "owner-token" not in cookie and "refresh-token" not in cookie
        csrf = login.json()["csrf"]
        endpoint = "/api/cloud/workspaces"
        form = {"title": "Research"}
        assert client.post(endpoint, json=form, headers={"Origin": ORIGIN}).status_code == 403
        assert client.post(endpoint, json=form, headers={"Origin": "https://other.test", "X-RPN-CSRF": csrf}).status_code == 403
        headers = {"Origin": ORIGIN, "X-RPN-CSRF": csrf}
        assert client.post(endpoint, json=form, headers=headers).status_code == 201
        assert client.patch(f"{endpoint}/{WORKSPACE}", json={"title": "Updated", "theme": "dark"}, headers=headers).status_code == 200
        assert client.get(endpoint).json()[0]["title"] == "Updated"
        assert client.post("/api/cloud/sign-out", headers=headers).status_code == 204
        assert client.get(endpoint).status_code == 401


def test_private_pdf_checks_identity_and_blocks_uploads_in_the_web_app():
    app = create_cloud_app(Auth(), Workspaces(), Pdfs(), origin=ORIGIN)
    base = f"/api/cloud/workspaces/{WORKSPACE}/pdfs"
    with TestClient(app, base_url=ORIGIN) as owner, TestClient(app, base_url=ORIGIN) as other:
        assert owner.get(f"{base}/{PAPER}").status_code == 401
        login = sign_in(owner)
        sign_in(other, "b@example.test")
        headers = {"Origin": ORIGIN, "X-RPN-CSRF": login.json()["csrf"]}
        assert owner.get(base).json() == {"documents": [str(PAPER)]}
        assert other.get(base).status_code == 404
        assert other.get(f"{base}/{PAPER}").status_code == 404
        result = owner.get(f"{base}/{PAPER}", headers={"Range": "bytes=0-4"})
        assert result.status_code == 206 and result.content == b"%PDF-"
        assert result.headers["cache-control"] == "private, no-store"
        assert owner.post(base, content=b"%PDF-1.4", headers=headers | {"Content-Type": "application/pdf"}).status_code == 403
        assert owner.delete(f"{base}/{PAPER}", headers=headers).status_code == 204
        assert owner.get(f"{base}/{PAPER}").status_code == 404


def test_invalid_password_is_not_echoed_in_validation_errors():
    app = create_cloud_app(Auth(), Workspaces(), Pdfs(), origin=ORIGIN)
    with TestClient(app, base_url=ORIGIN) as client:
        password = "secret-" * 160
        result = client.post("/api/cloud/sign-in", json={"email": "a@example.test", "password": password},
                             headers={"Origin": ORIGIN})
        assert result.status_code == 422
        assert "secret-" not in result.text


def test_hosted_revocation_invalidates_the_local_workspace_session():
    pdfs = Pdfs()
    app = create_cloud_app(Auth(), Workspaces(), pdfs, origin=ORIGIN)
    with TestClient(app, base_url=ORIGIN) as client:
        sign_in(client)
        assert client.get("/api/cloud/workspaces").status_code == 200
        pdfs.revoked.add("owner-token")
        assert client.get("/api/cloud/workspaces").status_code == 401
        assert client.get("/api/cloud/session").json() == {"csrf": None}


def test_numerical_inspection_uses_current_verified_citation():
    identity = f"{'a' * 64}.100.1"
    citation = SimpleNamespace(id=identity, page=2, quote="At −2.5 C, the increase was 7%.", provenance="server_verified")
    workspaces = Workspaces()
    workspaces.citation = lambda token, workspace, identity: citation if token == "owner-token" and workspace == WORKSPACE else None
    app = create_cloud_app(Auth(), workspaces, Pdfs(), origin=ORIGIN, lexical_enabled=True)
    route = f"/api/cloud/workspaces/{WORKSPACE}/evidence/{identity}/numbers"
    with TestClient(app, base_url=ORIGIN) as client:
        assert client.get(route).status_code == 401
        sign_in(client)
        assert client.get(route).json() == {"citation_id": identity, "page": 2, "tokens": ["−2.5", "7%"], "truncated": False}
        citation.provenance = "client_extracted"
        assert client.get(route).status_code == 422
        sign_in(client, "b@example.test")
        assert client.get(route).status_code == 404


def test_saved_citation_resolves_only_for_authenticated_workspace_member():
    identity = f"{'a' * 64}.100.1"
    citation = SimpleNamespace(id=identity, paper_id="a" * 64, page=2, bbox=(1, 2, 30, 40),
                               section="Results", kind="text", quote="A stored exact source passage.",
                               provenance="server_verified")
    workspaces = Workspaces()
    workspaces.citation = lambda token, workspace, requested: (
        citation if token == "owner-token" and workspace == WORKSPACE and requested == identity else None
    )
    app = create_cloud_app(Auth(), workspaces, Pdfs(), origin=ORIGIN, lexical_enabled=True)
    route = f"/api/cloud/workspaces/{WORKSPACE}/citations/{identity}"
    with TestClient(app, base_url=ORIGIN) as client:
        assert client.get(route).status_code == 401
        sign_in(client)
        assert client.get(route).json()["quote"] == citation.quote
        sign_in(client, "b@example.test")
        assert client.get(route).status_code == 404


def test_reviewed_staging_pdf_remains_attachment():
    from hashlib import sha256
    from pathlib import Path

    pdfs = Pdfs()
    data = b"%PDF-1.4"
    hash_value = sha256(data).hexdigest()
    pdfs.claim_ingestion = lambda: None
    app = create_cloud_app(Auth(), Workspaces(), pdfs, origin=ORIGIN, ingestion_enabled=True,
                           allowed_upload_hashes={hash_value}, inline_pdf_hashes={"a" * 64},
                           preview_interpreter=Path("/reviewed/python"))
    with TestClient(app, base_url=ORIGIN) as client:
        sign_in(client)
        result = client.get(f"/api/cloud/workspaces/{WORKSPACE}/pdfs/{PAPER}")
        assert result.content == data
        assert result.headers["content-disposition"].startswith("attachment")


def test_cloud_discovery_requires_workspace_ownership_and_explicit_consent():
    queries = []
    discovery = SimpleNamespace(search=lambda *args: queries.append(args) or {"records": [], "providers": []})
    app = create_cloud_app(Auth(), Workspaces(), Pdfs(), origin=ORIGIN, discovery=discovery)
    with TestClient(app, base_url=ORIGIN) as client:
        login = sign_in(client)
        headers = {"Origin": ORIGIN, "X-RPN-CSRF": login.json()["csrf"]}
        path = f"/api/cloud/workspaces/{WORKSPACE}/discovery"
        request = {"filters": {"query": "climate"}, "allow_external": True}
        assert client.post(path, json=request, headers=headers).status_code == 404
        client.post("/api/cloud/workspaces", json={"title": "Research"}, headers=headers)
        assert client.post(path, json=request | {"allow_external": False}, headers=headers).status_code == 422
        assert not queries
        assert client.post(path, json=request, headers=headers).status_code == 200
        assert len(queries) == 1


def test_approved_upload_uses_queue_and_rejects_other_bytes(monkeypatch):
    from hashlib import sha256
    from pathlib import Path

    monkeypatch.setattr("navigator.cloud_web.process_ingestion_job", lambda *args, **kwargs: False)
    pdfs = Pdfs()
    payload = b"%PDF-1.4"
    queued = []
    pdfs.enqueue_ingestion = lambda actor, workspace, data: queued.append(data) or PAPER
    pdfs.ingestion_status = lambda actor, workspace: [{"document": str(PAPER), "state": "queued", "attempts": 0}]
    app = create_cloud_app(Auth(), Workspaces(), pdfs, origin=ORIGIN, ingestion_enabled=True,
                           allowed_upload_hashes={sha256(payload).hexdigest()}, preview_interpreter=Path("/reviewed/python"))
    base = f"/api/cloud/workspaces/{WORKSPACE}/pdfs"
    with TestClient(app, base_url=ORIGIN) as client:
        login = sign_in(client)
        headers = {"Origin": ORIGIN, "X-RPN-CSRF": login.json()["csrf"], "Content-Type": "application/pdf"}
        assert client.post(base, content=payload + b" changed", headers=headers).status_code == 403
        assert client.post(base, content=payload, headers=headers).status_code == 202
        assert queued == [payload]
        assert client.get(f"{base}/ingestion").json()["jobs"][0]["state"] == "queued"
        assert client.get(f"{base}/{PAPER}").headers["content-disposition"] == 'inline; filename="document.pdf"'


def test_highlight_requires_exact_source_bytes_and_owner(monkeypatch):
    from hashlib import sha256
    from pathlib import Path

    digest = sha256(b"%PDF-1.4").hexdigest()
    citation = SimpleNamespace(paper_id=digest, page=1, bbox=(1, 2, 3, 4))
    workspaces = Workspaces()
    workspaces.citation = lambda token, workspace, identity: citation if token == "owner-token" else None
    monkeypatch.setattr("navigator.cloud_ingestion._run_confined", lambda *args: b"\x89PNG\r\n\x1a\nfixture")
    pdfs = Pdfs()
    app = create_cloud_app(Auth(), workspaces, pdfs, origin=ORIGIN, preview_interpreter=Path("/reviewed/python"))
    base = f"/api/cloud/workspaces/{WORKSPACE}/pdfs/{PAPER}/citations/{digest}.100.1/preview"
    with TestClient(app, base_url=ORIGIN) as client:
        assert client.get(base).status_code == 401
        sign_in(client)
        response = client.get(base)
        assert response.status_code == 200
        assert response.headers["cache-control"] == "private, no-store"
        citation.paper_id = "b" * 64
        assert client.get(base).status_code == 404
        sign_in(client, "b@example.test")
        assert client.get(base).status_code == 404


def test_qualified_upload_accepts_non_fixture_file_above_pilot_limit(monkeypatch):
    from pathlib import Path

    from navigator.private_pdf_delivery import MAX_PDF_BYTES, QUALIFIED_PDF_BYTES

    monkeypatch.setattr("navigator.cloud_web.process_ingestion_job", lambda *args, **kwargs: False)
    pdfs = Pdfs()
    received = []
    pdfs.enqueue_ingestion = lambda actor, workspace, data: received.append((actor.user, workspace, len(data))) or PAPER
    app = create_cloud_app(Auth(), Workspaces(), pdfs, origin=ORIGIN, ingestion_enabled=True,
                           preview_interpreter=Path("/reviewed/python"), qualified_uploads=True)
    path = f"/api/cloud/workspaces/{WORKSPACE}/pdfs"
    with TestClient(app, base_url=ORIGIN) as client:
        headers = {"Origin": ORIGIN, "Content-Type": "application/pdf"}
        assert client.post(path, content=b"%PDF-1.4", headers=headers).status_code == 401
        assert client.get("/api/cloud/capabilities").json()["pdf_upload"] == {
            "max_bytes": QUALIFIED_PDF_BYTES, "max_pages": 24, "approved_files_only": False,
        }
        login = sign_in(client)
        headers["X-RPN-CSRF"] = login.json()["csrf"]
        payload = b"%PDF-1.4".ljust(MAX_PDF_BYTES + 1, b"x")
        assert client.post(path, content=payload, headers=headers).status_code == 202
        assert received == [("owner-token", WORKSPACE, len(payload))]


def test_reader_rechecks_ownership_for_each_page(monkeypatch):
    from pathlib import Path

    png = b"\x89PNG\r\n\x1a\nfixture"
    rendered = []

    def render(source, page, **kwargs):
        rendered.append((source, page))
        return png

    monkeypatch.setattr("navigator.cloud_web.render_document_page", render)
    pdfs = Pdfs()
    app = create_cloud_app(Auth(), Workspaces(), pdfs, origin=ORIGIN, preview_interpreter=Path("/reviewed/python"))
    path = f"/api/cloud/workspaces/{WORKSPACE}/pdfs/{PAPER}/pages"
    with TestClient(app, base_url=ORIGIN) as client:
        assert client.get(f"{path}/1/preview").status_code == 401
        sign_in(client, "b@example.test")
        assert client.get(f"{path}/1/preview").status_code == 404
        sign_in(client)
        response = client.get(f"{path}/1/preview")
        assert response.content == png
        assert response.headers["cache-control"] == "private, no-store"
        assert client.get(f"{path}/99/preview").status_code == 404
        pdfs.live = False
        assert client.get(f"{path}/1/preview").status_code == 404
    assert rendered == [(b"%PDF-1.4", 1)]


def test_assistant_falls_back_to_stored_evidence_when_provider_budget_is_exhausted():
    from navigator.cloud_workspaces import SearchCitation
    from navigator.providers import ProviderBudgetExceeded

    passage = SearchCitation(
        id=f"{'a' * 64}.100.1", paper_id="a" * 64, page=1, bbox=(1, 2, 3, 4),
        section=None, kind="text", quote="Exact evidence.", provenance="authored_fixture", document_id=PAPER,
    )
    workspaces = Workspaces()
    workspaces.search_evidence = lambda *args: [passage]
    workspaces.search_selected_evidence = lambda *args: [passage]
    called = []

    def unavailable(*args, **kwargs):
        called.append(True)
        raise ProviderBudgetExceeded("secret provider response")

    app = create_cloud_app(Auth(), workspaces, Pdfs(), origin=ORIGIN, lexical_enabled=True, research_desk=True,
                           research_provider=SimpleNamespace(answer=unavailable))
    route = f"/api/cloud/workspaces/{WORKSPACE}/research-assistant"
    with TestClient(app, base_url=ORIGIN) as client:
        login = sign_in(client)
        headers = {"Origin": ORIGIN, "X-RPN-CSRF": login.json()["csrf"]}
        first = client.post(route, json={"query": "Evidence", "allow_external": False}, headers=headers)
        assert first.json()["mode"] == "evidence" and not called
        assert first.json()["evidence_state"] == "candidates_available"
        unscoped = client.post(route, json={"query": "Evidence", "allow_external": True}, headers=headers)
        assert unscoped.status_code == 422 and not called
        fallback = client.post(route, json={"query": "Evidence", "allow_external": True,
                                            "document_ids": [str(PAPER)]}, headers=headers)
        assert fallback.json()["external_unavailable"]
        assert fallback.json()["evidence"][0]["id"] == passage.id
        assert "secret provider response" not in fallback.text
        assert called == [True]


def test_hosted_assistant_marks_an_empty_search_insufficient_without_claiming_support():
    workspaces = Workspaces()
    workspaces.search_evidence = lambda *args: []
    app = create_cloud_app(Auth(), workspaces, Pdfs(), origin=ORIGIN, lexical_enabled=True)
    with TestClient(app, base_url=ORIGIN) as client:
        login = sign_in(client)
        response = client.post(f"/api/cloud/workspaces/{WORKSPACE}/research-assistant",
                               json={"query": "unrepresented topic", "allow_external": False},
                               headers={"Origin": ORIGIN, "X-RPN-CSRF": login.json()["csrf"]})
    assert response.status_code == 200
    assert response.json()["evidence"] == []
    assert response.json()["evidence_state"] == "insufficient"
    assert response.json()["answer"] == ""


def test_dense_only_result_retains_the_exact_pdf_link():
    from navigator.cloud_workspaces import SearchCitation

    passage = SearchCitation(
        id=f"{'a' * 64}.100.1", paper_id="a" * 64, page=2, bbox=(1, 2, 3, 4),
        section=None, kind="text", quote="Exact evidence.", provenance="authored_fixture", document_id=PAPER,
    )
    workspaces = Workspaces()
    workspaces.search_evidence = lambda *args: []
    workspaces.search_selected_evidence = lambda *args: []
    pdfs = Pdfs()
    def search_vectors(actor, workspace, vector, documents):
        assert documents == [PAPER]
        return [passage]
    pdfs.search_workspace_vectors = search_vectors
    app = create_cloud_app(Auth(), workspaces, pdfs, origin=ORIGIN, lexical_enabled=True, research_desk=True,
                           research_provider=SimpleNamespace(embed=lambda *args, **kwargs: [1.0],
                                                             answer=lambda *args, **kwargs: {"answer": "Found it.", "citations": [passage.id]}))
    route = f"/api/cloud/workspaces/{WORKSPACE}/research-assistant"
    with TestClient(app, base_url=ORIGIN) as client:
        login = sign_in(client)
        headers = {"Origin": ORIGIN, "X-RPN-CSRF": login.json()["csrf"]}
        result = client.post(route, json={
            "query": "Evidence", "allow_external": True, "retrieval": "dense",
            "document_ids": [str(PAPER)],
        }, headers=headers)
    assert result.status_code == 200
    assert result.json()["evidence"][0] == passage.model_dump(mode="json")
    assert result.json()["evidence_state"] == "support_unverified"
    assert result.json()["mode"] == "external" and result.json()["answer"] == "Found it."


def test_hybrid_answer_uses_ranked_eligible_passages_only():
    from navigator.cloud_workspaces import SearchCitation

    fixture = SearchCitation(
        id=f"{'a' * 64}.100.1", paper_id="a" * 64, page=1, bbox=(1, 2, 3, 4),
        section=None, kind="text", quote="Published evidence.", provenance="authored_fixture", document_id=PAPER,
    )
    private = fixture.model_copy(update={
        "id": f"{'b' * 64}.100.1", "paper_id": "b" * 64, "provenance": "server_verified",
    })
    workspaces = Workspaces()
    workspaces.search_evidence = lambda *args: [private, fixture]
    workspaces.search_selected_evidence = lambda *args: [private, fixture]
    pdfs = Pdfs()
    def search_vectors(actor, workspace, vector, documents):
        assert documents == [PAPER]
        return [fixture]
    pdfs.search_workspace_vectors = search_vectors
    sent = []

    def answer(actor, workspace, question, evidence, *, consent):
        assert consent is True
        sent.extend(evidence)
        return {"answer": "Based on the cited passage.", "citations": [fixture.id]}

    app = create_cloud_app(Auth(), workspaces, pdfs, origin=ORIGIN, lexical_enabled=True, research_desk=True,
                           research_provider=SimpleNamespace(embed=lambda *args, **kwargs: [1.0], answer=answer))
    with TestClient(app, base_url=ORIGIN) as client:
        login = sign_in(client)
        headers = {"Origin": ORIGIN, "X-RPN-CSRF": login.json()["csrf"]}
        result = client.post(f"/api/cloud/workspaces/{WORKSPACE}/research-assistant",
                             json={"query": "Evidence", "allow_external": True, "retrieval": "hybrid",
                                   "document_ids": [str(PAPER)]},
                             headers=headers)
    assert result.status_code == 200
    assert result.json()["mode"] == "external" and result.json()["retrieval"] == "hybrid"
    assert result.json()["evidence_state"] == "support_unverified"
    assert result.json()["evidence"] == [fixture.model_dump(mode="json")]
    assert {item.id for item in sent} == {private.id, fixture.id}


def test_external_embedding_accepts_only_consented_verified_workspace_citations():
    citation_id = "c" * 64 + ".100.1"
    citation = SimpleNamespace(id=citation_id, quote="A verified user paper passage.",
                               provenance="server_verified", paper_id="c" * 64)
    workspaces = Workspaces()
    workspaces.citation = lambda token, workspace, identity: (
        citation if token == "owner-token" and workspace == WORKSPACE and identity == citation_id else None
    )
    saved = []
    pdfs = Pdfs()

    def store(actor, workspace, source_id, vector, *, consent):
        saved.append((actor.user, workspace, source_id, vector, consent))
        return True

    pdfs.store_workspace_vector = store
    provider = SimpleNamespace(embed=lambda actor, workspace, text, *, purpose, consent:
                               [1.0] + [0.0] * 767)
    app = create_cloud_app(Auth(), workspaces, pdfs, origin=ORIGIN, lexical_enabled=True,
                           research_provider=provider)
    route = f"/api/cloud/workspaces/{WORKSPACE}/embeddings"
    with TestClient(app, base_url=ORIGIN) as client:
        login = sign_in(client)
        headers = {"Origin": ORIGIN, "X-RPN-CSRF": login.json()["csrf"]}
        payload = {"citation_id": citation_id, "allow_external": False}
        assert client.post(route, json=payload, headers=headers).status_code == 422
        assert not saved
        indexed = client.post(route, json=payload | {"allow_external": True}, headers=headers)
        assert indexed.status_code == 204
        assert saved == [("owner-token", WORKSPACE, citation_id, [1.0] + [0.0] * 767, True)]
        citation.provenance = "client_extracted"
        refused = client.post(route, json=payload | {"allow_external": True}, headers=headers)
        assert refused.status_code == 404
        assert len(saved) == 1
        other = sign_in(client, "b@example.test")
        other_headers = {"Origin": ORIGIN, "X-RPN-CSRF": other.json()["csrf"]}
        assert client.post(route, json=payload | {"allow_external": True}, headers=other_headers).status_code == 404


def test_research_desk_compares_exact_hosted_evidence_and_rejects_foreign_paper():
    from navigator.cloud_workspaces import ResearchPaper, SearchCitation

    identities = ["a" * 64, "b" * 64]
    papers = [ResearchPaper(
        id=identity, title=f"Paper {index}", authors=None, filename="document.pdf", doi=None,
        document_id=PAPER, page_count=2, provenance="server_verified", created_at="2026-12-04T01:00:00Z",
    ) for index, identity in enumerate(identities)]
    workspaces = Workspaces()
    workspaces.research_papers = lambda token, workspace: papers if token == "owner-token" else []

    def native_sources(token, workspace, identity):
        quote = "The random seed was 73." if identity == identities[0] else "The experiment concluded."
        return [SearchCitation(id=f"{identity}.100.1", paper_id=identity, document_id=PAPER,
                               page=1, bbox=(1, 2, 40, 20), section=None, kind="text",
                               quote=quote, provenance="server_verified")]

    workspaces.reporting_sources = native_sources
    workspaces.search_selected_evidence = lambda token, workspace, query, ids: native_sources(
        token, workspace, identities[0],
    ) if token == "owner-token" and ids == [PAPER] else []
    app = create_cloud_app(Auth(), workspaces, Pdfs(), origin=ORIGIN, lexical_enabled=True, research_desk=True)
    route = f"/api/cloud/workspaces/{WORKSPACE}"
    with TestClient(app, base_url=ORIGIN) as client:
        assert client.get(route + "/research-papers").status_code == 401
        headers = {"Origin": ORIGIN, "X-RPN-CSRF": sign_in(client).json()["csrf"]}
        result = client.post(route + "/reporting-comparison", json={"paper_ids": identities}, headers=headers)
        assert result.status_code == 200
        left, right = [next(item for item in paper["items"] if item["key"] == "seed")
                       for paper in result.json()["comparisons"]]
        assert left["evidence"]["passage_id"] == f"{identities[0]}.100.1"
        assert left["evidence"]["quote"] == "The random seed was 73."
        assert right["state"] == "not_found" and right["evidence"] is None
        selected = {"query": "random seed", "allow_external": False, "document_ids": [str(PAPER)]}
        search = client.post(route + "/research-assistant", json=selected, headers=headers)
        assert search.json()["evidence"][0]["id"] == left["evidence"]["passage_id"]
        opted_in = client.post(route + "/research-assistant",
                               json=selected | {"allow_external": True}, headers=headers)
        assert opted_in.status_code == 503
        assert opted_in.json()["detail"].startswith("GEMINI_PROVIDER_NOT_CONFIGURED:")
        other = {"Origin": ORIGIN, "X-RPN-CSRF": sign_in(client, "b@example.test").json()["csrf"]}
        assert client.post(route + "/reporting-comparison", json={"paper_ids": identities}, headers=other).status_code == 404


def test_staging_provider_trial_is_limited_to_configured_identity():
    class IndependentAuth(Auth):
        def sign_in(self, email, password):
            result = super().sign_in(email, password)
            return CloudSession(UUID(int=2), result.access_token, result.refresh_token) if email.startswith("b@") else result

    workspaces = Workspaces()
    workspaces.search_evidence = lambda *args: []
    provider = SimpleNamespace()
    app = create_cloud_app(IndependentAuth(), workspaces, Pdfs(), origin=ORIGIN, lexical_enabled=True,
                           research_provider=provider, research_test_users={UUID(int=1)})
    base = f"/api/cloud/workspaces/{WORKSPACE}"
    with TestClient(app, base_url=ORIGIN) as client:
        assert not client.get("/api/cloud/capabilities").json()["gemini"]
        other = sign_in(client, "b@example.test")
        headers = {"Origin": ORIGIN, "X-RPN-CSRF": other.json()["csrf"]}
        assert not client.get("/api/cloud/capabilities").json()["gemini"]
        assert client.get("/api/cloud/capabilities").json()["gemini_status"] == "account_not_eligible"
        assert client.post(f"{base}/embeddings", json={"citation_id": "a" * 64 + ".100.1",
                           "allow_external": True}, headers=headers).status_code == 404
        answer = client.post(f"{base}/research-assistant", json={"query": "fixture", "allow_external": True},
                             headers=headers)
        assert answer.status_code == 403
        assert answer.json()["detail"].startswith("GEMINI_ACCOUNT_NOT_ELIGIBLE:")
        sign_in(client)
        assert client.get("/api/cloud/capabilities").json()["gemini"]


def test_document_level_research_question_intent_expands_broad_questions():
    from navigator.cloud_web import research_question_intent

    assert research_question_intent("can u explain what is the main motive behind this paper")
    assert "objective" in research_question_intent("Summarize this study")
    assert "methodology" in research_question_intent("Explain the proposed method")
    assert "limitations" in research_question_intent("What are the limitations?")
    assert research_question_intent("What color is the cover?") is None


def test_broad_paper_objective_question_uses_document_level_search_terms():
    from navigator.cloud_workspaces import SearchCitation

    passage = SearchCitation(
        id="a" * 64 + ".100.1", paper_id="a" * 64, page=1, bbox=(1, 2, 3, 4),
        section="Abstract", kind="text", quote="The objective was to examine the proposed method.",
        provenance="server_verified", document_id=PAPER,
    )
    calls = []
    workspaces = Workspaces()
    workspaces.search_selected_evidence = lambda token, workspace, query, ids: (
        calls.append(query) or ([passage] if "abstract" in query.lower() else [])
    )
    app = create_cloud_app(Auth(), workspaces, Pdfs(), origin=ORIGIN,
                           lexical_enabled=True, research_desk=True)
    with TestClient(app, base_url=ORIGIN) as client:
        headers = {"Origin": ORIGIN, "X-RPN-CSRF": sign_in(client).json()["csrf"]}
        response = client.post(
            f"/api/cloud/workspaces/{WORKSPACE}/research-assistant",
            json={"query": "can u explain what is the main motive behind this paper",
                  "allow_external": False, "document_ids": [str(PAPER)]},
            headers=headers,
        )
    assert response.status_code == 200
    assert response.json()["evidence"][0]["quote"] == passage.quote
    assert calls[0] == "can u explain what is the main motive behind this paper"
    assert calls[-1].startswith("abstract OR introduction")


def test_selected_comparison_preserves_specific_matches_and_adds_section_evidence():
    from navigator.cloud_web import rank_selected_evidence
    from navigator.cloud_workspaces import SearchCitation

    def passage(paper, number, section, kind="text"):
        return SearchCitation(id=paper * 64 + f".100.{number}", paper_id=paper * 64, page=1,
                              bbox=(1, 2, 3, 4), section=section, kind=kind, quote=f"Fixture passage {number}.",
                              provenance="server_verified", document_id=UUID(int=ord(paper)))

    direct = [passage("a", number, "Results") for number in range(1, 9)]
    other_background = passage("b", 1, "Introduction")
    other_heading = passage("b", 2, "Results", "heading")
    other_results = passage("b", 3, "Results")
    ranked = rank_selected_evidence("Compare the reported outcomes", direct,
                                    [other_background, other_heading, other_results, direct[0]],
                                    "result OR results OR outcome")
    assert ranked == [direct[0], other_results, *direct[1:7]]


def test_all_user_provider_mode_still_requires_an_authenticated_session():
    app = create_cloud_app(Auth(), Workspaces(), Pdfs(), origin=ORIGIN, lexical_enabled=True,
                           research_provider=SimpleNamespace(), research_test_users=None)
    with TestClient(app, base_url=ORIGIN) as client:
        assert client.get("/api/cloud/capabilities").json()["gemini"] is False
        login = sign_in(client)
        assert client.get("/api/cloud/capabilities").json()["gemini"] is True
        headers = {"Origin": ORIGIN, "X-RPN-CSRF": login.json()["csrf"]}
        assert client.post("/api/cloud/sign-out", headers=headers).status_code == 204
        assert client.get("/api/cloud/capabilities").json()["gemini"] is False


def test_gemini_gate_reason_is_visible_without_exposing_provider_configuration():
    app = create_cloud_app(
        Auth(), Workspaces(), Pdfs(), origin=ORIGIN, lexical_enabled=True,
        research_provider_unavailable_reason="free_tier_not_confirmed",
    )
    route = f"/api/cloud/workspaces/{WORKSPACE}/research-assistant"
    with TestClient(app, base_url=ORIGIN) as client:
        status = client.get("/api/cloud/capabilities").json()
        assert status["gemini"] is False
        assert status["gemini_status"] == "free_tier_not_confirmed"
        assert "key" not in str(status).lower()
        headers = {"Origin": ORIGIN, "X-RPN-CSRF": sign_in(client).json()["csrf"]}
        answer = client.post(route, json={"query": "Explain the paper", "allow_external": True}, headers=headers)
        assert answer.status_code == 503
        assert answer.json()["detail"].startswith("GEMINI_FREE_TIER_NOT_CONFIRMED:")


def test_gemini_trial_reports_missing_allowlist_as_operator_action():
    app = create_cloud_app(
        Auth(), Workspaces(), Pdfs(), origin=ORIGIN, lexical_enabled=True,
        research_provider_unavailable_reason="tester_allowlist_not_configured",
    )
    with TestClient(app, base_url=ORIGIN) as client:
        sign_in(client)
        status = client.get("/api/cloud/capabilities").json()
        assert status["gemini_status"] == "tester_allowlist_not_configured"
        assert status["gemini"] is False


def test_workspace_conversation_followup_and_history_are_scoped():
    from navigator.cloud_workspaces import SearchCitation

    passage = SearchCitation(id="a" * 64 + ".100.1", paper_id="a" * 64, page=1,
                             bbox=(1, 2, 3, 4), section=None, kind="text",
                             quote="Observed signal was 21.", provenance="server_verified", document_id=PAPER)
    workspaces, pdfs = Workspaces(), Pdfs()
    workspaces.create("owner-token", "Research")
    thread = str(UUID(int=33))
    history, questions, searches = [], [], []

    def search(token, workspace, query, document_ids):
        assert token == "owner-token" and workspace == WORKSPACE and document_ids == [PAPER]
        searches.append(query)
        return [passage] if query == "What was measured?" else []

    workspaces.search_selected_evidence = search

    def conversation(operation, actor, workspace, **fields):
        assert actor.user == "owner-token" and workspace == WORKSPACE
        if operation == "history":
            return history[:]
        if operation == "delete":
            assert fields["target"] == thread
            history.clear()
            return True
        assert fields["parent_thread"] == (thread if history else None)
        assert fields["sources"] == [passage.id]
        history.insert(0, {"thread_id": thread, "question": fields["question_text"], "answer": fields["answer_text"]})
        return thread

    def answer(actor, workspace, question, evidence, *, consent):
        assert consent and evidence == [passage]
        questions.append(question)
        return {"answer": "Observed signal was 21.", "citations": [passage.id]}

    pdfs.research_conversation = conversation
    app = create_cloud_app(Auth(), workspaces, pdfs, origin=ORIGIN, lexical_enabled=True, research_desk=True,
                           research_provider=SimpleNamespace(answer=answer), conversations_enabled=True)
    base = f"/api/cloud/workspaces/{WORKSPACE}"
    with TestClient(app, base_url=ORIGIN) as client:
        login = sign_in(client)
        headers = {"Origin": ORIGIN, "X-RPN-CSRF": login.json()["csrf"]}
        payload = {"query": "What was measured?", "document_ids": [str(PAPER)], "allow_external": True, "save_turn": True}
        assert client.post(f"{base}/research-assistant", json=payload, headers=headers).json()["thread_id"] == thread
        next_turn = payload | {"query": "What was its value?", "thread_id": thread}
        assert client.post(f"{base}/research-assistant", json=next_turn, headers=headers).json()["thread_id"] == thread
        assert questions == ["What was measured?", "Prior questions in this conversation:\nWhat was measured?\nCurrent follow-up: What was its value?"]
        assert searches == ["What was measured?", '"measured"', "What was its value?", "What was measured?"]
        unrelated = next_turn | {"query": "Who funded the study?", "allow_external": False, "save_turn": False}
        assert client.post(f"{base}/research-assistant", json=unrelated, headers=headers).json()["evidence"] == []
        assert searches[-2:] == ["Who funded the study?", '"funded" OR "study"'] and len(searches) == 6
        sign_in(client, "b@example.test")
        assert client.get(f"{base}/research-history").status_code == 404
        login = sign_in(client)
        headers = {"Origin": ORIGIN, "X-RPN-CSRF": login.json()["csrf"]}
        assert len(client.get(f"{base}/research-history").json()) == 2
        assert client.delete(f"{base}/research-history/{thread}", headers=headers).status_code == 204
        assert client.get(f"{base}/research-history").json() == []


def test_groq_requires_recipient_specific_consent_and_has_no_embedding_route():
    from navigator.cloud_workspaces import SearchCitation

    source = SearchCitation(id="b" * 64 + ".100.1", paper_id="b" * 64, page=1,
                            bbox=(1, 2, 3, 4), section="Results", kind="text",
                            quote="Observed 23 C.", provenance="server_verified", document_id=PAPER)
    workspaces = Workspaces()
    workspaces.search_selected_evidence = lambda *args: [source]
    calls = []

    def answer(*args, **kwargs):
        calls.append(kwargs["consent"])
        return {"answer": "Observed 23 C.", "citations": [source.id]}

    app = create_cloud_app(Auth(), workspaces, Pdfs(), origin=ORIGIN, lexical_enabled=True, research_desk=True,
                           research_provider=SimpleNamespace(answer=answer), research_provider_name="groq")
    base = f"/api/cloud/workspaces/{WORKSPACE}"
    with TestClient(app, base_url=ORIGIN) as client:
        assert client.get("/api/cloud/capabilities").json()["research_ai"]["status"] == "sign_in_required"
        headers = {"Origin": ORIGIN, "X-RPN-CSRF": sign_in(client).json()["csrf"]}
        caps = client.get("/api/cloud/capabilities").json()
        assert caps["gemini"] is False
        assert caps["research_ai"] == {"provider": "groq", "status": "available", "embeddings": False}
        payload = {"query": "Temperature?", "allow_external": True, "document_ids": [str(PAPER)]}
        assert client.post(f"{base}/research-assistant", json=payload, headers=headers).status_code == 409
        assert client.post(f"{base}/research-assistant", json=payload | {"external_provider": "gemini"}, headers=headers).status_code == 409
        payload["external_provider"] = "groq"
        assert client.post(f"{base}/research-assistant", json=payload | {"retrieval": "hybrid"}, headers=headers).status_code == 422
        assert client.post(f"{base}/embeddings", json={"citation_id": source.id, "allow_external": True}, headers=headers).status_code == 404
        assert calls == []
        result = client.post(f"{base}/research-assistant", json=payload, headers=headers)
        assert result.status_code == 200
        assert result.json()["provider"] == "groq"
        assert result.json()["evidence"][0]["id"] == source.id
        assert calls == [True]


def test_document_bge_consent_and_scope_are_independent_of_groq():
    import json

    from navigator.cloud_bge import CloudBge, QUERY_PREFIX
    from navigator.cloud_workspaces import ResearchPaper, SearchCitation

    source = SearchCitation(id="a" * 64 + ".100.1", paper_id="a" * 64, page=2, bbox=(1, 100, 300, 120),
                            section="Evaluation", kind="text", quote="The calibrated baseline was 23 degrees.",
                            provenance="server_verified", document_id=PAPER)
    lexical_source = SearchCitation(id="a" * 64 + ".100.2", paper_id="a" * 64, page=2, bbox=(1, 130, 300, 150),
                                    section="Evaluation", kind="text", quote="The control group used a calibrated chamber.",
                                    provenance="server_verified", document_id=PAPER)
    events = []
    pdfs = Pdfs()
    stored = {}

    def rpc(actor, workspace, operation, **params):
        if actor.user != "owner-token" or workspace != WORKSPACE:
            return None
        if operation == "sources":
            assert params == {"target": str(PAPER)}
            return {"indexed": len(stored), "indexed_ids": list(stored), "started_at": "2026-12-05T08:00:00Z",
                    "sources": [{"id": row.id, "text": row.quote} for row in (source, lexical_source)]}
        if operation == "index_state":
            return len(stored)
        if operation == "store":
            assert params["external_consent"]
            stored.update(params["vectors"])
            return True
        if operation == "index_state":
            return len(stored)
        if operation == "remove":
            stored.clear()
            return True
        if operation == "search":
            assert params["source_documents"] == [str(PAPER)]
            return [source] if stored else []
        raise AssertionError(operation)

    def send(request):
        payload = json.loads(request.data)
        assert request.full_url.startswith("https://api.cloudflare.com/")
        assert payload["pooling"] == "cls"
        events.extend(payload["text"])
        return {"success": True, "result": {"shape": [len(payload["text"]), 768],
                                               "data": [[1.0] + [0.0] * 767 for _ in payload["text"]]}}

    pdfs.bge_call = rpc
    cloudflare = CloudBge("a" * 32, "fixture", lambda *args: True, send=send)
    workspaces = Workspaces()
    workspaces.research_papers = lambda *args: [ResearchPaper(
        id="a" * 64, title="Fixture study", authors=None, filename="fixture.pdf", doi=None,
        document_id=PAPER, page_count=3, provenance="server_verified", created_at="2026-12-05T08:00:00Z",
    )]
    workspaces.reporting_sources = lambda *args: [source, lexical_source]
    lexical_queries = []
    def search_selected(_token, _workspace, query, _documents):
        lexical_queries.append(query)
        return [lexical_source] if query == '"temperature"' else []
    workspaces.search_selected_evidence = search_selected
    answer_inputs = []
    def answer(_actor, _workspace, _question, sources, **_kwargs):
        answer_inputs.append({row.id for row in sources})
        return {"answer": "23 degrees [1]", "citations": [source.id]}
    groq = SimpleNamespace(answer=answer)
    app = create_cloud_app(Auth(), workspaces, pdfs, origin=ORIGIN, lexical_enabled=True, research_desk=True,
                           research_provider=groq, research_provider_name="groq", document_embedder=cloudflare)
    base = f"/api/cloud/workspaces/{WORKSPACE}"
    path = base + f"/pdfs/{PAPER}/semantic-index"
    with TestClient(app, base_url=ORIGIN) as client:
        session = sign_in(client)
        headers = {"Origin": ORIGIN, "X-RPN-CSRF": session.json()["csrf"]}
        assert client.post(path, json={"embedding_provider": "cloudflare", "allow_external": False}, headers=headers).status_code == 422
        assert not events
        assert client.post(path, json={"embedding_provider": "cloudflare", "allow_external": True}, headers=headers).json()["indexed_chunks"] == 2
        assert client.post(path, json={"embedding_provider": "cloudflare", "allow_external": True}, headers=headers).json()["indexed_chunks"] == 2
        indexed = client.get(path)
        assert indexed.status_code == 200
        assert indexed.json() == {"status": "indexed", "indexed_chunks": 2, "candidate_chunks": 2,
                                  "coverage_percent": 100, "excluded_page_furniture": 0,
                                  "reindex_required": False, "manifest_indexed_chunks": 2,
                                  "searchable_indexed_chunks": 2, "stale_indexed_chunks": 0,
                                  "counts_consistent": True, "diagnostic_code": None, "provider": "cloudflare"}
        query = {"query": "What temperature?", "allow_external": True, "external_provider": "groq",
                 "retrieval": "hybrid", "document_ids": [str(PAPER)]}
        assert client.post(base + "/research-assistant", json=query, headers=headers).status_code == 422
        response = client.post(base + "/research-assistant", json=query | {"embedding_provider": "cloudflare"}, headers=headers)
        assert response.json()["retrieval"] == "hybrid"
        assert response.json()["keyword_results"] == 1
        assert response.json()["semantic_results"] == 1
        assert response.json()["retrieval_fallback_reason"] is None
        assert response.json()["evidence"][0]["id"] == source.id
        assert answer_inputs == [{source.id, lexical_source.id}]
        assert '"temperature"' in lexical_queries
        assert client.delete(path, headers=headers).status_code == 204
        assert client.get(path).json()["status"] == "not_indexed"
        fallback = client.post(base + "/research-assistant", json=query | {"embedding_provider": "cloudflare"}, headers=headers).json()
        assert fallback["retrieval"] == "hybrid_lexical_fallback"
        assert fallback["semantic_results"] == 0
        assert fallback["retrieval_fallback_reason"] == "no_indexed_passages"
        other = sign_in(client, "b@example.test")
        other_headers = {"Origin": ORIGIN, "X-RPN-CSRF": other.json()["csrf"]}
        assert client.get(path).status_code == 404
        assert client.post(path, json={"embedding_provider": "cloudflare", "allow_external": True}, headers=other_headers).status_code == 404
    assert len(events) == 3
    assert "Evaluation" in events[0] and source.quote in events[0] and lexical_source.quote in events[0]
    assert lexical_source.quote in events[1]
    assert events[2] == QUERY_PREFIX + "What temperature?"


def test_repeated_page_furniture_is_excluded_without_changing_citation_ids():
    from navigator.cloud_web import contextual_bge_sources, page_furniture_ids

    def row(ordinal, page, quote, bbox, section="Introduction", kind="text"):
        return SimpleNamespace(id=f"{'a' * 64}.{page}.{ordinal}",
                               paper_id="a" * 64, page=page, quote=quote, bbox=bbox,
                               section=section, kind=kind)

    passages = []
    for page in range(1, 5):
        passages.extend((row(1, page, f"SentireCache · Page {page}", (40, 5, 500, 20)),
                         row(2, page, f"The cache protocol stores trace {page} for later validation.",
                             (40, 120, 500, 150)),
                         row(3, page, "Journal of Reliable Systems · Volume 18", (40, 760, 500, 778)),
                         row(4, page, "The method used a private baseline.", (40, 730, 500, 748)),
                         row(5, page, f"Distinct footer note {page}.", (40, 475, 500, 490))))
    passages.append(SimpleNamespace(id=f"{'a' * 64}.5.1", paper_id="a" * 64, page=5,
                                    quote="5", bbox=(40, 490, 500, 500), section="", kind="text"))
    excluded = page_furniture_ids([passages])
    headers = {entry.id for entry in passages if entry.quote.startswith("SentireCache")}
    assert headers <= excluded
    footers = {entry.id for entry in passages if entry.quote.startswith("Journal of Reliable Systems")}
    assert footers <= excluded
    assert f"{'a' * 64}.5.1" in excluded
    assert all(entry.id not in excluded for entry in passages if entry.quote.startswith("The cache protocol"))
    assert all(entry.id not in excluded for entry in passages if entry.quote.startswith("The method used"))

    sources = contextual_bge_sources([{"id": passages[0].id}, {"id": passages[1].id}], passages, excluded)
    assert [source["id"] for source in sources] == [passages[1].id]
    assert "SentireCache" not in sources[0]["text"]


def test_research_lexical_expansion_keeps_specific_terms_and_uses_or_semantics():
    from navigator.cloud_web import research_lexical_expansion

    assert research_lexical_expansion("How does SentireCache reduce stale reads?") == (
        '"sentirecache" OR "reduce" OR "stale" OR "reads"'
    )
    assert research_lexical_expansion("How does it work?") is None


def test_index_status_requires_rebuild_when_existing_vectors_contain_repeated_headers():
    from navigator.cloud_workspaces import ResearchPaper, SearchCitation

    paper_id = "a" * 64
    rows = []
    for page in range(1, 4):
        rows.extend((
            SearchCitation(id=f"{paper_id}.{page}.1", paper_id=paper_id, page=page,
                bbox=(40, 8, 500, 24), section="Header", kind="text",
                quote="Journal of Reliable Systems · Volume 18", provenance="server_verified", document_id=PAPER),
            SearchCitation(id=f"{paper_id}.{page}.2", paper_id=paper_id, page=page,
                bbox=(40, 150, 500, 190), section="Results", kind="text",
                quote=f"The tested cache protocol reduced the replay latency by {page} percent.", provenance="server_verified",
                document_id=PAPER),
        ))
    candidates = [{"id": row.id, "text": row.quote} for row in rows]
    pdfs, workspaces = Pdfs(), Workspaces()
    pdfs.bge_call = lambda _actor, _workspace, operation, **_params: (
        ({"indexed": 0, "indexed_ids": [row["id"] for row in candidates],
          "started_at": "2026-12-05T08:00:00Z", "sources": candidates}
         if operation == "sources" else 6 if operation == "index_state" else None)
    )
    workspaces.research_papers = lambda *_args: [ResearchPaper(
        id=paper_id, title="Study", authors=None, filename="study.pdf", doi=None, document_id=PAPER,
        page_count=3, provenance="server_verified", created_at="2026-12-05T08:00:00Z",
    )]
    workspaces.reporting_sources = lambda *_args: rows
    app = create_cloud_app(Auth(), workspaces, pdfs, origin=ORIGIN, lexical_enabled=True,
                           research_desk=True, research_provider=SimpleNamespace(), research_provider_name="groq",
                           document_embedder=SimpleNamespace())
    path = f"/api/cloud/workspaces/{WORKSPACE}/pdfs/{PAPER}/semantic-index"
    with TestClient(app, base_url=ORIGIN) as client:
        login = sign_in(client)
        headers = {"Origin": ORIGIN, "X-RPN-CSRF": login.json()["csrf"]}
        status = client.get(path)
        assert status.status_code == 200
        assert status.json() == {
            "status": "inconsistent", "indexed_chunks": 3, "candidate_chunks": 3,
            "searchable_indexed_chunks": 6, "stale_indexed_chunks": 3,
            "coverage_percent": None, "excluded_page_furniture": 3,
            "reindex_required": True, "manifest_indexed_chunks": 0,
            "counts_consistent": False, "diagnostic_code": "index_state_mismatch", "provider": "cloudflare",
        }
        response = client.post(path, headers=headers,
                               json={"embedding_provider": "cloudflare", "allow_external": True})
        assert response.status_code == 409
        assert "inconsistent with searchable vectors" in response.json()["detail"]


def test_index_status_accepts_exact_filtered_index_with_excluded_page_decorations():
    """Filtered furniture may remain in the source manifest without making vectors stale."""
    from navigator.cloud_workspaces import ResearchPaper, SearchCitation

    paper_id = "c" * 64
    rows = []
    for page in range(1, 7):
        for ordinal in range(1, 4):
            rows.append(SearchCitation(
                id=f"{paper_id}.{page}.{ordinal}", paper_id=paper_id, page=page,
                bbox=(40, 8 + ordinal * 10, 500, 16 + ordinal * 10), section="Header", kind="text",
                quote="SentireCache · Journal of Reliable Systems", provenance="server_verified", document_id=PAPER,
            ))
        rows.append(SearchCitation(
            id=f"{paper_id}.{page}.4", paper_id=paper_id, page=page,
            bbox=(40, 150, 500, 190), section="Results", kind="text",
            quote=f"The cache protocol reduced measured replay latency by {page} percent.",
            provenance="server_verified", document_id=PAPER,
        ))
    furniture = {row.id for row in rows if row.section == "Header"}
    indexed_ids = [row.id for row in rows if row.id not in furniture]
    sources = [{"id": row.id, "text": row.quote} for row in rows]
    pdfs, workspaces = Pdfs(), Workspaces()
    pdfs.bge_call = lambda _actor, _workspace, operation, **_params: (
        ({"indexed": 6, "indexed_ids": indexed_ids, "started_at": "2026-12-05T08:00:00Z",
          "sources": sources} if operation == "sources" else 6 if operation == "index_state" else None)
    )
    workspaces.research_papers = lambda *_args: [ResearchPaper(
        id=paper_id, title="Study", authors=None, filename="study.pdf", doi=None, document_id=PAPER,
        page_count=6, provenance="server_verified", created_at="2026-12-05T08:00:00Z",
    )]
    workspaces.reporting_sources = lambda *_args: rows
    app = create_cloud_app(Auth(), workspaces, pdfs, origin=ORIGIN, lexical_enabled=True,
                           research_desk=True, research_provider=SimpleNamespace(), research_provider_name="groq",
                           document_embedder=SimpleNamespace())
    path = f"/api/cloud/workspaces/{WORKSPACE}/pdfs/{PAPER}/semantic-index"
    with TestClient(app, base_url=ORIGIN) as client:
        sign_in(client)
        status = client.get(path)
    assert status.status_code == 200
    body = status.json()
    assert body["status"] == "indexed"
    assert body["indexed_chunks"] == body["candidate_chunks"] == 6
    assert body["searchable_indexed_chunks"] == body["manifest_indexed_chunks"] == 6
    assert body["coverage_percent"] == 100
    assert body["excluded_page_furniture"] == 18
    assert body["stale_indexed_chunks"] == 0
    assert body["reindex_required"] is False
    assert body["counts_consistent"] is True


def test_claim_challenge_search_uses_selected_verified_workspace_papers():
    from navigator.cloud_workspaces import ResearchPaper, SearchCitation

    claim_id = UUID(int=42)
    source_paper, challenge_paper = "a" * 64, "b" * 64
    candidate = SearchCitation(
        id=f"{challenge_paper}.200.1", paper_id=challenge_paper, page=2, bbox=(40, 100, 500, 140),
        section="Results", kind="text", quote="Our experiments show that the opposite approach increases the failure rate by 18 percent.",
        provenance="server_verified", document_id=UUID(int=12),
    )
    workspaces, pdfs = Workspaces(), Pdfs()
    workspaces.research_papers = lambda actor, workspace: [
        ResearchPaper(id=source_paper, title="Source", authors=None, filename="source.pdf", doi=None,
                      document_id=PAPER, page_count=3, provenance="server_verified", created_at="2026-12-05T08:00:00Z"),
        ResearchPaper(id=challenge_paper, title="Challenge", authors=None, filename="challenge.pdf", doi=None,
                      document_id=UUID(int=12), page_count=3, provenance="server_verified", created_at="2026-12-05T08:00:00Z"),
    ] if actor == "owner-token" else []
    searched = []
    def search_selected(actor, workspace, query, documents):
        searched.append((actor, query, documents))
        return [candidate]
    workspaces.search_selected_evidence = search_selected
    pdfs.claim_graph = lambda actor, workspace, operation, options: {
        "claims": [{"id": str(claim_id), "paper_id": source_paper, "statement": "The source claim is supported by the original passage.", "reviews": []}],
        "edges": [],
    } if actor.user == "owner-token" and operation == "list" else None
    app = create_cloud_app(Auth(), workspaces, pdfs, origin=ORIGIN, lexical_enabled=True,
                           research_desk=True, claim_graph_enabled=True)
    path = f"/api/cloud/workspaces/{WORKSPACE}/claim-challenge-search"
    with TestClient(app, base_url=ORIGIN) as client:
        session = sign_in(client)
        headers = {"Origin": ORIGIN, "X-RPN-CSRF": session.json()["csrf"]}
        response = client.post(path, json={"claim_id": str(claim_id), "paper_ids": [challenge_paper]}, headers=headers)
        assert response.status_code == 200
        assert response.json()["method"] == "keyword"
        assert response.json()["candidates"][0]["citation_id"] == candidate.id
        assert "not verified contradictions" in response.json()["limitation"]
        assert searched == [("owner-token", "The source claim is supported by the original passage.", [UUID(int=12)])]
        other = sign_in(client, "b@example.test")
        other_headers = {"Origin": ORIGIN, "X-RPN-CSRF": other.json()["csrf"]}
        assert client.post(path, json={"claim_id": str(claim_id), "paper_ids": [challenge_paper]},
                           headers=other_headers).status_code == 404


def test_cloud_calculation_uses_exact_scoped_operands():
    from navigator.cloud_workspaces import SearchCitation

    source = SearchCitation(id="a" * 64 + ".100.1", paper_id="a" * 64, page=1, bbox=(1, 2, 3, 4),
                            section="Results", kind="text", quote="Latency fell from 250 ms to 200 ms.",
                            provenance="server_verified", document_id=PAPER)
    workspaces, pdfs = Workspaces(), Pdfs()
    workspaces.citation = lambda token, workspace, identity: (
        source if (token, workspace, identity) == ("owner-token", WORKSPACE, source.id) else None)
    saved = {}
    record = str(UUID(int=16))

    def records(actor, workspace, **values):
        assert actor.user == "owner-token" and workspace == WORKSPACE
        if values:
            assert values["sources"] == [source.id, source.id]
            saved.update(values["snapshot"])
            return {"id": record}
        return [saved | {"id": record}]

    pdfs.numerical_records = records
    app = create_cloud_app(Auth(), workspaces, pdfs, origin=ORIGIN, lexical_enabled=True, numerical_enabled=True)
    path = f"/api/cloud/workspaces/{WORKSPACE}/numerical-records"
    body = {"operation": "relative_change", "context_note": "Same metric and test settings.", "operands": [
        {"source_id": source.id, "original": "250", "unit": "ms"},
        {"source_id": source.id, "original": "200", "unit": "ms"},
    ]}
    with TestClient(app, base_url=ORIGIN) as client:
        login = sign_in(client)
        headers = {"Origin": ORIGIN, "X-RPN-CSRF": login.json()["csrf"]}
        response = client.post(path, json=body, headers=headers)
        assert response.status_code == 201
        assert response.json()["result"]["value"] == "-20.0"
        assert client.get(path).json()[0]["operands"][0]["source"]["id"] == source.id
        assert "quote" not in saved["operands"][0]["source"]
        body["operands"][0]["original"] = "999"
        assert client.post(path, json=body, headers=headers).status_code == 422


def test_research_gap_proposal_persists_scoped_exact_source_and_review():
    from navigator.cloud_workspaces import ResearchPaper, SearchCitation

    paper_id = "a" * 64
    claim_id = UUID(int=42)
    quote = "Our approach is limited to one dataset. External replication remains future work."
    source = SearchCitation(id=f"{paper_id}.2.1", paper_id=paper_id, page=2,
                            bbox=(40, 100, 500, 140), section="Limitations", kind="text", quote=quote,
                            provenance="server_verified", document_id=PAPER)
    node = {"id": str(claim_id), "citation_id": source.id, "paper_id": paper_id,
            "statement": "Our approach is limited to one dataset.",
            "context": {"limitation": "limited to one dataset"}, "reviews": []}
    workspaces, pdfs = Workspaces(), Pdfs()
    workspaces.research_papers = lambda *_args: [ResearchPaper(
        id=paper_id, title="Fixture study", authors=None, filename="fixture.pdf", doi=None,
        document_id=PAPER, page_count=2, provenance="server_verified", created_at="2026-12-05T08:00:00Z")]
    workspaces.citation = lambda _token, _workspace, identity: source if identity == source.id else None
    pdfs.claim_graph = lambda actor, _workspace, operation, _options: (
        {"claims": [node], "edges": []} if actor.user == "owner-token" and operation == "list" else None)
    records = []
    def scientific_records(actor, workspace, operation, options):
        if actor.user != "owner-token" or workspace != WORKSPACE:
            return None
        if operation == "save_gap":
            records.append(options)
            return {"id": str(UUID(int=43)), "existing": False}
        if operation == "review_gap":
            return options["record_id"] == str(UUID(int=43))
        if operation == "remove_gap":
            if options["record_id"] == str(UUID(int=43)) and records:
                records.clear()
                return True
            return False
        return [{"id": str(UUID(int=43)), "proposal": records[0]["proposal"],
                 "citation_id": source.id}] if records else []
    pdfs.scientific_records = scientific_records
    app = create_cloud_app(Auth(), workspaces, pdfs, origin=ORIGIN, lexical_enabled=True,
                           research_desk=True, claim_graph_enabled=True, research_gaps_enabled=True)
    path = f"/api/cloud/workspaces/{WORKSPACE}/research-gaps"
    with TestClient(app, base_url=ORIGIN) as client:
        login = sign_in(client)
        headers = {"Origin": ORIGIN, "X-RPN-CSRF": login.json()["csrf"]}
        assert client.get(path).json() == []
        saved = client.post(path, json={"claim_id": str(claim_id), "paper_ids": [paper_id]}, headers=headers)
        assert saved.status_code == 201
        assert records[0]["citation_id"] == source.id
        assert records[0]["proposal"]["source_quotation"] == quote
        assert "cannot establish global novelty" in records[0]["proposal"]["uncertainty"]
        assert client.get(path).json()[0]["citation_id"] == source.id
        assert client.post(f"{path}/{UUID(int=43)}/reviews", headers=headers,
                           json={"decision": "needs_review", "note": "Check other datasets."}).status_code == 204
        sign_in(client, "b@example.test")
        assert client.get(path).status_code == 404
        assert client.post(path, json={"claim_id": str(claim_id), "paper_ids": [paper_id]},
                           headers={"Origin": ORIGIN, "X-RPN-CSRF": client.cookies.get("csrf", "")}).status_code in (403, 404)
        restored = sign_in(client)
        restored_headers = {"Origin": ORIGIN, "X-RPN-CSRF": restored.json()["csrf"]}
        assert client.delete(f"{path}/{UUID(int=43)}", headers=restored_headers).status_code == 204
        assert client.get(path).json() == []


def test_private_gap_challenge_persists_exact_candidates_and_screenings():
    from navigator.cloud_workspaces import ResearchPaper, SearchCitation

    source_paper, other_paper = "a" * 64, "b" * 64
    exact = SearchCitation(id=f"{other_paper}.200.1", paper_id=other_paper, page=2,
                           bbox=(40, 100, 500, 140), section="Evaluation", kind="text",
                           quote="A replication on another dataset found that cache latency increases under load.",
                           provenance="server_verified", document_id=UUID(int=12))
    workspaces, pdfs = Workspaces(), Pdfs()
    workspaces.research_papers = lambda actor, workspace: [
        ResearchPaper(id=source_paper, title="Source", authors=None, filename="source.pdf", doi=None,
                      document_id=PAPER, page_count=3, provenance="server_verified", created_at="2026-12-05T08:00:00Z"),
        ResearchPaper(id=other_paper, title="Replication", authors=None, filename="other.pdf", doi=None,
                      document_id=UUID(int=12), page_count=3, provenance="server_verified", created_at="2026-12-05T08:00:00Z"),
    ] if actor == "owner-token" else []
    searched = []
    def search(actor, workspace, query, documents):
        searched.append((actor, workspace, documents))
        return [exact]
    workspaces.search_selected_evidence = search
    workspaces.reporting_sources = lambda actor, workspace, paper: [exact]
    gap_id, candidate_id = str(UUID(int=43)), str(UUID(int=44))
    gap = {"id": gap_id, "citation_id": f"{source_paper}.100.1",
           "source": {"paper_id": source_paper}, "scope": [source_paper, other_paper],
           "proposal": {"domain_terms": ["cache", "latency", "dataset"]}}
    runs = []
    def records(actor, workspace, operation, options):
        if actor.user != "owner-token" or workspace != WORKSPACE:
            return None
        if operation == "list_gaps":
            return [gap]
        if operation == "list_challenges":
            return runs
        if operation == "challenge_gap":
            assert options["candidates"] == [{"citation_id": exact.id,
                "matched_terms": ["cache", "dataset", "latency"], "screening_hint": "requires_full_text_review"}]
            runs.append({"id": str(UUID(int=45)), "gap_id": gap_id, "query": options["query"],
                         "candidates": [{"id": candidate_id, "citation_id": exact.id,
                                         "source": {"quote": exact.quote, "page": exact.page,
                                                    "paper_id": exact.paper_id}, "screenings": []}]})
            return {"id": runs[-1]["id"], "candidate_count": 1}
        if operation == "screen_gap":
            if options["candidate_id"] != candidate_id:
                return False
            runs[0]["candidates"][0]["screenings"].append(options)
            return True
    pdfs.scientific_records = records
    pdfs.claim_graph = lambda actor, workspace, operation, options: (
        {"claims": [{"id": str(UUID(int=42)), "citation_id": gap["citation_id"]}], "edges": []}
        if actor.user == "owner-token" and workspace == WORKSPACE and operation == "list" else None)
    app = create_cloud_app(Auth(), workspaces, pdfs, origin=ORIGIN, lexical_enabled=True,
                           research_desk=True, claim_graph_enabled=True, research_gaps_enabled=True)
    base = f"/api/cloud/workspaces/{WORKSPACE}"
    with TestClient(app, base_url=ORIGIN) as client:
        login = sign_in(client)
        headers = {"Origin": ORIGIN, "X-RPN-CSRF": login.json()["csrf"]}
        result = client.post(f"{base}/research-gaps/{gap_id}/challenges", headers=headers, json={})
        assert result.status_code == 201, result.text
        assert result.json()["candidate_count"] == 1
        assert searched == [("owner-token", WORKSPACE, [UUID(int=12)])]
        assert client.get(f"{base}/research-gap-challenges").json()[0]["candidates"][0]["citation_id"] == exact.id
        dependencies = client.get(f"{base}/research-gap-dependencies")
        assert dependencies.status_code == 200
        assert any(edge["role"] == "exact_candidate_evidence" for edge in dependencies.json()["edges"])
        screened = client.post(f"{base}/research-gap-challenges/{candidate_id}/screenings", headers=headers,
                               json={"verdict": "requires_full_text_review", "note": "Compare methods."})
        assert screened.status_code == 204
        assert len(runs[0]["candidates"][0]["screenings"]) == 1
        other = sign_in(client, "b@example.test")
        other_headers = {"Origin": ORIGIN, "X-RPN-CSRF": other.json()["csrf"]}
        assert client.get(f"{base}/research-gap-challenges").status_code == 404
        assert client.get(f"{base}/research-gap-dependencies").status_code == 404
        assert client.post(f"{base}/research-gaps/{gap_id}/challenges", headers=other_headers, json={}).status_code == 404


def test_scoped_claim_comparison_run_persists_original_deterministic_analysis():
    from navigator.cloud_workspaces import SearchCitation

    paper_a, paper_b = "a" * 64, "b" * 64
    left_id, right_id = str(UUID(int=51)), str(UUID(int=52))
    left = SearchCitation(id=f"{paper_a}.1.1", paper_id=paper_a, page=1, bbox=(1, 2, 100, 20),
                          section="Results", kind="text",
                          quote="Our results show cache latency decreased by 12 percent.",
                          provenance="server_verified", document_id=PAPER)
    right = SearchCitation(id=f"{paper_b}.1.1", paper_id=paper_b, page=1, bbox=(1, 2, 100, 20),
                           section="Results", kind="text",
                           quote="Our results show cache latency increased by 8 percent.",
                           provenance="server_verified", document_id=UUID(int=12))
    nodes = [{"id": left_id, "citation_id": left.id, "statement": left.quote, "context": {}, "reviews": []},
             {"id": right_id, "citation_id": right.id, "statement": right.quote, "context": {}, "reviews": []}]
    workspaces, pdfs = Workspaces(), Pdfs()
    workspaces.citation = lambda actor, workspace, identity: (
        {left.id: left, right.id: right}.get(identity) if actor == "owner-token" else None)
    pdfs.claim_graph = lambda actor, workspace, operation, options: (
        {"claims": nodes, "edges": []} if actor.user == "owner-token" and operation == "list" else None)
    saved = []
    def records(actor, workspace, operation, options):
        if actor.user != "owner-token" or workspace != WORKSPACE:
            return None
        if operation == "list_comparisons":
            return saved
        if operation == "save_comparison":
            assert options["left_citation_id"] == left.id and options["right_citation_id"] == right.id
            assert options["result"]["relationship"] == "insufficient_evidence"
            saved.append({"id": str(UUID(int=53)), "left_id": left_id, "right_id": right_id,
                          "result": options["result"], "reviews": []})
            return {"id": saved[-1]["id"]}
        if operation == "review_comparison":
            saved[0]["reviews"].append(options)
            return True
    pdfs.scientific_records = records
    app = create_cloud_app(Auth(), workspaces, pdfs, origin=ORIGIN, lexical_enabled=True,
                           research_desk=True, claim_graph_enabled=True, research_gaps_enabled=True)
    base = f"/api/cloud/workspaces/{WORKSPACE}/claim-comparison-runs"
    with TestClient(app, base_url=ORIGIN) as client:
        login = sign_in(client)
        headers = {"Origin": ORIGIN, "X-RPN-CSRF": login.json()["csrf"]}
        result = client.post(base, json={"source_id": left_id, "target_id": right_id}, headers=headers)
        assert result.status_code == 201, result.text
        assert result.json()["result"]["verification_status"] == "citation_validated"
        assert client.get(base).json()[0]["result"]["left_citation_id"] == left.id
        review = client.post(base + "/" + saved[0]["id"] + "/reviews", headers=headers,
                             json={"decision": "needs_review", "note": "Different contexts."})
        assert review.status_code == 204
        sign_in(client, "b@example.test")
        assert client.get(base).status_code == 404


def test_table_result_page_is_scoped_and_returns_exact_linked_cell():
    from navigator.cloud_workspaces import ResearchPaper, SearchCitation

    identity = "a" * 64
    def evidence(number, quote, box, kind="text"):
        return SearchCitation(id=f"{identity}.1.{number}", paper_id=identity, page=1,
                              bbox=box, section="Results", kind=kind, quote=quote,
                              provenance="server_verified", document_id=PAPER)
    caption = evidence(1, "Table 3. CIFAR-10 test accuracy", (10, 10, 300, 22), "table_caption")
    heading = evidence(2, "Top-1 Acc.", (184, 35, 240, 46))
    row = evidence(3, "Baseline", (20, 70, 145, 82))
    cell = evidence(4, "91.19 ± 0.18", (192, 70, 232, 82))
    full = evidence(5, "Baseline 91.19 ± 0.18 in the reported table experiment.", (20, 70, 240, 82))
    paper = ResearchPaper(id=identity, title="Fixture paper", filename="fixture.pdf", authors=None,
                          doi=None, page_count=1, provenance="server_verified", created_at="2026-12-07T00:00:00Z",
                          document_id=PAPER)
    workspaces, pdfs = Workspaces(), Pdfs()
    workspaces.research_papers = lambda token, workspace: [paper] if token == "owner-token" else []
    workspaces.table_page = lambda token, workspace, paper_id, page: (
        [caption, heading, row, cell, full] if token == "owner-token" and paper_id == identity and page == 1 else [])
    workspaces.table_context = lambda token, workspace, paper_id: []
    pdfs.claim_graph = lambda actor, workspace, operation, options: (
        {"claims": [], "edges": []} if actor.user == "owner-token" and operation == "list" else None)
    app = create_cloud_app(Auth(), workspaces, pdfs, origin=ORIGIN, lexical_enabled=True,
                           research_desk=True, claim_graph_enabled=True)
    url = f"/api/cloud/workspaces/{WORKSPACE}/table-result-candidates"
    with TestClient(app, base_url=ORIGIN) as client:
        login = sign_in(client)
        headers = {"Origin": ORIGIN, "X-RPN-CSRF": login.json()["csrf"]}
        found = client.post(url, json={"paper_id": identity, "page": 1}, headers=headers)
        assert found.status_code == 200, found.text
        result = found.json()["candidates"]
        assert len(result) == 1 and result[0]["score_citation_id"] == cell.id
        assert result[0]["context"]["dataset"] == "CIFAR-10"
        other = sign_in(client, "b@example.test")
        assert client.post(url, json={"paper_id": identity, "page": 1}, headers={
            "Origin": ORIGIN, "X-RPN-CSRF": other.json()["csrf"]}).status_code == 404


def test_scoped_multi_paper_synthesis_persists_exact_evidence_matrix():
    from navigator.cloud_workspaces import ResearchPaper, SearchCitation

    identities = ["a" * 64, "b" * 64]
    papers = [ResearchPaper(id=identity, title=f"Study {index}", authors=None,
                            filename=f"study-{index}.pdf", doi=None, document_id=UUID(int=index),
                            page_count=2, provenance="server_verified", created_at="2026-12-05T08:00:00Z")
              for index, identity in enumerate(identities, 1)]
    rows = [SearchCitation(id=f"{identity}.1.1", paper_id=identity, page=1, bbox=(40, 100, 500, 140),
                           section="Results", kind="text",
                           quote="Our results show that the cache method reduced latency on the benchmark dataset.",
                           provenance="server_verified", document_id=UUID(int=index))
            for index, identity in enumerate(identities, 1)]
    workspaces, pdfs = Workspaces(), Pdfs()
    workspaces.research_papers = lambda actor, workspace: papers if actor == "owner-token" else []
    workspaces.reporting_sources = lambda actor, workspace, identity: (
        [row for row in rows if row.paper_id == identity] if actor == "owner-token" else [])
    pdfs.claim_graph = lambda actor, workspace, operation, options: (
        {"claims": [], "edges": []} if actor.user == "owner-token" and operation == "list" else None)
    saved = []
    def records(actor, workspace, operation, options):
        if actor.user != "owner-token" or workspace != WORKSPACE:
            return None
        if operation == "list_syntheses":
            return [{"id": str(UUID(int=75)), "scope": item["scope"],
                     "source_ids": item["source_ids"], "reviews": []} for item in saved]
        if operation in {"list_gaps", "list_challenges", "list_comparisons", "list_stress", "list_semantic", "list_plans"}:
            return []
        if operation == "save_synthesis":
            assert set(options["source_ids"]) == {row.id for row in rows}
            saved.append(options)
            return {"id": str(UUID(int=75))}
        if operation == "get_synthesis":
            return {"id": str(UUID(int=75)), "payload": saved[0]["payload"]} if saved else None
        if operation == "remove_synthesis":
            saved.clear()
            return True
    pdfs.scientific_records = records
    app = create_cloud_app(Auth(), workspaces, pdfs, origin=ORIGIN, lexical_enabled=True,
                           research_desk=True, claim_graph_enabled=True, research_gaps_enabled=True)
    base = f"/api/cloud/workspaces/{WORKSPACE}/scientific-syntheses"
    with TestClient(app, base_url=ORIGIN) as client:
        login = sign_in(client)
        headers = {"Origin": ORIGIN, "X-RPN-CSRF": login.json()["csrf"]}
        result = client.post(base, headers=headers, json={"paper_ids": identities, "dimensions": ["results"]})
        assert result.status_code == 201, result.text
        assert all(cell["entries"][0]["citations"][0]["id"] in {row.id for row in rows}
                   for cell in result.json()["payload"]["rows"][0]["cells"])
        assert client.get(base + "/" + str(UUID(int=75))).json()["payload"]["scope"] == identities
        lineage = client.get(f"/api/cloud/workspaces/{WORKSPACE}/scientific-dependencies")
        assert lineage.status_code == 200
        assert sum(edge["role"] == "exact_matrix_evidence" for edge in lineage.json()["edges"]) == 2
        sign_in(client, "b@example.test")
        assert client.get(base).status_code == 404
        assert client.get(f"/api/cloud/workspaces/{WORKSPACE}/scientific-dependencies").status_code == 404
        assert client.post(base, headers={"Origin": ORIGIN, "X-RPN-CSRF": client.cookies.get("csrf", "")},
                           json={"paper_ids": identities, "dimensions": ["results"]}).status_code in (403, 404)


def test_scoped_stress_run_and_review_use_exact_selected_citations():
    from navigator.cloud_workspaces import ResearchPaper, SearchCitation

    first, second = "a" * 64, "b" * 64
    anchor = SearchCitation(id=f"{first}.1.1", paper_id=first, page=1, bbox=(40, 100, 500, 140),
        section="Results", kind="text", quote="Our results show cache latency decreased by 12 percent on the benchmark dataset.",
        provenance="server_verified", document_id=PAPER)
    candidate = SearchCitation(id=f"{second}.2.1", paper_id=second, page=2, bbox=(40, 120, 500, 170),
        section="Evaluation", kind="text", quote="The independent benchmark found cache latency increased by 8 percent under load.",
        provenance="server_verified", document_id=UUID(int=12))
    papers = [ResearchPaper(id=row.paper_id, title="Study", authors=None, filename="study.pdf", doi=None,
              document_id=row.document_id, page_count=3, provenance="server_verified",
              created_at="2026-12-05T08:00:00Z") for row in (anchor, candidate)]
    claim_id = str(UUID(int=80))
    node = {"id": claim_id, "paper_id": first, "citation_id": anchor.id,
            "statement": anchor.quote, "reviews": []}
    workspaces, pdfs = Workspaces(), Pdfs()
    workspaces.research_papers = lambda actor, workspace: papers if actor == "owner-token" else []
    workspaces.reporting_sources = lambda actor, workspace, identity: (
        [row for row in (anchor, candidate) if row.paper_id == identity] if actor == "owner-token" else [])
    workspaces.citation = lambda actor, workspace, identity: anchor if actor == "owner-token" and identity == anchor.id else None
    pdfs.claim_graph = lambda actor, workspace, operation, options: (
        {"claims": [node], "edges": []} if actor.user == "owner-token" and operation == "list" else None)
    saved = []
    def records(actor, workspace, operation, options):
        if actor.user != "owner-token" or workspace != WORKSPACE:
            return None
        if operation == "list_stress":
            return [{"id": str(UUID(int=81)), "claim_id": claim_id, "citation_id": anchor.id,
                     "source_ids": item["source_ids"], "reviews": []} for item in saved]
        if operation == "save_stress":
            assert candidate.id in options["source_ids"]
            saved.append(options)
            return {"id": str(UUID(int=81))}
        if operation == "get_stress":
            return {"id": str(UUID(int=81)), "payload": saved[0]["payload"]} if saved else None
        if operation == "review_stress":
            return options["evidence_ids"] == [candidate.id]
    pdfs.scientific_records = records
    app = create_cloud_app(Auth(), workspaces, pdfs, origin=ORIGIN, lexical_enabled=True,
                           research_desk=True, claim_graph_enabled=True, research_gaps_enabled=True)
    base = f"/api/cloud/workspaces/{WORKSPACE}/scientific-stress"
    with TestClient(app, base_url=ORIGIN) as client:
        login = sign_in(client)
        headers = {"Origin": ORIGIN, "X-RPN-CSRF": login.json()["csrf"]}
        result = client.post(base, headers=headers, json={"claim_id": claim_id, "paper_ids": [first, second]})
        assert result.status_code == 201, result.text
        assert result.json()["payload"]["lanes"]["conflict"][0]["citation_id"] == candidate.id
        assert client.get(base + "/" + str(UUID(int=81))).json()["payload"]["anchor"]["citation_id"] == anchor.id
        review = client.post(base + "/" + str(UUID(int=81)) + "/reviews", headers=headers,
            json={"outcome": "requires_further_investigation", "note": "Compare methods.",
                  "evidence_ids": [candidate.id]})
        assert review.status_code == 204
        sign_in(client, "b@example.test")
        assert client.get(base).status_code == 404
