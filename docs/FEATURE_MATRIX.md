# Feature matrix

The table tracks the new application. Legacy behavior is documented in the audit. A feature marked partial has a working subset with listed gaps. See `VALIDATION_LOG.md` for commands and observed results.

Latest release addendum: these fixes are deployed on staging image `sha256:8001a441…`; hosted JS/CSS hashes match the committed bundle, and anonymous capabilities report the safe `sign_in_required` Gemini status. Candidate route suite: 30 passed, 1 production-image-incompatible synthetic guest seeder test deselected. Authenticated account eligibility, live Gemini and hosted PDF journeys remain unverified.

| Capability | Status | Acceptance criteria | Dependencies | Test evidence and known limitations |
| --- | --- | --- | --- | --- |
| Startup, migrations, CPU profile | Verified locally | Start clean, migrate and answer readiness checks | Python 3.12, FastAPI, SQLite | Fresh lock install, schema initialization/version rejection, Chromium startup and Compose readiness passed. Zero local inference is a deployment requirement. |
| Single/batch PDF, fingerprints, deletion, restart | Verified locally | Stable IDs, atomic write, independent errors, persisted retrieval and cascading deletion | SQLite, PyMuPDF | API and browser tests pass. Synchronous and queued imports, four PDFs per batch. Deletion removes active logical records. |
| Metadata, sections, provenance, captions | Partial | Exact 1-based page and region, visible missing extraction | PDF parser and fixtures | Tested page, quote, bbox, blank-page reporting, captions and simple two-column order. Metadata comes from the PDF. Section and ordering heuristics need broader gold fixtures. |
| OCR for image-only pages | Verified on generated scans | Configured language, matched text and source boxes, visible OCR labels and partial status | PyMuPDF and local Tesseract language data | Both normal and rotated scan fixtures verified. Up to ten raster pages per paper. Mixed text/image OCR and representative accuracy pending. |
| Structured academic extraction | Partial | Ordered exact-source passages, section hierarchy, native ruled table cells, candidate continuations and references | PyMuPDF, annotated synthetic layouts | Cell values, page fragments, bounding boxes, and structure UI tested. Three-column projection and unverified table regions checked on publisher samples. Other complex layouts, true paragraph stitching, vector figure association and broad equation recovery remain open. |
| DOI, arXiv, URL ingestion, versions | Planned | Resolved sources, provenance, allowed egress and explicit revision grouping | Provider contracts, outbound controls | No coverage |
| Ingestion orchestration | Verified locally | Observable stages, cancel, retry and recover after interruption | SQLite and Linux PDF workers | Native timeout, corrupt file handling, persistent restart recovery, payload cleanup, and cancellation contract tested. Stage progress is available. Per-page percentages and a full security sandbox remain open. |
| Lexical retrieval and evidence endpoints | Verified locally | Corpus and section filters, deterministic order and resolvable quotations | SQLite FTS5 | API, Chromium and synthetic benchmark passed. BM25 uses corpus-wide term statistics; representative recall unmeasured. |
| Hybrid and advanced RAG | Partial | Dense, lexical and fused ranking with source-scoped persisted vectors, versioned external-processing consent, and held-out evaluation | API-first external embeddings, PostgreSQL, SQLite, RRF | Migration 020 is installed and verified on Supabase. Staging has the protected key, free-tier confirmation and tester allowlist configured; the code supports selected, consented citations and scoped dense lookup. Anonymous capability correctly reports Gemini unavailable. Authenticated hosted embeddings and semantic/hybrid quality remain unverified. A no-UUID production mode now requires an active user session but is not enabled in the production account-entry factory. Representative scientific accuracy remains unmeasured. |
| Scientific verification | Partial | Exact citations, evidence support, numerical checks, abstention | Evidence schema and optional separate Responses model | IDs, pages, quotations and numeric tokens checked locally. Semantic support classifications are mock-provider verified. Deterministic arithmetic and source gating are available in the separate numerical workspace. Live answer accuracy remains unmeasured. |
| Claim/evidence graph | Deterministic persistence and mock-provider extraction verified | Versioned claim nodes, exact evidentiary links, structured context and append-only human review | Claim schema, SQLite, optional research API | Tested ingestion-to-graph flow, scope, migration, deletion, context integrity and browser source navigation. Live extraction accuracy unmeasured. |
| Context-aware contradiction detection | Deterministically verified and mock-provider verified | Scoped pairing, context and numerical gate, semantic reference validation, and durable reviews | Claim graph and optional research API | Synthetic context mismatch, uncertainty, numerical comparisons, blocked model overreach, and browser review verified. Live and representative accuracy unmeasured. |
| Counterexample-aware research gaps | Deterministically verified and mock-provider verified | Scoped source-backed gaps, bounded challenge searches, full-text proof, review history and provenance export | Claim graph, SQLite, optional discovery | Tests cover scope, rejected source claims, unavailable discovery, partial results, provenance, eligibility and deletion. Chromium exercises review and export. Live discovery and research accuracy unmeasured. |
| Reproducibility assessment | Deterministically verified | Versioned 25-dimension rubric, scoped citations, reviewer revisions, comparison and JSON export | Native text, optional persisted claim context, SQLite | Verify all five states, citation integrity, weights, applicability, restart and deletion. Automatic candidates use literal indicators. Practical and independent reproduction remain unassessed. |
| Scoped scientific calculations | Deterministically verified | Exact passage or cell operands, traceable arithmetic, compatibility gate, persistence and invalidation | Claim graph, native layout, SQLite, Decimal | Reports proportions, percent change, sample counts and scale conversions. Explicit bracketed intervals are transcribed. Pooled estimates and representative accuracy remain pending. |
| Academic discovery | Mock-provider verified | Contract-checked adapters, request limits, caching, filters, DOI deduplication and safe imports | Crossref and arXiv | Keyword/title/author/year/venue/topic, deposited references, history and saved strategies available. Forward citation counts are metadata only. Live integration and cross-provider coverage unmeasured. |
| Multi-paper evidence synthesis | Deterministically verified | Scoped configurable comparison matrix, citation and analysis navigation, CSV and JSON export | Claim graph, comparisons, numerical and reporting assessments | Browser checks the matrix, filters, source navigation, CSV and deletion. Unknown fields are explicit and no statistical pooling runs. |
| Conclusion stress testing | Deterministically and mock-provider verified | Bounded directional evidence, compatibility, scope, history, review and export | Retrieval, claims, gap records and evidence matrix | Local browser acceptance and authored counterevidence replay passed. Live model and representative scientific accuracy are unmeasured. |
| Experiment planning | Deterministically and mock-provider verified | Reviewed gap or explicit question, separated source facts, editable versions, design checks and cited exports | Gap reviews, claim context, source evidence and SQLite | Browser and API cover question and reviewed gap origins, editor, revisions, source navigation and export. Dataset access and experimental adequacy require independent validation. |
| Evidence dependency and impact analysis | Deterministically verified | Persisted cross-module provenance, bounded traversal, source removal, stale inspection and review | Schema 14, native artifact storage, SQLite | Browser and API acceptance cover upstream/downstream tracing, actual sources, transitive changes, query scopes and deletion. Pending future reviews, workflows and reports will register their own outputs. |
| Systematic literature review | Deterministically and mock-provider verified | Versioned protocols, real collection records, human screening, linked extraction, selection flow, synthesis and exports | Discovery, ingestion, PDF citations and impact registry | Credential-free accepts local papers. Mock Crossref/arXiv exercises collection and verified import. Browser verifies screening, citation navigation and export. Formal PRISMA compliance and representative reviewer performance are unmeasured. |
| Workspace organization | Planned | Projects, collections, annotations, bookmarks, reading status | Storage and frontend | Pending |
| Durable research workflows | Deterministically and mock-provider verified | Versioned definitions, real checkpoints, cancellation, restart recovery, stale input rejection, approval and shared budget enforcement | Schema 16, impact registry, evidence modules and optional research API | Offline integration and Chromium cover scoped execution, citations, comparison output and provider-unavailable state. The mocked API and race test cover approval, token and request caps, and non-replayable reservations. Saved artifact templates inspect prior findings. Live API reliability and scientific accuracy are unmeasured. |
| Evidence-backed reports | Deterministically verified | Compose versioned reports from current scoped artifacts with exact citations, review, and six export formats | Schema 17, workflows, provenance and evidence registry | Scope, staleness, deletion, tabular citations and export escaping verified with authored fixtures. Browser exercises revision, source navigation and export. Bibliography uses available local metadata. Evidence is bounded and PDF export is unavailable. |
| Cloud research conversations | Staging deployed; authenticated acceptance pending | Persist scoped turns, support follow-up questions, display citations, recover history, and erase answers when cited sources are deleted | Gemini adapter, authenticated PDF backend, proposal 021 | Proposal `202612030021_cloud_research_conversations.sql` passed hosted postflight with forced RLS, backend-only RPC grants, source-deletion trigger, and 40,960 bytes relation size. Staging reports conversations enabled and anonymous history is denied. Mocked ASGI routes, disposable PostgreSQL isolation/erasure checks, and Chromium fixtures pass. No authenticated tester session has verified persistent follow-up/history against the live service. |
| Responsive research UI | Staging deployed; local fixture browser verified | Professional capability-driven shell, grouped collapsible sidebar, workspace/account controls, command palette, persisted themes, responsive paper library and three-panel source research | Same-origin cloud API and native ES modules | Current staging image `sha256:7acef04…` includes the experiment planner, literature review, workflow and report interfaces. All 17 frontend files match the local build by SHA-256. Generated-data Chromium passed at 1440, 768 and 390 px; authenticated real-paper acceptance remains open. |
| Hosted scientific synthesis and stress | Staging deployed; authenticated acceptance pending | Persistent evidence matrix, deterministic stress candidates, exact citations, source lineage and researcher review | Original synthesis/stress algorithms, scoped Supabase RPCs 031–032 | Offline PostgreSQL, API and responsive UI fixtures pass. Candidate lane membership does not verify a contradiction. Source deletion cascades. |
| Hosted semantic comparison | Staging deployed; authenticated acceptance pending | Optional two-paper provider assessment, exact two-source citation requirement, deterministic baseline and researcher review | Existing Groq/Gemini adapter, existing budgets, scoped RPC 033 | Offline mocked provider and PostgreSQL isolation pass. No genuine hosted semantic assessment has been claimed. |
| Hosted experiment planning | Staging deployed; authenticated acceptance pending | Versioned designs from reviewed gaps or researcher questions, exact premise citations, design checklist, revision chain, reviewer decisions and Markdown export | Original experiment field vocabulary/checklist, scoped RPC 034 | Disposable PostgreSQL, authenticated API and responsive browser fixtures pass; staged image `sha256:510ae902…` serves the verified React assets and denies anonymous plan calls. Proposed methods and outcomes remain unverified; hosted real-paper acceptance is pending. |
| Security, deployment, performance | Partial | Isolation, dependency scan, load and Docker smoke, reproducible backups and recovery | Identity, dedicated test and deployment environment | Host/origin/input checks and non-root Compose smoke passed. Python advisory scan clean on runtime lock. Parser isolation, multi-user security, container CVE scan and load tests pending. |
| Evaluation and release | Partial | All 28 acceptance scenarios classified, representative evaluation, raw outputs and reproducible configurations | Legally usable corpora, human labels | Synthetic lexical benchmark with raw output. No held-out benchmark, baseline comparison or human panel. |

