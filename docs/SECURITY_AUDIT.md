# Security audit

## Scope and operating modes

The schema 17 baseline is a trusted local application. Its app factory creates one `Corpus`, one ingestion queue and one workflow queue. Paper selections constrain scientific operations inside that corpus. Authentication and workspace membership are separate requirements. The supported local command and Compose port publication bind to loopback. A local user or a service proxying that socket can reach the research endpoints.

The access review follows endpoint calls through `navigator/api.py`, the three research routers, the native scientific modules, the provider adapters and the job coordinators. All private data is contained in the SQLite corpus, including original PDFs and job payloads, indexed text, vectors, discovery history and cache state, analyses, usage reservations and report references. Page rendering uses PDF bytes read from that corpus and returns PNG in the request. Exported HTML, Markdown, CSV, JSON, BibTeX and RIS are generated per request. The static mount exposes packaged `navigator/web/assets` files. The data directory and parser temporary paths are outside that mount.

## Endpoint and authorization matrix

Paths below are the native workspace paths. In authenticated mode the design places them under `/w/{workspace_id}`. Membership must be verified before dispatch. Every POST and DELETE in that mode requires the current session's CSRF token and configured origin. An owner can run external inference and discovery when the workspace has a provider configuration. Members can use local analyses, shared papers and collaborative artifacts. The operator provisions accounts and manages membership outside the browser.

