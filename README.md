# Research Paper Navigator

Research Paper Navigator is an evidence-first workspace for researchers, students, and engineers reviewing scientific literature. Import PDF papers, search their native text, and inspect the exact quotation, page, and source region behind an answer or report.

The project separates extraction, retrieval, scientific checks, and researcher review. Local research tools can run without API credentials. External inference is optional and subject to source eligibility, explicit consent, and request budgets.

[Production landing page](https://research-paper-navigator-jj1u.onrender.com/) · [Authenticated staging workspace](https://rpn-cloud-staging-34730be.onrender.com/workspace) · [Architecture](docs/ARCHITECTURE.md) · [Feature implementation map](docs/HOSTED_RESEARCH_IMPLEMENTATION_MAP.md)

## Release status

| Environment | Available and verified | Limits and work in progress |
| --- | --- | --- |
| Production | Public landing page and separate Sign Up/Sign In pages. Account-entry image `sha256:9dee8661…` is live; Google is advertised and OAuth initiation reaches Google's account screen with the exact production callback. Chromium verified the account pages at 1440, 768, and 390 px. Readiness/capabilities return 200; anonymous workspace access returns 401. The previous image digest is retained for rollback. | This is an account-entry release only: no PDF upload or research modules are included. No real new-account OAuth callback, workspace recovery or second-account test was completed in this session. |
| Staging | Deployment `dep-dc9fspifngtc73f3co6g` serves React image `sha256:8001a441eda4c6c72b5efdce4b3d00608244aba3dc5c91ae1ecf1237189b5d88`. Read-only checks confirmed `/readyz` 200, `/workspace` 200, exact hosted JS/CSS hashes match the committed bundle, and anonymous workspace/history APIs return 401. Anonymous capabilities report `gemini_status=sign_in_required`, which confirms the free-tier/provider/tester configuration initialized without disclosing its values or identities. | Signed-in account eligibility, a real Gemini answer/embedding, persistent hosted follow-up, PDF citations/deletion, and second-account isolation still require authenticated acceptance. The previous staging image remains in deployment history. |
| Local V2 | SQLite scientific engine, confined native parsing, durable uploads, BM25, exact citation and table inspection, and the scientific modules below. Source includes consent-scoped Gemini answers, embeddings, and opt-in conversation storage. Provider capability now requires an active session even in a future no-UUID mode. | Current full regression: 216 passed, two intentional OCR skips, zero warnings. Focused cloud, Gemini, PDF and conversation tests: 49 passed. Supabase migrations 020 and 021 are installed. Representative scientific reasoning accuracy is unmeasured. |

Staging's qualified PDF profile accepts born-digital files up to 10 MiB and 24 pages. Capacity is capped at 16 live PDFs or 48 MiB per account and 64 PDFs or 128 MiB across the deployment, whichever comes first. Native extraction can reject unsupported layouts or oversized evidence. Free-tier deployment can cold-start and has shared egress and capacity limits. [Cloud acceptance and capacity](docs/CLOUD_PRODUCT_ACCEPTANCE.md)

The owner has reported signing into staging with the eligible Google account. The automated browser host cannot access that session, so live answer, embedding, upload, follow-up, citation/deletion, and second-account acceptance remain unverified here. The local React screenshots use synthetic fixture APIs and are not evidence of hosted functionality. See [the hosted acceptance procedure](docs/HOSTED_GEMINI_MANUAL_ACCEPTANCE.md) and [the cloud integration map](docs/HOSTED_RESEARCH_IMPLEMENTATION_MAP.md).

**Current staging issue (2026-12-04):** The newly deployed React bundle now exposes a safe Gemini status reason. Anonymous status is `sign_in_required`; only the owner's authenticated status can establish whether that account matches the configured staging tester. The local candidate also broadens document-level question retrieval and removes duplicate reader/status rendering. A genuine signed-in Gemini answer remains unverified here; do not interpret anonymous `gemini=false` as a signed-in account result.

## What it does

| Capability | Implementation and deployment |
| --- | --- |
| Private research workspace | Production and staging expose Google OAuth through the existing Supabase Auth project and the account profile creates a personal workspace on the verified OAuth callback path; authenticated account persistence and cross-account isolation still require a real-session acceptance. Local mode uses provisioned accounts and isolated corpus databases. |
| PDF ingestion and citations | Content fingerprints, durable jobs, source passages, page-local coordinates, reader and exact highlights. Local PyMuPDF adds native structure, table and figure candidates. Attached evidence remains tied to its source. |
| Evidence retrieval and discovery | Local SQLite FTS5 BM25 and adaptive retrieval. Staging has indexed PostgreSQL lexical search and source filters, with consent-gated Crossref and arXiv discovery. Gemini dense/hybrid retrieval is budgeted and selected-source scoped, with migration 020 installed. Staging configuration is now present for one allowlisted tester, but authenticated semantic/hybrid retrieval is not yet verified. Discovery UI tests use a fixture transport. |
| Reproducibility and numbers | Staging compares provisional reporting signals side by side and links them to quotations. Its numerical panel transcribes values from verified passages. Local tools persist rubric reviews and run traceable calculations. |
| Scientific analysis | Local modules cover claim extraction and review, evidence graphs, contradictions, gaps and counterexamples, synthesis, conclusion stress testing, experiment plans, dependency analysis and systematic reviews. Provider-assisted paths have mocked tests. Most modules still need a hosted persistence and interface port. |
| Durable research outputs | Local workflows, report revisions, source-deletion checks and Markdown, HTML, JSON, CSV, BibTeX and RIS exports. Staging saves evidence reports with source links and JSON export. |
| External AI | Optional OpenAI adapters locally. Staging code supports bounded Gemini generation and Gemini Embedding 2 calls, with explicit per-request opt-in, selected server-verified evidence and workspace-scoped vector queries. The owner reports the generated-text provider smoke passed; the staging server now has the required key and tester gates. Hosted answer/embedding calls, persistent follow-ups and scientific quality remain unverified until a real allowlisted session is exercised. The production account-entry image has no research AI. Public production Gemini requires a separate adult/region eligibility policy and must not rely on the staging UUID list. |

## Screenshots

The landing and account images are current hosted Chromium captures (December 2026). They show public pages only; the account image does not imply a completed sign-in. The reconstructed Research Desk screenshots are local Chromium runs at desktop/tablet/mobile sizes with authored synthetic papers. Academic discovery uses a mocked provider, and Gemini is not represented as live in these images. They are visual/interaction evidence for the local frontend, not a hosted authenticated or AI acceptance claim.

[Production landing · desktop](docs/screenshots/production-landing-1440.webp) · [Production landing · mobile](docs/screenshots/production-landing-390.webp) · [Production create-account page](docs/screenshots/production-signup-1440.webp)

![Three-panel research workspace with source selection, a quotation, and its exact highlight](docs/screenshots/fixture-evidence-and-citation.webp)

![Reconstructed research dashboard](docs/screenshots/fixture-research-desk-overview.webp)

![Reconstructed source library](docs/screenshots/fixture-research-desk-library.webp)

![Research question, saved conversation and citation inspector](docs/screenshots/fixture-research-desk-assistant.webp)

[Production landing](docs/screenshots/production-landing.webp) · [Production Google sign-up](docs/screenshots/production-google-signup.webp) · [Academic discovery](docs/screenshots/fixture-research-desk-discovery.webp) · [Scientific reporting comparison](docs/screenshots/fixture-research-desk-comparison.webp) · [Dark theme](docs/screenshots/fixture-research-desk-dark.webp) · [Mobile dashboard](docs/screenshots/fixture-research-desk-mobile.webp)

## Architecture

```mermaid
flowchart LR
    B["Browser · HTML, CSS, native JavaScript"]
    A["Supabase Auth · Google OAuth on staging"]
    P["Render production · public landing"]
    F["Render staging · FastAPI"]
    S["Supabase PostgreSQL · signed user and workspace RLS"]
    Q["Private PDF bytes and durable jobs"]
    W["Confined PDFium worker · exact text and geometry"]
    I["Evidence index · PostgreSQL lexical rank"]
    R["Scoped retrieval and citation resolution"]
    C["Crossref and arXiv · opt-in discovery"]
    G["Gemini and embeddings · staging session eligibility and consent required"]
    M["Reporting comparison · shared rubric"]
    O["Saved evidence reports · JSON export"]
    L["Local FastAPI · SQLite FTS5 and PyMuPDF"]
    T["Local scientific engine, workflows and report revisions"]

    B --> P
    B --> F
    F --> A
    F --> S
    S --- Q
    Q --> W
    W --> I
    I --> R
    R --> F
    R --> M
    R --> O
    F --> C
    R -. "optional, budgeted" .-> G
    B --> L
    L --> T
```

The hosted catalogue and research endpoints use signed user sessions. A dedicated backend path handles PDF bytes and worker operations. The current staging byte path uses a server-held Supabase role, and a production credential with independently verified narrower access is a release gate. The hosted original remains private, and citation page renders stay within the worker and origin.

### Research methodology

1. Validate and fingerprint a PDF. Queue a bounded ingestion job and retain its status in the workspace.
2. Extract native text and layout. Preserve the original bytes, deterministic passage IDs, one-based pages, exact quotation text, and page-space boxes.
3. Rank passages within the selected corpus. Local BM25 and hosted PostgreSQL lexical ranking are separate baselines. Apply source selection before hosted lexical ranking.
4. Show quotations and their source highlights, then apply task-specific analysis. A reporting signal is provisional and missing signals reflect sampled text.
5. Save source references with findings. Preserve revisions and dependency links where supported, and prevent deleted evidence from reappearing in later report exports.

## Run locally

The V2 runtime uses Python 3.12, SQLite with FTS5, FastAPI and Uvicorn. Native PDF parsing uses PyMuPDF locally and pypdfium2/PDFium with Pillow in the cloud profile. Docker uses a non-root user. The supported Linux parser needs Landlock ABI 4 or later and libseccomp. The historical `src/` code and `requirements.txt` are outside the V2 runtime. [Runtime and operational requirements](docs/OPERATIONS.md)

The public GitHub default branch is the history-free source-only `main`. The original V2 development history remains local and is not an ancestor of public `main`. Old public history is preserved on `archive/pre-source-main-0adfe85`; that archive includes research excerpts and figures with unresolved redistribution rights. The source-only `main` excludes those assets. The repository has no project license.

```bash
git clone --branch main https://github.com/KevinKattakayam/Research-Paper-Navigator.git
cd Research-Paper-Navigator
python3.12 -m venv .venv
.venv/bin/python -m pip install --only-binary=:all: -r requirements.lock
.venv/bin/python -m uvicorn navigator.api:app --host 127.0.0.1 --port 8000 --no-access-log --limit-concurrency 24
```

Open [the local workspace](http://127.0.0.1:8000). Upload PDFs, find a passage, then open its source highlight. The database is initialized at `.rpn-data/corpus.sqlite3` unless `RPN_DATABASE_PATH` is set. Use `docker compose up --build --wait` as an alternative. Compose binds to loopback and stores data in its `navigator-data` volume. See the [security audit](docs/SECURITY_AUDIT.md) before exposing any authenticated deployment.

### Optional cloud configuration

Copy `.env.example` to `.env` for Compose if you need optional settings. For a shell-launched server, export only the settings you need. Keep private values out of Git. Local SQLite schema initialization and hosted PostgreSQL migrations are separate. Use the reviewed migration and deployment runbooks on an existing Supabase project. Keep the exact HTTPS origin and OAuth callbacks configured. For the qualified cloud profile, `RPN_CLOUD_WEB_ORIGIN`, `RPN_STAGING_SUPABASE_URL`, `RPN_STAGING_SUPABASE_PUBLISHABLE_KEY`, and the protected staging backend key are configured on Render. URLs should use placeholders such as `https://research.example` and `https://PROJECT_REF.supabase.co` in shared config. Leave provider keys unset by default. [Supabase staging](docs/SUPABASE_STAGING.md) · [Render deployment](docs/RENDER_DEPLOYMENT.md) · [Google signup](docs/PUBLIC_SIGNUP.md)

### Tests

```bash
.venv/bin/python -m pip install --only-binary=:all: -r requirements-dev.lock
env -u RPN_TEST_TESSDATA -u RPN_OCR_LANGUAGE .venv/bin/python -m pytest -q
bash tests/postgres/run_private_pdf_delivery_test.sh
```

The PostgreSQL script uses a disposable local Docker database and a cached `postgres:16` image. Browser tests use Playwright and Chromium. The test workflow documents the optional dependency and browser install. [CI workflow](.github/workflows/ci.yml) · [Validation commands and results](docs/VALIDATION_LOG.md)

## Evaluation

| Scope | Verified observation |
| --- | --- |
| Regression | The latest development regression passed 208 tests with two intentional OCR skips and no warnings in 69.62 seconds. Tests cover parser bounds, exact citations, workspace boundaries, migrations, adapters and local scientific modules. |
| Chromium | The three-viewport research desk replay exercised the signed-in flow using fixtures. Hosted Chromium verified staging Google entry and anonymous denial for the catalogue and reporting endpoints. The production landing and account pages passed checks at 1440, 768 and 390 pixels. |
| Authored lexical baseline | All seven returned citations resolved. Five positive queries recovered their expected passage at rank 3 and the two negative cases returned no evidence. |
| SciFact development split | BM25 title-and-abstract retrieval measured 93.6% Recall@10 across 188 claims with labeled evidence, against 5,183 corpus abstracts. The full set contained 300 claims. This measures retrieval, with no inference evaluation. |
| Publisher replay | The final local callout replay retrieved all six reviewed anchors within the top ten across three checksummed PDFs. All 70 BM25 and 153 adaptive references resolved. Warm median/p95 timings were 3.46/4.03 ms for BM25 and 6.40/7.51 ms for adaptive, with 120 warm measurements per profile. |
| Confined cloud worker locally | Seven samples, including six licensed publisher papers and an authored 10,371,924-byte PDF, processed in 1.281–2.636 s at 30,784–50,368 KiB peak worker RSS. The Docker limit was 512 MiB and 0.5 CPU. These figures exclude remote transfers. |

[Evaluation methodology](docs/REAL_DATA_EVALUATION.md) · [Performance measurements](docs/PERFORMANCE_REPORT.md) · [Validation log](docs/VALIDATION_LOG.md)

## Security and privacy

- Google OAuth on staging uses protected cookies, a browser-bound flow and verified callbacks. Mutations check origin and CSRF. Supabase row-level policies and server-side workspace checks restrict research data.
- Uploaded bytes are delivered through an authenticated backend with no public storage URL. Linux worker confinement, timeouts, parser limits and storage quotas bound resource use. Previously fetched legacy Storage CDN URLs have a separate revocation limitation.
- Document deletion revokes subsequent app access and removes active indexed passages. Local dependency tracking and report source references preserve deletion semantics. Backup retention is a separate operational control.
- External provider calls require explicit opt-in and budgets. Authenticated hosted Gemini behavior is not yet verified. The unpaid Gemini tier may use submitted content to improve Google products and permit human review; do not submit sensitive, confidential, or personal material. Current terms restrict unpaid API clients offered in the EEA, UK, or Switzerland and clients directed to or likely accessed by under-18 users. No live request was made during this local verification; the owner separately reports a generated-text smoke passed. No local model, model weights, GPU runtime, or OCR ran.

[Security audit](docs/SECURITY_AUDIT.md) · [Repository privacy audit](docs/REPOSITORY_PRIVACY_AUDIT.md)

## Remaining release work

Production Google cutover, a two-account staging replay, ordinary PDF upload through deletion and restart, and restricted production byte access remain open. Proposals 020 and 021 are installed on Supabase. The current Research Desk image is live on staging, but authenticated Gemini/embedding acceptance and remaining scientific-module ports are incomplete; full report revision parity and representative AI accuracy are also unverified. The source-only default branch does not erase unreviewed assets from the preserved archive branch. [Continuation](docs/CONTINUATION.md) · [Release gates](docs/RELEASE_ACCEPTANCE.md)

## Licensing and acknowledgments

The project has no license; all rights remain reserved. Public `main` excludes legacy ChromaDB artifacts and unverified figures, while the preserved public archive branch still contains them. Do not treat that archive as cleared for redistribution. PyMuPDF/MuPDF are available under AGPL or commercial terms from Artifex. The hosted pypdfium2/PDFium stack includes BSD, Apache and third-party component notices. Preserve relevant notices when redistributing dependencies or images. [PyMuPDF license](https://pymupdf.readthedocs.io/en/latest/about.html#license-and-copyright) · [pypdfium2 licensing](https://pypdfium2.readthedocs.io/en/stable/readme.html#licensing)

The project uses FastAPI, SQLite, PostgreSQL, Supabase, PDFium, PyMuPDF, Pillow, pytest and Playwright. Evaluation references SciFact and openly licensed publisher PDFs on the documented basis. The README screenshots use authored examples and the evaluation reports disclose their scope.
