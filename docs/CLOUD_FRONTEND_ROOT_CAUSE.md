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
