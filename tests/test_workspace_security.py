"""Acceptance tests for authenticated authorization and per-workspace storage."""

import sqlite3
from time import monotonic, sleep

import pytest
from fastapi.testclient import TestClient

from navigator.admin import provision_workspace
from navigator.api import create_app, deployment_app
from navigator.auth import ACTOR, COOKIE, AccountStore, WorkspaceAccess, WorkspacePermission
from navigator.jobs import IngestionQueue
from navigator.research_provider import ResearchProvider
from navigator.reports import ReportDraft, save
from navigator.store import Corpus, fingerprint
from navigator.workspace_app import create_workspace_app
from navigator.workflows import Action, Definition, WorkflowQueue
from test_comparisons import study
from test_discovery import SampleTransport
from test_literature import protocol
from test_orchestration import SETTINGS as RESEARCH_SETTINGS, envelope
from test_retrieval import SETTINGS, FakeTransport
from test_workspace import paper_bytes

ORIGIN = "https://navigator.test"
PASSWORD = "offline workspace fixture password"


@pytest.fixture(scope="module")
def provisioned(tmp_path_factory):
    root = tmp_path_factory.mktemp("workspace-security")
    registry = AccountStore(root)
    registry.initialize()
    alice = registry.create_account("alice", PASSWORD)
    bob = registry.create_account("bob", PASSWORD)
    first = provision_workspace(registry, "alice", "Optical studies")
    second = provision_workspace(registry, "bob", "Thermal studies")
    return registry, alice, bob, first, second


def login(client, name):
    response = client.post("/api/account/login", json={"username": name, "password": PASSWORD},
                           headers={"Origin": ORIGIN})
    assert response.status_code == 204, response.text
    account = client.get("/api/account/session")
    assert account.status_code == 200, account.text
    return response, account.json()


def write(client, session, path, *, method="POST", **kwargs):
    return client.request(method, path, headers={"Origin": ORIGIN, "X-RPN-CSRF": session["csrf"]}, **kwargs)


def test_secure_login_expiry_rotation_throttle_and_fail_closed(provisioned, monkeypatch):
    registry, _, _, first, _ = provisioned
    monkeypatch.setenv("RPN_MODE", "authenticated")
    monkeypatch.delenv("RPN_AUTH_ROOT", raising=False)
    with pytest.raises(RuntimeError, match="requires"):
        deployment_app()
    with monkeypatch.context() as config:
        config.setenv("FORWARDED_ALLOW_IPS", "127.0.0.1, *")
        with pytest.raises(RuntimeError, match="explicit trusted proxy"):
            deployment_app()
    with pytest.raises(RuntimeError, match="canonical HTTPS"):
        create_workspace_app(registry.root, "http://navigator.test", create_app)
    with TestClient(create_workspace_app(registry.root, ORIGIN, create_app), base_url=ORIGIN) as client:
        assert client.get(f"/w/{first}/api/papers").status_code == 401
        assert client.get("/api/papers").status_code == 404
        attempt = client.post("/api/account/login", json={"username": "alice", "password": PASSWORD})
        assert attempt.status_code == 403
        invalid = client.post("/api/account/login", json={"username": "alice", "password": {"sample": PASSWORD}},
                              headers={"Origin": ORIGIN})
        assert invalid.status_code == 422 and PASSWORD not in invalid.text
        for user in ("alice", "unknown"):
            invalid = client.post("/api/account/login", json={"username": user, "password": "fixture wrong password"},
                                  headers={"Origin": ORIGIN})
            assert invalid.status_code == 401 and invalid.json()["detail"] == "Invalid username or password."
        response, session = login(client, "alice")
        cookie = response.headers["set-cookie"]
        assert "HttpOnly" in cookie and "Secure" in cookie and "SameSite=strict" in cookie and "Path=/" in cookie
        old_token = client.cookies[COOKIE]
        assert client.get(f"/w/{first}/api/papers").status_code == 200
        assert client.post(f"/w/{first}/api/evidence/search", json={"query": "sample"},
                           headers={"Origin": ORIGIN}).status_code == 403
        response, rotated = login(client, "alice")
        assert session["csrf"] != rotated["csrf"]
        assert registry.session(old_token) is None
        assert client.cookies[COOKIE] != old_token
        assert client.post("/api/account/logout", headers={"Origin": ORIGIN, "X-RPN-CSRF": session["csrf"]}).status_code == 403
        with registry.connect() as db:
            assert len(db.execute("SELECT verifier FROM sessions").fetchone()[0]) == 32
            db.execute("UPDATE sessions SET expires_at=1 WHERE actor_id=(SELECT id FROM accounts WHERE username='alice')")
        assert client.get("/api/account/session").status_code == 401
        _, session = login(client, "alice")
        assert write(client, session, "/api/account/logout").status_code == 204
        assert client.get(f"/w/{first}/api/papers").status_code == 401

        for _ in range(6):
            blocked = client.post("/api/account/login", json={"username": "throttled", "password": PASSWORD},
                                  headers={"Origin": ORIGIN})
            assert blocked.status_code == 401
        limited = client.post("/api/account/login", json={"username": "throttled", "password": PASSWORD},
                              headers={"Origin": ORIGIN})
        assert limited.status_code == 429 and limited.headers["retry-after"] == "300"


