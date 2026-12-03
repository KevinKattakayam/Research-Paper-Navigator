# Continuation

The API-first policy is enforced by the reduced lockfile and ordinary CI. The local workspace supports synchronous and durable queued ingestion, a native document inspector with hierarchical section links and ruled table grids, lexical, optional external dense and hybrid retrieval, and citations that preserve original page regions. Legacy files remain separate from V2.

Reproduce the current baseline:

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.lock
env -u RPN_TEST_TESSDATA -u RPN_OCR_LANGUAGE .venv/bin/python -m pytest -q
.venv/bin/python -m evaluation.run
```

HTTP PDF extraction and rendering now use resource-bounded child processes. Job recovery, bounded retries and cancellation are backed by SQLite. Phase 3 has the external embedding adapter, persistent vectors, cosine scoring, rank fusion, input consent and a usage ledger. A–D are reproducible with `.venv/bin/python -m evaluation.hybrid_fixture`. The next slice is E–F: add configurable external reranking and citation-preserving expansion from section neighbors, then compare A–F on identical annotations. Start with `.venv/bin/python -m pytest -q tests/test_retrieval.py`. After retrieval acceptance, build structured claim-level answers with an offline abstention path. Live calls require separate approval and a budget.

See [acceptance coverage](FEATURE_MATRIX.md), [validation](VALIDATION_LOG.md) and [decisions](DECISIONS.md).
