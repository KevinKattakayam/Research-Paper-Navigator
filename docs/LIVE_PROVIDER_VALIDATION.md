# Opt-in provider contract validation

Ordinary tests use fixtures and mocked transports. Run this module only after explicit approval for the provider, test scope and spending limits. Keep credentials in the protected backend environment. Use a dedicated provider project with server-side quotas when available. The runner generates a disposable PDF fixture and ignores workspace databases.

## Inference

The inference runner uses OpenAI. Set `RPN_OPENAI_API_KEY` and `RPN_EMBEDDING_MODEL` for embeddings. Set `RPN_RESEARCH_OPENAI_API_KEY` and `RPN_RESEARCH_MODEL` for structured research operations. Configure `RPN_RESEARCH_VERIFIER_MODEL` if verification uses a different model. Set the per-million token rates and daily and workflow limits documented in [.env.example](../.env.example). Use a research rate ceiling that covers both research models if they differ. Confirm the selected model prices before approving a run. [OpenAI API pricing](https://openai.com/api/pricing/)

The example caps the reservation at 20,000 microdollars (USD 0.02) across at most six requests. The authorized cost limit depends on the selected models and configured rate ceilings. Redirect standard output to a local JSON file to retain the bounded validation record.

With approved settings for embeddings, answer generation and semantic verification, use:

```bash
timeout 120 .venv/bin/python -m evaluation.live_contracts inference --allow-live \
  --requests 6 --tokens 30000 --output-tokens 6000 --microusd 20000
```

The numbers are example ceilings, separate from current provider pricing. The transport guard counts each attempt before sending it, including retries. It enforces combined token, output token and spending limits using a conservative serialized-request estimate and the operator-configured rates. The provider project governs actual billing. The runner uses the application's network timeouts, response-size limits, structured output decoder and citation revalidation. It records bounded task outcomes and reported usage and omits response text, keys and source content. Treat the result as transport and contract evidence. Scientific accuracy requires independent evaluation.

The contract checks cover embeddings, cited Q&A, structured claim extraction, separate semantic assessment, query refinement and reranking. Verify that the chosen models support the respective API and strict schemas. Empty or rejected output, budget exhaustion, refusals and invalid application references can make an individual check fail. [OpenAI embeddings](https://developers.openai.com/api/reference/resources/embeddings/methods/create), [Responses contract](https://developers.openai.com/api/reference/resources/responses/methods/create), [Structured outputs](https://developers.openai.com/api/docs/guides/structured-outputs)

## Gemini cloud workspace (separate adapter)

The existing staging adapter uses `gemini-3.1-flash-lite` for structured cited answers and `gemini-embedding-2` at 768 dimensions for external document/query embeddings. The key is server-only. Current source prefers `RPN_STAGING_GEMINI_KEY` and accepts the already-provisioned Render name `GEMINI_API_KEY` as a fallback. Staging must also have `RPN_CLOUD_GEMINI_FREE_CONFIRMED=1` and a bounded `RPN_STAGING_GEMINI_TEST_USER_IDS` list before the provider is constructed. The app sends no Gemini traffic when the free-tier confirmation is absent. Migration 020 is installed on the existing Supabase project.

The internal durable reservation currently caps the entire deployment at 2 calls per rolling 60 seconds, 12 calls per day, and 120,000 reserved units per day; each account is capped at 4 daily calls and 48,000 units. A hybrid turn may use one embedding request and one generation request. Search-embedding excerpts are limited to six passages, 1,200 bytes each, and a 16,000-byte total serialized request; generation output is capped at 512 tokens. The exact reservation implementation is in proposal `202612030018_cloud_ai_hybrid_budget.sql`. The capability is disabled until the key and explicit free-tier confirmation are present; these are application ceilings, not Google's quota guarantee.

Current Google documentation lists the Standard free-tier input/output prices for Gemini 3.1 Flash-Lite and text input for Gemini Embedding 2 as free of charge. That is not a zero-risk privacy mode: Google's unpaid-service terms allow submitted content and generated responses to be used to improve products, and human reviewers may read/process them. The UI therefore restricts processing to explicitly selected, server-verified citations and warns users to send only public, non-confidential material. Never transmit sensitive, confidential, personal, unpublished, or restricted-redistribution content. Google also states that API clients offered to users in the EEA, Switzerland, or UK may use only Paid Services; the current zero-cost public deployment has no verified region restriction and must not advertise Gemini globally until that contract boundary is implemented or otherwise cleared. Quotas, model availability, pricing, regions, and terms must be checked again before live testing. [Gemini pricing and model capability](https://ai.google.dev/gemini-api/docs/pricing), [Gemini Embedding 2 contract](https://ai.google.dev/gemini-api/docs/embeddings), [Gemini terms and region restriction](https://ai.google.dev/gemini-api/terms)

The existing opt-in runner `python -m evaluation.cloud_gemini_acceptance` uses generated public test text and has a fixed three-request profile. It requires explicit confirmation that the project is eligible, billing is disabled, and no sensitive data will be sent; it prompts for a key without echo and records only bounded outcomes. Do not run it without the owner's explicit live-request authorization. It validates only the tested embedding/answer contract; it is not representative scientific evaluation.

## Public metadata

For each provider, pass the DOI of a known record from that provider. The runner uses a fixed public search and verifies two result pages and a DOI lookup under one transport cap.

```bash
timeout 90 .venv/bin/python -m evaluation.live_contracts crossref --allow-live --requests 4 --doi "$CROSSREF_TEST_DOI"
timeout 90 .venv/bin/python -m evaluation.live_contracts arxiv --allow-live --requests 4 --doi "$ARXIV_TEST_DOI"
```

For arXiv, pass `--authorized-arxiv-pdf VERSIONED_ID` only after verifying that download and use of the matching paper are permitted. The optional check queues a validated PDF into the disposable store and clears it after the run. Existing offline fixtures exercise subsequent ingestion. The transport preserves fixed origins, provider pacing, content limits and redirect handling. [Crossref REST API](https://www.crossref.org/documentation/retrieve-metadata/rest-api), [Crossref access and rate limits](https://www.crossref.org/documentation/retrieve-metadata/rest-api/access-and-authentication), [arXiv API manual](https://info.arxiv.org/help/api/user-manual.html), [arXiv API terms](https://info.arxiv.org/help/api/tou.html)

## Current status

Mock transport tests verify explicit activation, shared request and token limits, configured spending checks, citation resolution and output redaction. The owner reported that the separate three-call Gemini fixture passed. Hosted inference, the OpenAI profiles and academic-provider checks remain unverified.

## One-call embeddings smoke

This profile needs only the embedding variables in the backend environment. It uses one generated input and accepts one authorized attempt, with zero output tokens. Fill in your approved token and microdollar limits based on the configured model's verified rate before running. No cost estimate is available without a selected model and rate.

```bash
timeout 60 .venv/bin/python -m evaluation.live_contracts inference \
  --profile embeddings-smoke --allow-live --requests 1 \
  --tokens "$APPROVED_TOKEN_CAP" --microusd "$APPROVED_MICROUSD_CAP"
```

For wider capability coverage, use the six-call command above with `--profile full-contract`. It still uses generated evidence. Representative evaluation requires a separately licensed corpus, frozen judgments and explicitly authorized experiment budgets. The normal test suite mocks both transport paths and records no real spending.

## Sign-off configuration

| Capability | Backend profile |
| --- | --- |
| Embedding smoke and full-contract embeddings | `RPN_EMBEDDING_PROVIDER=openai`, `RPN_OPENAI_API_KEY`, `RPN_EMBEDDING_MODEL`, and optional `RPN_EMBEDDING_REVISION`. Set `RPN_EMBEDDING_PRICE_MICROUSD_PER_MILLION`, `RPN_EMBEDDING_DAILY_MICROUSD`, `RPN_EMBEDDING_WORKFLOW_MICROUSD`, and `RPN_EMBEDDING_DAILY_REQUESTS`. |
| Answering, claim extraction, query refinement and passage reranking | `RPN_RESEARCH_OPENAI_API_KEY` and `RPN_RESEARCH_MODEL`. Reranking uses the same structured Responses capability. Set `RPN_RESEARCH_INPUT_MICROUSD_PER_MILLION`, `RPN_RESEARCH_OUTPUT_MICROUSD_PER_MILLION`, `RPN_RESEARCH_DAILY_MICROUSD`, `RPN_RESEARCH_WORKFLOW_MICROUSD`, and `RPN_RESEARCH_DAILY_REQUESTS`. |
| Semantic verification in full-contract | Also configure `RPN_RESEARCH_VERIFIER_MODEL`. The research rates must cover the verifier. |

The documented example commands request one embedding attempt and six full-contract attempts respectively. The hard runner ceilings are eight attempts, 40,000 combined reserved tokens and 50,000 reserved microdollars. Use `umask 077` and append `> "$PRIVATE_OUTPUT_DIR/openai-contract.json"` to the authorized command for a private validation record of checks, usage and accounting. No model-specific cost estimate is asserted. [OpenAI API reference](https://developers.openai.com/api/reference/resources/responses/methods/create)

### Staging trial preparation

Run `python3 -m evaluation.cloud_vector_migration` for a read-only check of proposal 020 against the existing Supabase project. The runner checks database and vector storage headroom, forced RLS, grants and migration completeness. Add `--apply` only for the approved schema rollout on the shared project. The runner pins the SQL checksum, uses transaction timeouts and repeats the checks afterward. Proposal 020 caps the consented index at 4,096 vectors across the deployment and 64 per workspace.

Confirm that the AI Studio project shows the Free tier with no billing and quota for both configured models. Run `python3 -m evaluation.cloud_gemini_acceptance` from the project environment. Type `FREE` to authorize exactly three API requests with generated text. Enter the key at the hidden prompt. The runner reports the result without printing the key or provider response.

A staged application trial requires `RPN_STAGING_GEMINI_TEST_USER_IDS` alongside a protected Gemini key and `RPN_CLOUD_GEMINI_FREE_CONFIRMED=1`. Set up to four comma-separated Supabase user UUIDs in the staging service. Admit only adult test users whose region and account are eligible for the unpaid API. Keep private, sensitive and personal material out of prompts. The staging server suppresses Gemini capability and refuses direct embedding calls for other accounts. A successful trial covers only those accounts and the generated test inputs. A public rollout requires a separate review of regional eligibility, age requirements and provider terms.


Proposal `202612030021_cloud_research_conversations.sql` is installed on Supabase after an authorized preflight. The combined 020/021 postflight verifies forced RLS, owner/session-scoped functions, service-role-only RPC grants, and passage deletion cleanup. Saved threads keep the latest 40 turns per workspace with an 8,192-turn deployment cap. On 2026-12-04 the reviewed image was deployed to the existing staging service and `RPN_CLOUD_CONVERSATIONS_ENABLED=1` was enabled there; public capabilities now report `research_conversations=true`, and anonymous history access returns 401. Render API checks of the staging service and linked groups found `RPN_STAGING_GEMINI_KEY`, `RPN_CLOUD_GEMINI_FREE_CONFIRMED`, and `RPN_STAGING_GEMINI_TEST_USER_IDS` missing. Consequently `gemini=false`; do not claim hosted inference or tester eligibility until the protected configuration is restored and authenticated acceptance passes.

The staging adapter configures `gemini-3.1-flash-lite` for generated answers and `gemini-embedding-2` for embeddings. Google's terms require API users to be at least 18 and prohibit API clients directed to or likely to be accessed by under-18s. They also require paid services for users in the EEA, Switzerland, and UK. Unpaid-service inputs may be used to improve Google products and may receive human review; do not send sensitive, confidential, or personal information. These rules constrain staging trials to eligible adult accounts and generated/public non-confidential text. A public rollout needs an independently reviewed age and region eligibility policy; an individual tester allowlist is not that policy. [Official model list](https://ai.google.dev/gemini-api/docs/models) · [Official embedding guide](https://ai.google.dev/gemini-api/docs/embeddings) · [Gemini API terms](https://ai.google.dev/gemini-api/terms)

**Render configuration audit, 2026-12-04:** the existing staging service has `GEMINI_API_KEY` and conversations enabled, but does not have the free-tier confirmation or tester allowlist; its public capability endpoint reports Gemini disabled. The production service has `GEMINI_API_KEY`, `RPN_CLOUD_GEMINI_FREE_CONFIRMED=1`, and a configured `RPN_STAGING_GEMINI_TEST_USER_IDS`, but its current account-entry image does not construct a Gemini provider and reports conversations and Gemini disabled. Variable values and account IDs were not displayed. The staging-only tester settings are therefore on the wrong service; do not treat production as AI-enabled, and do not remove or relax the staging gates. Configure eligible test identities and free-tier confirmation directly on the staging service before hosted AI acceptance. Production access for eligible users must use a separate policy and must not depend on this tester UUID list.

**Latest recheck, 2026-12-04:** staging now has the protected key, `RPN_CLOUD_GEMINI_FREE_CONFIRMED=1`, one valid tester UUID, and conversations enabled. Its latest deployment is live; anonymous capability still reports Gemini false by design, and no authenticated tester session has verified the allowlist path. Production remains Gemini-disabled, but the Render direct-variable API still reports the two staging-only gate variables there despite the owner's cleanup report. The public production image remains account-entry-only. No inference or embedding request was made.

**Production environment cleanup, 2026-12-04:** removed only `RPN_CLOUD_GEMINI_FREE_CONFIRMED` and `RPN_STAGING_GEMINI_TEST_USER_IDS` from the production service after the owner reported cleanup; a fresh read confirms both are absent and the production `GEMINI_API_KEY` remains configured. No deploy was triggered. The production account-entry image ignores Gemini configuration and continues to report Gemini/conversations disabled.

The cloud app now computes provider availability only for an active session; `research_test_users=None` means authenticated accounts, never anonymous callers. A focused test verifies anonymous false → signed-in true → sign-out false, and the staging UUID allowlist test still passes. This is a local code change only and is not present in the live staging image. It also does not implement production age/region eligibility; production still has no research provider route.
