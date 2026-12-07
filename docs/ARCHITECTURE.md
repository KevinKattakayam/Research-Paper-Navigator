# Architecture

## V2.1 result provenance candidate

The existing hosted claim graph now accepts separately cited fields within a selected workspace. PDFium retains original lines and appends exact-glyph numeric cells and split headings under the same 1-MiB manifest, 10-MiB PDF and 24-page bounds; the passage count ceiling is proposed to rise from 1,600 to 2,200. A bounded authenticated page RPC supplies table results, and a context RPC supplies nearby split descriptions. Both inherit workspace RLS. A deterministic geometry check requires a unique row, column heading and table caption on the same page. The score, dataset, metric, split, variability and statistical interpretation keep their own exact citations. Ambiguous associations abstain, and a passage-deletion trigger removes claims linked only through a field citation.

The existing `context-v1` compatibility engine still computes facets and numerical differences. The result layer turns disclosed conflicts into Not directly comparable, unresolved associations or baseline execution provenance into Insufficient evidence, and compatible disclosed conditions into Comparable. Same-table comparison is descriptive and never emits a performance winner. Researcher reviews and saved comparison snapshots remain on the original persistence path. Migrations 039–040 and the local staging image have passed disposable tests; hosted rollout is pending.

## Hosted Research Desk interface

FastAPI serves the authenticated React and TypeScript workspace and its compiled Vite assets from the same origin. The current research desk uses capability-driven navigation, a workspace selector, global evidence search, a keyboard-accessible command dialog, account/sign-out menu, persisted workspace theme, paper library, discovery, three-panel source search, citation inspector, reproducibility comparison, numerical inspection, and evidence reports. Controls remain tied to backend capability responses; the redesign does not replace the Supabase session, CSRF checks, workspace authorization, PDF endpoints, or migrations. This preserves the existing same-origin security model and avoids adding a separate frontend build origin.

This cloud UI is not yet a port of every local scientific module. Claim graphs, contradiction investigations, research gaps, counterexamples, multi-paper synthesis, stress testing, experiment planning, evidence dependencies, systematic reviews, durable orchestration, and full report editing/exports remain in the local research engine but are not all connected to the hosted Supabase workspace. Local fixture screenshots are explicitly labelled and do not establish hosted Gemini behavior.

## Local foundation

```mermaid
flowchart LR
  U[Local researcher] --> H[FastAPI]
  H --> I[Bounded PDF ingestion]
  I --> P[PyMuPDF parser]
  I --> S[(SQLite corpus and FTS5)]
  H --> S
  S --> E[Ranked passages and resolvable citations]
  E --> U
```

Use a modular monolith. Separate PDF extraction, storage, retrieval, and HTTP transport. The local workspace runs with one database file and no model or external service. Preserve `src/` as the separate legacy implementation.

A paper ID derives from the SHA-256 digest of its exact upload bytes. A passage carries its parser version, paper identity, one-based PDF page, region coordinates in PDF points, element type, and source text. Database commits persist the original and its passages together. Version grouping across different byte fingerprints will require bibliographic identity and explicit version relationships. Search filters are applied before ranking. An evidence response exposes stored passages as quotations and abstains on an empty result. Matching text alone offers no assurance of scientific entailment.

Optional OCR runs only on image pages with no extracted native text. It recognizes the displayed page orientation, then maps boxes back to original page coordinates for citations. The database stores the extraction method per passage and records which pages exceeded the OCR budget, exceeded raster dimensions or failed recognition. Schema version 2 backfills born-digital passages as native while retaining their original citation IDs.

The HTTP service is for a trusted local user. Network exposure and team deployments depend on identity, workspace isolation, audit and retention controls, abuse limits, and parser isolation. External fetching and model calls require opt-in adapters with their own boundaries. PostgreSQL becomes a candidate when concurrent multi-user workload warrants it. Dense retrieval should be evaluated as a separately configurable adapter before fusion is enabled by default.

## Hosted private PDF and evidence flow

