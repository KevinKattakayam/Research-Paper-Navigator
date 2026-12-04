# Authenticated cloud frontend: root cause and reconstruction

Date: 2026-12-04

## Why the staging interface still looked like the old prototype

The previous UI updates changed the styling and navigation around the existing native page, but `navigator/cloud_web.py` continued to serve `navigator/web/cloud.html` for `/workspace`. The separate local scientific application under `navigator/web/index.html` was not the deployed authenticated app. Render's cloud image script copied the old `cloud_assets/` files and did not build or include a React application. Thus a more polished landing page, a local browser test, or a passing old-shell screenshot did not replace the authenticated cloud page users actually saw.

There is a second, independent product gap: the local engine's claim graph, contradiction, gap/counterexample, complete reproducibility, typed numerical verification, synthesis, stress testing, experiments, dependency analysis, systematic reviews, durable workflows, and full report builder do not have corresponding authenticated Supabase cloud routes and workspace persistence. The prior cloud UI could not honestly expose these modules as working features. The route and feature matrix is documented in `HOSTED_RESEARCH_IMPLEMENTATION_MAP.md`.

## Changes in this candidate

- `/workspace` now serves a React 19 + TypeScript application compiled by Vite and hosted on the same origin. Existing FastAPI authentication, OAuth, CSRF, workspace-membership checks, Supabase persistence, private PDF routes, and research APIs remain in place.
- Render's image packaging script builds the frontend before assembling the image, then includes the compiled app assets.
- Asset filenames contain the build hash and the authenticated HTML response is `private, no-store`; this prevents old fixed-name JS/CSS being reused after an image change.
- The frontend is rebuilt around the existing cloud API surface: responsive dashboard and paper library; multi-file upload dialog, byte progress and ingestion polling; workspace switching/creation; source-selected conversations; page citation inspector; metadata discovery; study-reporting comparison; deterministic written-number inspection; persisted evidence reports and Markdown/JSON exports; history; preferences; and a hosted-engine availability disclosure.
- Mobile source selection is available in the conversation view. Workspace switching clears prior paper, conversation, reader and upload state before requesting the new workspace.

## Verification boundary

Local TypeScript/Vite build, cloud route tests, synthetic-API Chromium checks, and offline regression tests verify application behavior and asset packaging only. They do not establish that the candidate image is deployed, that an authenticated Render session works, or that live Gemini, uploads, embeddings or PDF citation rendering pass on staging. Those hosted checks remain separate.

Synthetic fixture screenshots are saved outside the repository in `/tmp/rpn-ui-screenshots`; they are not production screenshots and must not be represented as hosted research content.

## Live Gemini failure investigation — 2026-12-04

The reported message is consistent with two independent gaps. First, the client treated a false session capability as a generic provider outage. Gemini is constructed only when the unpaid/free-tier confirmation is enabled and the server-side key is present; an authenticated staging request is then allowed only when its Supabase identity matches the configured tester set. Second, broad natural-language questions were sent directly to full-text search; a phrase such as “main motive behind this paper” does not reliably match the paper's wording.

Read-only checks against the actual staging origin returned `/readyz` 200 and `/api/cloud/capabilities` 200. Staging reported the React desk, conversations, and ordinary-upload profile (10 MiB/24 pages), but its anonymous capabilities response did not include the newer `gemini_status` diagnostic. Its served JS/CSS were `app-C0b2YYIA.js` and `app-CKJCXjJi.css`, not the new local candidate assets. This proves a backend/frontend image mismatch. Because the request was anonymous, it does **not** establish the signed-in account's allowlist status or prove the owner-reported environment configuration is absent.

The candidate now returns non-secret gate reasons (`free_tier_not_confirmed`, `tester_allowlist_not_configured`, `provider_key_missing`, `account_not_eligible`, and `available`) and rejects opted-in requests with matching diagnostic codes instead of silently returning lexical results. The React assistant displays those reasons and keeps AI submission separate from evidence-only search. Broad objective/method/results/limitations/gap questions now try an intent-focused full-text query before the literal user wording. On a successful POST, the optimistic pending question is cleared before history refresh to avoid transient duplicate display. The paper-library reader is mounted once, the assistant status renders once, and the sidebar wordmark no longer truncates. These changes are now deployed as the staging candidate; staging reports `sign_in_required` to anonymous capability requests, confirming service-side Gemini config without exposing settings. No authenticated live Gemini request has been made by this agent.
