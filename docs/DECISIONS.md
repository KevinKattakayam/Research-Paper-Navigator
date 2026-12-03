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
| Opt in to OCR on image-only pages and preserve extraction method | Keeps the CPU default lean. Recognition runs on the rendered page with separate provenance to support visual verification. Existing citation IDs survive the schema upgrade. | Mixed native/raster pages, representative OCR quality, and bounded worker execution are tested. |
| Require external APIs for every AI capability | Removes local inference dependencies and keeps development and deployment credential-free by default. Preserve legacy files and keep optional existing OCR out of routine validation. | Mandatory project architecture. |
| Pin PyMuPDF to 1.28.2 for native PDF primitives | PyMuPDF 2.2 installed ONNX Runtime with the ML layout extras. The 1.x wheel supports the V2 native parsing and rendering paths and has no dependency on inference runtimes. | A maintained deterministic parser or newer standalone wheel passes provenance regression checks. |
| Add a versioned structure projection without rewriting passage IDs or FTS | Exposes higher-level hierarchy and layout data without changing the reproducible search baseline. Suppressed margins affect the structure view, and cross-page joins are marked as candidates. | Document reindexing supports atomic migration with old cite targets. |
| Use one persistent SQLite ingestion coordinator per corpus | Bounded retries and recovery work without adding infrastructure. The original upload endpoint remains available. | Concurrent team ingestion needs multiple worker owners or higher throughput. |
| Bound native PDF processing in a child process | OS limits, wall-clock termination and separate output protect the API against parser crashes and resource overrun. | A stronger OS sandbox is available for untrusted multi-tenant uploads. |
