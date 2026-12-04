"""Scoped external vector retrieval and deterministic reciprocal rank fusion."""

import math
import struct
from collections import OrderedDict, defaultdict
from contextlib import contextmanager
from threading import Lock

from navigator.providers import MAX_BATCH, MAX_INPUT_BYTES, EmbeddingProvider, ProviderBusy, ProviderFailure, WorkflowBudget
from navigator.store import Corpus, _passage, fingerprint

MAX_INDEX_PASSAGES = 64
MAX_VECTOR_CANDIDATES = 2000
RRF_K = 60


def _scope(paper_ids: list[str] | None, section: str | None):
    where = []
    parameters = []
    if paper_ids is not None:
        if not paper_ids:
            return "0", []
        where.append(f"p.paper_id IN ({','.join('?' for _ in paper_ids)})")
        parameters.extend(paper_ids)
    if section is not None:
        where.append("p.section = ? COLLATE NOCASE")
        parameters.append(section)
    return " AND ".join(where) or "1", parameters


def fuse(*rankings: list[dict], limit: int) -> list[dict]:
    scores = defaultdict(float)
    evidence = {}
    for ranking in rankings:
        for rank, passage in enumerate(ranking, 1):
            identity = passage["id"]
            scores[identity] += 1 / (RRF_K + rank)
            evidence[identity] = passage
    order = sorted(scores, key=lambda identity: (-scores[identity], identity))
    return [evidence[identity] for identity in order[:limit]]


class RetrievalEngine:
    def __init__(self, corpus: Corpus, provider: EmbeddingProvider):
        self.corpus = corpus
        self.provider = provider
        self.profile = provider.settings.profile
        self.lock = Lock()
        self.query_cache = OrderedDict()

    def _budget(self) -> WorkflowBudget:
        return WorkflowBudget(self.provider.settings.workflow_microusd)

    @contextmanager
    def _exclusive(self):
        if not self.lock.acquire(timeout=1):
            raise ProviderBusy("Embedding work is already running. Try again shortly.")
        try:
            yield
        finally:
            self.lock.release()

    def index(self, paper_ids: list[str]) -> dict:
        predicate, params = _scope(paper_ids, None)
        budget = self._budget()
        with self._exclusive():
            with self.corpus.connect() as db:
                pending = db.execute(
                    f"""SELECT p.id, p.quote FROM passages p
                        LEFT JOIN passage_embeddings e ON e.passage_id = p.id AND e.profile = ?
                        WHERE {predicate} AND e.passage_id IS NULL
                          AND length(CAST(p.quote AS BLOB)) BETWEEN 1 AND ?
                        ORDER BY p.paper_id, p.ordinal LIMIT ?""",
                    [self.profile, *params, MAX_INPUT_BYTES, MAX_INDEX_PASSAGES + 1],
                ).fetchall()
                oversized = db.execute(
                    f"SELECT count(*) FROM passages p WHERE {predicate} AND length(CAST(p.quote AS BLOB)) > ?",
                    [*params, MAX_INPUT_BYTES],
                ).fetchone()[0]
            pending_ids = defaultdict(list)
            for row in pending[:MAX_INDEX_PASSAGES]:
                pending_ids[row["quote"]].append(row["id"])
            quotes = list(pending_ids)
            indexed = 0
            for start in range(0, len(quotes), MAX_BATCH):
                batch = quotes[start:start + MAX_BATCH]
                vectors = self.provider.embed(batch, budget)
                with self.corpus.connect() as db:
                    db.execute("BEGIN IMMEDIATE")
                    existing = db.execute("SELECT length(vector) FROM passage_embeddings WHERE profile = ? LIMIT 1",
                                          (self.profile,)).fetchone()
                    width = len(vectors[0])
                    if existing and existing[0] != width * 4:
                        raise ProviderFailure("Embedding width changed. Configure a new model revision.")
                    for quote, vector in zip(batch, vectors, strict=True):
                        blob = struct.pack(f"<{width}f", *vector)
                        digest = fingerprint(quote.encode())
                        for passage_id in pending_ids[quote]:
                            indexed += db.execute(
                                """INSERT INTO passage_embeddings (passage_id, profile, content_hash, vector)
                                   SELECT id, ?, ?, ? FROM passages WHERE id = ? AND quote = ?
                                   ON CONFLICT (profile, passage_id) DO NOTHING""",
                                (self.profile, digest, blob, passage_id, quote),
                            ).rowcount
            return {"indexed": indexed, "remaining": len(pending) > MAX_INDEX_PASSAGES, "oversized": oversized}

    def search(self, query: str, paper_ids: list[str] | None, section: str | None, limit: int, mode: str):
        predicate, params = _scope(paper_ids, section)
        with self.corpus.connect() as db:
            rows = db.execute(
                f"""SELECT p.*, papers.filename, e.vector FROM passage_embeddings e
                    JOIN passages p ON p.id = e.passage_id JOIN papers ON papers.id = p.paper_id
                    WHERE e.profile = ? AND {predicate} ORDER BY p.paper_id, p.ordinal LIMIT ?""",
                [self.profile, *params, MAX_VECTOR_CANDIDATES + 1],
            ).fetchall()
            eligible = db.execute(f"SELECT count(*) FROM passages p WHERE {predicate}", params).fetchone()[0]
        if not rows:
            return self._fallback(query, paper_ids, section, limit, mode, eligible, "no_indexed_passages")
        if len(rows) > MAX_VECTOR_CANDIDATES:
            return self._fallback(query, paper_ids, section, limit, mode, eligible, "vector_scope_too_large")
        with self._exclusive():
            key = fingerprint(query.encode())
            if key not in self.query_cache:
                self.query_cache[key] = self.provider.embed([query], self._budget())[0]
                if len(self.query_cache) > 64:
                    self.query_cache.popitem(last=False)
            query_vector = self.query_cache[key]
            self.query_cache.move_to_end(key)
        if any(len(row["vector"]) != len(query_vector) * 4 for row in rows):
            raise ProviderFailure("Embedding width changed. Configure a new model revision.")
        packer = struct.Struct(f"<{len(query_vector)}f")
        ranking = []
        for row in rows:
            score = math.fsum(a * b for a, b in zip(query_vector, packer.unpack(row["vector"]), strict=True))
            if score > 0:
                ranking.append((score, row))
        ranking.sort(key=lambda hit: (-hit[0], hit[1]["id"]))
        depth = max(25, limit)
        dense = []
        for _, row in ranking[:depth]:
            passage = _passage(row)
            del passage["vector"]
            dense.append(passage)
        if mode == "hybrid":
            lexical = self.corpus.search(query, paper_ids, section, depth)
            matches = fuse(lexical, dense, limit=limit)
        else:
            lexical = []
            matches = dense[:limit]
        sources = defaultdict(list)
        for stage, ranked in (("bm25", lexical), ("dense", dense)):
            for rank, item in enumerate(ranked, 1):
                sources[item["id"]].append({"stage": stage, "rank": rank})
        return {"requested_mode": mode, "effective_mode": mode, "matches": matches,
                "indexed_candidates": len(rows), "eligible_passages": eligible, "sources": dict(sources)}

    def _fallback(self, query, paper_ids, section, limit, mode, eligible, reason):
        matches = self.corpus.search(query, paper_ids, section, limit) if mode == "hybrid" else []
        return {"requested_mode": mode, "effective_mode": "lexical" if mode == "hybrid" else None,
                "matches": matches, "reason": reason, "indexed_candidates": 0, "eligible_passages": eligible}