def test_workspace_gate_isolates_assets_jobs_artifacts_providers_and_fingerprints(provisioned):
    registry, alice_id, _, first, second = provisioned
    a, b = f"/w/{first}", f"/w/{second}"
    pdf = paper_bytes("Optical assay calibrated against a unique quartz specimen.")
    paper_id = fingerprint(pdf)
    corpus = Corpus(registry.corpus_path(first))
    claim = study(corpus, "Controlled specimen", "Optical response improved.")
    embed = FakeTransport()
    discovery = SampleTransport()
    app = create_workspace_app(registry.root, ORIGIN, create_app, workspace_options={
        first: {"embedding_settings": SETTINGS, "embedding_transport": embed, "discovery_transport": discovery},
        second: {"embedding_settings": SETTINGS, "embedding_transport": embed, "discovery_transport": discovery},
    })
    with TestClient(app, base_url=ORIGIN) as client:
        _, alice = login(client, "alice")
        assert {item["id"] for item in alice["workspaces"]} == {first}
        upload = write(client, alice, a + "/api/papers", files={"files": ("sample.pdf", pdf, "application/pdf")})
        assert upload.status_code == 200 and upload.json()[0]["status"] == "imported", upload.text
        search = write(client, alice, a + "/api/evidence/search", json={"query": "quartz"}).json()["matches"]
        passage = next(item["id"] for item in search if item["paper_id"] == paper_id)
        assert client.get(a + f"/api/evidence/{passage}/page.png").headers["content-type"] == "image/png"
        scope = {"paper_ids": [paper_id]}
        review = write(client, alice, a + "/api/research/literature", json=protocol()).json()
        route = a + f"/api/research/literature/{review['review_id']}"
        candidates = write(client, alice, route + "/papers", json=scope | {"protocol_id": review["id"]})
        assert candidates.status_code == 201
        candidate = client.get(route).json()["candidates"][0]
        screened = write(client, alice, route + f"/candidates/{candidate['id']}/screen", json={
            "protocol_id": review["id"], "stage": "full_text", "decision": "included",
            "reason": "Includes a calibration protocol.", "confirm": True,
        })
        assert screened.status_code == 201 and screened.json()["reviewer"] == alice_id
        indexed = write(client, alice, a + "/api/retrieval/index", json=scope | {"allow_external": True})
        assert indexed.status_code == 200, indexed.text
        assert client.get(a + "/api/retrieval/status").json()["daily_usage"]["requests"] > 0
        discovery_run = write(client, alice, a + "/api/discovery/search",
                              json={"query": "optical trees", "allow_external": True}).json()
        assert discovery_run["history_id"]
        workflow = write(client, alice, a + "/api/workflows", json=scope | {
            "template": "explore", "objective": "Find optical assay evidence",
        }).json()
        report = write(client, alice, a + "/api/reports", json=scope | {
            "template": "paper", "title": "Quartz calibration", "objective": "Record the optical assay.",
        }).json()
        job = write(client, alice, a + "/api/ingestion/jobs",
                    files={"files": ("queued.pdf", paper_bytes("A second fixture."), "application/pdf")}).json()[0]["job"]
        assert job["id"] and report["id"] and workflow["id"]
        _, bob = login(client, "bob")
        assert {item["id"] for item in bob["workspaces"]} == {second}
        assert client.get(a + "/").status_code == 404
        assert client.get(a + f"/api/evidence/{passage}/page.png").status_code == 404
        assert client.get(b + f"/api/evidence/{passage}").status_code == 404
        assert client.get(b + f"/api/evidence/{passage}/page.png").status_code == 404
        assert client.get(b + f"/api/papers/{paper_id}/structure").status_code == 404
        assert client.get(b + f"/api/ingestion/jobs/{job['id']}").status_code == 404
        assert client.get(b + f"/api/discovery/history/{discovery_run['history_id']}").status_code == 404
        assert client.get(b + "/api/retrieval/status").json()["daily_usage"]["requests"] == 0
        assert write(client, bob, b + "/api/evidence/search", json={"query": "quartz"}).json()["matches"] == []
        assert write(client, bob, b + "/api/retrieval/index", json=scope | {"allow_external": True}).status_code == 404
        for tail in (f"/api/reports/{report['id']}/export/json", f"/api/reports/{report['id']}/preview",
                     f"/api/workflows/{workflow['id']}/inspect", f"/api/workflows/{workflow['id']}/start"):
            assert write(client, bob, b + tail, json=scope).status_code == 404
        assert write(client, bob, b + f"/api/research/claims/{claim[1]}/reviews",
                     json={"paper_ids": [claim[0]], "decision": "confirmed", "note": "Synthetic"}).status_code == 404
        assert write(client, bob, b + f"/api/papers/{paper_id}", method="DELETE").status_code == 404
        assert write(client, bob, b + f"/api/ingestion/jobs/{job['id']}", method="DELETE").status_code == 404
        assert write(client, bob, a + f"/api/papers/{paper_id}", method="DELETE").status_code == 404
        upload = write(client, bob, b + "/api/papers", files={"files": ("independent.pdf", pdf, "application/pdf")})
        assert upload.json()[0]["status"] == "imported"
        assert client.get(b + f"/api/evidence/{passage}").json()["paper_id"] == paper_id
        with Corpus(registry.corpus_path(second)).connect() as db:
            assert db.execute("SELECT count(*) FROM passage_embeddings").fetchone()[0] == 0
            assert db.execute("SELECT count(*) FROM discovery_cache").fetchone()[0] == 0