Supabase's authenticated Storage CDN served fixture bytes after the object had been deleted. The opt-in pilot stores bounded PDF bytes in the existing PostgreSQL project and serves them only through FastAPI. Each byte operation checks a verified Auth user, a current session row and current workspace ownership. The SQL byte RPCs require a server-held key and deny direct anonymous and authenticated calls. The staged Storage policy denies browser access to the legacy pilot bucket after it is empty. Existing cached legacy URLs have a separate invalidation lifecycle.

The qualified staging profile accepts up to 10 MiB and 24 pages and uses per-account and project-wide storage caps. Uploads enqueue durable jobs. The confined PDFium worker checks exact glyphs and coordinates, and publication binds the manifest to the uploaded SHA-256. Workspace RLS and authenticated read-only RPCs scope the catalogue, indexed lexical search and reporting snapshots. Delete atomically revokes subsequent byte requests, removes dependent evidence and releases capacity. The application emits private, no-store responses and supports a single byte range. The staged byte path uses a server-side role and buffers the bounded original before a range response. Narrow production credentials, signed-in end-to-end acceptance and account deletion remain release requirements. [Cloud acceptance](CLOUD_PRODUCT_ACCEPTANCE.md)

The hosted research desk keeps up to eight selected-source lexical results. It retrieves the researcher's query and a bounded section-oriented expansion within the same selected papers. Direct matches lead, and expansion results favor stored matching headings and source text. Comparative questions give each represented paper a leading result while capacity permits. Ranking keeps the original citation, page, rectangle and quote together. Saved follow-ups can retrieve their latest relevant question when the current wording yields no evidence.

## API-first boundary

V2 ships deterministic parsing, rendering, structured inspection and lexical retrieval on ordinary hardware. The legacy ML dependencies are confined to the historical installation manifest. PyMuPDF 1.28.2 provides native PDF primitives. OCR remains an explicitly enabled exception and runs outside routine tests.

External adapters will be task-specific and explicitly configured. Send only the selected, authorized evidence to a provider, apply bounded budgets, and check returned references against local evidence. Keep provider identity, cache scope and failures visible. Use lexical retrieval by default until a configured provider and evaluated retrieval profile are selected.

## Academic structure

Schema 3 stores native layout separately from search passages in a transactional child table. The versioned document structure response groups exact passages by section anchors with parent IDs, flags repeated header and footer passages, and identifies candidate citation markers, DOI strings, references, footnotes, equations and cross-page continuations. Ruled grids keep page-local fragments and per-cell bounds and values. Placed image association is geometric and explicitly tentative. Layout and indicator budgets are included in the response. Older corpora have an explicit missing-layout state with their original evidence available.

## Ingestion lifecycle and PDF workers

Schema 4 adds a SQLite job queue with one coordinator per corpus, protected by an advisory lock. Queued or processing jobs retain their bounded PDF payload. Job completion publishes the paper, layout, citations and search index in the same database transaction as the final job status. Failed and cancelled jobs clear their payloads. Interrupted attempts are requeued within a two-attempt budget or terminated. The synchronous upload endpoint remains compatible.

HTTP extraction and source rendering use dedicated child processes with 320 MiB address space, 20 CPU seconds, 30 wall-clock seconds and a 16 MiB output cap per child. A two-slot process limit covers both extraction and rendering. Worker environment variables are minimal and do not inherit application secrets. These limits provide crash and resource isolation. Workers still share host UID and filesystem access, so hostile multi-tenant use requires a stricter operating-system boundary.

## External embedding retrieval

Hosted document embeddings use a separate Cloudflare Workers AI BGE Base CLS profile. A document action collects representative native PDF excerpts across pages, appends same-section context, reserves a bounded external batch and publishes the exact anchor-to-vector associations in one transaction. The workspace, active session and private document are rechecked before publication. Vector revocation rejects an in-flight index started before removal. An erased source passage cascades its vector. Gemini's existing passage profile remains separate. Scope and provider consent are checked before query embedding and selected-document dense ranking, with lexical fallback and reciprocal-rank fusion identified in the response.

