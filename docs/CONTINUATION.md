# Continuation

The API-first policy is enforced by the reduced lockfile and ordinary CI. The local workspace supports synchronous and durable queued ingestion, a native document inspector with hierarchical section links and ruled table grids, lexical, optional external dense and hybrid retrieval, and citations that preserve original page regions. Legacy files remain separate from V2.

Reproduce the current baseline:

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.lock
env -u RPN_TEST_TESSDATA -u RPN_OCR_LANGUAGE .venv/bin/python -m pytest -q
.venv/bin/python -m evaluation.run
```

HTTP PDF extraction and rendering now use resource-bounded child processes. Job recovery, bounded retries and cancellation are backed by SQLite. Phase 3 has the external embedding adapter, persistent vectors, cosine scoring, rank fusion, input consent and a usage ledger. The six retrieval configurations can be replayed with `.venv/bin/python -m evaluation.research_retrieval`. For a reviewed local corpus, pass `--corpus` and `--manifest` (JSON Lines with `name`, `question`, `paper_ids` and `relevant_ids`). The CLI only uses live-free profiles for supplied corpora. Claim-level Q&A now verifies scoped IDs, exact quotations, pages and reported numeric tokens. An optional separate model assesses semantic support. The versioned scientific claim graph now persists extracted candidates, exact context fields, source links, human review and typed relationships. Milestone D persists source-scoped candidates, comparison runs and append-only reviews. Reproduce its authored offline checks with `.venv/bin/python -m evaluation.comparison_fixture`. Milestone E adds opt-in Crossref and arXiv discovery, conservative metadata deduplication, cache and strategies, and controlled arXiv imports into durable jobs. Milestone F persists source-linked hypotheses, an inspectable challenge plan, budgeted metadata searches, scoped full-text proof, append-only screenings and review, and a provenance export. Reproduce the authored state transitions with `.venv/bin/python -m evaluation.gap_revision`. Milestone G persists a 25-dimension reporting rubric with scoped citations, human revisions, comparison and JSON export. Reproduce the authored reporting indicators with `.venv/bin/python -m evaluation.reproducibility_fixture`. Milestone G2 provides cited Decimal arithmetic and persists calculations with source invalidation. Milestone H builds a bounded multi-paper evidence matrix with date-stamped exports and scope-aware claims, reporting and calculations. Milestone H2 adds five separate candidate searches, source-scoped stress-test versions and human decisions. Reproduce its authored counterevidence replay with `.venv/bin/python -m evaluation.stress_fixture`. Milestone H3 links reviewed gaps to versioned editable plans, design checks, exact premises and JSON/Markdown exports. Milestone H4 adds a transactional provenance registry, bounded bidirectional impact inspection, lifecycle and review events, and an evidence dependency explorer. Milestone I adds versioned systematic review protocols, candidate collection from actual discovery or local uploads, human screening, exact-citation extraction, persisted selection counts and included-paper synthesis. Milestone J adds a SQLite-backed workflow runner, local research checkpoints, scoped history and artifact navigation, and objective-only API refinement behind an approval and a durable budget reservation. The suite verifies recovery, cancellation, stale-input rejection and usage accounting with mock transport.

Milestone J2 connects ordered report composition and review to current scoped artifacts and workflow checkpoints. Reports export Markdown, HTML, JSON, CSV, BibTeX and RIS. Report families support revision history, citation navigation, stale export rejection and source erasure. The major functional scope is frozen.

K1–K5 verified the route inventory, HTTPS account mode, workspace partition, durable authorization and read-only repository privacy audit. Schema 18 adds actors to jobs and approvals. The supported application offers trusted loopback mode and an opt-in authenticated deployment. Tracked historical Chroma artifacts contain excerpts and metadata. Redistribution clearance and any history remediation require separate authorization.

L1–L3 group the existing tools into six stages, preserve carry-over paper selection and exact citations, and expose real provider configuration and usage. Three Chromium modes cover the integrated paths. The release matrix records which gates remain open.

Begin M1 by inspecting the real request and accounting boundaries.

```bash
rg -n 'def (openai_json|embed|complete|_reserve|search|resolve|queue_preprint)' navigator/{providers,research_provider,discovery,discovery_service,discovery_http}.py
```

Implement a separate opt-in regression runner for existing external provider contracts. Use generated or redistribution-cleared fixtures, a shared hard request budget, strict token and spending caps, redacted results, and no external calls without explicit authorization. Then complete evaluation preparation, performance measurements, deployment backup and restore, and the remaining release review. Tracked legacy material remains subject to provenance clearance.


See [acceptance coverage](FEATURE_MATRIX.md), [validation](VALIDATION_LOG.md) and [decisions](DECISIONS.md).
