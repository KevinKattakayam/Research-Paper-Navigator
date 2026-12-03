# Release acceptance

This assessment covers schema 18 on `development/research-intelligence-v2`. Verification results come from authored fixtures unless an entry identifies a different method. No live inference or academic provider was contacted.

| Gate | Requirement and mode | Verification and evidence | Decision and remaining limits |
| --- | --- | --- | --- |
| 1 | Reproducible installation, both modes | Locked Python dependencies, successful Linux installs recorded in [validation](VALIDATION_LOG.md), current `python -m pip check`. | Verified for the supported Linux profile. Lockfile hash pinning remains open. |
| 2 | Startup without provider credentials, both modes | Fresh Docker startup and HTTPS Chromium with explicit account provisioning. [K validation](VALIDATION_LOG.md) | Verified. Authenticated mode requires its account registry and HTTPS configuration. |
| 3 | Supported functional workflows, both modes | Local and mocked Chromium exercise scientific modules, workflow execution and report export. Authenticated Chromium verifies sign-in and selected corpus operations. [Validation](VALIDATION_LOG.md) | Fixture verified. The authenticated browser scenario covers the common path, with broader artifact access checked through APIs. |
| 4 | Stable scientific evidence and citations, both modes | `pytest -q` covers exact source resolution, table cells, stale artifacts and source deletion. [Feature matrix](FEATURE_MATRIX.md) | Deterministically verified on fixtures. |
| 5 | Migration and persistence, both modes | Existing Docker fixture migrated from schema 17 to 18. Adoption test retains the original database and checks stable IDs, workflow checkpoints, report citations, quick check and foreign keys. [Validation](VALIDATION_LOG.md) | Fixture verified. Disposable local and authenticated restores passed. A production recovery drill remains open. |
| 6 | Authentication and authorization, authenticated | `pytest -q tests/test_workspace_security.py` and authenticated Chromium. [Security audit](SECURITY_AUDIT.md) | Fixture verified. Operator provisioning is required. |
| 7 | Workspace isolation, authenticated | Two independent corpora, two accounts, direct source and ID checks, revocation, budgets, jobs, exports and cache isolation. [Security audit](SECURITY_AUDIT.md) | Fixture verified. Independent deployment assessment remains open. |
| 8 | Security hardening, both modes | Risk inventory, pinned Python advisory scan and targeted adversarial tests. [Security audit](SECURITY_AUDIT.md) | Partial. Native PDF filesystem and socket restrictions are enforced in the tested Linux profile. OS advisories and final deployment review remain open. |
| 9 | Browser usability and accessibility, both modes | Three Chromium workflows, narrow and wide layouts, keyboard focus, stage navigation and active-tab contrast in both themes. [Validation](VALIDATION_LOG.md) | Fixture verified in the exercised paths. A manual assistive-technology review and full accessibility audit remain open. |
| 10 | Operational reliability, both modes | Non-root Compose fresh startup and upgrade, authenticated startup, queue recovery and integrity probes. [Validation](VALIDATION_LOG.md) | Local and authenticated backup and restore verified on disposable data. Production recovery remains open. |
| 11 | Performance, both modes | Twelve generated PDFs, local HTTP workload and measured memory peaks. [Performance report](PERFORMANCE_REPORT.md) | Synthetic reference and small publisher PDF/SciFact runs measured. Representative load and browser profiling remain open. |
| 12 | Repository privacy and redistribution, both modes | `python3 scripts/audit_repository_privacy.py` and read-only Chroma aggregates. [Privacy audit](REPOSITORY_PRIVACY_AUDIT.md) | Open for public release. The inherited tracked index contains source excerpts and metadata of unverified redistribution provenance. |
| 13 | External provider operation, optional in both modes | Mocked adapter and browser tests. [Validation](VALIDATION_LOG.md) | Mock-provider verified. An opt-in runner is fixture verified. Authorized live requests remain pending. |
| 14 | Representative scientific evaluation, both modes | Published SciFact development judgments and six manually checked PDF passage anchors. [Real-data evaluation](REAL_DATA_EVALUATION.md) | Deterministic retrieval measured on the evaluated sets. Semantic and scientific reasoning accuracy remain unmeasured. |
| 15 | Documentation and demonstration, both modes | Current setup and security instructions, runnable browser fixtures and an actual source-highlight screenshot. [Demonstration](DEMONSTRATION.md) | Verified for the documented fixture workflow. Public release remains subject to the privacy gate. |

## Release decisions

| Category | Decision | Evidence and remaining limits |
| --- | --- | --- |
| A. Private fixture demonstration | Verified | Three Chromium workflows and the [reproducible demonstration](DEMONSTRATION.md). |
| B. Private real-data demonstration | Verified for native PDF ingestion, retrieval and citation inspection | Three licensed articles and an independent lexical benchmark. Complex layout and table limitations remain visible. A complete real-data scientific workflow has not been exercised. [Evaluation](REAL_DATA_EVALUATION.md) |
| C. Public source-code redistribution | Blocked | Git archives omit the inherited database and figures. Git clones and history still expose material whose rights have not been verified. [Privacy audit](REPOSITORY_PRIVACY_AUDIT.md) |
| D. Trusted local deployment | Verified on supported Linux and Compose | Credential-free loopback use, fresh startup, disposable backup and restoration, and native parser confinement verified. [Validation](VALIDATION_LOG.md) |
| E. Authenticated production deployment | Pending | Authentication, workspace isolation and restoration are fixture verified. A staging TLS/proxy review, host and image security review, and production-like recovery drill remain open. [Security audit](SECURITY_AUDIT.md) |
| F. Live-provider-validated operation | Blocked pending authorization | The opt-in runner is fixture verified. No live contract or reliability result exists. [Provider validation](LIVE_PROVIDER_VALIDATION.md) |
| G. Scientifically evaluated operation | Partial | Independent SciFact document-ranking results are available. Representative evidence-span and scientific reasoning accuracy remain unmeasured. [Evaluation](REAL_DATA_EVALUATION.md) |