Schema 5 stores normalized float32 vectors with an exact content fingerprint, persisted passage ID, and provider/model/revision profile. Foreign keys remove vectors with their source passages. Indexing sends only explicitly selected source passages in bounded batches. Dense or hybrid search sends only the explicitly approved query and searches already indexed, scoped vectors. The current provider capability is OpenAI embeddings. Cosine similarity and reciprocal rank fusion are deterministic local operations, and the existing BM25 route remains the default.

The backend reserves request count and estimated charges in SQLite before an external request, using an operator-supplied price and a conservative UTF-8 byte bound. It reconciles valid reported token usage. Transport failures retain the reservation because billing is unknown. Retries, concurrency and cooldown are bounded. The user can inspect accounted usage and the effective mode. Failed or unconfigured hybrid searches fall back to lexical retrieval with a reason. Dense-only reports that it is unavailable. The browser never receives credentials.

## Evidence orchestration

The opt-in orchestration path keeps BM25 intact and records rank sources, intent-based section and caption preferences, lexical refinements, balanced paper selection, and external reranking separately. Context expansion returns separate evidence records linked to their anchor. It stays within the document and enclosing heading instance and preserves original page and geometry. Unsectioned context stays on its source page.

Optional decomposition and reranking use a separately configured OpenAI Responses profile, strict schemas, a two-request workflow budget, daily accounting, and explicit permission for selected papers. Decomposition sends the question. Reranking sends bounded excerpts. The endpoint retains locally selected evidence if an optional step fails. Adaptive sufficiency is a topical heuristic and only establishes candidates for later support verification.

## Evidence-grounded answers

Question intent and scoped lexical retrieval run before drafting. The app sends at most eight bounded excerpts to the separately configured research Responses API, with the selected paper scope and per-request permission. The model drafts structured individual claims with citation identifiers, source paper, page, and exact quote. The backend rejects alien citations, changed source text and numbers missing from the cited quotes. No tools are available to either model call.

A configured verification model can classify semantic support in a separate call against the supplied evidence. Its judgments are labeled as model judgments. A contradicted, partially supported, inferred or unverified claim stays outside the assembled answer. Without a verifier, only literal source quotations can appear. No-provider and no-evidence flows return candidate passages or explicit abstention with working source navigation. Numerical checking here verifies matching tokens and preserves percent notation. Unit conversions, inference from tables, and arithmetic belong to the later quantitative module.

## Scientific claim graph

Schema 6 adds versioned claim candidates, their exact passage links, context fields, review events and researcher-authored relationships. A structured extraction request accepts up to eight explicitly chosen passages from one paper. Every citation and numerical token uses the same integrity gate as Q&A, and proposed context values must occur in a cited quotation. Model extraction provenance and original wording survive append-only review. Extracted relationships to passages remain candidates. Researcher-authored relationships between claims are separately labeled.

Graph queries return a bounded page of claims and relationships among those in-scope nodes. The browser displays claim, source and relationship nodes with direct source navigation. Paper or passage deletion prunes references via foreign keys, and removing a paper deletes its claims, reviews and incident edges. Independent scientific validity and representative graph quality remain unmeasured. The comparison and discovery components described below consume the graph.

## Context-aware claim comparison

Schema 7 persists bounded candidate pairs, immutable comparison runs and append-only researcher reviews. Candidate generation uses an inverted index over cited entities, objective terms and lexical overlap, plus existing reviewed relationships. It examines at most 80 scoped claims and 1,500 bucket pairs per request. Manual pair selection uses the same scope checks. Both claim IDs are foreign keys on the candidate and deletion removes dependent runs and reviews.

The deterministic gate compares explicit cited context. Missing or ambiguous values remain distinct from differing values. A direct comparison requires matching objective or hypothesis, dataset or population, method, protocol, metric definition and unit. Point-value differences are calculated with Decimal only after the gate, preserve original tokens and sources, and produce no significance conclusion. Optional Responses classification sees bounded existing excerpts, requires opt-in, and accepts only classifications with valid evidence IDs from both sides. Numeric-only direct-contradiction proposals are withheld. Model judgments remain separate from deterministic findings and researcher corrections. A changed source-claim review marks existing results stale.

## Academic discovery and authorized preprint ingestion

