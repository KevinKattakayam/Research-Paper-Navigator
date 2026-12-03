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
| 8 | Security hardening, both modes | Risk inventory, pinned Python advisory scan and targeted adversarial tests. [Security audit](SECURITY_AUDIT.md) | Partial. OS advisories, filesystem confinement of native parsing and final deployment review remain open. |
| 9 | Browser usability and accessibility, both modes | Three Chromium workflows, narrow and wide layouts, keyboard focus, stage navigation and active-tab contrast in both themes. [Validation](VALIDATION_LOG.md) | Fixture verified in the exercised paths. A manual assistive-technology review and full accessibility audit remain open. |
| 10 | Operational reliability, both modes | Non-root Compose fresh startup and upgrade, authenticated startup, queue recovery and integrity probes. [Validation](VALIDATION_LOG.md) | Local and authenticated backup and restore verified on disposable data. Production recovery remains open. |
| 11 | Performance, both modes | Twelve generated PDFs, local HTTP workload and measured memory peaks. [Performance report](PERFORMANCE_REPORT.md) | Synthetic reference measured. Representative load and browser performance profiling remain open. |
| 12 | Repository privacy and redistribution, both modes | `python3 scripts/audit_repository_privacy.py` and read-only Chroma aggregates. [Privacy audit](REPOSITORY_PRIVACY_AUDIT.md) | Open for public release. The inherited tracked index contains source excerpts and metadata of unverified redistribution provenance. |
| 13 | External provider operation, optional in both modes | Mocked adapter and browser tests. [Validation](VALIDATION_LOG.md) | Mock-provider verified. An opt-in runner is fixture verified. Authorized live requests remain pending. |
| 14 | Representative scientific evaluation, both modes | Existing authored fixture results and published benchmark methodology. [Related work and evaluation](NOVELTY_ANALYSIS.md) | Unmeasured. Keep fixture benchmarks separate from representative performance. |
| 15 | Documentation and demonstration, both modes | Current setup and security instructions, runnable browser fixtures and an actual source-highlight screenshot. [Demonstration](DEMONSTRATION.md) | Verified for the documented fixture workflow. Public release remains subject to the privacy gate. |

## Release designations

| Designation | Decision |
| --- | --- |
| Trusted local software release candidate | Verified for private fixture demonstrations. Public redistribution and operational release validation remain open. |
| Authenticated deployment release candidate | Authentication and isolation are fixture verified. Operational recovery and independent security review remain open before production acceptance. |
| Live-provider-validated release | Opt-in runner available. Pending explicitly authorized, budgeted requests. |
| Scientifically evaluated research platform | Pending representative data, independent annotations and measured accuracy. |