| Native route | Handler | Access requirement |
| --- | --- | --- |
| `GET /assets/*` | Static files | Public packaged assets only |
| `GET /openapi.json` | Generated research API schema | Workspace member in authenticated mode |
| `GET /api/account/session` | Account scope | Current authenticated session |
| `POST /api/account/login` | Sign-in | Configured HTTPS origin, JSON request and throttling |
| `POST /api/account/logout` | Session revocation | Authenticated session and CSRF verification |
| `GET /` | `index` | Workspace member. Public sign-in is served at the authenticated deployment root. |
| `GET /healthz` | `health` | Public minimal health |
| `GET /readyz` | `ready` | Public minimal health |
| `GET /api/papers` | `papers` | Workspace member |
| `POST /api/papers` | `import_papers` | Workspace member |
| `POST /api/ingestion/jobs` | `submit_jobs` | Workspace member |
| `GET /api/ingestion/jobs` | `list_jobs` | Workspace member |
| `GET /api/ingestion/jobs/{job_id}` | `job_status` | Workspace member |
| `DELETE /api/ingestion/jobs/{job_id}` | `cancel_job` | Workspace member |
| `GET /api/papers/{paper_id}/structure` | `paper_structure` | Workspace member |
| `GET /api/papers/{paper_id}/tables/{index}/page.png` | `table_preview` | Workspace member |
| `GET /api/papers/{paper_id}/images/{page}/{index}/page.png` | `image_preview` | Workspace member. Stored page-local region only. |
| `DELETE /api/papers/{paper_id}` | `delete_paper` | Workspace member |
| `POST /api/evidence/search` | `search` | Workspace member |
| `GET /api/retrieval/status` | `retrieval_status` | Workspace member |
| `POST /api/retrieval/index` | `index_embeddings` | Workspace member. Owner permission for configured external operation. |
| `POST /api/retrieval/search` | `retrieval_search` | Workspace member. Owner permission for configured external operation. |
| `GET /api/evidence/{passage_id}` | `evidence` | Workspace member |
| `GET /api/research/status` | `research_status` | Workspace member |
| `POST /api/retrieval/orchestrate` | `orchestrated_search` | Workspace member. Owner permission for configured external operation. |
| `POST /api/research/answers` | `research_answer` | Workspace member. Owner permission for configured external operation. |
| `POST /api/research/claims/extract` | `scientific_extraction` | Workspace member. Owner permission for configured external operation. |
| `POST /api/research/graph` | `scientific_graph` | Workspace member |
| `POST /api/research/claims/{claim_id}/reviews` | `scientific_claim_review` | Workspace member |
| `POST /api/research/relationships` | `scientific_relationship` | Workspace member |
| `POST /api/research/comparisons/candidates` | `comparison_candidates` | Workspace member |
| `POST /api/research/comparisons` | `run_comparison` | Workspace member. Owner permission for configured external operation. |
| `POST /api/research/comparisons/history` | `comparison_history` | Workspace member |
| `POST /api/research/comparisons/{comparison_id}/inspect` | `comparison_detail` | Workspace member |
| `POST /api/research/comparisons/{comparison_id}/reviews` | `comparison_review` | Workspace member |
| `GET /api/discovery/status` | `discovery_status` | Workspace member |
| `POST /api/discovery/search` | `discovery_search` | Workspace member. Owner permission for configured external operation. |
| `POST /api/discovery/doi` | `discovery_doi` | Workspace member. Owner permission for configured external operation. |
| `POST /api/discovery/related` | `discovery_related` | Workspace member. Owner permission for configured external operation. |
| `POST /api/discovery/import` | `discovery_import` | Workspace member. Owner permission for configured external operation. |
| `GET /api/discovery/history` | `discovery_history` | Workspace member |
| `GET /api/discovery/history/{history_id}` | `discovery_history_entry` | Workspace member |
| `POST /api/discovery/history/{history_id}/save` | `discovery_save` | Workspace member |
| `POST /api/research/gaps/generate` | `generate_gap_proposals` | Workspace member |
| `POST /api/research/gaps` | `gap_library` | Workspace member |
| `POST /api/research/gaps/{gap_id}/inspect` | `gap_details` | Workspace member |
| `POST /api/research/gaps/{gap_id}/challenge` | `gap_challenge` | Workspace member. Owner permission for configured external operation. |
| `POST /api/research/gaps/{gap_id}/counterexamples/{candidate_id}/reviews` | `counterexample_screening` | Workspace member |
| `POST /api/research/gaps/{gap_id}/reviews` | `hypothesis_review` | Workspace member |
| `GET /api/research/reproducibility/rubric` | `get_reproducibility_rubric` | Workspace member |
| `POST /api/research/reproducibility` | `run_reproducibility` | Workspace member |
| `POST /api/research/reproducibility/history` | `reproducibility_history` | Workspace member |
| `POST /api/research/reproducibility/{run_id}/inspect` | `inspect_reproducibility` | Workspace member |
| `POST /api/research/reproducibility/{run_id}/reviews` | `review_reproducibility` | Workspace member |
| `POST /api/research/numerical` | `run_calculation` | Workspace member |
| `POST /api/research/numerical/{run_id}/inspect` | `inspect_calculation` | Workspace member |
| `GET /api/research/numerical/cell/{cell_id}/page.png` | `calculation_cell_preview` | Workspace member |
| `GET /api/research/synthesis/dimensions` | `synthesis_dimensions` | Workspace member |
| `POST /api/research/synthesis` | `research_synthesis` | Workspace member |
| `POST /api/research/stress` | `run_stress_test` | Workspace member |
| `POST /api/research/stress/history` | `stress_history` | Workspace member |
| `POST /api/research/stress/{run_id}/inspect` | `inspect_stress` | Workspace member |
| `POST /api/research/stress/{run_id}/reviews` | `review_stress` | Workspace member |
| `GET /api/research/experiments/fields` | `experiment_fields` | Workspace member |
| `POST /api/research/experiments` | `save_experiment` | Workspace member |
| `POST /api/research/experiments/history` | `experiment_history` | Workspace member |
| `POST /api/research/experiments/{plan_id}/inspect` | `inspect_experiment` | Workspace member |
| `POST /api/research/experiments/{plan_id}/reviews` | `review_experiment` | Workspace member |
| `POST /api/research/impact/catalogue` | `impact_catalogue` | Workspace member |
| `POST /api/research/impact` | `impact_graph` | Workspace member |
| `POST /api/research/impact/review` | `review_impact` | Workspace member |
| `GET /api/evidence/{passage_id}/page.png` | `source_preview` | Workspace member |
| `GET /api/research/literature` | `list_reviews` | Workspace member |
| `POST /api/research/literature` | `create_review` | Workspace member |
| `GET /api/research/literature/{review_id}` | `get_review` | Workspace member |
| `POST /api/research/literature/{review_id}/protocol` | `revise_protocol` | Workspace member |
| `POST /api/research/literature/{review_id}/search` | `search` | Workspace member. Owner permission for configured external operation. |
| `POST /api/research/literature/{review_id}/collect` | `collect` | Workspace member |
| `POST /api/research/literature/{review_id}/papers` | `add_papers` | Workspace member |
| `POST /api/research/literature/{review_id}/candidates/{candidate_id}/attach` | `attach_paper` | Workspace member |
| `POST /api/research/literature/{review_id}/candidates/{candidate_id}/import` | `import_preprint` | Workspace member. Owner permission for configured external operation. |
| `POST /api/research/literature/{review_id}/candidates/{candidate_id}/link-import` | `link_preprint` | Workspace member |
| `GET /api/research/literature/{review_id}/candidates/{candidate_id}/history` | `screening_history` | Workspace member |
| `POST /api/research/literature/{review_id}/candidates/{candidate_id}/screen` | `screen` | Workspace member |
| `POST /api/research/literature/{review_id}/candidates/{candidate_id}/extract` | `extract` | Workspace member |
| `POST /api/research/literature/{review_id}/synthesis` | `synthesize` | Workspace member |
| `GET /api/workflows/templates` | `templates` | Workspace member |
| `POST /api/workflows/history` | `history` | Workspace member |
| `POST /api/workflows` | `create` | Workspace member |
| `POST /api/workflows/{identity}/inspect` | `inspect` | Workspace member |
| `POST /api/workflows/{identity}/{verb}` | `action` | Workspace member. Owner permission for external approval. |
| `GET /api/reports/templates` | `templates` | Workspace member |
| `POST /api/reports/history` | `history` | Workspace member |
| `POST /api/reports` | `create` | Workspace member |
| `POST /api/reports/{identity}/preview` | `preview` | Workspace member |
| `POST /api/reports/{identity}/review` | `review` | Workspace member |
| `POST /api/reports/{identity}/export/{kind}` | `export` | Workspace member |

