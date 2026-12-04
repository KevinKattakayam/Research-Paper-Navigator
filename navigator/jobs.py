"""SQLite-backed ingestion queue for a single V2 coordinator."""

import fcntl
import logging
import sqlite3
from contextlib import contextmanager
from threading import Event, Thread
from uuid import uuid4

from navigator.auth import ACTOR
from navigator.pdf import InvalidPDF, OCRConfig
from navigator.pdf_process import WorkerCancelled, WorkerFailure, extract_in_worker
from navigator.store import Corpus, fingerprint

MAX_ATTEMPTS = 2
MAX_ACTIVE_JOBS = 24
MAX_PENDING_BYTES = 96 * 1024 * 1024
FIELDS = "id, paper_id, filename, status, attempts, error, created_at, updated_at"
NOW = "strftime('%Y-%m-%dT%H:%M:%fZ', 'now')"
LOG = logging.getLogger(__name__)


class QueueFull(RuntimeError):
    pass


class IngestionQueue:
    def __init__(self, corpus: Corpus, workspace=None):
        self.corpus = corpus
        self.workspace = workspace
        self.wake = Event()

    def submit(self, filename, data):
        paper_id = fingerprint(data)
        with self.corpus.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            active = db.execute(
                f"""SELECT {FIELDS} FROM ingestion_jobs WHERE paper_id = ?
                    AND status IN ('queued', 'processing')""", (paper_id,),
            ).fetchone()
            if active:
                return dict(active)
            existing = db.execute("SELECT pages_without_text FROM papers WHERE id = ?", (paper_id,)).fetchone()
            if existing:
                prior = db.execute(
                    f"""SELECT {FIELDS} FROM ingestion_jobs WHERE paper_id = ?
                        AND status IN ('completed', 'partially_completed')
                        ORDER BY updated_at DESC, id LIMIT 1""", (paper_id,),
                ).fetchone()
                if prior:
                    return dict(prior)
                status = "partially_completed" if existing["pages_without_text"] != "[]" else "completed"
                data = None
            else:
                count, size = db.execute(
                    """SELECT count(*), coalesce(sum(length(pdf)), 0) FROM ingestion_jobs
                       WHERE status IN ('queued', 'processing')"""
                ).fetchone()
                if count >= MAX_ACTIVE_JOBS or size + len(data) > MAX_PENDING_BYTES:
                    raise QueueFull("The ingestion queue is full.")
                status = "queued"
            job_id = uuid4().hex
            db.execute("INSERT INTO ingestion_jobs (id,paper_id,filename,status,pdf,actor_id) VALUES (?,?,?,?,?,?)",
                       (job_id, paper_id, filename, status, data, ACTOR.get()))
            job = dict(db.execute(f"SELECT {FIELDS} FROM ingestion_jobs WHERE id = ?", (job_id,)).fetchone())
        self.wake.set()
        return job

    def get(self, job_id):
        with self.corpus.connect() as db:
            row = db.execute(f"SELECT {FIELDS} FROM ingestion_jobs WHERE id = ?", (job_id,)).fetchone()
            return dict(row) if row else None

    def list(self, limit, offset):
        with self.corpus.connect() as db:
            return [dict(row) for row in db.execute(
                f"""SELECT {FIELDS} FROM ingestion_jobs
                    ORDER BY (status IN ('queued', 'processing')) DESC, created_at DESC, id LIMIT ? OFFSET ?""",
                (limit, offset),
            )]

    def cancel(self, job_id):
        with self.corpus.connect() as db:
            db.execute(
                f"""UPDATE ingestion_jobs SET status = 'cancelled', pdf = NULL, error = NULL, updated_at = {NOW}
                    WHERE id = ? AND status IN ('queued', 'processing')""", (job_id,),
            )
            row = db.execute(f"SELECT {FIELDS} FROM ingestion_jobs WHERE id = ?", (job_id,)).fetchone()
            return dict(row) if row else None

    def recover(self):
        with self.corpus.connect() as db:
            db.execute(
                f"""UPDATE ingestion_jobs
                    SET status = CASE WHEN attempts < ? THEN 'queued' ELSE 'failed' END,
                        pdf = CASE WHEN attempts < ? THEN pdf ELSE NULL END,
                        error = 'Interrupted during ingestion.', updated_at = {NOW}
                    WHERE status = 'processing'""", (MAX_ATTEMPTS, MAX_ATTEMPTS),
            )

    def claim(self):
        with self.corpus.connect() as db:
            return db.execute(
                f"""UPDATE ingestion_jobs SET status = 'processing', attempts = attempts + 1, updated_at = {NOW}
                    WHERE id = (SELECT id FROM ingestion_jobs WHERE status = 'queued'
                                ORDER BY created_at, id LIMIT 1)
                    RETURNING id, paper_id, filename, attempts, pdf, actor_id"""
            ).fetchone()

    def fail(self, job, error, retry):
        with self.corpus.connect() as db:
            retry = retry and job["attempts"] < MAX_ATTEMPTS
            db.execute(
                f"""UPDATE ingestion_jobs SET status = ?, error = ?,
                      pdf = CASE WHEN ? THEN pdf ELSE NULL END, updated_at = {NOW}
                    WHERE id = ? AND status = 'processing'""",
                ("queued" if retry else "failed", error, retry, job["id"]),
            )

    def complete(self, job, paper):
        with self.corpus.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            current = db.execute("SELECT status FROM ingestion_jobs WHERE id = ?", (job["id"],)).fetchone()
            if current["status"] != "processing":
                return
            if self.workspace and not self.workspace.allows(job["actor_id"]):
                db.execute(f"""UPDATE ingestion_jobs SET status='failed',pdf=NULL,error=?,updated_at={NOW}
                               WHERE id=?""", ("Workspace authorization is required.", job["id"]))
                return
            self.corpus.persist(db, job["paper_id"], job["filename"], job["pdf"], paper)
            stored = db.execute("SELECT pages_without_text FROM papers WHERE id = ?", (job["paper_id"],)).fetchone()
            status = "partially_completed" if stored["pages_without_text"] != "[]" else "completed"
            db.execute(
                f"UPDATE ingestion_jobs SET status = ?, pdf = NULL, error = NULL, updated_at = {NOW} WHERE id = ?",
                (status, job["id"]),
            )

    def _work(self, stopping: Event, ocr: OCRConfig | None):
        while not stopping.is_set():
            try:
                job = self.claim()
                if job is None:
                    self.wake.wait(0.5)
                    self.wake.clear()
                    continue
                try:
                    if self.workspace and not self.workspace.allows(job["actor_id"]):
                        self.fail(job, "Workspace authorization is required.", retry=False)
                        continue
                    paper = extract_in_worker(
                        job["pdf"], ocr,
                        cancelled=lambda: stopping.is_set() or self.get(job["id"])["status"] == "cancelled",
                    )
                    self.complete(job, paper)
                except InvalidPDF as exc:
                    self.fail(job, str(exc), retry=False)
                except WorkerCancelled:
                    if stopping.is_set():
                        # Preserve processing and its bytes for the next coordinator's recovery.
                        return
                except WorkerFailure as exc:
                    self.fail(job, str(exc), retry=True)
                    stopping.wait(0.25)
                except sqlite3.Error:
                    self.fail(job, "The corpus could not be updated.", retry=True)
            except sqlite3.Error:
                LOG.warning("The ingestion queue is temporarily unavailable.")
                stopping.wait(0.5)

    @contextmanager
    def running(self, ocr: OCRConfig | None):
        # A process lock makes restart recovery safe even if another instance is launched.
        lock_path = self.corpus.path.with_name(f"{self.corpus.path.name}.ingestion.lock")
        lock_path.touch(mode=0o600, exist_ok=True)
        with lock_path.open("r+b") as lock:
            try:
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise RuntimeError("This corpus already has an ingestion coordinator.") from exc
            self.recover()
            stopping = Event()
            worker = Thread(target=self._work, args=(stopping, ocr), name="rpn-ingestion", daemon=True)
            worker.start()
            try:
                yield
            finally:
                stopping.set()
                self.wake.set()
                worker.join()