Schema 8 stores bounded metadata result caches, search history, saved strategies and preprint-to-ingestion job provenance. Crossref and arXiv have independent normalization adapters. Exact DOI matches merge across providers. A no-DOI fallback requires the same normalized substantial title, first author and year, plus a uniquely paired match. Distinct arXiv versions and different declared DOIs remain separate. Deposited references and citation counts are identified as Crossref metadata, and title-keyword related searches use standard discovery without claiming semantic similarity.

Discovery is off by default and search/lookup requires request-level consent when enabled. The transport uses fixed providers, public address checks with pinned connections, TLS hostname validation, no proxies or redirects, and bounded transfer sizes. arXiv metadata calls and downloads share one connection budget and spacing. The backend ignores provider-supplied download URLs. Import accepts only a recently discovered modern arXiv identifier, requires the user's permission to download, validates the PDF MIME type and signature, and submits to the durable ingestion queue.

## Research gaps and counterexample review

Schema 9 stores the original hypothesis and source, selected paper IDs, challenge runs, grouped metadata candidates and append-only screening and hypothesis reviews. Candidate generation inspects a bounded page of claim nodes for exact limitation and future-work disclosures. An algorithm identifier and source-linked hash make repeated generation idempotent. Deleting any original corpus member invalidates the corresponding gap. A current rejected source claim blocks new searches and takes precedence in the displayed revision.

Each authorized challenge uses the two visible query plans and requests at most five records per provider. Up to six runs per hypothesis are stored. A stale active run can be marked interrupted when another challenge is requested. Run records retain provider outcomes, search history IDs, filters, result counts and pagination indicators. Exact DOI and conservative metadata matching reuse the discovery adapters. Term overlap serves as a screening hint. A human-reviewed direct or partial counterexample requires a citation in a selected paper with durable import provenance matching the result's arXiv identifier. Deleting the proof invalidates its screening event. Abstracts and metadata support triage and remain identified by access level.

The revision function considers search completeness and current screening, with selected proof citations required to show direct or partial findings. Researcher approval is tied to the most recent completed challenge and each of its returned groups must have been screened to show bounded support. The JSON export includes visible proof references and recorded search scope. The search covers two result pages per challenge in total, one per provider. It supplies neither full-field coverage nor an estimate of false gap frequency.

## Reproducibility reporting

Schema 10 persists immutable assessment snapshots, source passage dependencies and append-only dimension reviews. The 25-dimension rubric has an algorithm version and per-run policy snapshot. Each selected dimension can configure its evidence requirement, integer weight and applicability. Overall and category scores show exact earned and possible points, citation coverage and review weight. Applicability exclusions require a reason from a researcher. Scoring can include all applicable items or only reviewed items, and partial credit is explicit.

The offline scan examines up to 600 ordered passages and 500 linked context rows per paper, for up to five selected papers. Cited claim context and literal text indicators can seed partial reporting. Automatic OCR indicators are unverifiable until reviewed. Only a human can mark full reporting, and every positive review requires exact text from the assessment's paper. The scope retains page and passage coverage and warns of incomplete text. Changed supporting claim reviews flag dependent automatic items. Deleting a source removes its dependent draft or review, depending on where the citation was used.

The browser compares selected assessments under the same rubric, opens highlighted sources and exports the requested snapshots and visible review history. Reported prerequisites and open questions describe a path to replication, while availability checks, execution and independent reproduction require separate verification. The API runs no external requests for this workflow. It inherits the existing trusted single-user local deployment boundary.

## Scientific calculations

Schema 11 stores immutable, content-addressed calculation results and their paper and source dependencies. Inputs resolve against currently selected paper IDs, stable passage IDs or persisted table cell regions. Exact numeric tokens and explicit percent notation are validated from native text. Missing or ambiguous cells and OCR operands are refused. Conversions use whitelisted scale factors and label researcher-selected units separately from a literal percent marker. The UI can link directly to the cell's outlined region.

Cross-paper operations require two current claims with matching disclosed context and matching reported result tokens and units. Within one paper, researcher-supplied comparability notes can authorize arithmetic over selected values. Decimal arithmetic distinguishes ratios, relative changes, percentage points, signed differences, sample counts and physical-unit conversions. Reported relative changes can be checked at their written precision using half-even rounding. One explicit bracketed confidence interval format is preserved as source-reported information. The workflow performs no pooling or inferential statistics.

