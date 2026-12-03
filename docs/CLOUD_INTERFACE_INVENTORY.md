# Research Paper Navigator interface inventory

The production Render release is a temporary sample workspace. The authenticated staging product uses the same-origin `navigator/cloud_web.py` API and stores workspace data in Supabase. The full scientific interface lives in `navigator/web/index.html` and its feature scripts under `navigator/web/assets/`. Its local API uses a selected SQLite corpus. Enabling its controls in the cloud requires a workspace-scoped adapter and the same evidence and provenance checks that run locally.

The same-origin frontend remains the implementation for this release slice. React and TypeScript can help when state sharing across scientific views grows. The current screen transitions, loading states, inspector and semantic markup fit native HTML, CSS and modules, which reuse the existing CSP, authentication and deployment.

| Capability | Existing implementation and interface | Authenticated cloud interface | Integration needed |
| --- | --- | --- | --- |
| Dashboard and onboarding | Account workspace UI in `account.html` and `workspace_app.py` | Live workspace counts and settings, guest demo link, server-side OAuth and automatic private workspace provisioning prepared | Activate the signup hook and Google provider, verify new external account registration, and complete secure recovery and account deletion |
| Paper library and upload | `api.py`, `jobs.py`, `store.py`, `pdf_process.py`; local intake and library | PDF list, approved upload, durable status, range delivery and deletion tested on the four-page CC BY ASTRA research paper | Broader representative coverage, documented resource limits and quota, qualified production credential, source metadata in library |
| PDF structure, tables and figures | `structure.py`, `layout.py`; local page panels | Highlighted source image and page link | PDFium extraction parity for tables and figures, broader Unicode and layout acceptance |
| Exact citations and evidence search | `store.py`, `answers.py`, `api.py`; evidence and reader | Indexed keyword search and exact passage inspector verified on ASTRA across extraction, storage and rendering | Coverage for more publication layouts, and ranking that avoids over-representing repeated footers |
| Academic discovery | `discovery.py`, `discovery_http.py`, `discovery_service.py`; discovery panel | Consent-gated Crossref and arXiv metadata search | Durable saved search and reviewed article import |
| AI research assistant | `answers.py`, `research_provider.py`, `cloud_gemini.py`; local question interface | Stored evidence results; optional Gemini controls gated | Free-project validation, live structured citation acceptance, conversation history |
| Embeddings and dense, hybrid, adaptive retrieval | `retrieval.py`, `orchestration.py`, `cloud_gemini.py`; local retrieval controls | Offline contract tested; hosted feature off | Apply reviewed quota and vector migrations, check real egress and evaluate retrieval |
| Scientific claim analysis | `claims.py`; claim extraction and review controls | No cloud write/read UI | Workspace-scoped exact passages, claim storage and review adapter |
| Evidence graph | `claims.py`, `impact.py`; graph and dependency panels | No cloud graph | Scope nodes and links to current documents and preserve revision and deletion behavior |
| Contradictions | `comparisons.py`; contradiction explorer | No cloud tool | Store claim pairs, evidence and review decisions with isolation |
| Research gaps | `gaps.py`; gap explorer | No cloud tool | Persist cited hypotheses and reviews under authenticated workspace |
| Counterexamples | `gaps.py`; challenge and screening in gap explorer | No cloud tool | Integrate scoped screening evidence and review decisions |
| Reproducibility | `reproducibility.py`; rubric, assessment and review | No cloud tool | Preserve citations, assessment revisions and coverage limits |
| Numerical verification | `numerical.py`; numerical panel | Exact written-number inspection in a server-verified citation using the shared evidence tokenizer | Port verified unit selection, arithmetic and scoped calculation history |
| Multi-paper synthesis | `synthesis.py`; evidence matrix | No cloud tool | Workspace-scoped multi-paper evidence and current claim projections |
| Conclusion stress testing | `stress.py`; conclusion, evidence lanes and review | No cloud tool | Scoped retrieval and immutable assessment history |
| Experiment planner | `experiment.py`; plan editing, review and export | No cloud tool | Persist plan revisions, validate sources and port exports |
| Systematic literature review | `literature.py`, `literature_api.py`; review protocol and screening | No cloud review workflow | Store protocol, candidate screening, notes, source dependencies and synthesis |
| Research workflows | `workflows.py`, `workflows_api.py`; workflow launch and history | PDF ingestion queue only | Port scientific artifacts and durable workflow events with cancellation and restart checks |
| Reports and exports | `reports.py`, `reports_api.py`; revision and six export formats | Saved evidence reports and JSON exports | Integrate scientific artifacts, template and revision workflows, and supported export formats |
| Research history | Per-tool history in local scientific APIs | Persistent reports and ingestion state | Unified authorized scientific activity feed |
| Workspace and account settings | `workspace_app.py`, `auth.py`; local account screen | Workspace title, persistent theme, empty-workspace deletion, sign-out | Verified recovery and account deletion, secure provisioning path |

## Release acceptance

Verify the landing page, onboarding, library, inspector, discovery, assistant, scientific workflows, reviews, plans and exports in real browser flows, including desktop light, desktop dark and mobile. Inspect screenshots for typography, spacing, keyboard focus, contrast, and responsive behavior. Require actual backing operations, tenant isolation, restart persistence, and exact citation checks, including deletion. Keep unavailable controls out of the workflow and record gaps here.

Production requires reviewed credentials with a narrower scope than the staging project secret, qualification on representative authorized PDFs, measured quotas, live provider validation in a confirmed free project with consent, and the required scientific end-to-end flows. Preserve the existing production digest for rollback.
