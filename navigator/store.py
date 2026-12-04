"""Private local corpus and an independently callable lexical baseline."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from contextlib import closing, contextmanager, nullcontext
from pathlib import Path
from typing import TYPE_CHECKING

from navigator.impact_schema import install as install_impact
from navigator.literature_schema import SCHEMA as LITERATURE_MIGRATION
from navigator.workflow_schema import SCHEMA as WORKFLOW_MIGRATION
from navigator.report_schema import SCHEMA as REPORT_MIGRATION

if TYPE_CHECKING:
    from navigator.pdf import Paper

_CALLOUT = re.compile(r"\b(box|figure|fig\.|table|listing|algorithm)\s+([a-z]?\d+[a-z]?)(?![\w]|\.\d)", re.I)
_CALLOUT_TITLE = re.compile(r"^\s*(box|figure|fig\.|table|listing|algorithm)\s+([a-z]?\d+[a-z]?)\s*[.:]\s+\S", re.I)


def _callout_key(match):
    label, number = (value.casefold() for value in match.groups())
    return ("figure" if label == "fig." else label, number)


def _follow_callouts(db, rows, limit):
    """Follow explicit inline references to the immediately following native title."""
    anchors = {}
    for row in rows[:6]:
        quote = row["quote"]
        if row["extraction"] != "native" or row["kind"] != "text" or _CALLOUT_TITLE.match(quote):
            continue
        keys = {_callout_key(match) for match in _CALLOUT.finditer(quote)}
        if keys:
            anchors[row["id"]] = keys
    if not anchors:
        return rows
    slots = ",".join("?" for _ in anchors)
    candidates = db.execute(
        f"""SELECT p.*, papers.filename, a.id AS anchor_id
            FROM passages a JOIN passages p ON p.paper_id = a.paper_id AND p.ordinal = a.ordinal + 1
              AND p.page = a.page AND p.section IS a.section AND p.extraction = 'native'
            JOIN papers ON papers.id = p.paper_id WHERE a.id IN ({slots})""",
        list(anchors),
    )
    present = {row["id"] for row in rows[:min(limit, 10)]}
    additions = {}
    for candidate in candidates:
        match = _CALLOUT_TITLE.match(candidate["quote"])
        if (candidate["id"] not in present and match
                and _callout_key(match) in anchors[candidate["anchor_id"]]):
            target = dict(candidate)
            additions[target["anchor_id"]] = target
    ranked = []
    emitted = set()
    for row in rows:
        if row["id"] in emitted:
            continue
        ranked.append(row)
        emitted.add(row["id"])
        if len(ranked) < limit and (target := additions.get(row["id"])) and target["id"] not in emitted:
            ranked.append(target)
            emitted.add(target["id"])
    return ranked[:limit]

SCHEMA = (
    """CREATE TABLE papers (
        id TEXT PRIMARY KEY, filename TEXT NOT NULL, title TEXT, authors TEXT,
        page_count INTEGER NOT NULL, pages_without_text TEXT NOT NULL,
        parser_version TEXT NOT NULL, pdf BLOB NOT NULL, created_at TEXT NOT NULL
            DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
    )""",
    """CREATE TABLE passages (
        id TEXT PRIMARY KEY, paper_id TEXT NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
        ordinal INTEGER NOT NULL, page INTEGER NOT NULL, bbox TEXT NOT NULL,
        section TEXT, kind TEXT NOT NULL, quote TEXT NOT NULL,
        UNIQUE (paper_id, ordinal)
    )""",
    "CREATE VIRTUAL TABLE passage_fts USING fts5(quote, content='passages', content_rowid='rowid')",
    """CREATE TRIGGER passages_insert AFTER INSERT ON passages BEGIN
        INSERT INTO passage_fts(rowid, quote) VALUES (new.rowid, new.quote);
    END""",
    """CREATE TRIGGER passages_delete AFTER DELETE ON passages BEGIN
        INSERT INTO passage_fts(passage_fts, rowid, quote) VALUES ('delete', old.rowid, old.quote);
    END""",
)
OCR_MIGRATION = (
    """ALTER TABLE papers ADD COLUMN ocr TEXT NOT NULL DEFAULT '{"pages":[],"issues":{}}'""",
    """ALTER TABLE passages ADD COLUMN extraction TEXT NOT NULL DEFAULT 'native'
       CHECK (extraction IN ('native', 'ocr'))""",
)
LAYOUT_MIGRATION = """CREATE TABLE paper_layouts (
    paper_id TEXT PRIMARY KEY REFERENCES papers(id) ON DELETE CASCADE,
    layout TEXT NOT NULL
)"""
JOB_MIGRATION = (
    """CREATE TABLE ingestion_jobs (
        id TEXT PRIMARY KEY,
        paper_id TEXT NOT NULL,
        filename TEXT NOT NULL,
        status TEXT NOT NULL CHECK (status IN (
            'queued', 'processing', 'completed', 'partially_completed', 'failed', 'cancelled'
        )),
        attempts INTEGER NOT NULL DEFAULT 0,
        error TEXT,
        pdf BLOB,
        created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
        updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
    )""",
    """CREATE UNIQUE INDEX one_active_ingestion_per_paper ON ingestion_jobs (paper_id)
       WHERE status IN ('queued', 'processing')""",
    "CREATE INDEX ingestion_jobs_status ON ingestion_jobs (status, created_at, id)",
)
RETRIEVAL_MIGRATION = (
    """CREATE TABLE passage_embeddings (
        passage_id TEXT NOT NULL REFERENCES passages(id) ON DELETE CASCADE,
        profile TEXT NOT NULL, content_hash TEXT NOT NULL, vector BLOB NOT NULL,
        PRIMARY KEY (profile, passage_id)
    )""",
    """CREATE TABLE provider_usage (
        id INTEGER PRIMARY KEY, day TEXT NOT NULL DEFAULT (date('now')),
        provider TEXT NOT NULL, profile TEXT NOT NULL, reserved_microusd INTEGER NOT NULL,
        charged_microusd INTEGER, input_tokens INTEGER
    )""",
    "CREATE INDEX provider_usage_day ON provider_usage(day, provider)",
)
CLAIM_MIGRATION = (
    """CREATE TABLE scientific_claims (
        id TEXT PRIMARY KEY, schema_version INTEGER NOT NULL,
        paper_id TEXT NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
        statement TEXT NOT NULL, original_wording TEXT NOT NULL,
        extraction_model TEXT NOT NULL, verification_status TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
    )""",
    "CREATE INDEX scientific_claims_paper ON scientific_claims(paper_id, id)",
    """CREATE TABLE claim_evidence (
        claim_id TEXT NOT NULL REFERENCES scientific_claims(id) ON DELETE CASCADE,
        passage_id TEXT NOT NULL REFERENCES passages(id) ON DELETE CASCADE,
        role TEXT NOT NULL CHECK (role IN ('supporting_candidate', 'conflicting_candidate')),
        quotation TEXT NOT NULL, PRIMARY KEY (claim_id, passage_id, role)
    )""",
    """CREATE TABLE claim_context (
        claim_id TEXT NOT NULL REFERENCES scientific_claims(id) ON DELETE CASCADE,
        passage_id TEXT NOT NULL REFERENCES passages(id) ON DELETE CASCADE,
        kind TEXT NOT NULL, exact_value TEXT NOT NULL,
        PRIMARY KEY (claim_id, passage_id, kind, exact_value)
    )""",
    """CREATE TABLE claim_reviews (
        id INTEGER PRIMARY KEY, claim_id TEXT NOT NULL REFERENCES scientific_claims(id) ON DELETE CASCADE,
        decision TEXT NOT NULL, note TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
    )""",
    "CREATE INDEX claim_reviews_history ON claim_reviews(claim_id, id)",
    """CREATE TABLE claim_relationships (
        id INTEGER PRIMARY KEY, source_id TEXT NOT NULL REFERENCES scientific_claims(id) ON DELETE CASCADE,
        target_id TEXT NOT NULL REFERENCES scientific_claims(id) ON DELETE CASCADE,
        relationship TEXT NOT NULL, rationale TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
        CHECK (source_id <> target_id)
    )""",
    "CREATE INDEX claim_relationships_source ON claim_relationships(source_id, target_id, id)",
)
COMPARISON_MIGRATION = (
    """CREATE TABLE comparison_candidates (
        left_id TEXT NOT NULL REFERENCES scientific_claims(id) ON DELETE CASCADE,
        right_id TEXT NOT NULL REFERENCES scientific_claims(id) ON DELETE CASCADE,
        algorithm TEXT NOT NULL, signals TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
        PRIMARY KEY (left_id, right_id, algorithm), CHECK (left_id < right_id)
    )""",
    """CREATE TABLE claim_comparisons (
        id INTEGER PRIMARY KEY, left_id TEXT NOT NULL, right_id TEXT NOT NULL, algorithm TEXT NOT NULL,
        result TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
        FOREIGN KEY (left_id, right_id, algorithm)
            REFERENCES comparison_candidates(left_id, right_id, algorithm) ON DELETE CASCADE
    )""",
    "CREATE INDEX comparisons_pair_runs ON claim_comparisons(left_id, right_id, algorithm, id)",
    """CREATE TABLE comparison_reviews (
        id INTEGER PRIMARY KEY, comparison_id INTEGER NOT NULL REFERENCES claim_comparisons(id) ON DELETE CASCADE,
        decision TEXT NOT NULL, relationship TEXT, note TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
    )""",
    "CREATE INDEX comparison_review_history ON comparison_reviews(comparison_id, id)",
)
DISCOVERY_MIGRATION = (
    """CREATE TABLE discovery_cache (
        cache_key TEXT PRIMARY KEY, response TEXT NOT NULL, fetched_at INTEGER NOT NULL
    )""",
    """CREATE TABLE discovery_history (
        id INTEGER PRIMARY KEY, operation TEXT NOT NULL, filters TEXT NOT NULL, results TEXT NOT NULL,
        strategy TEXT, created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
    )""",
    """CREATE TABLE discovery_preprints (
        arxiv_id TEXT PRIMARY KEY, observed_at INTEGER NOT NULL
    )""",
    """CREATE TABLE discovery_imports (
        job_id TEXT NOT NULL REFERENCES ingestion_jobs(id) ON DELETE CASCADE, arxiv_id TEXT NOT NULL,
        imported_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
        PRIMARY KEY (job_id, arxiv_id)
    )""",
)
GAP_MIGRATION = (
    """CREATE TABLE research_gaps (
        id TEXT PRIMARY KEY, claim_id TEXT NOT NULL REFERENCES scientific_claims(id) ON DELETE CASCADE,
        passage_id TEXT NOT NULL REFERENCES passages(id) ON DELETE CASCADE,
        algorithm TEXT NOT NULL, hypothesis TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
    )""",
    """CREATE TABLE research_gap_scope (
        gap_id TEXT NOT NULL REFERENCES research_gaps(id) ON DELETE CASCADE,
        paper_id TEXT NOT NULL REFERENCES papers(id) ON DELETE CASCADE, PRIMARY KEY (gap_id,paper_id)
    )""",
    "CREATE INDEX gap_members_paper ON research_gap_scope(paper_id,gap_id)",
    """CREATE TRIGGER invalidate_gaps_before_paper_delete BEFORE DELETE ON papers BEGIN
        DELETE FROM research_gaps WHERE id IN (SELECT gap_id FROM research_gap_scope WHERE paper_id = old.id);
    END""",
    """CREATE TABLE gap_search_runs (
        id INTEGER PRIMARY KEY, gap_id TEXT NOT NULL REFERENCES research_gaps(id) ON DELETE CASCADE,
        status TEXT NOT NULL, searches TEXT NOT NULL, started_at INTEGER NOT NULL
    )""",
    "CREATE INDEX gap_runs_order ON gap_search_runs(gap_id,id)",
    "CREATE UNIQUE INDEX active_gap_search ON gap_search_runs(gap_id) WHERE status = 'running'",
    """CREATE TABLE gap_counterexamples (
        id INTEGER PRIMARY KEY, run_id INTEGER NOT NULL REFERENCES gap_search_runs(id) ON DELETE CASCADE,
        discovery_record TEXT NOT NULL, matched_terms TEXT NOT NULL, screening_hint TEXT NOT NULL
    )""",
    "CREATE INDEX gap_candidates_run ON gap_counterexamples(run_id,id)",
    """CREATE TABLE gap_screening_reviews (
        id INTEGER PRIMARY KEY, candidate_id INTEGER NOT NULL REFERENCES gap_counterexamples(id) ON DELETE CASCADE,
        verdict TEXT NOT NULL, note TEXT NOT NULL, passage_id TEXT REFERENCES passages(id) ON DELETE CASCADE,
        created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
    )""",
    "CREATE INDEX gap_screenings_candidate ON gap_screening_reviews(candidate_id,id)",
    """CREATE TABLE gap_reviews (
        id INTEGER PRIMARY KEY, gap_id TEXT NOT NULL REFERENCES research_gaps(id) ON DELETE CASCADE,
        decision TEXT NOT NULL, note TEXT NOT NULL, run_id INTEGER REFERENCES gap_search_runs(id) ON DELETE CASCADE,
        created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
    )""",
    "CREATE INDEX gap_reviews_history ON gap_reviews(gap_id,id)",
)
REPRODUCIBILITY_MIGRATION = (
    """CREATE TABLE reproducibility_runs (
        id TEXT PRIMARY KEY, paper_id TEXT NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
        snapshot TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
    )""",
    "CREATE INDEX reproducibility_runs_paper ON reproducibility_runs(paper_id)",
    """CREATE TABLE reproducibility_sources (
        run_id TEXT NOT NULL REFERENCES reproducibility_runs(id) ON DELETE CASCADE,
        passage_id TEXT NOT NULL REFERENCES passages(id) ON DELETE CASCADE,
        PRIMARY KEY(run_id,passage_id)
    )""",
    "CREATE INDEX reproducibility_sources_passage ON reproducibility_sources(passage_id)",
    """CREATE TRIGGER invalidate_reproducibility_before_passage_delete BEFORE DELETE ON passages BEGIN
        DELETE FROM reproducibility_runs WHERE id IN (
            SELECT run_id FROM reproducibility_sources WHERE passage_id=old.id
        );
    END""",
    """CREATE TABLE reproducibility_reviews (
        id INTEGER PRIMARY KEY, run_id TEXT NOT NULL REFERENCES reproducibility_runs(id) ON DELETE CASCADE,
        dimension TEXT NOT NULL, state TEXT NOT NULL, note TEXT NOT NULL,
        passage_id TEXT REFERENCES passages(id) ON DELETE CASCADE, evidence TEXT,
        created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
    )""",
    "CREATE INDEX reproducibility_reviews_history ON reproducibility_reviews(run_id,dimension,id)",
)
NUMERICAL_MIGRATION = (
    """CREATE TABLE numerical_runs (
        id TEXT PRIMARY KEY, snapshot TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
    )""",
    """CREATE TABLE numerical_dependencies (
        run_id TEXT NOT NULL REFERENCES numerical_runs(id) ON DELETE CASCADE,
        paper_id TEXT NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
        source_id TEXT NOT NULL, PRIMARY KEY(run_id,source_id)
    )""",
    "CREATE INDEX numerical_inputs_paper ON numerical_dependencies(paper_id)",
    "CREATE INDEX numerical_inputs_source ON numerical_dependencies(source_id)",
    """CREATE TRIGGER invalidate_numerical_before_paper_delete BEFORE DELETE ON papers BEGIN
        DELETE FROM numerical_runs WHERE id IN (SELECT run_id FROM numerical_dependencies WHERE paper_id=old.id);
    END""",
    """CREATE TRIGGER invalidate_numerical_before_passage_delete BEFORE DELETE ON passages BEGIN
        DELETE FROM numerical_runs WHERE id IN (SELECT run_id FROM numerical_dependencies WHERE source_id=old.id);
    END""",
    """CREATE TRIGGER invalidate_numerical_before_layout_delete BEFORE DELETE ON paper_layouts BEGIN
        DELETE FROM numerical_runs WHERE id IN (
            SELECT run_id FROM numerical_dependencies WHERE paper_id=old.paper_id AND source_id LIKE '%.layout1.grid.%'
        );
    END""",
    """CREATE TRIGGER invalidate_numerical_before_layout_update BEFORE UPDATE OF layout ON paper_layouts
    WHEN old.layout <> new.layout BEGIN
        DELETE FROM numerical_runs WHERE id IN (
            SELECT run_id FROM numerical_dependencies WHERE paper_id=old.paper_id AND source_id LIKE '%.layout1.grid.%'
        );
    END""",
)
STRESS_MIGRATION = (
    """CREATE TABLE stress_runs (
        id TEXT PRIMARY KEY, previous_id TEXT REFERENCES stress_runs(id) ON DELETE SET NULL, snapshot TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
    )""",
    """CREATE TABLE stress_papers (
        run_id TEXT NOT NULL REFERENCES stress_runs(id) ON DELETE CASCADE,
        paper_id TEXT NOT NULL REFERENCES papers(id) ON DELETE CASCADE, PRIMARY KEY(run_id,paper_id)
    )""",
    "CREATE INDEX stress_papers_paper ON stress_papers(paper_id)",
    """CREATE TABLE stress_sources (
        run_id TEXT NOT NULL REFERENCES stress_runs(id) ON DELETE CASCADE,
        passage_id TEXT NOT NULL REFERENCES passages(id) ON DELETE CASCADE, PRIMARY KEY(run_id,passage_id)
    )""",
    "CREATE INDEX stress_sources_passage ON stress_sources(passage_id)",
    """CREATE TABLE stress_reviews (
        id INTEGER PRIMARY KEY, run_id TEXT NOT NULL REFERENCES stress_runs(id) ON DELETE CASCADE,
        outcome TEXT NOT NULL, note TEXT NOT NULL, evidence_ids TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
    )""",
    "CREATE INDEX stress_review_history ON stress_reviews(run_id,id)",
    """CREATE TRIGGER invalidate_stress_before_paper_delete BEFORE DELETE ON papers BEGIN
        DELETE FROM stress_runs WHERE id IN (SELECT run_id FROM stress_papers WHERE paper_id=old.id);
    END""",
    """CREATE TRIGGER invalidate_stress_before_passage_delete BEFORE DELETE ON passages BEGIN
        DELETE FROM stress_runs WHERE id IN (SELECT run_id FROM stress_sources WHERE passage_id=old.id);
    END""",
)
EXPERIMENT_MIGRATION = (
    """CREATE TABLE experiment_plans (
        id TEXT PRIMARY KEY, previous_id TEXT REFERENCES experiment_plans(id) ON DELETE SET NULL,
        gap_id TEXT REFERENCES research_gaps(id) ON DELETE CASCADE, snapshot TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
    )""",
    """CREATE TABLE experiment_papers (
        plan_id TEXT NOT NULL REFERENCES experiment_plans(id) ON DELETE CASCADE,
        paper_id TEXT NOT NULL REFERENCES papers(id) ON DELETE CASCADE, PRIMARY KEY(plan_id,paper_id)
    )""",
    "CREATE INDEX experiment_papers_paper ON experiment_papers(paper_id)",
    """CREATE TABLE experiment_sources (
        plan_id TEXT NOT NULL REFERENCES experiment_plans(id) ON DELETE CASCADE,
        passage_id TEXT NOT NULL REFERENCES passages(id) ON DELETE CASCADE, PRIMARY KEY(plan_id,passage_id)
    )""",
    "CREATE INDEX experiment_sources_passage ON experiment_sources(passage_id)",
    "CREATE INDEX experiment_plans_gap ON experiment_plans(gap_id)",
    """CREATE TABLE experiment_reviews (
        id INTEGER PRIMARY KEY, plan_id TEXT NOT NULL REFERENCES experiment_plans(id) ON DELETE CASCADE,
        decision TEXT NOT NULL, note TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
    )""",
    "CREATE INDEX experiment_review_history ON experiment_reviews(plan_id,id)",
    """CREATE TRIGGER invalidate_experiment_before_paper_delete BEFORE DELETE ON papers BEGIN
        DELETE FROM experiment_plans WHERE id IN (SELECT plan_id FROM experiment_papers WHERE paper_id=old.id);
    END""",
    """CREATE TRIGGER invalidate_experiment_before_passage_delete BEFORE DELETE ON passages BEGIN
        DELETE FROM experiment_plans WHERE id IN (SELECT plan_id FROM experiment_sources WHERE passage_id=old.id);
    END""",
)
PAPER_FIELDS = """id, filename, title, authors, page_count, pages_without_text,
                  parser_version, created_at, ocr"""


def fingerprint(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def preview_key(paper_id, page, bbox):
    return fingerprint(json.dumps([paper_id, page, tuple(map(float, bbox))], separators=(",", ":")).encode())


def _paper(row: sqlite3.Row) -> dict:
    return dict(row) | {"pages_without_text": json.loads(row["pages_without_text"]),
                        "ocr": json.loads(row["ocr"])}


def _passage(row: sqlite3.Row) -> dict:
    return dict(row) | {"bbox": json.loads(row["bbox"])}


class Corpus:
    def __init__(self, path: Path, *, max_pages=None):
        self.path = path
        self.max_pages = max_pages

    @contextmanager
    def connect(self):
        with closing(sqlite3.connect(self.path, timeout=10)) as connection:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute("PRAGMA secure_delete = ON")
            if self.max_pages is not None:
                connection.execute(f"PRAGMA max_page_count={int(self.max_pages)}")
            with connection:
                yield connection

    def initialize(self) -> None:
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.path.touch(mode=0o600, exist_ok=True)
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                for statement in SCHEMA:
                    connection.execute(statement)
            if version in {0, 1}:
                for statement in OCR_MIGRATION:
                    connection.execute(statement)
                connection.execute("PRAGMA user_version = 2")
            if version in {0, 1, 2}:
                connection.execute(LAYOUT_MIGRATION)
                connection.execute("PRAGMA user_version = 3")
            if version in {0, 1, 2, 3}:
                for statement in JOB_MIGRATION:
                    connection.execute(statement)
                connection.execute("PRAGMA user_version = 4")
            if version in {0, 1, 2, 3, 4}:
                for statement in RETRIEVAL_MIGRATION:
                    connection.execute(statement)
                connection.execute("PRAGMA user_version = 5")
            if version in {0, 1, 2, 3, 4, 5}:
                for statement in CLAIM_MIGRATION:
                    connection.execute(statement)
                connection.execute("PRAGMA user_version = 6")
            if version in {0, 1, 2, 3, 4, 5, 6}:
                for statement in COMPARISON_MIGRATION:
                    connection.execute(statement)
                connection.execute("PRAGMA user_version = 7")
            if version in {0, 1, 2, 3, 4, 5, 6, 7}:
                for statement in DISCOVERY_MIGRATION:
                    connection.execute(statement)
                connection.execute("PRAGMA user_version = 8")
            if version in {0, 1, 2, 3, 4, 5, 6, 7, 8}:
                for statement in GAP_MIGRATION:
                    connection.execute(statement)
                connection.execute("PRAGMA user_version = 9")
            if 0 <= version <= 9:
                for statement in REPRODUCIBILITY_MIGRATION:
                    connection.execute(statement)
                connection.execute("PRAGMA user_version = 10")
            if 0 <= version <= 10:
                for statement in NUMERICAL_MIGRATION:
                    connection.execute(statement)
                connection.execute("PRAGMA user_version = 11")
            if 0 <= version <= 11:
                for statement in STRESS_MIGRATION:
                    connection.execute(statement)
                connection.execute("PRAGMA user_version = 12")
            if 0 <= version <= 12:
                for statement in EXPERIMENT_MIGRATION:
                    connection.execute(statement)
                connection.execute("PRAGMA user_version = 13")
            if 0 <= version <= 13:
                install_impact(connection)
                connection.execute("PRAGMA user_version = 14")
            if 0 <= version <= 14:
                for statement in LITERATURE_MIGRATION:
                    connection.execute(statement)
                connection.execute("PRAGMA user_version = 15")
            if 0 <= version <= 15:
                for statement in WORKFLOW_MIGRATION:
                    connection.execute(statement)
                connection.execute("PRAGMA user_version = 16")
            if 0 <= version <= 16:
                for statement in REPORT_MIGRATION:
                    connection.execute(statement)
                connection.execute("PRAGMA user_version = 17")
            if 0 <= version <= 17:
                connection.execute("ALTER TABLE ingestion_jobs ADD COLUMN actor_id TEXT")
                connection.execute("ALTER TABLE research_workflows ADD COLUMN actor_id TEXT")
                connection.execute("ALTER TABLE workflow_approvals ADD COLUMN actor_id TEXT")
                connection.execute("PRAGMA user_version = 18")
            elif version != 18:
                raise RuntimeError(f"Unsupported corpus schema version: {version}")

    def ready(self) -> None:
        with self.connect() as connection:
            connection.execute("SELECT rowid FROM passage_fts LIMIT 1").fetchone()

    def get_paper(self, paper_id: str) -> dict | None:
        with self.connect() as connection:
            row = connection.execute(
                f"SELECT {PAPER_FIELDS} FROM papers WHERE id = ?", (paper_id,)
            ).fetchone()
        return _paper(row) if row else None

    def list_papers(self, limit: int, offset: int) -> list[dict]:
        with self.connect() as connection:
            rows = connection.execute(
                f"SELECT {PAPER_FIELDS} FROM papers ORDER BY created_at DESC, id LIMIT ? OFFSET ?",
                (limit, offset),
            ).fetchall()
        return [_paper(row) for row in rows]

    def save(self, paper_id: str, filename: str, data: bytes, paper: Paper) -> bool:
        with self.connect() as connection:
            return self.persist(connection, paper_id, filename, data, paper)

    @staticmethod
    def persist(connection: sqlite3.Connection, paper_id: str, filename: str, data: bytes, paper: Paper) -> bool:
        inserted = connection.execute(
            """INSERT INTO papers (id, filename, title, authors, page_count, pages_without_text,
                                    parser_version, pdf, ocr)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (id) DO NOTHING""",
            (paper_id, filename, paper.title, paper.authors, paper.page_count,
             json.dumps(paper.pages_without_text), paper.parser_version, data,
             json.dumps({"pages": paper.ocr_pages, "issues": paper.ocr_issues})),
        ).rowcount
        if inserted and paper.layout is not None:
            connection.execute("INSERT INTO paper_layouts VALUES (?, ?)",
                               (paper_id, paper.layout.model_dump_json()))
        if inserted:
            connection.executemany(
                """INSERT INTO passages (id, paper_id, ordinal, page, bbox, section, kind, quote, extraction)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    (f"{paper_id}.{paper.parser_version}.{ordinal}", paper_id, ordinal, passage.page,
                     json.dumps(passage.bbox), passage.section, passage.kind, passage.quote, passage.extraction)
                    for ordinal, passage in enumerate(paper.passages, 1)
                ),
            )
        return bool(inserted)

    def structure_inputs(self, paper_id: str) -> tuple[dict, list[dict], str | None] | None:
        with self.connect() as connection:
            connection.execute("BEGIN")
            paper = connection.execute(
                f"SELECT {PAPER_FIELDS} FROM papers WHERE id = ?", (paper_id,)
            ).fetchone()
            if paper is None:
                return None
            layout = connection.execute(
                "SELECT layout FROM paper_layouts WHERE paper_id = ?", (paper_id,)
            ).fetchone()
            passages = connection.execute(
                "SELECT * FROM passages WHERE paper_id = ? ORDER BY ordinal", (paper_id,)
            ).fetchall()
            return _paper(paper), [_passage(row) for row in passages], layout[0] if layout else None

    def table_source(self, paper_id: str, index: int) -> tuple[bytes, int, tuple] | None:
        with self.connect() as connection:
            row = connection.execute(
                """SELECT p.pdf, json_extract(l.layout, ?) AS grid FROM papers p
                   JOIN paper_layouts l ON l.paper_id = p.id WHERE p.id = ?""",
                (f"$.grids[{index - 1}]", paper_id),
            ).fetchone()
        if row is None or row["grid"] is None:
            return None
        grid = json.loads(row["grid"])
        return row["pdf"], grid["page"], tuple(grid["bbox"])

    def image_source(self, paper_id: str, page: int, index: int) -> tuple[bytes, int, tuple] | None:
        with self.connect() as connection:
            row = connection.execute(
                """SELECT p.pdf, json_extract(l.layout, ?) AS box FROM papers p
                   JOIN paper_layouts l ON l.paper_id = p.id WHERE p.id = ?""",
                (f"$.pages[{page - 1}].images[{index - 1}]", paper_id),
            ).fetchone()
        if row is None or row["box"] is None:
            return None
        return row["pdf"], page, tuple(json.loads(row["box"]))

    def delete(self, paper_id: str) -> bool:
        with self.connect() as connection:
            deleted = connection.execute("DELETE FROM papers WHERE id = ?", (paper_id,)).rowcount
            if deleted:
                connection.execute(
                    """UPDATE ingestion_jobs SET status = 'cancelled', pdf = NULL,
                          updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                       WHERE paper_id = ? AND status IN ('queued', 'processing')""", (paper_id,),
                )
            return bool(deleted)

    def get_passage(self, passage_id: str) -> dict | None:
        with self.connect() as connection:
            row = connection.execute(
                "SELECT * FROM passages WHERE id = ?", (passage_id,)
            ).fetchone()
        return _passage(row) if row else None

    def source_for_passage(self, passage_id: str) -> tuple[bytes, int, tuple] | None:
        with self.connect() as connection:
            row = connection.execute(
                """SELECT papers.pdf, passages.page, passages.bbox FROM passages
                   JOIN papers ON papers.id = passages.paper_id WHERE passages.id = ?""",
                (passage_id,),
            ).fetchone()
        return (row["pdf"], row["page"], tuple(json.loads(row["bbox"]))) if row else None

    def search(
        self, query: str, paper_ids: list[str] | None, section: str | None, limit: int, *, connection=None
    ) -> list[dict]:
        # Tokenize user input before constructing an FTS expression.
        terms = list(dict.fromkeys(re.findall(r"[^\W_]+", query.lower())))[:32]
        if not terms or paper_ids == []:
            return []
        predicates = ["passage_fts MATCH ?"]
        values = [" OR ".join(f'"{term}"' for term in terms)]
        if paper_ids is not None:
            predicates.append(f"p.paper_id IN ({','.join('?' for _ in paper_ids)})")
            values.extend(paper_ids)
        if section is not None:
            predicates.append("p.section = ? COLLATE NOCASE")
            values.append(section)
        values.append(limit)
        with (self.connect() if connection is None else nullcontext(connection)) as db:
            rows = db.execute(
                f"""SELECT p.*, papers.filename FROM passage_fts
                    JOIN passages p ON p.rowid = passage_fts.rowid
                    JOIN papers ON papers.id = p.paper_id
                    WHERE {' AND '.join(predicates)}
                    ORDER BY bm25(passage_fts), p.paper_id, p.ordinal LIMIT ?""",
                values,
            ).fetchall()
            rows = _follow_callouts(db, rows, limit)
        return [_passage(row) for row in rows]