Calculations record inputs, normalized values, formula and compatibility findings. Scoped inspection flags changed claim review events. Paper or passage deletion removes directly affected calculations, and replacing or deleting stored table layout invalidates table-backed runs.

## Multi-paper evidence synthesis

A read-only SQLite snapshot builds a matrix for two to five selected papers. Each paper contributes at most twelve current claim candidates and each cell displays at most five distinct entries. Optional dataset and metric filters match cited identities before falling back to supporting fields. Claim-derived entries use exact, validated context excerpts. The matrix distinguishes imported metadata, reported excerpts, extracted claims, researcher-reviewed relationships, deterministic calculations, reporting assessments and corpus-level gap hypotheses. Unavailable cells are explicit.

Reporting uses the latest run per paper. Pair relationships only enter the matrix when researchers confirmed or corrected them and the corresponding claim reviews remain current. Saved calculations must remain wholly within the surviving paper scope after filters. Gap hypotheses retain their saved source and review provenance. Links open source pages, table cells, comparison records and gap hypotheses. JSON exports the displayed snapshot with its scope and filters. CSV refreshes the matrix for those same inputs and includes evidence IDs and a generation timestamp, with formula-like content neutralized for spreadsheet use.

The matrix uses schema 11 without a migration. It leaves statistical aggregation, unverified synthesis claims, discussion of wider consensus and inferred publication dates outside its data model. Paper deletion invalidates the browser view. New builds reflect source changes and the latest reviews.

## Conclusion stress testing

Schema 12 persists immutable scoped assessment snapshots, previous-version links, exact passage dependencies and append-only researcher decisions. Input comes from a researcher-authored conclusion, selected claim, persisted gap, or an evidence-linked matrix entry reconstructed from current inputs. Artifacts and review citations are validated within the selected corpus. Deleted sources or selected papers invalidate dependent snapshots and remove their retained content. Source claim reviews, scoped claim relationships, gap events and applicable reporting reviews can flag a saved assessment for review.

Five bounded searches surface topical, opposing, qualifying, alternative-explanation and limitation candidates. Every lane records its query and retrieval stages. The existing hybrid and decomposition options require consent and are restricted to the support search. Literal cues select candidates, with reviewed graph edges considered separately. The existing claim compatibility gate checks up to six peer claims and exposes missing disclosures and eligible point-value comparisons. The UI and export distinguish retrieval from human adjudication. Only selected local papers count toward coverage, and the workflow has no automatic scientific verdict.

## Experiment planning

Schema 13 stores immutable plan versions, scope and exact passage dependencies, and append-only review decisions. A plan begins with a researcher question or a gap that a human reviewed for scope. The gap mode carries original quoted evidence, literal claim context, metadata access status and counterexample screening. Revisions recheck the current gap and cited sources. The planner flags changes to the originating review or screening and removes dependent plans on source deletion.

The design editor identifies researcher-authored fields and adopted suggestions separately from reported evidence. The deterministic checklist exposes absent or provisional hypotheses, methods, datasets, variables, baselines, controls, metrics and reproducibility requirements. A review can approve the written design after these items and evidence are present. Actual access, experimental validity and execution remain independent. Markdown exports use literal blocks for researcher and source text and link exact evidence IDs. JSON preserves the plan snapshot and visible review history.

## Evidence dependency and impact registry

Schema 14 transactionally backfills versioned nodes, scope membership and edges from the existing research tables. SQLite triggers maintain the registry in the same transaction as native writes. The registered types include papers, passages, readable table cells, claims and reviews, relationships, comparisons, reproducibility runs, calculations, gaps and counterexample screenings, synthesis manifests, stress tests and experiment plans. The registry assigns a distinct identity when a native key is retired and later reused. Module tables remain authoritative for scientific content and citation resolution.

