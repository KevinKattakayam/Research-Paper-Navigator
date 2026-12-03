"""Private local corpus and an independently callable lexical baseline."""

import hashlib
import json
import re
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

from navigator.pdf import Paper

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
PAPER_FIELDS = """id, filename, title, authors, page_count, pages_without_text,
                  parser_version, created_at, ocr"""


def fingerprint(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _paper(row: sqlite3.Row) -> dict:
    return dict(row) | {"pages_without_text": json.loads(row["pages_without_text"]),
                        "ocr": json.loads(row["ocr"])}


def _passage(row: sqlite3.Row) -> dict:
    return dict(row) | {"bbox": json.loads(row["bbox"])}


class Corpus:
    def __init__(self, path: Path):
        self.path = path

    @contextmanager
    def connect(self):
        with closing(sqlite3.connect(self.path, timeout=10)) as connection:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute("PRAGMA secure_delete = ON")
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
            elif version != 2:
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
            inserted = connection.execute(
                """INSERT INTO papers (id, filename, title, authors, page_count, pages_without_text,
                                        parser_version, pdf, ocr)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (id) DO NOTHING""",
                (paper_id, filename, paper.title, paper.authors, paper.page_count,
                 json.dumps(paper.pages_without_text), paper.parser_version, data,
                 json.dumps({"pages": paper.ocr_pages, "issues": paper.ocr_issues})),
            ).rowcount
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

    def delete(self, paper_id: str) -> bool:
        with self.connect() as connection:
            return bool(connection.execute("DELETE FROM papers WHERE id = ?", (paper_id,)).rowcount)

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
        self, query: str, paper_ids: list[str] | None, section: str | None, limit: int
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
        with self.connect() as connection:
            rows = connection.execute(
                f"""SELECT p.*, papers.filename FROM passage_fts
                    JOIN passages p ON p.rowid = passage_fts.rowid
                    JOIN papers ON papers.id = p.paper_id
                    WHERE {' AND '.join(predicates)}
                    ORDER BY bm25(passage_fts), p.paper_id, p.ordinal LIMIT ?""",
                values,
            ).fetchall()
        return [_passage(row) for row in rows]
