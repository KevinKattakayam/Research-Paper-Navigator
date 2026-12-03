# Decisions

| Decision | Rationale | Revisit when |
| --- | --- | --- |
| Separate V2 package beside legacy `src/` | The checkout has useful primitives but no integrated entry point. Isolates new data and preserves legacy interfaces for regression work. | Functional parity has evidence. |
| FastAPI and SQLite/FTS5 for the CPU slice | Enables a small, offline installation and atomic document/index lifecycle. | Team concurrency or retrieval experiments identify a bottleneck. |
| Seal originals and passages in the same transaction | Avoids orphaned PDFs or partially indexed documents after a failed write. | Corpus size calls for private blob storage with verified lifecycle. |
| Start with lexical evidence and exact references | Establishes a deterministic baseline and keeps verification independent of model availability. | Grounded synthesis and hybrid retrieval pass their own acceptance suites. |
| Keep Phase 1 deployments local | Shared deployment needs identity, workspace scoping, and isolation around untrusted PDFs. | Phase 9 gates pass. |
| Serve the initial workspace from the same local process | Existing Streamlit widgets had no integrated application. A small browser client makes the evidence flow testable with no Node build and a single HTTP origin. | Specialized research workflows justify the planned React/TypeScript client. |
| Use synchronous, bounded PDF batches for the first slice | Establish document and citation invariants before introducing job state, retries and parser processes. | Phase 2 durable jobs and parser isolation. |