Exact sources and selected corpus membership are causal dependencies. Review-of and version-history edges support navigation without propagating changes backward to the reviewed or previous artifact. Native writes append identity-only change events. The scoped explorer evaluates affected downstream states from those persisted events and the artifact's publication boundary. It distinguishes current, requires review, stale, missing source, invalidated and superseded. Retirement takes precedence over upstream changes, followed by bounded coverage and supersession. Reviewer acknowledgment and recomputation requests retain the exact event acted on. Existing module rebuild and revision flows perform recomputation. Source deletion applies native removal rules and retains identifier-only graph tombstones. A new PDF has a new content fingerprint. A changed table layout retires old cell identities and calculations that depended on that layout.

Traversal limits each graph to eight levels, 80 nodes and 240 edges. Lifecycle evaluation considers at most 128 visible ancestors per node and reports partial coverage. Interactive queries also enforce a SQLite execution deadline. Every returned node requires all its registered paper members to be in the selection. These checks operate inside the existing trusted single-user boundary.

JSON evidence matrices publish a fingerprinted input manifest without copying matrix text. CSV remains a current read of the selected papers. The migration restores historical dependencies represented by persisted rows and flags supported historical review mismatches. Change events that occurred before the registry existed and lack an archived source record are unavailable. Systematic reviews, automated workflows and reports will register their own dependencies as those modules are implemented.

## Systematic literature review

Schema 15 adds immutable protocol versions, preserved discovery runs and candidate observations, explicit full-text attachments, append-only human screening, and exact-citation extraction. A review can collect local uploads without credentials or reuse a recorded discovery search. Configured discovery reuses Crossref and arXiv with the approved protocol term, year interval, providers and page. The review stores actual provider coverage and deduplication counts. Exact provider identities and the existing conservative discovery grouping identify candidates. Ambiguous candidates stay separate for human duplicate review. Preprints use the existing authorized durable ingestion, and imported text is linked only after checking the completed job's arXiv identity.

Title and abstract screening preserve provider metadata used for the decision. Full-text screening requires a linked paper, and a citation must resolve inside that paper. Final inclusion requires the protocol's selected final stage. Exclusion, duplicate resolution and inclusion are confirmed human decisions. Protocol revisions preserve the earlier criteria and move prior decisions outside the current selection until a researcher screens them again. The trusted local actor label records the available reviewer identity.

Extracted facts require exact quotes from attached full text, and unavailability is a separate state. The selection flow uses persisted counts. JSON exports current decisions, protocol history, search records and evidence. Candidate decision histories remain separately inspectable. CSV escapes formula-like content and preserves citation IDs and pages. The included-paper matrix reuses the existing synthesis implementation, including claims, reviewed comparisons, reproducibility, numerical calculations and gaps when available.

The dependency registry records review collection, protocol, decision, extraction and synthesis nodes. It marks existing syntheses for review when the protocol, collection or extraction changes. Source deletion removes dependent extraction rows and invalidates full-text decisions for current selection while preserving the human screening event. Review provenance operates within the trusted single-user workspace. This is PRISMA-inspired reporting with no formal compliance claim.

## Durable research workflows

Schema 16 adds versioned definitions, ordered steps, approvals, checkpoints and a scoped execution trace. A per-database process lock and single coordinator limit concurrency. Local operations commit their native writes, checkpoint and dependency edges in one transaction. Recovery retains finished steps and retries interrupted local steps within their attempt limit. Pause and cancellation take effect at checkpoint boundaries. Interrupted provider reservations are retained and never automatically replayed.

Only topic exploration can opt into an API step. It sends the researcher-entered objective to the configured research model. The approved model and rate profile, selected papers, and execution limits stay attached to the run. Reservations commit together with the existing daily provider ledger before transmission. Reported token counts and their estimated cost remain distinct from reserved cost. Cancellation leaves usage from a request already sent on the ledger.

Workflows link selected papers, retrieved passages and native artifact outputs in the dependency registry. The API rejects stale saved inputs and suppresses changed findings in the trace. On paper or linked passage deletion, triggers erase definitions and checkpoint payloads and retire the registry node. Evidence retrieval runs locally using BM25. Paper selection is the scope for this trusted single-user deployment.

## Evidence-backed reports