Proposed targets remain 90% citation precision, 85% Recall@10, 80% contradiction macro-F1, 85% critical branch coverage, zero fabricated citation IDs and 100% resolvable internal citations in the acceptance suite, zero open critical security findings, and all critical end-to-end cases passing. Record Recall@K, Precision@K, MRR, nDCG, answer quality, citation validity/precision/recall, grounding, abstention, unsupported statements, contradiction results, numerical/table/parser quality, gap and rubric quality, latency, memory and cost where applicable.

## End-to-end acceptance scenarios

| # | Workflow | Current evidence |
| --- | --- | --- |
| 1 | Fresh installation and startup | Passed clean Linux environment and service startup. |
| 2 | Single paper | Passed API and browser upload. |
| 3 | Multiple papers | Passed browser and API with a mixed valid/corrupt batch. |
| 4 | Duplicate detection | Passed API, concurrent storage and browser. |
| 5 | Structured extraction | Partial. Source text, page bounds, metadata, basic sections and captions verified. |
| 6 | Scanned PDF | Passed on two generated image-only pages, one with PDF rotation metadata, using configured English language data. |
| 7 | Single-paper QA | Mock-provider verified with scoped quotations and source navigation. Live answer accuracy is unmeasured. |
| 8 | Cross-paper QA | Mock-provider verified for selected corpus and separate contradictory evidence. General comparison and inference quality is unmeasured. |
| 9 | Clickable citations | Passed keyboard navigation, matching source metadata and highlighted PDF rendering. |
| 10 | Table-based numerical QA | Ruled-table operands, units, conversions and exact cell highlights verified. Generative numerical QA remains pending. |
| 11 | Figure and caption analysis | Partial. Caption extraction verified. Figure interpretation pending. |
| 12 | Equation explanation | Pending. |
| 13 | Scoped scientific calculations | Deterministically verified | Exact passage or cell operands, traceable arithmetic, compatibility gate, persistence and invalidation | Claim graph, native layout, SQLite, Decimal | Reports proportions, percent change, sample counts and scale conversions. Explicit bracketed intervals are transcribed. Pooled estimates and representative accuracy remain pending. |
| Academic discovery | Mock-provider search, DOI resolution, cached results, recorded provenance and authorized arXiv PDF ingestion passed. |
| 14 | Multi-paper comparison | Pairwise claim comparison and configurable paper-level evidence matrices verified. |
| 15 | Claim-evidence graph | Mock-provider extraction and deterministic persistence, review and browser source navigation passed. |
| 16 | Contradiction detection | Deterministic gate and browser review verified. Semantic classifications verified only with mocked transport. |
| 17 | Research gap discovery | Deterministic hypothesis generation, scope, revision and deletion verified. Mocked discovery, browser screening and export verified. |
| 18 | Reproducibility assessment | Deterministic rubric, evidence inspection, two-paper reporting comparison, human correction, history and JSON export verified. |
| 19 | Review screening | Pending. |
| 20 | Research report export | Gap hypothesis and provenance JSON export verified. Full research report export remains pending. |
| 21 | AI provider operation | OpenAI embedding contract verified using mocked transport. Live calls require user authorization and an agreed budget. |
| 22 | Model/provider failures | Mocked rate-limit, cooldown, invalid vector, budget exhaustion and unconfigured fallback verified. Answer drafting and verification are mock-provider verified, including malformed output, timeouts and unexpected usage. |
| 23 | Background job cancellation and recovery | Passed restart recovery and idempotency against a persisted processing record, real child timeout recovery and mocked in-flight cancellation. Browser queue completion verified. |
| 24 | Authentication and workspace isolation | Fixture verified. HTTPS sessions, role and membership checks, independent corpus storage, background authorization, and two-account Chromium flows passed. |
| 25 | Malicious input and prompt injection resistance | Partial. Invalid/encrypted PDFs and unsafe query syntax exercised. PDF runs in resource-bounded child processes. A hardened security sandbox and model-level prompt injection cases remain pending. |
| 26 | Restart preserves data | Passed API restart using the same database file. |
| 27 | Delete and clean index | Passed citation invalidation, FTS integrity check and browser library refresh. |
| 28 | Docker deployment | Passed CPU-only image build, readiness and non-root runtime checks. |