def test_member_role_revocation_and_persisted_work_assignment(provisioned):
    registry, alice_id, bob_id, first, _ = provisioned
    registry.grant(first, "bob")
    corpus = Corpus(registry.corpus_path(first))
    paper, _, _ = study(corpus, "revocation", "Optical spectroscopy was measured.")
    scope = {"paper_ids": [paper]}
    a = f"/w/{first}"
    access = WorkspaceAccess(registry, first)
    embed = FakeTransport()
    try:
        app = create_workspace_app(registry.root, ORIGIN, create_app, workspace_options={
            first: {"embedding_settings": SETTINGS, "embedding_transport": embed},
        })
        with TestClient(app, base_url=ORIGIN) as client:
            _, bob = login(client, "bob")
            assert write(client, bob, a + "/api/evidence/search", json={"query": "spectroscopy"}).status_code == 200
            assert write(client, bob, a + "/api/retrieval/index", json=scope | {"allow_external": True}).status_code == 403
            assert not embed.requests
            assert client.get(a + "/api/retrieval/status").json()["embedding_status"] == "permission_required"
            registry.revoke(first, "bob")
            assert client.get(a + "/api/papers").status_code == 404
        registry.grant(first, "bob")
        ctx = ACTOR.set(bob_id)
        try:
            ingestion = IngestionQueue(corpus, access)
            pending = ingestion.submit("revoke.pdf", paper_bytes("Pending permission fixture."))
            workflows = WorkflowQueue(corpus, access)
            workflow = workflows.create(Definition(template="explore", objective="Study optical spectroscopy", **scope))
            workflows.action(workflow["id"], "start", Action(**scope))
        finally:
            ACTOR.reset(ctx)
        registry.revoke(first, "bob")
        # A new coordinator sees persisted work but cannot run it under expired membership.
        with TestClient(create_workspace_app(registry.root, ORIGIN, create_app), base_url=ORIGIN) as client:
            _, alice = login(client, "alice")
            end = monotonic() + 5
            while monotonic() < end:
                record = client.get(a + f"/api/ingestion/jobs/{pending['id']}").json()
                workflow_record = write(client, alice, a + f"/api/workflows/{workflow['id']}/inspect", json=scope).json()
                if record["status"] == "failed" and workflow_record["status"] == "failed":
                    break
                sleep(0.05)
            assert record["error"] == "Workspace authorization is required."
            assert workflow_record["reason"] == "workspace_authorization_required"
            assert workflow_record["actor_id"] == bob_id and workflow_record["actor_id"] != alice_id
            assert not workflow_record["steps"][0]["result"]
            assert client.get(a + f"/api/papers/{pending['paper_id']}/structure").status_code == 404
    finally:
        if registry.role(first, bob_id) == "member":
            registry.revoke(first, "bob")