## Boundary findings

| ID | Severity | Component and condition | Impact | Mitigation and evidence | Status |
| --- | --- | --- | --- | --- | --- |
| K-01 | High for shared deployment | The baseline app binds all handlers to one corpus and accepts a client-selected set of papers. Direct document, rendered image, job and discovery routes resolve IDs inside that corpus. | Shared deployment would expose unrelated records and mutations to callers who can reach the service. | Keep trusted mode on loopback. Dispatch authenticated requests only after checking membership and select a separate corpus before touching identifiers. | Deterministically verified in authenticated fixtures and Chromium |
| K-02 | High for shared deployment | Baseline requests have host and optional origin validation. Sessions and login throttling are absent. | Host validation supplies no user identity. Cookie-authenticated mutation requires independent CSRF enforcement. | Add explicit authenticated mode, operator provisioning, bounded password verification, server-side sessions and CSRF controls. | Deterministically verified in authenticated fixtures and Chromium |
| K-03 | High for shared deployment | Background records carry document fingerprints and scoped steps. Baseline records lack an authenticated actor and approval identity. | A permission revocation cannot currently stop an outstanding job or prevent fresh use of an old approval. | Bind the queue to its workspace database, persist the actor and approver, and check membership at restart and before operation boundaries. | Deterministically verified for queued execution, revocation and owner approval |
| K-04 | High for shared deployment | FTS term statistics, fingerprint lookups, embeddings, discovery responses and usage reservations share the application database. | A shared corpus would mix private data and deduplication behavior. | Use a separate SQLite database and provider instances per workspace. Keep provider profiles and usage accounting partitioned. | Deterministically verified for independent hashes, cache, vector and usage state |
| K-05 | Medium | The PDF parser and page renderer have subprocess time, size and resource limits. They run with the application user's privileges. | Resource limits reduce malicious PDF impact. A native-code compromise could still reach files available to the application user. | Keep disposable fixtures for tests, preserve subprocess limits, and validate filesystem and network confinement during final hardening. | Partially mitigated |
| K-06 | Medium | Discovery takes normalized identifiers and fixed provider destinations with redirect and response checks. Provider response fields and paper contents remain untrusted inputs. | Provider outages or malformed content can interrupt an operation. Destination and output defenses need negative testing as providers evolve. | Retain fixed destinations, typed schemas, provenance verification, URL validation and transport boundary tests. | Fixture verified in earlier milestones and pending final review |
| K-07 | Medium | Existing reports scope source lookups and suppress stale output. Export attachments contain selected research text. | Access to the local service grants access to selected exports. Downloads remain under the researcher's control. | Authorize before report lookup, retain HTML and formula escaping, and exercise export scope and erasure in both modes. | Fixture verified for scope, source rendering and export access |
| K-08 | Medium | The source tree contains a legacy vector database. Its contents are outside supported V2 storage. | Tracked research material could require redistribution review. | Examine aggregate metadata without displaying stored documents. Keep sources out of new commits and preserve history pending explicit remediation approval. | Data-bearing artifacts confirmed. Redistribution clearance open. |

