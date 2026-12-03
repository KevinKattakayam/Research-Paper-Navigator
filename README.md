# Research Paper Navigator

Research Paper Navigator is a local research workspace for building a PDF corpus and tracing retrieved passages back to their source pages. The V2 foundation connects a browser workspace, a persistent corpus, and a deterministic retrieval baseline. It runs on CPU without model downloads or API credentials.

![Evidence workspace with synthetic PDF fixtures and a highlighted source citation](docs/workspace.png)

## Run locally

Python 3.12 and SQLite with FTS5 are required. The supported native PDF worker requires Linux with Landlock ABI 4 or later and libseccomp 2. The Docker image supplies libseccomp and uses the host kernel. The dependency lock was verified on Linux. The V2 runtime has no local AI inference stack. The legacy `requirements.txt` is historical. Install `requirements.lock` for V2.

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install --only-binary=:all: -r requirements.lock
.venv/bin/python -m uvicorn navigator.api:app --host 127.0.0.1 --port 8000 --no-access-log --limit-concurrency 24
```

Open [the local workspace](http://127.0.0.1:8000). Import up to four PDFs per batch, choose all or selected papers, and search for keywords. Open a result to view the cited passage outlined on the PDF page. Files with identical bytes share one paper record. The workspace displays pages without extractable text and reports individual failures within a batch. Choose **Queue PDFs** to track work in the ingestion panel, cancel active jobs, and retain job state across restarts.

Use **Literature** for discovery and systematic review, **Scientific analysis** to search and compare evidence, **Research design** for gaps and experiment planning, and **Research outputs** for workflows and cited reports. The paper selection and source inspector remain available between stages. **Settings** shows provider availability and configured usage limits. The screenshot above uses generated PDFs in the credential-free mode.

The database defaults to `.rpn-data/corpus.sqlite3`. Set `RPN_DATABASE_PATH` before startup to use a different private path. Follow the verified [backup, restore and upgrade procedure](docs/OPERATIONS.md). To troubleshoot startup, check write permissions to the database directory and run `.venv/bin/python -m pip check`. Check `/readyz` for database readiness.

### Optional OCR for scanned PDFs

Install local Tesseract language data, for example `tesseract-ocr-eng` on Debian or Ubuntu, then set `RPN_OCR_LANGUAGE` and `TESSDATA_PREFIX` when starting the app. Use the directory reported by `tesseract --list-langs`. This example uses the Linux path verified in development.

```bash
RPN_OCR_LANGUAGE=eng TESSDATA_PREFIX=/usr/share/tesseract-ocr/5/tessdata \
  .venv/bin/python -m uvicorn navigator.api:app --host 127.0.0.1 --port 8000 --no-access-log --limit-concurrency 24
```

New uploads can use OCR on up to ten image pages per paper that have no extractable text. The workspace labels OCR transcriptions and highlights their source regions. Check the page image before using an OCR result as evidence. Already imported PDFs retain their existing index when the setting changes. Recognition remains unverified with the current worker confinement.

## Run with Docker Compose

```bash
docker compose up --build --wait
```

Compose publishes the same application on `127.0.0.1:8000` and persists the database in the `navigator-data` volume. The container runs as a non-root user.

## Authenticated workspaces

Trusted local mode remains the default for a single researcher on loopback. Use authenticated mode for shared deployment. The service requires a canonical HTTPS origin and an operator-provisioned account registry.

```bash
.venv/bin/python -m navigator.admin --root .rpn-auth init
.venv/bin/python -m navigator.admin --root .rpn-auth add-user researcher
.venv/bin/python -m navigator.admin --root .rpn-auth create-workspace researcher "Calibration study"
```

The last command prints the workspace ID. Provision additional accounts with `add-user`, then use `grant-member WORKSPACE_ID USERNAME` to share a workspace. Owners and members can upload, analyze, review, export and remove shared research data. An owner is required for external requests and external workflow approval. The operator can revoke membership, disable an account or suspend a workspace using `navigator.admin --help`. Restart the deployment after provisioning a new workspace. Membership and account changes apply to subsequent requests immediately.

Set `RPN_MODE=authenticated`, `RPN_AUTH_ROOT=.rpn-auth`, and `RPN_AUTH_ORIGIN=https://research.example`. Replace the example origin with the dedicated HTTPS origin served by your TLS proxy. Keep the Uvicorn listener private, preserve the original Host and HTTPS scheme at the proxy, and configure `FORWARDED_ALLOW_IPS` with the explicit trusted proxy address when forwarding. Compose also accepts those environment settings. Keep the registry and all corpus files in a private volume owned by the runtime user.