def test_explicit_schema17_adoption_keeps_source_ids_and_unowned_data_private(tmp_path):
    source = Corpus(tmp_path / "local.sqlite3")
    source.initialize()
    paper, claim, passage = study(source, "adopted", "Delayed optical response was recorded.")
    local_queue = WorkflowQueue(source)
    scope = {"paper_ids": [paper]}
    workflow = local_queue.create(Definition(template="explore", objective="Inspect optical response", **scope))
    local_queue.action(workflow["id"], "start", Action(**scope))
    assert local_queue.run_one()
    report = save(source, ReportDraft(template="paper", title="Adopted optical study", objective="Record optical response.",
                                     **scope))
    with source.connect() as db:
        db.execute("ALTER TABLE ingestion_jobs DROP COLUMN actor_id")
        db.execute("ALTER TABLE research_workflows DROP COLUMN actor_id")
        db.execute("ALTER TABLE workflow_approvals DROP COLUMN actor_id")
        db.execute("PRAGMA user_version=17")
    original = source.path.read_bytes()
    registry = AccountStore(tmp_path / "accounts")
    registry.initialize()
    registry.create_account("owner", PASSWORD)
    registry.create_account("outsider", PASSWORD)
    identity = provision_workspace(registry, "owner", "Imported research", source.path)
    assert source.path.read_bytes() == original
    with pytest.raises(ValueError, match="already adopted"):
        provision_workspace(registry, "outsider", "Duplicate", source.path)
    with sqlite3.connect(registry.corpus_path(identity)) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 18
        assert db.execute("PRAGMA quick_check").fetchone()[0] == "ok"
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        assert db.execute("SELECT id FROM scientific_claims").fetchone()[0] == claim
    with TestClient(create_workspace_app(registry.root, ORIGIN, create_app), base_url=ORIGIN) as client:
        _, outsider = login(client, "outsider")
        assert outsider["workspaces"] == [] and client.get(f"/w/{identity}/api/papers").status_code == 404
        _, _ = login(client, "owner")
        assert client.get(f"/w/{identity}/api/evidence/{passage}").json()["paper_id"] == paper
        owner = client.get("/api/account/session").json()
        saved = write(client, owner, f"/w/{identity}/api/reports/{report['id']}/preview", json=scope)
        assert saved.json()["citations"][0]["id"] == passage
        run = write(client, owner, f"/w/{identity}/api/workflows/{workflow['id']}/inspect", json=scope)
        assert run.json()["status"] == "completed" and run.json()["actor_id"] is None


def test_external_approval_is_role_bound_and_revalidated_before_reservation(tmp_path):
    registry = AccountStore(tmp_path / "permissions")
    registry.initialize()
    owner = registry.create_account("research-owner", PASSWORD)
    member = registry.create_account("research-member", PASSWORD)
    workspace = provision_workspace(registry, "research-owner", "Approval gates")
    registry.grant(workspace, "research-member")
    corpus = Corpus(registry.corpus_path(workspace))
    paper, _, _ = study(corpus, "approval", "Optical response metric.")
    queue = WorkflowQueue(corpus, WorkspaceAccess(registry, workspace))
    calls = []

    def transport(_key, payload):
        calls.append(payload)
        return envelope({"queries": ["optical response"]})

    queue.provider = ResearchProvider(corpus, RESEARCH_SETTINGS, transport)
    scope = Action(paper_ids=[paper], confirmed=True)
    context = ACTOR.set(member)
    try:
        leaf = queue.create(Definition(template="explore", paper_ids=[paper], objective="Inspect optical response",
                                       refine_with_api=True, limits={"max_requests": 1, "max_input_tokens": 2500,
                                                                    "max_output_tokens": 192, "max_microusd": 4000}))
        assert queue.action(leaf["id"], "start", scope)["status"] == "awaiting_approval"
        with pytest.raises(WorkspacePermission):
            queue.action(leaf["id"], "approve", scope)
    finally:
        ACTOR.reset(context)
    context = ACTOR.set(owner)
    try:
        approved = queue.action(leaf["id"], "approve", scope)
    finally:
        ACTOR.reset(context)
    assert approved["approvals"][0]["actor_id"] == owner
    assert queue.run_one()
    registry.disable_account("research-owner")
    assert queue.run_one()
    failed = queue.inspect(leaf["id"], [paper])
    assert failed["status"] == "partially_completed" and failed["reason"] == "workspace_authorization_required"
    assert not calls and failed["usage"] == []
    with corpus.connect() as db:
        assert db.execute("SELECT count(*) FROM provider_usage").fetchone()[0] == 0
