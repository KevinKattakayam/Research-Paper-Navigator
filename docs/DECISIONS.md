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
| Integrate one external embedding capability first | OpenAI's documented embedding request uses indexed vectors and returned token usage. The transport can be replaced in tests. All credentials and spending controls are backend-only. | Additional capabilities and providers have explicit data policy, authorization, budgets and test evidence. |
| Keep BM25 as default and make external indexing and querying explicit | Dense and hybrid can improve specific retrieval paths but missed a negative case in the prescribed-vector fixture. No representative evidence supports switching defaults. | Reranking, expansion and live-provider evaluation are compared on held-out data. |
| Keep search rankings and expanded context separate | A neighboring passage remains independently citable and cannot silently inflate rank metrics. Exact source IDs also make parent and neighbor choices auditable. | Publication-quality evaluation compares rank quality with context usefulness. |
| Use a single strict Responses adapter for optional research operations | Reranking only reorders supplied indices and decomposition supplies bounded lexical refinements. Both are separately configurable and retain local results when unavailable. | A dedicated reranker demonstrates justified quality or cost benefits. |
| Assemble answers from accepted claims and keep quote integrity separate from semantic support | Exact IDs and quotations prevent citation fabrication but do not establish entailment. Separate semantic classifications and explicit abstention keep unsupported claims out of the assembled answer. | External accuracy and contradictory-evidence performance are measured on independently annotated cases. |
| Store versioned claim candidates and append-only review in SQLite | Relational source references preserve paper and passage identity, while reviewer notes and edges leave the original extraction intact. Caption, table and semantic verification remain separate concerns. | Graph traversals exceed bounded local single-user needs. |
| Gate semantic contradiction classification on cited experimental context | Study, metric, unit and protocol differences can make different results incomparable. Compatibility and reported numerical disagreement remain explicit alongside any model judgment. | A representative annotated comparison establishes which requirements can safely be relaxed. |
| Start with Crossref and arXiv and restrict server-side imports to known preprints | Crossref offers DOI resolution and deposited journal metadata. arXiv adds fielded preprint discovery and an identifier-derived PDF path. Provider-rendered links cannot turn into arbitrary backend requests. | Additional providers have reviewed access requirements, tests and explicit provenance. |

## Milestone F

- Start hypotheses from exact limitation and future-work disclosures in the claim graph. Deterministic proposals retain the author's wording separately from the suggested research question, search terms and study design, and reject source disclosures flagged by the existing directive filter.
- Send two inspectable searches only on researcher authorization. Treat metadata and abstracts as screening material. Require currently selected, provenance-matched full-text evidence for direct and partial counterexamples.
- Preserve screening and hypothesis review history separately from the original proposal. Recompute the scoped decision from available evidence and mark a rejected source claim explicitly. Use an authored state replay for regression and reserve false-gap evaluation for independently screened literature.

## Milestone G

- Score reporting using a versioned per-dimension rubric and distinguish citation coverage, reviewer coverage, practical reproducibility and independent reproduction. A literal candidate may earn partial credit under the configured policy. Full reporting requires a human and an exact source passage.
- Keep text indicators and structured claim context inspectable. Preserve ambiguous or unavailable information as explicit states. Include a reviewed-only scoring option so users can exclude automatic judgments from the denominator.
- Bind assessments to content-addressed papers and cited passages. Retain review history and invalidate scoped results when source evidence is deleted. The reporting workflow does not check external artifacts or execute replication steps.

## Milestone G2

- Require source-bound operands and Decimal arithmetic. A reviewer attests experimental comparability for same-paper raw values. Cross-paper arithmetic goes through the existing claim context gate and verifies the exact operand and unit on each side.
- Keep relative change and percentage-point difference as distinct operations. Leave improvement direction unknown unless selected by the researcher. Parse explicit intervals as reported and defer pooled estimates and significance testing.

## Milestone H

- Build the evidence matrix from a single read snapshot. Reuse the same scoped claim graph and reporting review state used by the specialist views. Show comparison decisions only if a researcher reviewed them and those source reviews remain current.
- Preserve distinct entry categories and source IDs in exports. Treat report timestamps and paper IDs as provenance. Metadata fields unavailable in imported PDFs remain explicit, including unverified publication dates.

## Milestone H2

