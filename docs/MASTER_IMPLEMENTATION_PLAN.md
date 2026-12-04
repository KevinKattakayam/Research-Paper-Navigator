# Master implementation plan

| Phase | Scope | Exit gate |
| --- | --- | --- |
| 0 | Inventory, resources, startup, risk audit, competitor research | Baseline commands and failures reproduced and documented |
| 1 | CPU application entry point, locked dependencies, isolated persistent store, CI | Fresh local environment starts and offline regression suite passes |
| 2 | Bounded ingestion, stable page/region evidence, richer parsing and jobs | Single/batch, duplicate, corrupt, multi-column, scanned, table, caption and job recovery fixtures pass |
| 3 | Lexical baseline, external API embeddings, hybrid comparisons, exact evidence verification | Held-out retrieval metrics and fusion ablations recorded, citations checked and unsupported output withheld |
| 4 | Structured claims, graph and context-aware contradictions | Paired excerpts and reviewer corrections usable, macro-F1 compared with semantic/NLI baselines |
| 5 | Research gap candidates and reproducibility rubric | Corpus-scoped hypotheses with counterexample searches and inspectable scores |
| 6 | Provider adapters and multi-paper workflows | Live and mocked provider tests distinguished, query history and evidence-bearing exports verified |
| 7 | Responsive research workspace | Browser tests cover actual provenance navigation, keyboard use, responsive layouts and task feedback |
| 8 | Human-supervised review and bounded workflows | Explicit screening decisions and failure checkpoints survive restart, budgets and cancellation tested |
| 9 | Deployment, isolation and performance | Access controls, parser isolation, retention, audit, dependency scans, backups and Compose smoke validated |
| 10 | Evaluation and release | Critical scenarios pass and results, screenshots, limits and instructions match shipped behavior |

AI inference and embeddings use external APIs only. Default deployments, ordinary development and CI are model-free and offline-capable. Optional existing OCR remains off in CI. Provider calls require explicit document selection and permission, task-specific capability configuration, and request and cost limits. Live benchmarks require credentials, authorization and an agreed budget. Mock-based tests verify contracts and workflow behavior. The first vertical slice covers Phase 1 and initial Phase 2–3 capabilities. Review each slice with the feature matrix and validation log. Release targets remain provisional until a representative baseline exists. Keep original acceptance thresholds in the feature matrix and report measurements regardless of outcome.

The reporting rubric is the verified Milestone G slice. Quantitative verification (G2) gates cross-paper calculations in the evidence matrix (H). Follow the matrix with conclusion stress testing, gap-to-experiment planning and dependency tracing (H2–H4), then human screening (I), bounded orchestration (J) and cited reports (J2).

G2 and H now provide source-validated calculations and a bounded evidence matrix, with browser and offline regression coverage. H2 begins with separate, traceable retrieval of supporting and conflicting evidence. Representative scientific evaluation remains a release gate for these workflows.

H2 implements scoped, directional candidate searches with compatibility checks and human adjudication. H3 will use reviewed gaps and the existing citation controls to keep experiment proposals separate from source-reported facts.

H3 implements evidence-preserving experiment design drafts and researcher review. H4 begins with the existing source dependencies and invalidation contracts before systematic review, durable workflows and research report assembly.

H4 establishes native artifact dependencies and scoped lifecycle inspection. I will publish literature review protocols, candidates and screening evidence into this registry before the workflow and report milestones. Paper selection remains a local data scope. Authenticated ownership and workspace separation are later release gates.

I adds persistent protocol versions, verified human screening and exact review evidence. J must checkpoint real module outputs and respect provider approval, cost and scope controls. J2 will export evidence-backed reports built from current registered artifacts. The feature freeze follows both remaining milestones and their verification.

Milestone J added bounded local workflows and an approval-gated, mock-verified research API refinement step. Local results and evidence dependencies commit with checkpoints. Remaining major functional scope is J2 report composition, lifecycle and cited export. Feature freeze follows that milestone's acceptance tests.

J2 completes the bounded release-scope workflow and report path. Major functional expansion freezes at schema 17. Milestone K now owns the move from trusted, corpus-scoped local operation to authenticated workspace access. Independent live-provider verification and representative scientific evaluation remain open.

The release-hardening sequence now has fixture evidence for authenticated dispatch and workspace partitioning, grouped research tools, an opt-in provider runner, a frozen judgment manifest, and local and authenticated restores. The remaining production gates cover reverse-proxy deployment review, stronger native parser confinement, representative workloads and scientific judgment sets, explicitly authorized live provider validation, and clearance of inherited research data for redistribution. The [release acceptance matrix](RELEASE_ACCEPTANCE.md) tracks these gates separately.