## Release gates

| Gate | Status at schema 18 |
| --- | --- |
| 1. Installation and startup | Credential-free Docker startup and test suite verified with pinned dependencies. |
| 2. Functional workflows | Durable workflow and cited report paths verified using local and mocked fixtures. The major feature scope is frozen. |
| 3. Citation and data integrity | Fixture verification covers migration, citation navigation, table cells, stale reports and source deletion. |
| 4. Authentication and workspace security | Verified against disposable account and workspace fixtures. An external deployment assessment remains open. |
| 5. Browser usability and accessibility | Stage navigation, keyboard focus, contrast and responsive widths were exercised in Chromium. Manual assistive-technology validation remains open. |
| 6. Deployment and restart | Fresh and migrated local Docker startup and workflow checkpoint recovery verified. Backup, restore and multi-user operations require separate acceptance. |
| 7. Authorized live API validation | Open. Provider validation in this milestone used mocked responses. |
| 8. Representative scientific evaluation | Unmeasured. Fixture results cover behavior and citation resolution. |
| 9. Documentation and demonstration | Developer and browser instructions updated. Release screenshots and the complete demonstration remain pending. |


### Authenticated cloud interface reconstruction (candidate, 2026-12-04)

- **Implemented locally:** React/TypeScript/Vite application shell, responsive dashboard/library/assistant/discovery/comparison/numerical inspection/reports/history/settings, multi-file upload UI with byte progress and polling, source selection on narrow screens, exact-page preview, and JSON/Markdown evidence exports.
- **Verified locally:** TypeScript production build and Chromium interaction checks against explicitly synthetic API fixtures (desktop/tablet/mobile). This is fixture verification, not hosted acceptance.
- **Subsequent deployment:** staging now serves the scientific UI through the report builder. This historical reconstruction entry documents its initial candidate state; the current staging scope is recorded below.
- **Current hosted gate:** signed-in real-paper scientific replay and independent-account acceptance remain open. See `docs/HOSTED_RESEARCH_IMPLEMENTATION_MAP.md`.