The owner can optionally configure providers using workspace-specific environment variables. Prefix the existing suffix with `RPN_WORKSPACE_<UPPERCASE_WORKSPACE_ID>_`, for example `RPN_WORKSPACE_<UPPERCASE_WORKSPACE_ID>_RESEARCH_MODEL`. Supply the corresponding key and limits through the protected backend environment. An unconfigured workspace uses credential-free operations. Native API paths in authenticated mode start with `/w/WORKSPACE_ID`. Mutations require the authenticated session, its CSRF token and the configured origin.

To adopt an existing local corpus, stop its service and use `create-workspace OWNER TITLE --adopt-local-db PATH`. The operator assigns the owner explicitly. The command verifies and copies schema 17 or 18 local data into a separate workspace database and preserves the original file and stable citation IDs. Historical jobs and approvals without an authenticated actor stay visible as history. The authenticated worker requires a current actor for pending execution. [Security audit](docs/SECURITY_AUDIT.md)

## API

The schema is available at `/openapi.json`.

| Method and path | Operation |
| --- | --- |
| `GET /healthz`, `GET /readyz` | Liveness and database readiness |
| `POST /api/papers` | Multipart upload using repeated `files` fields, returning each file’s result |
| `POST /api/ingestion/jobs` | Queue multipart uploads and return persistent job IDs |
| `GET /api/ingestion/jobs`, `GET /api/ingestion/jobs/{job_id}` | Monitor stages and attempt counts |
| `DELETE /api/ingestion/jobs/{job_id}` | Cancel active ingestion |
| `GET /api/papers` | List paper metadata with `limit` and `offset` |
| `GET /api/papers/{paper_id}/structure` | Versioned outline, source passages and native layout regions |
| `GET /api/papers/{paper_id}/tables/{index}/page.png` | Render a one-based table fragment with its grid outlined |
| `DELETE /api/papers/{paper_id}` | Remove the original and its indexed passages from the active corpus |
| `POST /api/evidence/search` | Ranked source passages with optional `paper_ids`, `section`, and `limit` |
| `GET /api/evidence/{passage_id}` | Resolve a citation to exact extracted text, page and bounding box |
| `GET /api/evidence/{passage_id}/page.png` | Render the source page with the passage outlined |

```bash
curl --fail-with-body -F 'files=@paper.pdf' http://127.0.0.1:8000/api/papers
curl --fail-with-body http://127.0.0.1:8000/api/evidence/search \
  -H 'Content-Type: application/json' -d '{"query":"evaluation benchmark","limit":5}'
```

## Validation

```bash
.venv/bin/python -m pip install -r requirements-dev.lock
.venv/bin/python -m pytest -q
.venv/bin/python -m evaluation.run
```

The synthetic retrieval smoke benchmark resolved all 7 returned citation IDs to the expected paper, page and quotation. The five positive keyword cases returned all labeled passages at rank 3. The two negative cases returned no evidence. See the raw output and method for the fixture scope. [Baseline results](docs/BASELINE_RESULTS.json), [validation log](docs/VALIDATION_LOG.md)

## Scope and privacy

The trusted local mode is designed for one researcher. Authenticated mode stores each workspace's PDFs, indexes, scientific artifacts, jobs and usage in its own corpus. Optional provider workflows send selected evidence or queries after configuration and explicit consent. Removing a paper clears its active corpus entry, citations and searchable content. The dependency registry retains scoped identifiers and change events for impact inspection. Jobs retain filenames and status history after the paper is deleted. Terminal jobs discard their payload. Backups and physical storage retention are governed separately. Keep the service bound to loopback and use a private database directory.

The default search returns keyword-ranked quotations. Section and column ordering are heuristic. The current parser supports native text, captions, and optional image-only page OCR. OCR accuracy on varied commercial or archival scans is unmeasured. The document inspector exposes detected ruled table cells with source highlights. Captioned partially ruled tables can expose an unverified region with an exact source link. Numerical inputs still require structured cells. Clear three-column pages can be reordered in the inspector while retaining their original citations. Optional configured research APIs support evidence-grounded answers. Academic discovery and scientific comparison are available with the coverage described below. Authenticated workspace isolation is fixture verified. Production acceptance remains open.