Schema 17 stores report families, revision lineage, ordered sections, researcher text, append-only review events and references to scoped native artifacts and source incarnations. Source excerpts resolve from the corpus and table layouts at preview or export. Artifact projections label candidate claims, research hypotheses, model provenance, researcher judgments and calculations. The bounded collector takes up to six directly or transitively linked sources per artifact and keeps at most 24 per report. The selected-paper scope and separate limitations accompany every report.

Source revisions block stale exports through the existing impact registry. Report revisions keep an unchanged paper scope and retire prior revisions from current use. Deleting a source paper or a directly used passage erases the associated report families from the corpus. HTML escapes document and author content. CSV guards formula-prefixed cells. BibTeX and RIS preserve only available bibliographic data. The report runner uses the same transaction as the workflow checkpoint.

### Authentication boundary at feature freeze

The app factory constructs a single corpus and binds its two background coordinators to that database. The local host, origin and body-size middleware controls requests, while selected-paper scopes bound scientific operations. No route authenticates a principal or checks workspace membership. Direct paper and evidence reads, ingestion and job status, discovery history and caches, research exports, report and workflow routes, and provider usage all belong to the same local installation.

Milestone K must resolve principals and authorized workspaces before selecting a corpus or dispatching work. Its migration needs explicit ownership assignment for the existing database, with citation IDs preserved. Corpus-specific queues and provider ledgers must stay partitioned with the same authority as synchronous requests. Keep the current local deployment bound to loopback until those checks have been verified.

## Authenticated workspace boundary

The authenticated entry point validates one configured HTTPS origin, checks its opaque session and authorizes the workspace ID before dispatch. The application mounts the same research handlers under `/w/{id}`, with separate SQLite files, FTS indexes, fingerprint lookup, provider adapters, caches, usage ledgers and job coordinators. Protected paths are never resolved through the local corpus. The public mount exposes only packaged static assets and the sign-in screen. Public health responses expose status only.

The private account database records operator-provisioned accounts, ownership, membership, throttling windows and hashed session verifiers. Sessions expire after eight hours and rotate on login. Mutations require an exact origin match and a session CSRF token. Owner-only provider guards run before requests and reservations. Provider capability reporting also requires an active session, including when no tester UUID allowlist is configured; the no-allowlist mode therefore means all authenticated accounts only. Production still needs a separate age/region eligibility policy before enabling unpaid Gemini. Schema 18 persists original job actors and external workflow approvers. Workers revalidate membership before parsing, checkpointing, and reserving external calls. Workspace provider settings use namespaced environment variables. Each workspace accounts for its own usage.

An operator can adopt schema 17 local data by creating a verified SQLite copy and assigning its workspace owner explicitly. The original is retained. Imported actorless pending work cannot execute as authenticated work. Completed jobs, report versions, citations and scientific records remain addressable inside the adopted corpus.

## Research-stage navigation

The workspace retains the existing browser modules and a shared paper selection and source inspector. Six stages group local activity, discovery and systematic review, analysis, research design, reports and automation, and settings. Native cross-module controls reveal their destination stage before moving focus. Stable hash links and browser history identify the stage without changing the authenticated API workspace prefix. The overview uses loaded paper and queue records, while settings present backend provider configuration, current accounting and budget limits.

### Linux PDF confinement

A startup probe verifies the child can enter Landlock ABI 4 and load a libseccomp syscall filter. A child repeats these restrictions before reading each PDF. PDF bytes and output pass through anonymous temporary files. Native mode grants no filesystem path access to the confined child. The parent retains timeouts and cancellation. Compose uses a read-only image filesystem, bounded temporary storage and a private writable corpus volume. [Threat model and tested limits](SECURITY_AUDIT.md)

### Evidence checks and layout follow-up

Context expansion batches up to six anchors in one corpus-scoped query. It retains the selected passage order, section-boundary checks and exact source IDs. Answers distinguish candidate evidence, insufficient evidence, unverified support, model assessment and possible conflicts. Without semantic verification, the answer surface can quote a complete candidate passage with literal topic overlap. This prevents strict substrings and truncated excerpts from being promoted as answer quotations. Literal evidence coverage remains a heuristic. Researcher confirmation is tracked separately in the claim graph.

