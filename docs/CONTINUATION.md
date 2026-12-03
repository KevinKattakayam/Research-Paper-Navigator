# Continuation

The API-first policy is enforced by the reduced lockfile and ordinary CI. The local workspace supports synchronous and durable queued ingestion, a native document inspector with hierarchical section links and ruled table grids, lexical, optional external dense and hybrid retrieval, and citations that preserve original page regions. Legacy files remain separate from V2.

Reproduce the current baseline:

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.lock
env -u RPN_TEST_TESSDATA -u RPN_OCR_LANGUAGE .venv/bin/python -m pytest -q
.venv/bin/python -m evaluation.run
```

HTTP PDF extraction and rendering now use resource-bounded child processes. Job recovery, bounded retries and cancellation are backed by SQLite. Phase 3 has the external embedding adapter, persistent vectors, cosine scoring, rank fusion, input consent and a usage ledger. The six retrieval configurations can be replayed with `.venv/bin/python -m evaluation.research_retrieval`. For a reviewed local corpus, pass `--corpus` and `--manifest` (JSON Lines with `name`, `question`, `paper_ids` and `relevant_ids`). The CLI only uses live-free profiles for supplied corpora. Claim-level Q&A now verifies scoped IDs, exact quotations, pages and reported numeric tokens. An optional separate model assesses semantic support. The versioned scientific claim graph now persists extracted candidates, exact context fields, source links, human review and typed relationships. Milestone D persists source-scoped candidates, comparison runs and append-only reviews. Reproduce its authored offline checks with `.venv/bin/python -m evaluation.comparison_fixture`. Milestone E adds opt-in Crossref and arXiv discovery, conservative metadata deduplication, cache and strategies, and controlled arXiv imports into durable jobs. Milestone F persists source-linked hypotheses, an inspectable challenge plan, budgeted metadata searches, scoped full-text proof, append-only screenings and review, and a provenance export. Reproduce the authored state transitions with `.venv/bin/python -m evaluation.gap_revision`. Milestone G persists a 25-dimension reporting rubric with scoped citations, human revisions, comparison and JSON export. Reproduce the authored reporting indicators with `.venv/bin/python -m evaluation.reproducibility_fixture`. Milestone G2 provides cited Decimal arithmetic and persists calculations with source invalidation. Begin H by reading `navigator/claims.py`, `navigator/reproducibility.py`, `navigator/comparisons.py` and `navigator/numerical.py`, then build a bounded multi-paper evidence matrix using current source passages, claim context, reporting assessments and reviewed comparisons. Verify that unavailable cells remain explicit and every exported scientific cell carries a resolvable citation. Add dataset and metric filters before integrating the browser. Live provider benchmarking requires an agreed budget and explicit authorization.

See [acceptance coverage](FEATURE_MATRIX.md), [validation](VALIDATION_LOG.md) and [decisions](DECISIONS.md).