### December 5 provider and public interface slice

| Capability | Status and acceptance |
| --- | --- |
| Gemini region incident | Reproduced on the Singapore Free service. Support drafts and an Oregon Free comparison preflight are documented. No Oregon service has been provisioned. |
| Configurable Groq generation | Implemented for explicitly consented tester requests with keyword retrieval. Requires a verified Free Groq account and one live synthetic acceptance before enabling. |
| Public React entry | Landing uses a real application capture with generated examples, and Sign Up and Sign In have distinct action headings. This is the staging React surface. |
| Document-level embeddings and advanced cloud science | Still pending. Existing Gemini passage embeddings, persistent hosted conversations, evidence exports, and the original local scientific modules remain in the implementation map. |

### Latest hosted development

| Capability | Verified status |
| --- | --- |
| Groq generation | Authenticated GPT-OSS 120B PDF-backed generation passed on Singapore staging, and the owner confirmed a SentireCache answer with three citations. Rolling and daily allowance reconcile settled usage. A live 20B call remains unverified. |
| Selected-paper lexical retrieval | Direct matches survive intent expansion. Stored headings order expansion candidates. Comparative questions prioritize evidence from each represented paper. Exact source IDs and PDF coordinates survive ranking. Verified with authored fixtures. |
| External document embeddings | Cloudflare Workers AI BGE Base document indexing, separate consent, exact anchors, scoped dense and hybrid search, adaptive routing and revocation are implemented. The staging schema and candidate are deployed. Genuine inference requires protected configuration of the eligible Workers Free account. |
| Research answer presentation | Markdown headings, tables, MathML, inline citation inspection and readable Markdown export pass the local browser fixture. Evidence reports export JSON, HTML, CSV, BibTeX and RIS using available bibliographic metadata. |
| Numerical verification | Saved exact-token arithmetic and unit conversion reuse the original numerical engine. Scope checks and erasure passed in disposable PostgreSQL. Cross-paper arithmetic still requires the hosted claim-compatibility workflow. |
| Scientific claim review | Extractive candidates, exact source nodes, append-only reviews, analyst relationships, and deterministic context comparison are implemented. PostgreSQL fixtures verify independent-account scope and cascading erasure. Full multi-evidence model extraction and versioned semantic adjudication remain separate ports. |

