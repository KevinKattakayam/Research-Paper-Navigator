# Research Paper Navigator on Render Free

The preceding hosted image exposed a single read-only page with two papers and precomputed outputs. The restored image serves the existing six-stage workspace and the research API. Each visitor opens a separate temporary workspace containing six authored synthetic papers across optical calibration, urban cooling and data deduplication. Two scenarios include native table geometry. The sample claims are authored and use the existing claim schema. Research operations run on the visitor's copy of the corpus.

## Feature parity

This inventory compares the hosted profile with [FEATURE_MATRIX.md](FEATURE_MATRIX.md). The full local application retains its original entry point and provider, workspace and PDF configurations.

| Capability | Hosted workspace | Limits |
| --- | --- | --- |
| Dashboard and six-stage navigation | Original Overview, Literature, Scientific analysis, Research design, Research outputs, and Settings. | Temporary workspace activity only. |
| Paper library, document inspection and citation highlighting | Browse and select six sample papers. Native structure, sections, tables, cells, passages and exact outlined source regions use stored sample geometry. | Paper upload, deletion, extraction and OCR are disabled. The final image has no parser. Source images were generated during the local image build. The samples are born-digital. |
| Academic discovery | Interactive search across the hosted sample catalog, with source links. Original discovery panel reports external availability. | Crossref/arXiv search, DOI resolution, saved external searches, and download/import are disabled on the public service. Local metadata deduplication and provider implementations remain available. |
| Research Q&A | Real evidence retrieval, exact excerpts and abstention when evidence is insufficient. | Generated drafting and model semantic verification are disabled on Render. |
| Adaptive and hybrid retrieval | Lexical ranking, adaptive query variants, balance, filters and cited context expansion. | Embedding indexing, dense retrieval, semantic hybrid fusion, external decomposition and reranking are disabled on Render. |
| Scientific claim-evidence graph | Inspect, filter, review and relate stored authored candidate claims with exact evidence. | Provider extraction of new candidate claims is disabled. No model-generated results are substituted. |
| Contradiction explorer | Run candidate matching, deterministic compatibility checks and eligible numerical differences, inspect sources, and record researcher judgments. | Optional remote semantic classification is disabled. |
| Research gaps and counterexample screening | Generate gaps from cited sample limitations, search other selected sample papers, screen candidates with exact full-text evidence, review and export. | Search coverage is the selected sample corpus. External challenge searches and preprint import are disabled. |
| Reproducibility and numerical verification | Run and review the original rubric, open sources, and perform exact-token arithmetic, including from sample table cells. | No automatic scientific or experimental verification beyond the original checks. |
| Multi-paper evidence synthesis | Build and export scoped evidence matrices with evidence links. | No wider-consensus or statistical inference. |
| Conclusion stress testing and experimental planning | Run deterministic challenge lanes, append reviews, draft and revise plans, and export. | External decomposition and dense retrieval are disabled. |
| Evidence dependency analysis | Actual artifact impact and evidence links, with review actions. | Scoped to the visitor's artifacts and selected papers. |
| Systematic literature reviews | Create protocols, add sample papers, screen, extract exact text, synthesize and export. | External metadata searches and acquisition are disabled. |
| Research workflow orchestration | Create drafts and execute research workflows on the original local checkpoint engine. | Remote steps are disabled. The workspace expires or resets with its files. |
| Research report builder and exports | Compose, revise, review and export cited reports in Markdown, HTML, JSON, CSV, BibTeX and RIS. | Export before the temporary session ends. |
| Workspace management and settings | Create/rejoin/end a single browser-owned workspace. Inspect real provider availability. | No permanent accounts, sharing, administrator UI, credential entry, or persistent storage on Render. |

## Hosting boundary

The hosted image uses the same FastAPI research handlers, SQLite schema and frontend as the local workspace. Runtime starts with a build-time snapshot of authored evidence and copies it to a private directory for each session. The `papers.pdf` field in this snapshot holds only the ASCII paper ID, which keys a shared immutable set of pre-rendered PNGs. No PDF bytes, private database, live provider credentials or PyMuPDF runtime are part of the image. Render terminates HTTPS. The app validates the canonical Host and Origin and ignores forwarded headers. A Secure HttpOnly SameSite cookie identifies the browser session, and writes also require a CSRF token. Session IDs cannot authorize access to other visitor corpora.