- Keep distinct directional candidate pools. Topical proximity and opposing wording do not establish that a study tests the same conclusion. Reuse reviewed graph relationships and the existing compatibility gate, and require a reviewer, rationale and in-scope evidence for support or conflict decisions.
- Keep hybrid retrieval and optional query decomposition within the explicitly approved support search to bound provider usage. Keep local directional searches available without credentials.
- Persist exact scope and source dependencies. Flag changed reviews and remove dependent snapshots when a source is deleted. Leave representative evidence retrieval, scientific agreement and adjudication accuracy unmeasured until evaluated.

## Milestone H3

- Begin from a human-reviewed current gap or an explicit researcher question. A directly contradicted or rejected gap requires researcher resolution before becoming the origin of a new plan.
- Keep exact reported claims and screened counterexample records separate from provisional design ideas, adopted suggestions and researcher-authored predictions. Approving the plan checks design fields and evidence presence. No experiment, licensing, or external access is inferred.
- Preserve historical plan versions. Changes in originating gap records require a new plan version before review. Delete retained derivatives when a referenced passage or scoped paper is removed.

## Milestone H4

- Maintain one relational provenance registry with native publication, review and deletion triggers. The registry stores identities, scope, edge roles and change events. Existing modules continue to own full research records and citation text.
- Separate source changes from revision and review navigation. Compute scoped transitive impact at read time with cycle and execution limits. Keep acknowledgments tied to an event and require an explicit rebuild to publish a current result.
- Preserve identifiers on retirement for deletion impact inspection. Retire table cell identities on layout replacement and require fresh publication for recalculations. Native data erasure remains in force.

## Milestone I

- Version protocols independently of screening. Store the applied revision, decision reason, stage source and timestamp for every confirmed decision. Changing criteria requires explicit reassessment.
- Use authorized discovery adapters and existing ingestion jobs. Keep independent candidates when identification is ambiguous. Track resolved duplicates and stage-specific source availability.
- Require exact citations for extracted facts and expose unavailable fields. Publish extraction and synthesis provenance through H4. Report observed selection counts and provider coverage.

## Run allowlisted research workflows with SQLite checkpoints

The workflow runner uses a second corpus-local file lock and a single coordinator. Each local step shares the native module's SQLite write transaction so an interrupted step cannot leave an orphaned result. A non-replayable external step reserves its request, tokens and spending atomically with the shared daily provider ledger. Recovery preserves the reservation if the remote outcome is unknown.

The first external template refines a researcher-entered objective after explicit approval of the configured model and bounded cost. It then runs another local retrieval. It conveys no source passages. The scope of local artifact templates remains the original selected papers. Superseded or unavailable artifacts require a fresh run. Workflows linked to deleted paper or passage content are erased and only their change tombstones remain.

## Publish report revisions from native evidence references

Report drafts retain researcher text and identifiers. Exports resolve current evidence rather than store a second copy of the source text. Snapshot interpretation is opt-in researcher content, supported projections disclose their provenance, and stale artifacts suppress cited outputs until regenerated. The comparison workflow also accepts the native integer comparison identifier so it can link existing results. New report workflows build from an eligible completed or partially completed run without contacting a provider.

The initial bibliography uses imported PDF metadata and corpus fingerprints. PDF generation and an editor for arbitrary report layouts are outside the supported export path. Major feature expansion freezes after J2 acceptance. Authenticated access, release hardening and evaluation remain required.

## Authorize before corpus dispatch

Use an independent authenticated control plane and one SQLite database per provisioned workspace. This boundary covers full-text indexes, deduplication, derived data, caches and background processing without adding tenant predicates to every scientific query. Explicit workspace prefixes also keep source links and export requests attached to the workspace that rendered them. The deployment supports up to eight registered workspaces with two bounded local coordinators each. New workspaces are loaded on restart.

Use operator-only provisioning, scrypt via the Python standard library, opaque server-side sessions, exact-origin validation and per-session CSRF tokens. Password hashing concurrency and login attempt rates are bounded. A member has collaborative write access. An owner can authorize external operations for a server-configured workspace provider. Neither role provisions accounts through HTTP. Workspace access checks precede scientific permissions; selected-paper scope remains an additional check inside the authorized corpus.

## Group the existing workspace by research stage

Keep one paper selection and one source inspector across overview, literature, scientific analysis, research design, outputs and settings. Cross-module links reveal their target before moving focus. Background job, provider and recent-paper indicators use existing API records. This approach keeps evidence navigation and existing feature code available on small screens while limiting each view to related tasks.