### Hosted scientific batch candidate (2026-12-06)

| Capability | Local candidate status | Hosted gate |
| --- | --- | --- |
| Literature reviews | Proposal 035, scoped protocol versions, screening, exact extraction, quality judgment and selected-paper synthesis passed authored API, PostgreSQL and browser fixtures. Migrations 035 and 038 are applied on staging with forced RLS, service-only RPC and workspace-deletion cascade. | Authenticated real-paper replay; collection remains selected-paper rather than exhaustive search. |
| Research workflows | Proposal 036 and React checkpoint UI passed disposable PostgreSQL, pinned route and generated-data browser checks. Sequential artifact dependencies, researcher approval, revision-checked resume, bounded correction attempts and source/artifact erasure are persisted. Migration is applied on staging with forced RLS and service-only RPC. No provider call runs. | Hosted restart and real-paper replay. Autonomous background generation is not part of this workflow. |
| Scientific reports | Proposal 037 and React composer passed disposable PostgreSQL, authored composition/export checks and generated-data browser preview. Versioned reports include exact citations, recorded artifact details, review state, uncertainty, limitations, dependencies and six formats. Migration is applied on staging with forced RLS and service-only RPC. Stale exports fail. | Authenticated real-paper export/deletion replay. |

Production still serves the prior account-entry image. The source-only GitHub release is published at `4debdff`. Public account deletion, non-Google recovery, production AI eligibility and intended-host security/recovery remain open gates. Use `CONSOLIDATED_PRODUCT_ACCEPTANCE.md` for one hosted session.