The prior package advisory scan found no known findings in the Python lockfiles. It did not cover OS packages, native parser behavior, deployment configuration or user authorization.

## Security design references

- [OWASP Password Storage Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html)
- [OWASP Session Management Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html)
- [OWASP Cross-Site Request Forgery Prevention Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html)

## Authenticated-mode evidence

The K2–K4 tests exercise absent and expired sessions, fixation prevention on login, wrong credentials, throttling, CSRF and HTTPS requirements, malformed login-body redaction, independent tenant access in both directions, duplicate fingerprints and separate vector and usage state, adopted citation and workflow history, revalidated queued work and approval, and blocked exports and mutations using unrelated identifiers. Chromium renders the actual source through the authenticated path, then verifies access after logout and as a second account. See [commands and results](VALIDATION_LOG.md).

The process and its operating-system account can read all workspace databases. Filesystem compromise, backup disclosure, external TLS proxy configuration and native parser confinement remain separate operational boundaries. Signed-in members have collaborative write access, including deletion within their workspace. Revocation stops new requests and checks pending jobs before execution and replay. An external request already sent cannot be recalled. Authenticated deployment uses a dedicated private origin and explicit TLS proxy trust.

## Final PDF worker review

| Finding | Mitigation and evidence | Status |
| --- | --- | --- |
| K-05a. Native PDF process could read adjacent corpus files or initiate network requests | The worker now loads trusted runtime code, initializes its serializer, sets no-new-privileges, and enters a Landlock ABI 4 domain and libseccomp filter before reading document bytes. The filesystem rule handles reads, writes, creation, removal, execution and truncation. Seccomp denies socket creation, subprocess and thread creation, program execution, interprocess memory access and signal-related calls. An offline worker test proves read, write, UDP and Unix socket denial. | Verified on Linux x86-64 and the tested Docker image. Arm64 and additional kernel/container policies remain unverified. |
| K-05b. Large input could stall after a subprocess polling timeout | Anonymous temporary-file input replaces the partially written pipe. The parent still applies cancellation and wall-clock deadlines. Worker limits bound CPU, memory, open files, output size and core dumps. Tests cover over-limit page counts, a 256 KiB embedded fixture payload, recovery, and highlighted PNG rendering. | Verified against fixtures and three publisher PDFs. |
| K-05c. Container process retained default capabilities and a writable root | Compose drops all Linux capabilities and uses a read-only root, bounded no-exec temporary storage, a private data volume, and no-new-privileges. | Verified on the fresh disposable configuration. |

The confinement allowlist contains no file directories in default native mode. Optional OCR would receive read-only access to its configured language-data directory. OCR compatibility under the new restrictions remains unverified. The syscall policy blocks specific operations. Kernel bugs, inherited descriptors, metadata access outside Landlock's handled file operations, and remaining same-user process interactions remain part of the residual risk. Document-size, page-count and geometry budgets are resource controls. No test in this milestone establishes exploit resistance against every malformed document.

The authenticated route inventory remains current. This slice adds no public resource endpoint. Backup and restore are operator CLI commands requiring local access to the private corpus or registry files. The application serves only packaged static assets and data from the authorized workspace. The deployed reverse proxy still requires independent review with the real trusted peer addresses and TLS configuration. [Linux kernel Landlock documentation](https://docs.kernel.org/userspace-api/landlock.html)

## Recovery and proxy acceptance follow-up

An offline restore test copied two authenticated workspaces and interrupted the copy after both SQLite files had been written. The operator's interrupt now removes the incomplete destination. Retrying restored workspace memberships, both cited papers and a stored cited report. Old sessions were revoked and cross-workspace citation access remained denied. Each restored corpus passed full SQLite integrity and foreign-key checks. Hard process termination and actual production filesystem recovery require separate validation.

The optional browser fixture flag `--tls-proxy` adds a disposable local HTTPS terminator with a private HTTP backend. It checks that the backend rejects the forwarded HTTPS scheme from an untrusted loopback peer, then exercises normal authenticated workspace upload, citation navigation, membership, CSRF-protected requests and logout through the trusted proxy. The configured production proxy, certificates, backend network boundary and host/container OS advisories remain outside this disposable check.