The existing Streamlit components, Chroma code and local model integration are preserved under `src/`, with `requirements.txt` retained for the legacy code. Their integrated launch was missing from the initial checkout. The supported runtime uses [FastAPI](https://fastapi.tiangolo.com/), [PyMuPDF](https://pymupdf.readthedocs.io/), [Uvicorn](https://www.uvicorn.org/) and [SQLite FTS5](https://www.sqlite.org/fts5.html). PyMuPDF is dual-licensed under AGPL or commercial terms, which must be reviewed for redistribution or a hosted release.

- [Repository audit](docs/REPOSITORY_AUDIT.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Feature matrix](docs/FEATURE_MATRIX.md)
- [Implementation plan](docs/MASTER_IMPLEMENTATION_PLAN.md)
- [Competitive analysis and research hypotheses](docs/NOVELTY_ANALYSIS.md)

## Optional external embeddings

Keyword search works without credentials. For semantic and hybrid retrieval, copy [.env.example](.env.example) to a private `.env` and configure a supported OpenAI embedding model, a cache revision label, the backend key, and all request and spending limits. Set the price and budgets as integer microdollars. Estimates are based on the configured rate and provider-reported usage where available. Consult your provider's actual rate before enabling requests. [OpenAI embedding contract](https://developers.openai.com/api/reference/resources/embeddings/methods/create), [OpenAI API pricing](https://openai.com/api/pricing/)

For Compose, use `docker compose --env-file .env up --build --wait`. For the host runner, export the settings from your private environment before starting Uvicorn. Select papers, acknowledge external processing, and select **Send selected passages for indexing**. This sends existing source passages to the configured provider. After indexing, a semantic or hybrid search sends the approved query. The workspace shows when a hybrid request uses keyword fallback instead.

- `GET /api/retrieval/status` returns configuration state and estimated daily usage.
- `POST /api/retrieval/index` accepts selected `paper_ids` and `allow_external: true`.
- `POST /api/retrieval/search` accepts the evidence search fields plus `mode` and `allow_external`.
- `.venv/bin/python -m evaluation.hybrid_fixture` reproduces the A–D workflow fixture with prescribed vectors.

### Evidence settings and retrieval evaluation

Open **Evidence settings** to expand within the same section, adapt retrieval to the question, or balance results across papers. The browser shows how each result was selected. The original keyword search remains the default. Optionally configure the separate Responses API variables in `.env.example` for decomposition and reranking. Select papers and explicitly allow external processing before using either operation.

Run `.venv/bin/python -m evaluation.research_retrieval` for the six-profile synthetic replay. Provide `--corpus /path/to/corpus.sqlite3 --manifest /path/to/reviewed.jsonl` to run the lexical profiles on a separately prepared corpus. Each manifest line contains `name`, `question`, `paper_ids`, and independently reviewed `relevant_ids`. The harness checks all gold passage IDs against the selected papers. It reports ranks and expanded context separately.

### Evidence-grounded Q&A

Use **Research question** to inspect evidence even without credentials. For API drafting, select the papers you want to use and explicitly allow sending the question and excerpts. The answer is assembled from claims with resolved source citations. Optional `RPN_RESEARCH_VERIFIER_MODEL` enables a second semantic support assessment using the same research API configuration. Set research prices conservatively for both models. Without a verifier the answer can display exact source quotations, and the workspace identifies them as quotations.

`POST /api/research/answers` accepts `question`, optional `paper_ids`, and `allow_external`. It returns answer text when supported, individual claim support states and citations, warnings, provider provenance, and an abstention reason where applicable.

### Scientific claim graph

Select evidence passages from one paper in the **Scientific claim graph** panel and explicitly allow sending them to the configured research API. The workspace persists claim candidates, verified quote links and context values that occur in cited source text. Load the graph for selected papers to inspect source pages, save review decisions, and record relationships between visible claims. Automated contradiction decisions and live extraction accuracy are still pending.

The graph API provides `POST /api/research/claims/extract`, scoped `POST /api/research/graph`, `POST /api/research/claims/{claim_id}/reviews`, and `POST /api/research/relationships`. Extraction requires explicit `allow_external: true`. Graph reads and human reviews work without provider credentials.

### Scientific contradiction explorer

Load graph claims from selected papers, then choose two claims or request bounded candidate suggestions. The explorer displays side-by-side excerpts and cited context, distinguishes missing disclosures from incompatible findings, and calculates any eligible point-value difference. Optional semantic checking uses the configured research API after the compatibility gate. Save a review or correction without changing the original claims or comparison.

The API provides scoped `POST /api/research/comparisons/candidates`, `POST /api/research/comparisons`, `POST /api/research/comparisons/history`, and scoped `/inspect` and `/reviews` under each comparison ID. Run `.venv/bin/python -m evaluation.comparison_fixture` for the offline synthetic replay. A JSON Lines file of reviewed pairs is accepted with `--manifest`.

### Academic literature discovery

Set `RPN_DISCOVERY_ENABLED=1` to enable Crossref and arXiv metadata search. Optionally set `RPN_DISCOVERY_CONTACT` to a contact address for polite requests. The workspace requires explicit consent before sending search terms or a DOI, displays metadata and abstracts separately from full text, and supports saved search strategies. Crossref reference links are deposited metadata. Forward citation counts do not enumerate citing papers.

Choose **Queue public preprint PDF** on a recently discovered arXiv record if you are authorized to retrieve and use it. The backend downloads only a validated arXiv ID from the fixed arXiv PDF endpoint, refuses redirects, and submits the file to the existing ingestion queue. It ignores publisher-supplied PDF URLs.

The API includes `GET /api/discovery/status`, `POST /api/discovery/search`, `POST /api/discovery/doi`, `POST /api/discovery/related`, `POST /api/discovery/import`, and `GET /api/discovery/history`. Discovery is disabled in the default deployment.

### Research gaps and counterexample review

Select papers with extracted scientific claims and choose **Generate hypotheses from cited limitations**. The workspace uses cited limitations and future-work statements, shows the original source, and previews the two planned searches. Authorize a challenge to send those search terms to enabled academic metadata providers. Review the returned metadata and abstracts. To record a direct or partial counterexample, import its authorized arXiv preprint through discovery, select it alongside the original papers, and search for the proof passage. Open the hypothesis again with that selection and attach the passage to the screening. Export the scoped hypothesis, source references and review history as JSON.

The scoped API starts at `POST /api/research/gaps/generate`. Use `/api/research/gaps/{gap_id}/inspect`, `/challenge`, `/counterexamples/{candidate_id}/reviews`, and `/reviews` for follow-up. Reproduce the authored revision scenarios with `.venv/bin/python -m evaluation.gap_revision`.

### Reproducibility reporting

Select up to five papers and choose **Assess reproducibility**. The 25-dimension rubric records reported details and open questions using local PDF passages and available claim context. **Configure reporting rubric** controls included dimensions, required evidence, applicability, weights, partial credit and the denominator. Automatic indicators are provisional. Review a dimension with an exact source quote to confirm full reporting. Compare selected papers, reopen saved assessments and export the result as JSON.

The scoped API starts at `POST /api/research/reproducibility`. Use `GET /api/research/reproducibility/rubric` for the default definition, scoped `/history` for saved runs, and `/{run_id}/inspect` and `/{run_id}/reviews` for review. All rubric operations run locally without inference or OCR. Reporting scores do not measure independent reproduction.

### Scientific calculations

Select the source papers and find evidence passages or inspect a paper's table. Refresh calculation sources, choose exact reported operands, and select an operation. For two values from one paper, record why they can be compared. Use **Open cited values in calculator** from a compatible scientific claim comparison when the values come from different papers. Results show the formula, normalized inputs and highlighted source links.

Submit calculations at `POST /api/research/numerical` and reload a saved result with `POST /api/research/numerical/{run_id}/inspect` using the original paper scope. The API also accepts an exact reported relative change for rounding-aware checks. Calculations use reported point values and provide no inference of statistical significance.

### Multi-paper evidence matrix

Select two to five papers and choose **Build evidence matrix**. Filter by reported dataset or metric and choose which dimensions to display. Expand entries for exact source citations, reviewed claim comparisons, cited calculations, rubric findings and gap hypotheses. JSON exports the displayed snapshot. CSV rebuilds the matrix for the same selection and filters and includes source IDs.

The local API accepts `POST /api/research/synthesis` with selected paper IDs and optional dimensions, dataset and metric. Use `?format=csv` for a CSV response. Unavailable fields reflect the evidence sampled in the selected papers.

### Conclusion stress testing

Select one to eight papers, then enter a conclusion or use the stress-test action on a claim, gap or evidence-matrix finding. Review supporting candidates, possible conflicts, qualifications, alternative explanations and limitations. Where claim context exists, inspect differences in datasets, methods and evaluation. Record a cited reviewer decision, reopen or revise a saved run, and export JSON. Hybrid retrieval and query refinement in the supporting search are optional and require explicit permission to send search text.

The API begins at `POST /api/research/stress`. Use its scoped `/history` endpoint and `/{run_id}/inspect` and `/{run_id}/reviews` for saved assessments and researcher decisions.

### Experiment planning

Open a reviewed research gap and choose **Plan an experiment for this gap**, or enter a research question in **Experiment planning**. The editor separates cited source facts and counterexample access levels from your proposed methods, controls, baselines and outcomes. The checklist exposes information that needs review before approving the written plan. Reopen saved versions, attach exact premise passages from evidence search, and export JSON or Markdown.

Use scoped `POST /api/research/experiments` to create or revise a plan, `/history` to list saved plans, and `/{plan_id}/inspect` and `/{plan_id}/reviews` to reopen and review a version. Add `?format=markdown` on inspection to export the saved plan with source links.

### Evidence dependencies

Load artifacts from selected papers in **Evidence dependencies**. Trace upstream to see sources, or downstream to see affected findings. The matrix, stress-test and experiment views offer direct links. The explorer shows lifecycle state, relevant change events, exact source links and review actions. If a paper is removed while tracing it, the current view refreshes with identifier-only tombstones.

Use `POST /api/research/impact/catalogue` to list scoped artifacts and `POST /api/research/impact` to trace an artifact by registry ID or native kind and ID. Use `/api/research/impact/review` to acknowledge a reported change or request recomputation review. Select the artifact's original papers when inspecting historical outcomes.

### Systematic literature review

Create a review protocol with research questions, selection criteria, search terms, the final inclusion stage and extraction fields. Collect selected library PDFs, adopt a saved discovery strategy, or approve a protocol search with configured Crossref or arXiv. Authorize public preprint downloads in the candidate card, then link the completed verified import from the ingestion queue.

Confirm screening decisions with a reason and inspect their protocol versions in history. For included studies, choose exact quotes from the attached PDF or record the field as unavailable. The review shows persisted selection counts, exclusions and source-linked extraction. Select up to five included full-text studies for the existing scientific synthesis and trace its dependencies. Export the review as JSON or the extraction matrix as CSV.

The local API starts at `/api/research/literature`. Saved review details include the active protocol, observed selection counts, current extracted evidence and discovery coverage. Use the candidate `/history` endpoint for prior screening events.

### Research workflows

Select one to five papers and use **Research workflows** to save a draft, preview its operations and start a run. Choose a local evidence, reporting, comparison or conclusion template, or link a current saved research artifact. Open the checkpointed matrix, saved assessment or highlighted evidence from the execution trace. Load workflow history for the selected papers to return to a run later.

Topic exploration can optionally refine its search using the configured research API. Enter a spending limit and approve the transfer of the objective to that provider. Use a non-confidential objective. The trace displays provider-reported token counts and estimated cost, and preserves reservations for requests whose outcome is unknown. Local workflows work without API credentials.

### Research reports

In **Research reports**, select the papers, a report template and up to three saved artifacts. Pick exact passages or include the artifact's sampled citations. Arrange the sections, enter any researcher interpretation separately from the evidence and save a draft. Preview highlighted sources, record a human review or save a new revision. You can also use a completed research workflow as the input to a report-generating workflow.

Reports export to Markdown, HTML, JSON and CSV. BibTeX and RIS export the bibliography using the PDF's available metadata and the paper fingerprint. Stale source artifacts block evidence exports until a fresh revision is saved. Removing a source paper clears its report families from the workspace. Previously downloaded files remain under the researcher's control.

The [opt-in provider validation guide](docs/LIVE_PROVIDER_VALIDATION.md) describes isolated inference and metadata contract checks. Ordinary tests remain offline. See the [release acceptance matrix](docs/RELEASE_ACCEPTANCE.md) for current release gates.

Follow the [reproducible demonstration](docs/DEMONSTRATION.md) to replay the research lifecycle with generated PDFs. The [performance report](docs/PERFORMANCE_REPORT.md) records the measured local fixture workload and its limits.

Published-paper ingestion and citation checks and the independent SciFact lexical benchmark are documented with runnable commands and raw rankings. Representative scientific reasoning accuracy remains unmeasured. [Real-data evaluation](docs/REAL_DATA_EVALUATION.md)
