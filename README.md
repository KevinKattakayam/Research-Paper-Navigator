# Research Paper Navigator

Research Paper Navigator is an evidence-first workspace for researchers, students, and engineers reviewing scientific literature. Import PDF papers, search their native text, and inspect the exact quotation, page, and source region behind an answer or report.

The project separates extraction, retrieval, scientific checks, and researcher review. Local research tools can run without API credentials. External inference is optional and subject to source eligibility, explicit consent, and request budgets.

[Production landing page](https://research-paper-navigator-jj1u.onrender.com/) · [Authenticated staging workspace](https://rpn-cloud-staging-34730be.onrender.com/workspace) · [Architecture](docs/ARCHITECTURE.md) · [Feature implementation map](docs/HOSTED_RESEARCH_IMPLEMENTATION_MAP.md)

## Release status

| Environment | Verified scope | Open gates |
| --- | --- | --- |
| Production | The original public URL serves the public landing and Google account-entry pages. Anonymous workspace access is denied. The existing account-entry image remains the rollback-safe production release. | Authenticated research features, account recovery and deletion, production AI policy, and intended-host recovery have not passed release acceptance. |
| Staging | The authenticated V2 candidate is deployed to the existing Free service. Migrations 035–038, RLS/RPC restrictions, anonymous denial, review erasure linkage and all 17 frontend asset hashes passed hosted checks. The owner confirmed two-paper evidence-only retrieval returned eight exact candidate passages and PDF citation highlighting worked. | Full real-paper scientific replay, independent-account isolation, disposable-account deletion, production AI eligibility/quota and intended-host runtime recovery remain open. Staging is not production. |
| Published V2.1 source (hosted V2 unchanged) | The original SQLite scientific engine remains intact. The full pinned regression passed with 277 tests and two intentional OCR skips. Disposable PostgreSQL and desktop/tablet/mobile browser fixtures cover table provenance and the earlier scientific modules. A ten-pair, three-paper selected-result benchmark has been measured locally. | Migrations 039–040, hosted V2.1 acceptance and the consolidated production gates remain open. |

The implementation uses the existing Free profiles and has no local model execution. Avoid paid plans, paid one-off jobs, or provider use without verified no-billing eligibility. External AI stays behind explicit per-request consent, eligibility and database-backed request budgets. The original production URL currently serves its older account-entry image and has no research AI; no V2 production promotion has occurred. The [consolidated acceptance session](docs/CONSOLIDATED_PRODUCT_ACCEPTANCE.md) lists remaining hosted gates. Local generated screenshots are UI fixtures, not proof of hosted scientific accuracy.

## What it does

| Capability | Implementation and deployment |
| --- | --- |
| Private research workspace | Production and staging expose Google OAuth through the existing Supabase Auth project and the account profile creates a personal workspace on the verified OAuth callback path; authenticated account persistence and cross-account isolation still require a real-session acceptance. Local mode uses provisioned accounts and isolated corpus databases. |
| PDF ingestion and citations | Content fingerprints, durable jobs, source passages, page-local coordinates, reader and exact highlights. Local PyMuPDF adds native structure, table and figure candidates. Attached evidence remains tied to its source. |
| Evidence retrieval and discovery | Local SQLite FTS5 BM25 and adaptive retrieval. Staging has PostgreSQL lexical search and source filters, with consent-gated Crossref and arXiv discovery. It also supports workspace-scoped Cloudflare BGE indexing, dense/hybrid retrieval, coverage and result counters, and explicit fallback reasons. The owner confirmed a hosted hybrid query with six keyword and six semantic results, no fallback, and working citation highlighting; the complete two-paper scientific replay remains open. Discovery UI tests use a fixture transport. |
| Reproducibility and numbers | Staging compares provisional reporting signals side by side and links them to quotations. Its numerical panel transcribes values from verified passages. Local tools persist rubric reviews and run traceable calculations. |
| Scientific analysis | Local modules cover claim extraction and review, evidence graphs, contradictions, gaps and counterexamples, synthesis, conclusion stress testing, experiment plans, dependency analysis and systematic reviews. Provider-assisted paths have mocked tests. Staging deploys the workspace-scoped claim, gap, synthesis, stress, experiment, literature review, workflow checkpoint and scientific report modules; real-paper hosted acceptance remains open. |
| V2.1 result comparability candidate | The existing claim comparison now links a reported score to its exact numeric glyphs, row, column, caption and separately cited study context. The side-by-side view shows disclosed fields, missing values as Not reported, statistical context and a deterministic Comparable / Not directly comparable / Insufficient evidence verdict, with no automatic winner. A selected-result replay across three licensed papers measured 20/20 numeric entries and citations, 139/139 reviewed fields and 10/10 frozen verdicts; the small, selector-assisted scope is detailed in the [evaluation report](docs/RESULT_COMPARABILITY_EVALUATION.md). The source is published on GitHub main; the V2.1 image is not deployed to staging. |
| Durable research outputs | Local workflows, report revisions and source-deletion checks remain available. Staging has persistent literature protocols, human screening, ordered workflow checkpoints and versioned scientific reports with Markdown, HTML, JSON, CSV, BibTeX and RIS exports. Hosted real-paper export and deletion acceptance remains open. |
| External AI | Optional OpenAI adapters locally. Staging has a consent-gated Groq GPT-OSS 120B research answer path; Gemini generation remains blocked by the documented location rejection. Cloudflare Workers AI BGE is a separate, explicitly consented embedding recipient on its unpaid profile. The production account-entry image has no research AI. |

## Screenshots

The landing and account images are current hosted Chromium captures (December 2026). They show public pages only; the account image does not imply a completed sign-in. The reconstructed Research Desk screenshots are local Chromium runs at desktop/tablet/mobile sizes with authored synthetic papers. Academic discovery uses a mocked provider, and Gemini is not represented as live in these images. They are visual/interaction evidence for the local frontend, not a hosted authenticated or AI acceptance claim.

[Staging landing · desktop](docs/screenshots/staging-landing-1440.webp) · [Staging Sign Up · mobile](docs/screenshots/staging-signup-390.webp) · [Staging Sign In · tablet](docs/screenshots/staging-signin-768.webp)

[Live staging account recovery · mobile](docs/screenshots/staging-account-recovery-390.webp) · [Live staging account recovery · desktop](docs/screenshots/staging-account-recovery-1440.webp)

[Production landing · desktop](docs/screenshots/production-landing-1440.webp) · [Production landing · mobile](docs/screenshots/production-landing-390.webp) · [Production create-account page](docs/screenshots/production-signup-1440.webp)

![Three-panel research workspace with source selection, a quotation, and its exact highlight](docs/screenshots/fixture-evidence-and-citation.webp)

![Reconstructed research dashboard](docs/screenshots/fixture-research-desk-overview.webp)

![Reconstructed source library](docs/screenshots/fixture-research-desk-library.webp)

![Research question, saved conversation and citation inspector](docs/screenshots/fixture-research-desk-assistant.webp)

[Production landing](docs/screenshots/production-landing.webp) · [Production Google sign-up](docs/screenshots/production-google-signup.webp) · [Academic discovery](docs/screenshots/fixture-research-desk-discovery.webp) · [Scientific reporting comparison](docs/screenshots/fixture-research-desk-comparison.webp) · [Dark theme](docs/screenshots/fixture-research-desk-dark.webp) · [Mobile dashboard](docs/screenshots/fixture-research-desk-mobile.webp)

The V2.1 table-result panel has passed a local generated-data browser fixture. A genuine hosted V2.1 comparison screenshot awaits the staging migration and authenticated real-paper replay. [75-second evidence demonstration script](docs/V21_DEMO_SCRIPT.md)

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
    G["Groq and Cloudflare embeddings · staging eligibility, consent and budgets required"]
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

For V2.1, PDFium retains each original line and appends exact-glyph numeric and heading subpassages within the existing bounded manifest. A workspace-scoped page RPC supplies candidate cells. The deterministic geometry check requires a unique row, heading and caption on the same PDF page; a separate bounded source window can cite a disclosed split or statistical context. The existing claim record persists field-to-citation links, and linked passage deletion removes dependent claims. The comparison engine checks dataset, metric, split and protocol disclosures, permits descriptive same-table comparisons under shared conditions, and abstains when the association or referenced baseline execution is uncertain. The React view and existing review/export paths consume that result without a new model or service.

### Research methodology

1. Validate and fingerprint a PDF. Queue a bounded ingestion job and retain its status in the workspace.
2. Extract native text and layout. Preserve the original bytes, deterministic passage IDs, one-based pages, exact quotation text, and page-space boxes.
3. Rank passages within the selected corpus. Local BM25 and hosted PostgreSQL lexical ranking are separate baselines. Apply source selection before hosted lexical ranking.
4. Show quotations and their source highlights, then apply task-specific analysis. A reporting signal is provisional and missing signals reflect sampled text.
5. Save source references with findings. Preserve revisions and dependency links where supported, and prevent deleted evidence from reappearing in later report exports.

## Run locally

The V2 runtime uses Python 3.12, SQLite with FTS5, FastAPI and Uvicorn. Native PDF parsing uses PyMuPDF locally and pypdfium2/PDFium with Pillow in the cloud profile. Docker uses a non-root user. The supported Linux parser needs Landlock ABI 4 or later and libseccomp. The React research desk uses TypeScript, React, Vite and Lucide. Hosted workspace and scientific records use Supabase Auth/PostgreSQL with workspace-scoped RLS and server-only RPC access; private PDF delivery and bounded processing use existing cloud storage and Render worker paths. Optional integrations include Crossref/arXiv discovery, Groq generation and separately consented Cloudflare Workers AI embeddings. Providers remain unavailable unless account and budget policies allow them. The historical `src/` code and `requirements.txt` are outside the V2 runtime. [Runtime and operational requirements](docs/OPERATIONS.md)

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

The latest full pinned regression passed **277 tests with 2 intentional OCR-dependent skips** in 46.79 seconds. The PostgreSQL script uses a disposable local Docker database and a cached `postgres:16` image. Generated-data browser fixtures cover desktop, tablet and mobile. These results do not replace the open authenticated staging and intended-host checks above. [CI workflow](.github/workflows/ci.yml) · [Validation commands and results](docs/VALIDATION_LOG.md)

## Evaluation

| Scope | Verified observation |
| --- | --- |
| Regression | The pinned V2.1 run passed 277 tests with two intentional OCR skips in 46.79 seconds. Tests cover parser bounds, exact citations, workspace isolation, migrations, providers, table provenance and local scientific modules. |
| Selected real-paper comparability | Ten frozen pairs across three licensed papers: 20/20 numerical entries, 20/20 table-cell citation checks, 20/20 dataset labels, 20/20 metric labels, 139/139 reviewed fields, 44/44 explicitly missing table fields and 10/10 verdicts. These are selected-result, repeated-cell counts; see [method and limitations](docs/RESULT_COMPARABILITY_EVALUATION.md). |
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
- External provider calls require per-provider opt-in and budgets. Two staging Gemini probes returned an unsupported-location error. A signed-in staging account uploaded a generated PDF and received a genuine GPT-OSS 120B answer of `23 °C`, with its exact PDF highlight and saved conversation. GPT-OSS 20B live acceptance and representative public-paper quality checks remain open. [Provider runbook](docs/GEMINI_REGION_AND_PROVIDER_RUNBOOK.md)

The hosted research desk preserves direct keyword matches when it expands document-level questions. It uses stored section headings for expansion and surfaces evidence from multiple represented papers on comparative questions. Ranking keeps exact source and PDF coordinates. Saved conversations can retrieve related evidence from a prior question under the current source selection.

Groq staging displays the effective application request and token allowance, the reset time, and the cause of a temporary block. Confirmed usage reconciles both rolling-minute and daily budgets. Novelty questions prioritize contributions, mechanisms, quantitative evaluation and limitations. Each neighboring passage retains its own exact PDF citation. Answers render Markdown and math with inline source controls, copy and Markdown export.

Staging now supports saved numerical verification over exact PDF values, including unit conversions, relative changes and ratios. Research answers and evidence reports export human-readable references and supporting passages. Evidence reports also support JSON, HTML, CSV, BibTeX and RIS. Missing bibliographic fields remain blank or explicitly unavailable. The owner confirmed Cloudflare Workers Free eligibility and staging configuration, and reports one successful SentireCache document index. The actual indexed chunk count and semantic results for that query were not exposed, so full hosted semantic acceptance remains pending. The current development UI reports coverage, actual retrieval method, keyword and semantic counts, fallback reason, and verified index removal while checking that the PDF remains accessible. See the [provider setup](docs/GEMINI_REGION_AND_PROVIDER_RUNBOOK.md#cloudflare-document-index) and [release validation](docs/VALIDATION_LOG.md).

The scientific claim workflow extracts verbatim candidates from selected PDFs, saves source-linked claims and append-only reviews, and compares disclosed study context with the original scientific compatibility engine. The evidence graph records researcher-assessed links separately from computed compatibility and numerical differences.

[Security audit](docs/SECURITY_AUDIT.md) · [Repository privacy audit](docs/REPOSITORY_PRIVACY_AUDIT.md)

## Remaining release work

The complete V2 scientific workflow candidate is already staged. Published V2.1 source is frozen; migrations 039–040 and its image are prepared but not deployed because staging and production share one Supabase Free database. Disposable PostgreSQL verified authored legacy claims and PDF data through migration and backup restoration, but exact production-image compatibility and a restorable live backup remain unverified. Keep the hosted V2 application unchanged. Authenticated two-account result comparison, source deletion and restart acceptance remain open, along with production Google lifecycle, AI eligibility, quota, restricted byte access and intended-host recovery gates. The original production service remains on its prior account-entry image. Historical assets remain in the preserved archive branch. [Continuation](docs/CONTINUATION.md) · [Release gates](docs/RELEASE_ACCEPTANCE.md)

## Licensing and acknowledgments

The project has no license; all rights remain reserved. Public `main` excludes legacy ChromaDB artifacts and unverified figures, while the preserved public archive branch still contains them. Do not treat that archive as cleared for redistribution. PyMuPDF/MuPDF are available under AGPL or commercial terms from Artifex. The hosted pypdfium2/PDFium stack includes BSD, Apache and third-party component notices. Preserve relevant notices when redistributing dependencies or images. [PyMuPDF license](https://pymupdf.readthedocs.io/en/latest/about.html#license-and-copyright) · [pypdfium2 licensing](https://pypdfium2.readthedocs.io/en/stable/readme.html#licensing)

The project uses FastAPI, SQLite, PostgreSQL, Supabase, PDFium, PyMuPDF, Pillow, pytest and Playwright. Evaluation references SciFact and openly licensed publisher PDFs on the documented basis. The README screenshots use authored examples and the evaluation reports disclose their scope.
