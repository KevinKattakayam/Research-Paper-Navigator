import time

import pytest
from fastapi.testclient import TestClient

from navigator.api import create_app
from navigator.jobs import MAX_ATTEMPTS, IngestionQueue, QueueFull
from navigator.pdf_process import WorkerCancelled, WorkerFailure, _run, extract_in_worker
from navigator.store import Corpus, fingerprint
from test_workspace import paper_bytes

TERMINAL = {"completed", "partially_completed", "failed", "cancelled"}


def submit(client, name, pdf):
    response = client.post("/api/ingestion/jobs", files={"files": (name, pdf, "application/pdf")})
    assert response.status_code == 202, response.text
    return response.json()[0]["job"]


def wait_for_job(client, job_id, wanted=TERMINAL):
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        result = client.get(f"/api/ingestion/jobs/{job_id}").json()
        if result["status"] in wanted:
            return result
        time.sleep(0.04)
    pytest.fail(f"Job did not reach {wanted}: {result}")


def test_pdf_child_timeout_and_recovery():
    data = paper_bytes()
    with pytest.raises(WorkerFailure, match="time limit"):
        _run(data, ["extract"], timeout=0.001)
    assert extract_in_worker(data).passages[0].quote == "1. Methods"


def test_queue_recovers_claim_after_restart_and_keeps_citations(tmp_path):
    path = tmp_path / "corpus.sqlite3"
    corpus = Corpus(path)
    corpus.initialize()
    queue = IngestionQueue(corpus)
    data = paper_bytes()
    job = queue.submit("../native.pdf", data)
    claimed = queue.claim()
    assert claimed["id"] == job["id"] and claimed["attempts"] == 1

    with TestClient(create_app(path), base_url="http://localhost") as client:
        stored = wait_for_job(client, job["id"])
        assert stored["status"] == "partially_completed"
        assert stored["attempts"] == MAX_ATTEMPTS
        assert submit(client, "renamed.pdf", data)["id"] == job["id"]
        paper = fingerprint(data)
        citation = client.get(f"/api/evidence/{paper}.1.1").json()
        assert citation["quote"] == "1. Methods"
        assert client.get(f"/api/evidence/{paper}.1.1/page.png").status_code == 200
        assert client.delete(f"/api/ingestion/jobs/{job['id']}").status_code == 409
        assert client.delete(f"/api/papers/{paper}").status_code == 204
        assert client.get(f"/api/evidence/{paper}.1.1").status_code == 404
        with corpus.connect() as db:
            assert db.execute("SELECT pdf FROM ingestion_jobs WHERE id = ?", (job["id"],)).fetchone()[0] is None


def test_job_failure_and_later_valid_upload(tmp_path):
    with TestClient(create_app(tmp_path / "corpus.sqlite3"), base_url="http://localhost") as client:
        bad = submit(client, "corrupt.pdf", b"%PDF-broken")
        assert wait_for_job(client, bad["id"])["status"] == "failed"
        assert wait_for_job(client, bad["id"])["attempts"] == 1
        completed = submit(client, "good.pdf", paper_bytes())
        assert wait_for_job(client, completed["id"])["status"] == "partially_completed"
        assert len(client.get("/api/papers").json()) == 1


def test_cancel_running_job_never_publishes_document(tmp_path, monkeypatch):
    def delayed(_data, _ocr, *, cancelled):
        for _ in range(500):
            if cancelled():
                raise WorkerCancelled("Cancelled by fixture.")
            time.sleep(0.01)
        pytest.fail("Cancellation did not reach worker.")

    monkeypatch.setattr("navigator.jobs.extract_in_worker", delayed)
    path = tmp_path / "corpus.sqlite3"
    with TestClient(create_app(path), base_url="http://localhost") as client:
        data = paper_bytes()
        active = submit(client, "first.pdf", data)
        wait_for_job(client, active["id"], {"processing"})
        assert submit(client, "duplicate.pdf", data)["id"] == active["id"]
        assert client.delete(f"/api/ingestion/jobs/{active['id']}").json()["status"] == "cancelled"
        assert wait_for_job(client, active["id"])["status"] == "cancelled"
        assert client.get("/api/papers").json() == []
    with Corpus(path).connect() as db:
        assert db.execute("SELECT pdf FROM ingestion_jobs WHERE id = ?", (active["id"],)).fetchone()[0] is None


def test_queue_capacity_retry_exhaustion_and_coordinator_lock(tmp_path, monkeypatch):
    monkeypatch.setattr("navigator.jobs.MAX_PENDING_BYTES", len(paper_bytes()) + 4)
    corpus = Corpus(tmp_path / "corpus.sqlite3")
    corpus.initialize()
    queue = IngestionQueue(corpus)
    job = queue.submit("first.pdf", paper_bytes())
    with pytest.raises(QueueFull):
        queue.submit("second.pdf", paper_bytes("Different fixture."))
    claimed = queue.claim()
    queue.fail(claimed, "Resource budget exceeded.", retry=True)
    assert queue.get(job["id"])["status"] == "queued"
    assert queue.claim()["attempts"] == MAX_ATTEMPTS
    queue.recover()
    assert queue.get(job["id"])["status"] == "failed"
    with queue.running(None):
        with pytest.raises(RuntimeError, match="already has an ingestion coordinator"):
            with IngestionQueue(corpus).running(None):
                pass