There are eight active workspace slots, a 45-minute session lifetime, a maximum of 2,048 SQLite pages per workspace (8 MiB at 4 KiB per page), a 64 KiB request body limit, three concurrent research requests and a single Uvicorn worker. Workflow workers wait for a submission in the hosted profile. The snapshot is bounded at 8 MiB and shared preview images are loaded once. Render Free resets ephemeral workspace storage on restarts and after idle spin-down. [Render Free limits](https://render.com/docs/free)

## Gemini preparation

The private local configuration can select the Gemini Developer API with `RPN_RESEARCH_PROVIDER=gemini`, `RPN_GEMINI_FREE_ONLY=1` and `RPN_RESEARCH_GEMINI_API_KEY`. Use the appropriate workspace prefix in the authenticated local profile. The flag records the operator's verification that billing is disabled on that project. The application cannot detect Google account billing configuration. The adapter fixes the model to `gemini-3.1-flash-lite`, disallows tools, validates output with the existing domain schemas, retains the exact citation verification, and reserves each attempt in the existing durable usage ledger. It caps the local profile at five calls per day. Separate embeddings and semantic verifier configuration are outside this Gemini delivery. The Render profile ignores provider configuration and performs no outbound model requests. Provider tests exercise request translation and quota handling using an injected fixture transport. [Gemini structured outputs](https://ai.google.dev/gemini-api/docs/structured-output), [Gemini pricing](https://ai.google.dev/gemini-api/docs/pricing), [Gemini rate limits](https://ai.google.dev/gemini-api/docs/rate-limits)

## PDF engine review

Inspected the published Linux wheels and their dependency metadata with `pip download --only-binary=:all: pypdf pdfplumber pypdfium2` in an isolated directory. These packages were neither installed into nor shipped in the hosted image.

| Candidate | Inspected license and dependency path | Fit |
| --- | --- | --- |
| pypdf 7.2.0 | BSD-3-Clause. No base dependency on Python 3.12. `typing_extensions` is conditional on older Python. | Pure Python reading and extraction. A separate renderer and a geometry/reading-order validation suite would still be needed. [Package](https://pypi.org/project/pypdf/7.2.0/) |
| pdfplumber 0.11.11 | MIT. Resolves to pdfminer.six 20260107 (MIT), Pillow 13.0.0 (MIT-CMU), and pypdfium2 5.15.2. The resolved PDFMiner chain also included charset-normalizer 3.5.3 (MIT), cryptography 51.0.0 (Apache-2.0 OR BSD-3-Clause), cffi 2.1.1 (MIT-0) and pycparser 3.12 (BSD-3-Clause). | Strong candidate for table and text geometry. It carries a larger binary and notice footprint when used with its default rendering dependencies. [Package](https://pypi.org/project/pdfplumber/0.11.11/) |
| pypdfium2 5.15.2 | BSD-3-Clause and Apache-2.0 plus dependency notices. The inspected Linux wheel bundles PDFium 159.0.8149.0 and 37 notice files, including PDFium, FreeType, ICU, JPEG, PNG and OpenJPEG notices. No mandatory Python runtime dependencies. | Candidate for outlined raster previews and text geometry. A production review must inventory the exact binary's bundled notices, document transforms, rendering limits and native confinement. [Package](https://pypi.org/project/pypdfium2/5.15.2/), [Upstream licensing](https://pypdfium2.readthedocs.io/en/stable/readme.html#licensing) |

Permissive package metadata does not establish safe parsing. A replacement would need to reproduce exact citation coordinates for rotation, cropping, multi-column layouts, tables and failures, and prove its filesystem, network, memory, CPU and decompression limits on the target. The hosted service still accepts no PDFs. The full local workflow retains its original parser and worker confinement.