The document inspector projects clear three-column reading order without changing stored passage order or citation IDs. Captioned parallel horizontal rules can expose an unverified table region and native evidence links when no cells were recovered. The numerical pipeline continues to consume only existing structured table cells.

The lexical path can place a titled callout immediately after a highly ranked passage that cites its exact label and number. Expansion is limited to adjacent passages in the same paper, page and section. Locator queries preserve the original query and rank order. Figure inspection returns original native image regions and retains overlapping or ambiguous candidates rather than presenting one as verified.

### Hosted generation providers

The staging app selects one generation adapter through an explicit deployment setting. The shared grounded-answer service checks consent, filters authorized excerpts by provenance, bounds external payloads, reserves budget with the authenticated workspace session, and validates exact citation IDs. The Groq staging adapter is keyword-only. Gemini vectors retain their model-specific storage and search path. The web request names the consented provider, so an operator's provider change cannot redirect a queued or stale browser request to a new recipient. Evidence-only search remains independent of external providers. Historical turn storage does not persist a generation provider, so the interface labels historical answers generically. [Configuration and incident notes](GEMINI_REGION_AND_PROVIDER_RUNBOOK.md)

The Groq ledger records provider and workspace, preserves legacy unclassified usage through its normal expiration, and serializes reservations across requests. It caps the rolling minute at two requests and 7,000 estimated tokens, with daily ceilings of 16 requests and 32,000 tokens per account, 14 requests per workspace, and 48 requests and 90,000 tokens per service. Daily reset uses midnight Pacific time. Confirmed prompt and completion usage replaces the daily estimate. Reported reasoning tokens are part of completion usage and are recorded separately without double counting. Unknown usage retains its full estimate. The rolling minute retains original estimates to leave headroom for Groq's rate enforcement.

Selected-paper retrieval filters section headings and bibliography passages from ordinary questions. A scoped context RPC returns existing adjacent passages from the same page and section. Each neighbor keeps its own exact quote, citation ID and PDF bounds. This extends existing documents without renumbering passages or rebuilding their indexes.

Proposal 023 reconciles settled Groq calls in the rolling-minute window using reported prompt and completion tokens plus 192 units of headroom. Unresolved and unclassified requests keep their full reservation. The two-request rolling ceiling and daily caps still apply. Request estimates use the UTF-8 prompt and schema bound, a framing margin, and only the completion cap selected for the current question. The small, standard and detailed caps are 640, 1,152 and 1,792 tokens. Detailed questions use medium reasoning and share the same overall service limits.

Novelty questions reserve evidence slots for author-stated contributions, mechanisms, numerical evaluation and limitations before filling from ordinary ranking. Contribution anchors favor nearby continuation lines on the same page and section. Groq answers preserve the exact source list order used by their validated inline markers. The React workspace renders restricted Markdown and MathML, resolves markers through current citation APIs, and offers Markdown export with the source IDs. Provider HTML, remote images and external answer links are inert in the conversation.

### Hosted workflow and report candidate (2026-12-06)

The cloud workflow runner uses the original `research-workflow-v1` stage vocabulary but attaches existing workspace artifacts rather than rerunning an inference pipeline. An active owner session and workspace scope precede every store call. PostgreSQL records ordered checkpoints, source links, revision numbers, researcher decisions and bounded attempts; passage and artifact erasure removes dependent workflows. The runner makes zero external calls. Reports compose current source-bound artifacts into a versioned snapshot with exact quotations, pages, review state, uncertainty, limitations and dependencies. The report export endpoint rechecks current citations and artifact review state; stale input returns 409, while source or artifact deletion removes dependent reports. Outputs are Markdown, HTML, JSON, CSV, BibTeX and RIS. Literature proposal 035, workflow/report proposals 036–037 and review-root workspace erasure proposal 038 are applied on staging. The 12 new tables enforce forced RLS; anonymous and authenticated direct reads are denied, and the three private RPCs are service-role only. Staging image `sha256:7acef04…` serves the new UI. Authenticated real-paper replay and production security acceptance remain open.
