# Validation log

## Baseline, December 3, 2026

| Command | Observed result |
| --- | --- |
| `git status --short --branch` and `git ls-files` | Clean initial checkout, no app entry point or tests |
| `PYTHONDONTWRITEBYTECODE=1 python3 -m streamlit run app.py` | Failed import, missing `google.protobuf`. `app.py` also absent per inventory. |
| `PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -q` | No tests, exit 5 when run independently |
| `python3 src/chunker.py` | Missing `fitz` |
| `python3 src/rag_pipeline.py` and `python3 src/crossref.py` | Missing `sentence_transformers` |
| `python3 src/prompt_chains.py` | Missing `torch`. Full model execution exceeds available RAM based on weight size. |
| `python3 -m pip check` | Ambient packages inconsistent, including Streamlit without protobuf |
| `docker compose config --quiet` | Passed with obsolete-version warning |
| `docker info --format '{{.ServerVersion}}'` | Docker socket permission denied in sandbox |
| `ollama list` | Sandbox blocked localhost socket access. Runtime inventory unknown. |
| `tesseract --list-langs` | `eng`, `osd` |
| SQLite immutable connection to `chromadb/chroma.sqlite3` | Counted stored documents and index rows without displaying private text or writing to the database |

## Local V2 foundation, December 3, 2026

| Command | Observed result |
| --- | --- |
| `/tmp/rpn-v2-clean/bin/python -m pip install --no-cache-dir --only-binary=:all: -r requirements-dev.lock` | Fresh Linux Python 3.12 environment installed exact versions. The PyMuPDF wheel is 69 MB and includes transitive CPU packages. No language-model weights were downloaded. |
| `/tmp/rpn-v2-clean/bin/python -m pip check` | No broken requirements. |
| `PYTHONDONTWRITEBYTECODE=1 /tmp/rpn-v2-clean/bin/python -m pytest -q` | 8 passed in 0.64 s. Starlette emitted one deprecation warning for its HTTPX TestClient backend. The sandboxed full test process stalled on the event loop, then passed with local socket access. No external providers were mocked or exercised. |
| `PYTHONDONTWRITEBYTECODE=1 python3 tests/browser_smoke.py --app-python /tmp/rpn-v2-env/bin/python --browser-executable /usr/bin/google-chrome --screenshot docs/workspace.png` | Passed with real Uvicorn and Chromium. Covered batch, partial failure, duplicate, unscoped/scoped search, keyboard citation, actual highlighted image, 390px viewport, explicit deletion and reload. Only synthetic inputs. |
| `PYTHONDONTWRITEBYTECODE=1 /tmp/rpn-v2-env/bin/python -m evaluation.run` | Three synthetic PDFs, seven queries. Recall@3 1.0, Precision@3 0.4, MRR 1.0, nDCG@3 1.0 across five positive cases. Precision uses a fixed denominator of 3. One query returned a non-relevant passage despite resolving its citation correctly. All seven returned citations matched the gold paper/page/quote and both negative cases returned no result. Median direct ingestion 4.538 ms, median direct search 0.253 ms in the archived run. See [raw results](BASELINE_RESULTS.json). These are fixture measurements. |
| `/tmp/rpn-v2-env/bin/pip-audit --disable-pip --no-deps -r requirements.lock` | No known vulnerabilities reported by the Python advisory service for the resolved runtime lock. OS packages, native parser hardening, and legacy requirements remain outside this scan. |
| `docker info --format '{{.ServerVersion}}'` | Docker 29.10.0 with approved daemon access. |
| `docker compose -p rpn-v2-smoke build` and `docker compose -p rpn-v2-smoke up --wait --wait-timeout 60` | Image built and health check passed. `curl --fail --silent http://127.0.0.1:8000/readyz` returned `{"status":"ready"}`. Container user UID 10001. Smoke instance stopped afterward. |
| `ollama list` | With local socket access, the CLI reported that it could not connect to the app. No local-model run was attempted. |
| `node --check navigator/web/assets/workspace.js`, `docker compose config --quiet`, `git diff --check` | Passed. |

GitHub-hosted CI, branch coverage targets, automated accessibility auditing, real-provider tests, scientific QA quality, load tests and representative benchmark runs remain unverified. The benchmark and browser fixtures are generated code, with no discovered or user papers redistributed.

## Optional OCR slice

| Command | Observed result |
| --- | --- |
| `RPN_TEST_TESSDATA=/usr/share/tesseract-ocr/5/tessdata PYTHONDONTWRITEBYTECODE=1 /tmp/rpn-v2-clean/bin/python -m pytest -q -o faulthandler_timeout=10` | 13 passed in 0.97 s with the installed English data. Verified rotated and unrotated OCR quotations, source-region geometry and highlight pixels, OCR page budget, missing language setup, disabled OCR, and schema 1 to 2 migration with stable native citations. |
| `PYTHONDONTWRITEBYTECODE=1 /tmp/rpn-v2-clean/bin/python -m pytest -q` | 11 passed, 2 skipped, with one TestClient deprecation warning. The two tests using installed OCR data require `RPN_TEST_TESSDATA`. |
| `PYTHONDONTWRITEBYTECODE=1 python3 tests/browser_smoke.py --app-python /tmp/rpn-v2-clean/bin/python --browser-executable /usr/bin/google-chrome --tessdata /usr/share/tesseract-ocr/5/tessdata` | Passed. The library indicated two OCR pages. Page 2 citation rendered and displayed the OCR verification prompt. |
| `docker compose -p rpn-v2-smoke up --build --wait --wait-timeout 60` | Rebuilt the default OCR-disabled image against the existing smoke volume and reached readiness. HTTP readiness returned `{"status":"ready"}` and the instance stopped after verification. |
| `PYTHONDONTWRITEBYTECODE=1 /tmp/rpn-v2-clean/bin/python -m evaluation.run` | Native retrieval regression reproduced the archived rank metrics and 7/7 citation integrity. Latencies varied as expected. |

The OCR suite uses synthetic, clean scans. OCR accuracy on representative research PDFs, mixed native/image pages and complex orientations remains unmeasured. OCR processing is request-bound and uses a capped render, with parser process isolation and wall-clock cancellation pending. Hosted CI and OCR-enabled Docker remain unverified.

## API-first continuation and academic structure

| Command | Observed result |
| --- | --- |
| `env -u RPN_TEST_TESSDATA -u RPN_OCR_LANGUAGE PYTHONDONTWRITEBYTECODE=1 /tmp/rpn-v2-clean/bin/python -m pytest -q` on `38ee1f0` | 11 passed, 2 skipped (OCR execution), 1 existing TestClient backend warning. The existing benchmark resolved 7/7 citations. |
| `/tmp/rpn-api-first/bin/python -m pip install --no-cache-dir --only-binary=:all: -r requirements-dev.lock` and `/tmp/rpn-api-first/bin/python -m pip check` | Fresh reduced Linux installation, no broken requirements. PyMuPDF 1.28.2 wheel 25.8 MB. Development environment 115 MiB versus 337 MiB for the previous retained environment. No inference runtimes or model artifacts in the V2 lock closure. |
| `env -u RPN_TEST_TESSDATA -u RPN_OCR_LANGUAGE PYTHONDONTWRITEBYTECODE=1 /tmp/rpn-api-first/bin/python -m pytest -q` | 15 passed, 2 skipped (OCR execution), 1 existing warning. Annotated fixture checked five headings, the section parent, repeated margins, all six cells including an empty cell, DOI and citation offsets, native equation text, continuation candidates, and exact citation/page geometry. A second fixture checked separate page grid fragments, signed/zero values, image caption geometry and a mixed image-only page with OCR off. |
| `PYTHONDONTWRITEBYTECODE=1 /usr/bin/time -f 'Peak RSS: %M KiB' /tmp/rpn-api-first/bin/python -m evaluation.run` | Same three synthetic papers and seven queries. Recall@3 1.0, Precision@3 0.4, MRR 1.0, nDCG@3 1.0 on positive cases, 7/7 exact citations, and 2/2 empty negatives. Median direct ingestion 4.506 ms and search 0.234 ms, peak whole-process RSS 70,132 KiB. [Raw fixture output](API_FIRST_BASELINE_RESULTS.json) |
| `PYTHONDONTWRITEBYTECODE=1 python3 tests/browser_smoke.py --app-python /tmp/rpn-api-first/bin/python --browser-executable /usr/bin/google-chrome` | Passed prior native browser flows plus outline navigation and actual table cells with source outline. |
| `docker compose -p rpn-v2-smoke up --build --wait --wait-timeout 75` | Pinned CPU image rebuilt, existing smoke volume migrated, readiness passed, UID 10001, service stopped afterward. |

OCR execution skipped by instruction. Historical OCR compatibility remains supported in source and migration checks, and runtime OCR behavior with the reduced wheel requires an authorized rerun. Live AI calls and representative benchmarks were not run.

## Durable ingestion and bounded PDF workers

| Command | Observed result |
| --- | --- |
| `env -u RPN_TEST_TESSDATA -u RPN_OCR_LANGUAGE PYTHONDONTWRITEBYTECODE=1 /tmp/rpn-api-first/bin/python -m pytest -q` | 20 passed in 5.87 s, 2 OCR execution tests skipped, 1 existing warning. Tested a real child timeout followed by a successful native extraction, persisted restart recovery and retry exhaustion, corrupt upload recovery, queue resource caps, coordinator ownership, and a mocked in-flight cancellation. |
| `PYTHONDONTWRITEBYTECODE=1 python3 tests/browser_smoke.py --app-python /tmp/rpn-api-first/bin/python --browser-executable /usr/bin/google-chrome` | Passed existing citation, rendering, deletion and table workflows. The new browser queue completed an upload and exposed the resulting paper in the library. |
| `docker compose -p rpn-v2-smoke up --build --wait --wait-timeout 75` | Bounded non-root CPU service migrated the existing smoke volume and reached readiness. It was stopped after verification. |

The restart test simulates a crash by persisting an already claimed job before starting a new coordinator. In-flight cancellation uses a controlled extractor double for race-free observation; subprocess wall-clock cleanup is exercised separately. OCR, provider calls and representative load tests remain outside this run.

## API-based hybrid retrieval

| Command | Observed result |
| --- | --- |
| `env -u RPN_TEST_TESSDATA -u RPN_OCR_LANGUAGE -u RPN_EMBEDDING_MODEL -u RPN_OPENAI_API_KEY PYTHONDONTWRITEBYTECODE=1 /tmp/rpn-api-first/bin/python -m pytest -q` | 26 passed, 2 OCR execution tests skipped, 1 existing warning. Exercises immutable source citations, scoped passage indexing, opt-in, persistent vectors, no-key fallback, request construction, deletion cleanup, provider rate-limit and cooldown, malformed vectors, and pre-request budget reservations with a mocked transport. |
| `PYTHONDONTWRITEBYTECODE=1 python3 tests/browser_smoke.py --app-python /tmp/rpn-api-first/bin/python --browser-executable /usr/bin/google-chrome` | Passed credential-free native workflows, including the provider configuration-required state. |
| `PYTHONDONTWRITEBYTECODE=1 python3 tests/browser_smoke.py --app-python /tmp/rpn-api-first/bin/python --browser-executable /usr/bin/google-chrome --mock-provider` | Passed explicit consent, selected-paper indexing, semantic query and native source highlight through mocked transport. |
| `env -u RPN_EMBEDDING_MODEL -u RPN_OPENAI_API_KEY docker compose -p rpn-v2-smoke up --build --wait --wait-timeout 75` | Rebuilt, migrated the smoke volume to schema 5, returned healthy readiness and `configuration_required` from retrieval status, then stopped. |
| `/tmp/rpn-v2-env/bin/pip-audit --disable-pip --no-deps -r requirements.lock` | No known Python advisory findings for the current reduced lock. Native libraries and container OS packages were outside scope. |
| `PYTHONDONTWRITEBYTECODE=1 /usr/bin/time -f 'Peak RSS: %M KiB' /tmp/rpn-api-first/bin/python -m evaluation.hybrid_fixture` | A–D replayed the same 3 synthetic PDFs and 7 queries, peak process RSS 71,828 KiB. All profiles returned full Recall@5 and Recall@10 on five relevant cases. Baseline/lexical MRR 1.0 and nDCG@10 1.0, dense MRR 0.7667 and nDCG@10 0.8262, and hybrid MRR 0.9 and nDCG@10 0.9262. Baseline/lexical abstained on 2/2 negatives. Dense and hybrid each returned a match for one negative. Medians were 0.386/0.393/6.220/1.503 ms in order, with hybrid reusing query vectors from the dense run. These timings omit any real provider latency. See [raw results](HYBRID_FIXTURE_RESULTS.json). |

OpenAI contract details came from the official embedding reference. No model was downloaded or executed locally. No external model was called. Reranking, section-aware expansion, representative evaluation, and evidence-grounded generation were not tested in this milestone. [Official embedding reference](https://developers.openai.com/api/reference/resources/embeddings/methods/create)

## Scientific continuation and Milestone A

| Command | Observed result |
| --- | --- |
| `env -u RPN_TEST_TESSDATA -u RPN_OCR_LANGUAGE -u RPN_EMBEDDING_MODEL -u RPN_OPENAI_API_KEY PYTHONDONTWRITEBYTECODE=1 /tmp/rpn-api-first/bin/python -m pytest -q` on `054c37b` | Clean source tree at the reported five commits. 26 passed, 2 OCR skips, existing TestClient warning. A–D synthetic workflow reproduced with fixture embeddings. |
| `env -u RPN_OCR_LANGUAGE -u RPN_TEST_TESSDATA -u RPN_RESEARCH_MODEL -u RPN_EMBEDDING_MODEL PYTHONDONTWRITEBYTECODE=1 /tmp/rpn-api-first/bin/python -m pytest -q` | 29 passed, 2 OCR skips, 1 existing warning. New cases cover heading-instance boundaries, document and metadata scoping, exact context citations, topical abstention, cross-paper balancing, provider opt-in, malformed reranking and request accounting. |
| `PYTHONDONTWRITEBYTECODE=1 /tmp/rpn-api-first/bin/python -m evaluation.research_retrieval` | Synthetic 3-paper, 7-query, 6-profile replay. A/B/C/D/E/F MRR 1.0/0.7667/0.9/0.9/0.7667/1.0 and negative abstentions 2/1/1/1/1/2 of 2. Mocked API requests 0/5/5/5/11/0. Separate section expansion is logged outside ranked matches. E deliberately reverses candidates to exercise the regression path. Whole-process peak RSS 72,548 KiB. [Raw replay](RESEARCH_RETRIEVAL_FIXTURE.json) |
| `PYTHONDONTWRITEBYTECODE=1 python3 tests/browser_smoke.py --app-python /tmp/rpn-api-first/bin/python --browser-executable /usr/bin/google-chrome` | Passed credential-free flows, including context expansion and stage trace. |
| `env -u RPN_RESEARCH_MODEL -u RPN_RESEARCH_OPENAI_API_KEY -u RPN_EMBEDDING_MODEL -u RPN_OPENAI_API_KEY docker compose -p rpn-v2-smoke up --build --wait --wait-timeout 75` | Credential-free CPU service healthy. Smoke instance stopped. |

Official [Scale and licensing documentation for QASPER](https://huggingface.co/datasets/allenai/qasper) identifies CC BY 4.0 dataset licensing. [SciFact](https://github.com/allenai/scifact) provides claim labels and abstract rationale positions. The evaluation CLI accepts separately ingested PDFs and a JSON Lines manifest with paper IDs and reviewed passage qrels. External datasets were not downloaded, mapped or redistributed in this milestone. Live model effectiveness, given provider latency, and research accuracy are unmeasured. [OpenAI Responses contract](https://developers.openai.com/api/reference/resources/responses/methods/create)

## Milestone B — grounded question answering

| Command | Observed result |
| --- | --- |
| `env -u RPN_OCR_LANGUAGE -u RPN_TEST_TESSDATA -u RPN_RESEARCH_MODEL -u RPN_RESEARCH_OPENAI_API_KEY -u RPN_EMBEDDING_MODEL PYTHONDONTWRITEBYTECODE=1 /tmp/rpn-api-first/bin/python -m pytest -q` | 43 passed (8.53 s), 2 OCR skips, 1 existing warning. Mocked cases rejected fabricated citation IDs, mismatched paper and page IDs, cross-scope evidence, altered quotes, unsupported numerical values, unauthorized model tool actions, timeout, malformed objects and out-of-budget token usage. A distinct mock verifier withheld contradicted claims and labeled support judgments. |
| `PYTHONDONTWRITEBYTECODE=1 python3 tests/browser_smoke.py --app-python /tmp/rpn-api-first/bin/python --browser-executable /usr/bin/google-chrome --mock-provider` | Passed consented mock drafting, quote-only output and claim-level click-through, alongside earlier workspace checks. |
| `PYTHONDONTWRITEBYTECODE=1 python3 tests/browser_smoke.py --app-python /tmp/rpn-api-first/bin/python --browser-executable /usr/bin/google-chrome` | Passed credential-free candidate evidence and abstention. |
| `env -u RPN_RESEARCH_MODEL -u RPN_RESEARCH_VERIFIER_MODEL -u RPN_RESEARCH_OPENAI_API_KEY -u RPN_EMBEDDING_MODEL -u RPN_OPENAI_API_KEY docker compose -p rpn-v2-smoke up --build --wait --wait-timeout 75` | CPU service healthy. Research status returned `configuration_required`. Smoke instance stopped. |

Tests use synthetic sources and mocked API contracts. OCR, live model quality, independent scientific entailment evaluation, arithmetic, and representative accuracy are unmeasured.

## Milestone C — claim-evidence graph

| Command | Observed result |
| --- | --- |
| `env -u RPN_OCR_LANGUAGE -u RPN_TEST_TESSDATA -u RPN_RESEARCH_MODEL -u RPN_RESEARCH_OPENAI_API_KEY -u RPN_EMBEDDING_MODEL -u RPN_OPENAI_API_KEY PYTHONDONTWRITEBYTECODE=1 /tmp/rpn-api-first/bin/python -m pytest -q` | 46 passed in 9.32 s, 2 OCR skips, 1 existing warning. Mocked extraction, exact context validation, idempotent candidate IDs, scoped graph queries, separate review history, relation ownership, deletion and version 5 to 6 migration verified. |
| `PYTHONDONTWRITEBYTECODE=1 python3 tests/browser_smoke.py --app-python /tmp/rpn-api-first/bin/python --browser-executable /usr/bin/google-chrome --mock-provider` | First run exposed an ambiguous test locator when a passage appeared both as a ranked excerpt and an extraction selection. After scoping the locator, passed extraction from uploaded PDF evidence, review, exact source click-through, and existing browser flows. |
| `PYTHONDONTWRITEBYTECODE=1 python3 tests/browser_smoke.py --app-python /tmp/rpn-api-first/bin/python --browser-executable /usr/bin/google-chrome` | Passed credential-free evidence and existing workflow regression. |
| `env -u RPN_RESEARCH_MODEL -u RPN_RESEARCH_OPENAI_API_KEY -u RPN_EMBEDDING_MODEL -u RPN_OPENAI_API_KEY docker compose -p rpn-v2-smoke up --build --wait --wait-timeout 75` | CPU smoke deployment migrated the previous volume to schema 6 and reached readiness. Smoke instance stopped. |

Provider tests are synthetic and use no credentials or live inference. The graph preserves extraction provenance and supports researcher-authored relationships. Live extraction, automatic context-aware contradiction classification, representative scientific accuracy and multi-tenant security are still open.

## Milestone D — scientific comparison

| Command | Observed result |
| --- | --- |
| `env -u RPN_OCR_LANGUAGE -u RPN_TEST_TESSDATA -u RPN_RESEARCH_MODEL -u RPN_RESEARCH_OPENAI_API_KEY -u RPN_EMBEDDING_MODEL -u RPN_OPENAI_API_KEY PYTHONDONTWRITEBYTECODE=1 /tmp/rpn-api-first/bin/python -m pytest -q` on `407f487` | Clean checkout at the reported commits. Baseline 46 passed, 2 OCR execution skips, 1 existing TestClient deprecation warning. |
| Same command after integration | 62 passed, 2 skips, 1 warning. Checks include context incompatibility, missing methodological disclosures, exact percentage-point arithmetic, OCR uncertainty, mocked semantic evidence validation, numeric overreach, review history, scope restrictions and cascading deletion. |
| `PYTHONDONTWRITEBYTECODE=1 /tmp/rpn-api-first/bin/python -m evaluation.comparison_fixture` | Eight authored comparison cases. Context-free rule matched 1 of 8 (macro-F1 0.1429); context gate matched 7 of 8 (macro-F1 0.8095) and abstained on the direct semantic contradiction. Cases exercise the gate by design. [Raw results](COMPARISON_FIXTURE_RESULTS.json) |
| `PYTHONDONTWRITEBYTECODE=1 python3 tests/browser_smoke.py --app-python /tmp/rpn-api-first/bin/python --browser-executable /usr/bin/google-chrome` with and without `--mock-provider` | Both passed. Mocked workflow imported claims, ran a source-scoped comparison, reviewed it, and reopened it from history. |
| `env -u RPN_RESEARCH_MODEL -u RPN_RESEARCH_OPENAI_API_KEY -u RPN_EMBEDDING_MODEL -u RPN_OPENAI_API_KEY docker compose -p rpn-v2-smoke up --build --wait --wait-timeout 75` | CPU deployment migrated the existing smoke volume and returned healthy readiness. Smoke service stopped. |

No live inference or local OCR ran. The deterministic comparison gate uses literal disclosed context and does not establish significance. Live semantic performance and research accuracy remain unmeasured.

## Milestone E — academic discovery

| Command | Observed result |
| --- | --- |
| `env -u RPN_DISCOVERY_ENABLED -u RPN_DISCOVERY_CONTACT -u RPN_OCR_LANGUAGE -u RPN_TEST_TESSDATA -u RPN_RESEARCH_MODEL -u RPN_RESEARCH_OPENAI_API_KEY -u RPN_EMBEDDING_MODEL -u RPN_OPENAI_API_KEY PYTHONDONTWRITEBYTECODE=1 /tmp/rpn-api-first/bin/python -m pytest -q` | 68 passed in 11.54 s, 2 OCR skips, 1 existing TestClient warning. Includes mocked provider pagination and metadata, conservative title matching, DOI merge, cache, consent, rate-limited partial responses, response limits, redirect and private-network rejection, and imported-byte deduplication. |
| `PYTHONDONTWRITEBYTECODE=1 python3 tests/browser_smoke.py --app-python /tmp/rpn-api-first/bin/python --browser-executable /usr/bin/google-chrome` with and without `--mock-provider` | Both passed after disambiguating a test locator for the new discovery form. Mocked workflow searched, saved a strategy, and queued a public preprint. Credential-free browser showed the disabled discovery state. |
| `env -u RPN_DISCOVERY_ENABLED -u RPN_RESEARCH_MODEL -u RPN_RESEARCH_OPENAI_API_KEY -u RPN_EMBEDDING_MODEL -u RPN_OPENAI_API_KEY docker compose -p rpn-v2-smoke up --build --wait --wait-timeout 75` | CPU deployment migrated the existing smoke volume to schema 8, returned readiness and a disabled discovery configuration, and stopped. |

Discovery providers were verified against official contracts and local transport fixtures. Public-provider app requests and real PDF downloads were not executed in this milestone. Legacy arXiv identifiers, explicit open-license resolution, forward-citing-paper enumeration, and additional providers remain open.

## Milestone F — counterexample-aware research gaps

| Command | Observed result |
| --- | --- |
| `env -u RPN_DISCOVERY_ENABLED -u RPN_DISCOVERY_CONTACT -u RPN_OCR_LANGUAGE -u RPN_TEST_TESSDATA -u RPN_RESEARCH_MODEL -u RPN_RESEARCH_OPENAI_API_KEY -u RPN_EMBEDDING_MODEL -u RPN_OPENAI_API_KEY PYTHONDONTWRITEBYTECODE=1 timeout 85 /tmp/rpn-api-first/bin/python -m pytest -q` | The restricted invocation timed out before reporting results. The approved rerun passed 71 tests in 13.46 s, with 2 intentional OCR execution skips and 1 existing TestClient deprecation warning. Tests cover partial discovery, selected and provenance-matched citations, rejected source claims, revision and deletion. |
| `PYTHONDONTWRITEBYTECODE=1 /tmp/rpn-api-first/bin/python -m evaluation.gap_revision` | Seven authored audit states. Candidate-only limitations replay matched 1 of 7 expected states, and the challenge revision policy matched 7 of 7. The raw output reproduced byte-for-byte with `cmp`. [Raw results](GAP_REVISION_FIXTURE_RESULTS.json) |
| `PYTHONDONTWRITEBYTECODE=1 python3 tests/browser_smoke.py --app-python /tmp/rpn-api-first/bin/python --browser-executable /usr/bin/google-chrome` with and without `--mock-provider` | Both passed on final source. The mocked flow generated a source-linked hypothesis, previewed and authorized the challenge, screened a candidate and downloaded the scoped JSON export. |
| `env -u RPN_DISCOVERY_ENABLED -u RPN_RESEARCH_MODEL -u RPN_RESEARCH_OPENAI_API_KEY -u RPN_EMBEDDING_MODEL -u RPN_OPENAI_API_KEY docker compose -p rpn-v2-smoke up --build --wait --wait-timeout 75` | The existing smoke volume reached schema 9. Final rebuild returned `{"status":"ready"}` at `/readyz` and reported `PRAGMA user_version=9`. The smoke service was stopped. |
| `git diff --check` and `node --check navigator/web/assets/research-gaps.js` | Passed. |

No local inference, local OCR, live inference or live discovery requests ran. Counterexample recall, false gap rates, and independent reviewer agreement remain unmeasured. Metadata and abstracts support screening, and decisive reviews require selected full-text evidence from a provenance-matched preprint.

## Milestone G — reproducibility reporting

Verified clean `ed09cfe` on `development/research-intelligence-v2` before editing. The host reported 8 logical CPUs, about 3.3 GiB available RAM and 51 GiB available in the workspace.

| Command | Observed result |
| --- | --- |
| `env -u RPN_DISCOVERY_ENABLED -u RPN_DISCOVERY_CONTACT -u RPN_OCR_LANGUAGE -u RPN_TEST_TESSDATA -u RPN_RESEARCH_MODEL -u RPN_RESEARCH_OPENAI_API_KEY -u RPN_EMBEDDING_MODEL -u RPN_OPENAI_API_KEY PYTHONDONTWRITEBYTECODE=1 timeout 85 /tmp/rpn-api-first/bin/python -m pytest -q` | Approved baseline passed 71 tests in 13.60 s. Milestone rerun passed 74 in 13.19 s, including scoped evidence, all five assessment states, weighting, applicability, correction history, claim staleness, deletion, restart, and schema 5 and 9 upgrades. Both runs intentionally skipped two OCR tests and emitted the existing Starlette TestClient deprecation warning. |
| `env -u RPN_TEST_TESSDATA -u RPN_OCR_LANGUAGE PYTHONDONTWRITEBYTECODE=1 timeout 20 /tmp/rpn-api-first/bin/python -m pytest -xvv -o faulthandler_timeout=8` | Restricted diagnostic reproduced exit 124. Stack dump stopped at Starlette TestClient startup in `test_offline_abstains_and_preserves_candidate_links`, awaiting AnyIO's event-loop portal. A separate restricted `socket.socketpair()` probe returned EPERM. This is consistent with the portal wake-up being constrained. The timed-out invocation yielded no valid acceptance result. Both the earlier approved rerun at F and the new approved baseline supplied successful suite results. |
| `PYTHONDONTWRITEBYTECODE=1 python3 tests/browser_smoke.py --app-python /tmp/rpn-api-first/bin/python --browser-executable /usr/bin/google-chrome` with and without `--mock-provider` | Initial attempts exposed an ambiguous test locator across the 25 dimension forms. After targeting the visible control, both passed, including rubric configuration, multi-paper comparison, source navigation, human review, history, export and removal. |
| `env -u RPN_DISCOVERY_ENABLED -u RPN_RESEARCH_MODEL -u RPN_RESEARCH_OPENAI_API_KEY -u RPN_EMBEDDING_MODEL -u RPN_OPENAI_API_KEY docker compose -p rpn-v2-smoke up --build --wait --wait-timeout 75` | Existing smoke volume migrated to schema 10. `/readyz` returned ready and `PRAGMA foreign_key_check` returned no violations. The smoke service stopped afterward. |
| `PYTHONDONTWRITEBYTECODE=1 /tmp/rpn-api-first/bin/python -m evaluation.reproducibility_fixture` | Seven generated cases, five matched the intended state and all three returned citations resolved. One topic-only match and one paraphrased-seed miss are retained in the raw results. [Raw fixture results](REPRODUCIBILITY_FIXTURE_RESULTS.json) |

The workflow made no external academic or inference requests. Local inference and OCR remained disabled. Reporting-state and extraction accuracy on representative papers are unmeasured. Dependency updates solely to silence the TestClient warning were deferred to avoid changing the validated lockfile without separate compatibility testing.

## Milestone G2 — cited scientific calculations

| Command | Observed result |
| --- | --- |
| `env -u RPN_DISCOVERY_ENABLED -u RPN_DISCOVERY_CONTACT -u RPN_OCR_LANGUAGE -u RPN_TEST_TESSDATA -u RPN_RESEARCH_MODEL -u RPN_RESEARCH_OPENAI_API_KEY -u RPN_EMBEDDING_MODEL -u RPN_OPENAI_API_KEY PYTHONDONTWRITEBYTECODE=1 timeout 85 /tmp/rpn-api-first/bin/python -m pytest -q` | 77 passed in 25.19 s, 2 intended OCR skips, 1 existing TestClient warning. Exercises unit mismatch, exact token and cell validation, zero baseline, percent versus percentage-point calculations, metric direction, rounded relative-change verification, interval transcription, incompatible studies, scope, staleness and source invalidation. |
| `PYTHONDONTWRITEBYTECODE=1 python3 tests/browser_smoke.py --app-python /tmp/rpn-api-first/bin/python --browser-executable /usr/bin/google-chrome` with and without `--mock-provider` | Initial browser runs timed out on a locator for an implicit select label. Added explicit accessible names and reran both successfully, including conversion of a native table's 1.25 seconds to 1250 milliseconds, selection of the actual cell and opening its highlighted region. |
| `env -u RPN_DISCOVERY_ENABLED -u RPN_RESEARCH_MODEL -u RPN_RESEARCH_OPENAI_API_KEY -u RPN_EMBEDDING_MODEL -u RPN_OPENAI_API_KEY docker compose -p rpn-v2-smoke up --build --wait --wait-timeout 75` | Existing smoke database reached schema 11, readiness returned ready, foreign-key check returned no violations, and the isolated smoke service stopped. |
| `/tmp/rpn-api-first/bin/python -m pytest -q tests/test_numerical.py tests/test_reproducibility.py` with the same disabled-provider environment | Final focused rerun after adding citation dependencies for claim context passed 6 tests in 3.61 s, with the existing TestClient warning. |
| `node --check navigator/web/assets/numerical.js` and `git diff --check` | Passed. |

Matched claim context still depends on the quality and completeness of the stored disclosures. Researcher-attested comparisons and units remain explicitly identified. Browser verification covers cell conversion and exact source navigation. API tests cover the cross-paper and reported-change gates. No representative scientific benchmark, local inference, local OCR or live provider request ran.

## Milestone H — multi-paper evidence matrix

| Command | Observed result |
| --- | --- |
| `env -u RPN_DISCOVERY_ENABLED -u RPN_DISCOVERY_CONTACT -u RPN_OCR_LANGUAGE -u RPN_TEST_TESSDATA -u RPN_RESEARCH_MODEL -u RPN_RESEARCH_OPENAI_API_KEY -u RPN_EMBEDDING_MODEL -u RPN_OPENAI_API_KEY PYTHONDONTWRITEBYTECODE=1 timeout 85 /tmp/rpn-api-first/bin/python -m pytest -q` | The first run found that a conflicting dataset-version string could make an unrelated paper pass a dataset identity filter. Updated the filter to prefer cited dataset and metric names. Rerun passed 78 tests in 34.60 s with 2 intentional OCR skips and the existing TestClient warning. Integration checks resolve every scientific entry citation and cover unknown cells, stale reviews, scoped calculations and gaps, source deletion and formula-safe CSV. |
| `PYTHONDONTWRITEBYTECODE=1 python3 tests/browser_smoke.py --app-python /tmp/rpn-api-first/bin/python --browser-executable /usr/bin/google-chrome` with and without `--mock-provider` | Both passed with the final matrix, configurable dimensions, dataset empty state, reporting citation navigation, CSV download and invalidation on paper removal. |
| `env -u RPN_DISCOVERY_ENABLED -u RPN_RESEARCH_MODEL -u RPN_RESEARCH_OPENAI_API_KEY -u RPN_EMBEDDING_MODEL -u RPN_OPENAI_API_KEY docker compose -p rpn-v2-smoke up --build --wait --wait-timeout 75` | Existing smoke database remained on schema 11, readiness passed and `PRAGMA foreign_key_check` returned no violations. No new migration was required. Smoke service stopped. |
| `node --check navigator/web/assets/synthesis.js` and `git diff --check` | Passed. |

The matrix samples current scoped evidence and excludes invalidated reviewed comparisons. JSON export is the displayed snapshot and CSV reads current data for the same options. Source availability, population comparability and review status remain explicit. Conclusion stress testing and later browser scenarios are pending. No live provider calls, local inference or OCR ran, and representative research accuracy remains unmeasured.

## Milestone H2 — conclusion stress testing

Verified a clean `fdd1101` baseline. The historical exit 124 and approved 71-test rerun remain separate in the Milestone G entry. The first approval request for this turn's baseline reached the review deadline without starting a process. The clean-environment retry ran successfully.

| Command | Observed result |
| --- | --- |
| `env -i PATH=/usr/bin:/bin PYTHONDONTWRITEBYTECODE=1 timeout 85 /tmp/rpn-api-first/bin/python -m pytest -q` | Baseline 78 passed in 9.48 s. Integrated 81 passed in 12.08 s, including separate directional retrieval, scope, comparison abstention, exact artifact resolution, review evidence validation, persisted revisions, stale review, deletion and consent-gated mock decomposition. Both runs skipped the two intentional OCR tests and emitted the existing TestClient warning. |
| `env -i PATH=/usr/bin:/bin PYTHONDONTWRITEBYTECODE=1 python3 tests/browser_smoke.py --app-python /tmp/rpn-api-first/bin/python --browser-executable /usr/bin/google-chrome` with and without `--mock-provider` | Both passed, including retrieval of the authored opposing benchmark passage, highlighted source navigation, human review, JSON download and deletion invalidation. |
| `env -i PATH=/usr/bin:/bin docker compose -p rpn-v2-smoke up --build --wait --wait-timeout 75` | Existing smoke volume upgraded from schema 11 to 12. Readiness passed, `PRAGMA foreign_key_check` returned no violations, and the service stopped. Schema 5 and 9 upgrade regressions also passed. |
| `env -i PATH=/usr/bin:/bin PYTHONDONTWRITEBYTECODE=1 /tmp/rpn-api-first/bin/python -m evaluation.stress_fixture` | Eight authored PDFs. The topical support lane retrieved zero of one designed counterevidence passage. The conflict lane retrieved one of one. No external calls. [Raw fixture results](STRESS_FIXTURE_RESULTS.json) |

The installed Starlette 1.10.0 TestClient warns when falling back from HTTPX2 to HTTPX 0.29.0. Upstream recommends HTTPX2. The existing API and browser suites pass with the current development lock, so the transport migration remains a separate compatibility check. [Starlette TestClient documentation](https://starlette.dev/testclient/)

No live model or academic provider calls, local inference or OCR execution ran. The directional replay measures authored candidate routing. Representative scientific and model accuracy are unmeasured.

## Milestone H3 — experiment planning

| Command | Observed result |
| --- | --- |
| `env -i PATH=/usr/bin:/bin PYTHONDONTWRITEBYTECODE=1 timeout 85 /tmp/rpn-api-first/bin/python -m pytest -q` | 83 passed in 12.31 s with the previous development environment, two intentional OCR skips and one Starlette warning. Validated reviewed-gap eligibility, abstract screening labels, scope, exact premises, revision immutability, incomplete-design rejection, researcher approval, Markdown escaping, stale gap reviews, source deletion and restart. |
| `env -i PATH=/usr/bin:/bin PYTHONDONTWRITEBYTECODE=1 python3 tests/browser_smoke.py --app-python /tmp/rpn-api-first/bin/python --browser-executable /usr/bin/google-chrome` with and without `--mock-provider` | Both passed. The credential-free workflow created, revised and exported a plan. The mock workflow also drafted from a reviewed gap and opened its highlighted source page. |
| `env -i PATH=/usr/bin:/bin docker compose -p rpn-v2-smoke up --build --wait --wait-timeout 75` | Existing smoke volume migrated from schema 12 to 13. Readiness passed, `PRAGMA foreign_key_check` returned no violations, and the service stopped. |
| `node --check navigator/web/assets/experiment.js` and `git diff --check` | Passed. |

The checklist checks documented structure and evidence presence. Research design quality, feasibility, practical access and reported assumptions require human investigation. No local AI, OCR, live inference or live academic provider ran. Only synthetic fixtures and mocked providers were used for acceptance.

### TestClient transport follow-up

A temporary HTTPX2 2.17.0 trial passed all 83 tests with two intentional OCR skips and no warning. The dev lock now pins HTTPX2 and HTTPCore2 2.17.0 and Truststore 0.10.5, using the existing locked AnyIO, h11 and IDNA versions. The application runtime lock is unchanged.

A fresh Python 3.12 virtual environment installed the updated lock with `python -m pip install --only-binary=:all: -r requirements-dev.lock`. `python -m pip check` reported no broken requirements. The clean-environment `python -m pytest -q` run passed 83 tests in 10.48 s, two OCR tests skipped, zero warnings. The original exit 124 remains a separately recorded shell timeout during TestClient startup under restricted execution.

Both Chromium workflows also passed with the clean lock via `env -i PATH=/usr/bin:/bin PYTHONDONTWRITEBYTECODE=1 python3 tests/browser_smoke.py --app-python /tmp/rpn-dev-lock-q2rFZQ/bin/python --browser-executable /usr/bin/google-chrome`, with and without `--mock-provider`.

## Milestone H4 — dependency and impact analysis

Verified clean `c820f02` on `development/research-intelligence-v2`. The earlier exit 124 and separate successful rerun remain recorded under Milestone G. This turn used the validated HTTPX2 environment with an empty inherited environment for automation. About 4 GiB RAM and 51 GiB workspace disk were available at baseline.

| Command | Observed result |
| --- | --- |
| `env -i PATH=/usr/bin:/bin PYTHONDONTWRITEBYTECODE=1 timeout 85 /tmp/rpn-dev-lock-q2rFZQ/bin/python -m pytest -q` | Baseline 83 passed in 17.65 s. Integrated suite 88 passed in 26.66 s. Final rerun after checking supersession behavior passed 88 tests in 27.18 s. Two intentional OCR skips and no warnings in both runs. Tests exercised materialized edges from native writes, transitive review changes, counterexample review, cell incarnation replacement, source revisions and FTS consistency, deletion, bounded cycles, scope, restart and citation preservation on upgrade. |
| `env -i PATH=/usr/bin:/bin PYTHONDONTWRITEBYTECODE=1 python3 tests/browser_smoke.py --app-python /tmp/rpn-dev-lock-q2rFZQ/bin/python --browser-executable /usr/bin/google-chrome` with and without `--mock-provider` | Both passed. Browser acceptance included upstream evidence tracing, report of missing sources after deletion, an experiment affected by a revised gap, and acknowledgment of the outstanding dependency event. |
| `env -i PATH=/usr/bin:/bin docker compose -p rpn-v2-smoke up --build --wait --wait-timeout 75` | A read-only probe of the named smoke volume first returned schema 13. The upgraded service returned ready on schema 14, no foreign-key violations, and `PRAGMA quick_check` returned `ok`. The smoke service stopped. The suite also verified upgrades from earlier supported fixtures. |
| `node --check navigator/web/assets/impact.js` and `git diff --check` | Passed. |

No local AI inference, local OCR, live AI or live academic-provider requests ran. Scientific accuracy remains unmeasured. H4 verification covers local corpus scope and metadata-only graph tombstones. Authenticated ownership and tenant isolation are still pending. Literature review, orchestration and report acceptance remain open, so the feature-freeze and release gates have not been reached.

## Milestone I — systematic literature review

Verified clean `8a92ef5` on `development/research-intelligence-v2`. The clean HTTPX2 environment was reused, with provider and OCR settings absent. Baseline host availability was about 4 GiB RAM and 51 GiB workspace disk.

| Command | Observed result |
| --- | --- |
| `env -i PATH=/usr/bin:/bin PYTHONDONTWRITEBYTECODE=1 timeout 85 /tmp/rpn-dev-lock-q2rFZQ/bin/python -m pytest -q` | Baseline 88 passed, two intentional OCR skips and no warnings in 26.55 s. |
| `env -i PATH=/usr/bin:/bin PYTHONDONTWRITEBYTECODE=1 timeout 100 /tmp/rpn-dev-lock-q2rFZQ/bin/python -m pytest -q` | Integrated suite passed 91 tests in 29.97 s and final rerun passed 91 in 29.24 s, with two intentional OCR skips and no warnings. Review tests cover protocol revision, duplicate reuse and cycles, recorded provider coverage, verified preprint linking with mocked discovery, stage validation, explicit confirmation, exact evidence, stale synthesis, source removal, restart and CSV escaping. |
| `env -i PATH=/usr/bin:/bin PYTHONDONTWRITEBYTECODE=1 python3 tests/browser_smoke.py --app-python /tmp/rpn-dev-lock-q2rFZQ/bin/python --browser-executable /usr/bin/google-chrome` with and without `--mock-provider` | Final credential-free and mocked-provider workflows passed. They exercised local collection, confirmed full-text screening, cited extraction and highlighting, extraction CSV, reload and deletion, plus protocol-based search with mocked coverage in the provider workflow. |
| `env -i PATH=/usr/bin:/bin docker compose --env-file /dev/null -p rpn-v2-smoke up --build --wait --wait-timeout 75` and the same with project `rpn-v2-review-fresh` | The existing volume was first probed at schema 14. Both upgraded and fresh schema 15 services reached readiness, returned `ok` from `PRAGMA quick_check` and no violations from `PRAGMA foreign_key_check`. Both services stopped. The temporary schema smoke probe found and then verified correction of SQLite constraint ordering before deployment. |
| `env -i PATH=/usr/bin:/bin timeout 100 /tmp/rpn-v2-env/bin/pip-audit --disable-pip --no-deps --progress-spinner off -r requirements-dev.lock` | No known vulnerabilities reported for pinned Python packages, including the runtime lock referenced by the development lock. The scanner recommended hash-pinning. Native libraries, container OS packages and enterprise authorization are outside the advisory check. |

Initial browser attempts exposed an ambiguous select label, an extraction-panel refresh race and an overbroad source caption selector. The interface now preserves open review panels during updates, controls have explicit accessible names, and source assertions target the actual inspector.

The review counts represent saved local and mocked observations. No live inference, live academic-provider requests, local AI inference or local OCR ran. Formal PRISMA compliance and representative scientific accuracy are unmeasured.

## Milestone J — durable research workflow execution

Verified branch `development/research-intelligence-v2` and clean baseline `3957aab`. The existing Docker smoke fixture was at schema 15. Eight CPU cores and about 51 GiB free workspace disk were available.

| Command | Observed result |
| --- | --- |
| `env -i PATH=/usr/bin:/bin PYTHONDONTWRITEBYTECODE=1 timeout 100 /tmp/rpn-dev-lock-q2rFZQ/bin/python -m pytest -q` | Baseline 91 passed, two intentional OCR skips, zero warnings in 30.64 s. |
| `env -i PATH=/usr/bin:/bin PYTHONDONTWRITEBYTECODE=1 timeout 120 /tmp/rpn-dev-lock-q2rFZQ/bin/python -m pytest -q` | 97 passed, two intentional OCR skips, zero warnings in 32.98 s. Tests cover allowlists, scope and duplicate protection, real local artifacts, stale inputs, pause, cancellation, checkpoint recovery, approval, concurrent reservations, provider failure and budget exhaustion. |
| `env -i PATH=/usr/bin:/bin PYTHONDONTWRITEBYTECODE=1 timeout 100 python3 tests/browser_smoke.py --app-python /tmp/rpn-dev-lock-q2rFZQ/bin/python --browser-executable /usr/bin/google-chrome` with and without `--mock-provider` | Both passed. The credential-free run exercised stored checkpoints, reopening a saved matrix, citation navigation, trace, unavailable configuration, cancellation and source deletion. The mocked run also verified explicit approval, query refinement and recorded usage. The first launcher attempt used the app virtualenv and exited because Playwright is installed under system Python. |
| `env -i PATH=/usr/bin:/bin docker compose --env-file /dev/null -p rpn-v2-smoke up --build --wait --wait-timeout 75` | The existing fixture volume upgraded from schema 15 to 16. The service was ready, SQLite quick check returned `ok` and the foreign-key check returned zero violations. Service stopped after verification. |
| `env -i PATH=/usr/bin:/bin docker compose --env-file /dev/null -p rpn-v2-workflow-fresh up --build --wait --wait-timeout 75` | Fresh fixture database reached schema 16 and readiness. Quick check returned `ok` and there were no foreign-key violations. Service stopped. |
| `env -i PATH=/usr/bin:/bin timeout 100 /tmp/rpn-v2-env/bin/pip-audit --disable-pip --no-deps --progress-spinner off -r requirements-dev.lock` | No known Python package advisory findings. The auditor recommended hash-pinning. |
| `node --check navigator/web/assets/workflows.js` and `git diff --check` | Passed. |

No local inference, OCR, live inference or live academic-provider requests ran. The API path validates contract behavior using a mock. Representative research accuracy and live provider reliability remain unmeasured. Local persistence is intended for one trusted researcher. Report assembly, feature freeze, and authenticated authorization remain open.

## Milestone J2 — cited report revisions and export

Started from local commit `0eb4274`. Reports consume current native artifacts, PDF excerpts and table-cell references. A workflow can build a report from a completed or partially completed run. The report surface combines deterministic output with separately labeled researcher interpretation.

| Command | Observed result |
| --- | --- |
| `env -i PATH=/usr/bin:/bin PYTHONDONTWRITEBYTECODE=1 timeout 120 /tmp/rpn-dev-lock-q2rFZQ/bin/python -m pytest -q --tb=short` | Final suite passed 99 tests in 36.95 s, with two intentional OCR skips and zero warnings. Report cases verify scoped creation, six export formats, HTML and CSV escaping, review and revisions, workflow output, citation integrity, table-cell expiration, protocol changes and source erasure. |
| `env -i PATH=/usr/bin:/bin docker compose --env-file /dev/null -p rpn-v2-smoke up --build --wait --wait-timeout 75` and the same with project `rpn-v2-report-fresh` | Existing smoke fixture upgraded from schema 16 to 17. Fresh fixture initialized at schema 17. Both reported ready, `PRAGMA quick_check` returned `ok`, and `PRAGMA foreign_key_check` returned no violations. Both services stopped. |
| `env -i PATH=/usr/bin:/bin PYTHONDONTWRITEBYTECODE=1 timeout 110 python3 tests/browser_smoke.py --app-python /tmp/rpn-dev-lock-q2rFZQ/bin/python --browser-executable /usr/bin/google-chrome` with and without `--mock-provider` | Both final runs passed. Browser acceptance exercised report creation from a saved workflow, highlighted citations, a human review, Markdown download, revision saving and source deletion. |
| `node --check navigator/web/assets/reports.js`, `node --check navigator/web/assets/impact.js`, and `git diff --check` | Passed. |

Initial tests exposed a report insert column mismatch and a name collision in workflow execution. The report writes now use named columns and workflow reporting no longer shadows the report module. A later test clarified that a corrected claim can be used by a fresh report while an artifact derived from a revised passage must be rebuilt. Chromium attempts also exposed ambiguous labels. The browser checks now target the exact search control and the researcher interpretation textbox. Each failed run is distinct from the final acceptance run.

The dependency scan from Milestone J applies to the unchanged lockfiles. No local AI inference, OCR, live inference or live academic-provider requests ran. Authenticated isolation and independent scientific evaluation remain open. The authorization inventory found one app-global database and two database-local workers, without a principal or membership check. The history audit found the already documented legacy Chroma database and binary index files, which are outside V2 deployment.

## Milestone K1 — server-side access inventory

Verified clean `4e24dce` on `development/research-intelligence-v2`. Eight CPUs, about 3.7 GiB of available system memory, and 51 GiB of free workspace disk were observed. The [route and authorization matrix](SECURITY_AUDIT.md) covers native handlers, generated files, both queues, corpus storage and provider state. The findings record the trusted local boundary before authenticated changes.

`env -i PATH=/usr/bin:/bin PYTHONDONTWRITEBYTECODE=1 timeout 120 /tmp/rpn-dev-lock-q2rFZQ/bin/python -m pytest -q` returned 99 passed, two intentional OCR skips and zero warnings in 42.32 s. Prior Chromium, Docker and advisory results are recorded under J and J2. No OCR, local models, live inference or academic-provider requests ran during the baseline rerun.

## Milestones K2–K4 — authentication and workspace isolation

Implemented explicit account provisioning and session security, workspace dispatch before native handlers, separate corpora and provider state, schema 18 actor-bound work, and operator-controlled adoption of an existing schema 17 copy. Existing research IDs were preserved. Workspace researchers share local research operations; owners authorize configured external operations.

| Command | Observed result |
| --- | --- |
| `env -i PATH=/usr/bin:/bin PYTHONDONTWRITEBYTECODE=1 timeout 140 /tmp/rpn-dev-lock-q2rFZQ/bin/python -m pytest -q --tb=short` | 104 passed, two intentional OCR skips, zero test warnings in 32.32 s. Five security tests exercise sessions, isolation, scoped mutations and exports, actor-based screening, queue revocation, external approval and local corpus adoption. |
| `env -i PATH=/usr/bin:/bin PYTHONDONTWRITEBYTECODE=1 timeout 110 python3 tests/browser_smoke.py --app-python /tmp/rpn-dev-lock-q2rFZQ/bin/python --browser-executable /usr/bin/google-chrome` with and without `--mock-provider` | Both trusted local cases passed. |
| `env -i PATH=/usr/bin:/bin PYTHONDONTWRITEBYTECODE=1 timeout 100 python3 tests/browser_workspace_security.py --app-python /tmp/rpn-dev-lock-q2rFZQ/bin/python --browser-executable /usr/bin/google-chrome` | Passed against a disposable HTTPS deployment. Chromium tested actual sign-in, shared-workspace switching, PDF upload, source highlights and cross-workspace denial after logout and account change. |
| `env -i PATH=/usr/bin:/bin docker compose --env-file /dev/null -p rpn-v2-smoke up --build --wait --wait-timeout 75` and the same with project `rpn-v2-isolation-fresh` | Existing schema 17 to 18 upgrade and fresh schema 18 startup passed. Both ran with UID 10001, returned ready and SQLite quick check `ok`, and had zero foreign-key violations. |
| `env -i PATH=/usr/bin:/bin RPN_MODE=authenticated RPN_AUTH_ROOT=/data/.rpn-auth RPN_AUTH_ORIGIN=https://navigator.example docker compose --env-file /dev/null -p rpn-v2-isolation-fresh up --build --wait --wait-timeout 75` | Fresh disposable registry and workspace reached ready. From the trusted loopback peer, a simulated forwarded HTTPS request returned 204 with a Secure session cookie. Chromium independently verified actual HTTPS. All smoke containers stopped. |
| `env -i PATH=/usr/bin:/bin PIP_NO_CACHE_DIR=1 /tmp/rpn-dev-lock-q2rFZQ/bin/python -m pip check`, asset `node --check` and `git diff --check` | Passed. An initial package-check invocation reported an unwritable cache directory. Disabling the package cache removed that warning. |

The first focused security test run tried embedding indexing without its explicit consent field and received a 422. The corrected fixtures provide consent and verify that workspace authorization still blocks unrelated or unauthorized operations. No OCR, local models, live inference or academic-provider requests ran. The credential-free fixture deployment and session boundary are verified. Full production hardening, independent security review and representative scientific evaluation remain pending.

## Milestone K5 — repository privacy

`env -i PATH=/usr/bin:/bin PYTHONDONTWRITEBYTECODE=1 timeout 45 python3 scripts/audit_repository_privacy.py` completed at `e0eb696`. It examined 469 distinct historical text blobs with zero matches for its bounded credential patterns. The legacy SQLite database contained 129 source excerpts, 129 embedding IDs and one email-shaped text metadata value. Four index files total 16,800,100 bytes. No stored value was printed. The [privacy audit](REPOSITORY_PRIVACY_AUDIT.md) records scan exclusions and the open redistribution gate. No legacy artifact or Git history was removed.

## Milestones L1–L3 — integrated research workspace

The existing modules now appear under six research stages. The paper selection and source inspector stay shared. The overview uses loaded papers and active ingestion jobs. Settings uses backend provider state, daily accounting and configured limits. The README screenshot was captured from actual Chromium execution with synthetic PDFs.

| Command | Observed result |
| --- | --- |
| `env -i PATH=/usr/bin:/bin PYTHONDONTWRITEBYTECODE=1 timeout 130 /tmp/rpn-dev-lock-q2rFZQ/bin/python -m pytest -q --tb=short` | 104 passed in 46.09 s, two intentional OCR skips, and no warnings. |
| `env -i PATH=/usr/bin:/bin PYTHONDONTWRITEBYTECODE=1 timeout 120 python3 tests/browser_smoke.py --app-python /tmp/rpn-dev-lock-q2rFZQ/bin/python --browser-executable /usr/bin/google-chrome` with and without `--mock-provider` | Both passed. The credential-free run also captured the README screenshot using `--screenshot /tmp/rpn-verified-stage-workspace.png`. Stage switching, 390, 768, 1024 and 1440 px widths, keyboard focus, duplicate IDs and active navigation contrast in both themes were checked. |
| `env -i PATH=/usr/bin:/bin PYTHONDONTWRITEBYTECODE=1 timeout 100 python3 tests/browser_workspace_security.py --app-python /tmp/rpn-dev-lock-q2rFZQ/bin/python --browser-executable /usr/bin/google-chrome` | Passed. In addition to existing security coverage, verified role-specific Settings and the workspace switch link. |
| `env -i PATH=/usr/bin:/bin timeout 100 /tmp/rpn-v2-env/bin/pip-audit --disable-pip --no-deps --progress-spinner off -r requirements-dev.lock` | No known vulnerabilities. The scanner recommended hash-pinning as before. |

An initial mocked-provider browser run selected a control before activating its stage and reached the Playwright timeout. The outer bounded command exited 143. A subsequent run found a duplicate DOM ID that blocked the discovery form. The header ID is now distinct, and the browser checks for duplicates. Authenticated testing caught an overbroad Settings selector that counted hidden panels. The final assertion is scoped to the visible Settings region. All three subsequent browser runs passed. Formal accessibility compliance and representative scientific accuracy remain unverified.

## Milestones M1–M2 — provider contracts and evaluation preparation

Reviewed the official Responses, Embeddings, Crossref and arXiv contracts and recorded the provider documentation in [live validation](LIVE_PROVIDER_VALIDATION.md). The separate runner validates explicit activation, combined budget limits at the transport boundary, evidence references and safe usage reporting. Ordinary CI uses its mocked transport tests. The local retrieval harness records corpus provenance and a frozen judgment checksum. SciFact and QASPER license details and candidate evaluation designs are recorded in [novelty analysis](NOVELTY_ANALYSIS.md).

| Command | Observed result |
| --- | --- |
| `env -i PATH=/usr/bin:/bin PYTHONDONTWRITEBYTECODE=1 timeout 135 /tmp/rpn-dev-lock-q2rFZQ/bin/python -m pytest -q --tb=short` | 108 passed, two intentional OCR skips, zero warnings in 53.62 s before adding the frozen-manifest test. |
| `env -i PATH=/usr/bin:/bin PYTHONDONTWRITEBYTECODE=1 timeout 45 /tmp/rpn-dev-lock-q2rFZQ/bin/python -m pytest -q tests/test_live_contracts.py tests/test_retrieval_manifest.py` | All 5 passed in 2.10 s. |
| `env -i PATH=/usr/bin:/bin PYTHONDONTWRITEBYTECODE=1 timeout 30 /tmp/rpn-dev-lock-q2rFZQ/bin/python -m evaluation.research_retrieval` | Seven authored judgments. All returned citations resolved in every fixture profile. BM25 and adaptive lexical resolved 7 of 7 references each. Each prescribed dense/hybrid profile resolved 11 of 11 references. |

No live inference or academic-provider request was made. Representative evaluation, paid provider verification, and any redistribution of source evaluation data remain pending.

## Milestones N1–N3 and O — performance, recovery and release evidence

| Command | Observed result |
| --- | --- |
| `env -i PATH=/usr/bin:/bin PYTHONDONTWRITEBYTECODE=1 timeout 65 /tmp/rpn-dev-lock-q2rFZQ/bin/python -m evaluation.performance --papers 12` | Completed under the subprocess and test-transport permission used by the other offline verification commands. Median scoped lexical search 13.939 ms, median highlighted PNG 378.462 ms, parent peak RSS 101,616 KiB. See [methodology and limits](PERFORMANCE_REPORT.md) and [raw measurements](PERFORMANCE_FIXTURE_RESULTS.json). The first restricted-shell invocation reached exit 124 with no measurements. |
| `env -i PATH=/usr/bin:/bin PYTHONDONTWRITEBYTECODE=1 timeout 70 /tmp/rpn-dev-lock-q2rFZQ/bin/python -m pytest -q tests/test_backup.py --tb=short` | Both passed in 4.15 s. The local backup rejected a running database and an existing destination, then restored the report and highlighted citation. The authenticated recovery retained memberships, restored exact evidence, and removed previously issued sessions. |
| `env -i PATH=/usr/bin:/bin PYTHONDONTWRITEBYTECODE=1 timeout 150 /tmp/rpn-dev-lock-q2rFZQ/bin/python -m pytest -q --tb=short` | Final complete offline suite passed 111 tests in 56.64 s, with two intentional OCR skips and zero warnings. |
| `env -i PATH=/usr/bin:/bin docker compose --env-file /dev/null -p rpn-v2-smoke config --quiet` and `env -i PATH=/usr/bin:/bin docker compose --env-file /dev/null -p rpn-v2-smoke up --build --wait --wait-timeout 75` | Final local image rebuilt and started against the existing disposable schema 18 volume. `curl --fail --silent http://127.0.0.1:8000/readyz` returned ready. Verified UID 10001, SQLite quick check `ok`, and zero foreign-key violations. The service stopped. |
| `node --check` for each frontend asset, `python -m compileall -q navigator evaluation`, and `git diff --check` | Passed. |

The [demonstration](DEMONSTRATION.md) describes the actual browser fixture workflows and links to the [release matrix](RELEASE_ACCEPTANCE.md). GitHub Actions now checks authenticated Chromium, all JavaScript assets, SQLite and non-root Docker operation, and both Python lock layers. Commands were exercised locally. The hosted workflow was not triggered. Production recovery under real infrastructure, independent security and accessibility review, public redistribution clearance, live provider validation and representative scientific accuracy remain open. No live inference, live academic metadata, local inference or OCR recognition ran.

## PDF confinement and real-size document handoff

Verified a clean `5bcc89f` before changes. The initial baseline command overlapped a worker edit and recorded one authenticated upload failure, with 110 passed and two OCR skips. This was an interrupted baseline, not a clean reproduction. A direct worker run exposed a lazy Pydantic import after filesystem confinement. Initializing the adapter before confinement fixed it. The first real-size PDF test then timed out after a polling interval left pending pipe bytes unwritten. Anonymous file-backed input fixed the stall.

- `env -i PATH=/usr/bin:/bin PYTHONDONTWRITEBYTECODE=1 timeout 150 /tmp/rpn-dev-lock-q2rFZQ/bin/python -m pytest -q --tb=short` passed 114 tests in 58.58 s with two intentional OCR skips and zero warnings. New tests prove filesystem and socket restrictions, excessive-page rejection and recovery, and reliable handling of larger PDFs.
- `COMPOSE_PROJECT_NAME=rpn-v2-confinement-fresh docker compose --env-file /dev/null up --build --wait --wait-timeout 75` passed on the pinned image. The fresh service ingested the generated fixture and the rebuilt service ingested a published 20-page PDF through the API. UID 10001, schema 18, quick check `ok`, no foreign-key violations. The disposable service was stopped.
- Credential-free, mocked-provider and authenticated Chromium passed with the confinement policy installed. Browser reruns after the input handoff change are recorded separately.

## Final confinement regression and real-data evaluation

- Post-fix Chromium passed in all three modes. Ran `env -i PATH=/usr/bin:/bin PYTHONDONTWRITEBYTECODE=1 timeout 120 python3 tests/browser_smoke.py --app-python /tmp/rpn-dev-lock-q2rFZQ/bin/python --browser-executable /usr/bin/google-chrome` with and without `--mock-provider`, and the same command with `tests/browser_workspace_security.py`.
- `env -i PATH=/usr/bin:/bin timeout 100 /tmp/rpn-v2-env/bin/pip-audit --disable-pip --no-deps --progress-spinner off -r requirements-dev.lock` reported no known Python vulnerabilities. Host, image OS and native packages are outside the scope of that scan.
- `python3 scripts/audit_repository_privacy.py` inspected 520 Git text blobs with no bounded credential signature matches and found 129 source excerpts in the inherited database. Tested archive exclusions with `git archive --worktree-attributes HEAD | tar -tf -`. See the [privacy audit](REPOSITORY_PRIVACY_AUDIT.md).
- `/tmp/rpn-dev-lock-q2rFZQ/bin/python -m evaluation.public_pdfs /tmp/rpn-public-rc` evaluated three licensed papers and measured 33 text-bearing pages, 456 passages and six positive judgments. Every returned citation resolved. See [commands and results](REAL_DATA_EVALUATION.md) for raw rankings, supported structures and extraction failures.
- `/tmp/rpn-dev-lock-q2rFZQ/bin/python -m evaluation.scifact_lexical /tmp/rpn-public-rc/scifact.tar.gz` evaluated 300 development claims against 5,183 abstracts. Title-and-abstract BM25 reached .936 Recall@10 on positive queries. Both profiles returned candidates for all 112 cases without labeled evidence. See the [raw record](SCIFACT_LEXICAL_RESULTS.json).
- `python3 -m compileall -q navigator evaluation`, `node --check` for each frontend asset, and `git diff --check` passed.

The Linux worker, local release, public redistribution, operator deployment, live provider and scientific accuracy gates have separate decisions in the [release matrix](RELEASE_ACCEPTANCE.md). This work ran no local models, OCR, live inference or academic-provider operations.

## Evidence guard and adaptive retrieval optimization

- The unchanged publisher and SciFact baselines were rerun with `python -m evaluation.public_pdfs /tmp/rpn-public-rc` and `python -m evaluation.scifact_lexical /tmp/rpn-public-rc/scifact.tar.gz` using the locked virtual environment. Historical ranks, context and SciFact metrics reproduced exactly. See the [failure analysis](BENCHMARK_FAILURE_ANALYSIS.md).
- The restricted-shell baseline and targeted TestClient invocations reached exit 124 without test results. The authorized offline regression completed with `env -i PATH=/usr/bin:/bin PYTHONDONTWRITEBYTECODE=1 timeout 150 /tmp/rpn-dev-lock-q2rFZQ/bin/python -m pytest -q --tb=short`. Result 115 passed, two OCR skips and zero warnings in 58.25 s.
- A cProfile run of 48 adaptive searches identified per-anchor connections and queries as the main extra cost. Batched SQL retained identical ranks and context IDs on eight queries. Warm median/p95 fell from 24.53/27.15 ms to 8.88/9.70 ms over 120 observations per version. BM25 warm median stayed near 4.5 ms. [Methodology](PERFORMANCE_REPORT.md)

## Layout, recovery, proxy and release-package follow-up

- Replayed `python -m evaluation.public_pdfs /tmp/rpn-public-rc` with the locked Python. The three-paper ranks and context IDs matched the original, with all 224 returned references resolved. The Sandve page 2 rule order changed from 1, 3, 5, 4, 2, 6 to 1–6 in the inspector. The Conte fallback preserved one native fragment and a page 4 source region. Added and ran `python -m evaluation.public_pdfs /tmp/rpn-public-rc --materials` for an independent 11-page native-layout sample. [Evaluation details](REAL_DATA_EVALUATION.md)
- `python -m evaluation.scifact_lexical /tmp/rpn-public-rc/scifact.tar.gz` again preserved every historical ranking and metric, including .93590 Recall@10 on positives. Confirmed that all 112 claims without rationale have upstream cited documents. The ruler and layout checks do not change retrieval or reasoning baselines.
- `python -m evaluation.research_retrieval`, `python -m evaluation.comparison_fixture`, `python -m evaluation.gap_revision`, `python -m evaluation.stress_fixture` and `python -m evaluation.reproducibility_fixture` ran offline. The six retrieval profiles resolved every returned fixture citation. Compatibility screening matched 7/8 authored cases versus 1/8 for the context-free heuristic. Gap replay matched 7/7 authored outcomes versus 1/7 for the limitations-only heuristic. The conflict lane found the one authored counterevidence passage missed by the support-only lane. Reproducibility matched 5/5 authored outcomes and resolved 3/3 references. These cases are fixture behavior.
- `env -i PATH=/usr/bin:/bin PYTHONDONTWRITEBYTECODE=1 timeout 155 /tmp/rpn-dev-lock-q2rFZQ/bin/python -m pytest -q --tb=short` passed 118 tests, with two intentional OCR skips and no test warnings in 59.52 s. Includes the interrupted two-workspace restore, exact report citation, isolated membership and session revocation checks, new layout fixtures, and one-request mocked provider smoke profile.
- `env -i PATH=/usr/bin:/bin PYTHONDONTWRITEBYTECODE=1 timeout 120 python3 tests/browser_smoke.py --app-python /tmp/rpn-dev-lock-q2rFZQ/bin/python --browser-executable /usr/bin/google-chrome` passed with `--screenshot /tmp/rpn-final-optimized-workspace.png` and separately with `--mock-provider`. The final runs verified manual table-region navigation and exact rendering. `tests/browser_workspace_security.py` passed both directly and with `--tls-proxy`, verifying forwarded-scheme trust, login, secure session cookie, CSRF, citation access and logout. An early proxy run passed its assertions but logged an SSL EOF when Chromium canceled an image. The fixture now handles that cancellation.
- `env -i PATH=/usr/bin:/bin timeout 100 /tmp/rpn-v2-env/bin/pip-audit --disable-pip --no-deps --progress-spinner off -r requirements-dev.lock` reported no known Python advisories and repeated the hash-pinning recommendation. It does not assess image OS packages.
- `python3 scripts/audit_repository_privacy.py` scanned 580 Git text blobs and found no common credential signatures. The legacy count remains 129 excerpts. The first archive scan rejected ten inherited bytecode files. After excluding them, `python3 scripts/audit_repository_privacy.py --export "$package"` reported 145 scanned files and zero findings under its bounded checks.
- The first independent Docker build installed pinned dependencies but failed with a non-root source-read error from the private archive's permissions. Fixed the Dockerfile and repeated `docker compose --env-file /dev/null -p "$project" -f docker-compose.yml -f "$override" up --build --wait --wait-timeout 75` from a corrected archive with a fresh volume and a disposable loopback port. It installed the pinned wheels and started as UID 10001. `python -m pip check` found no broken requirements. The build printed the standard root-install notice and the non-root pip check printed a cache warning. The app imported a generated paper. While the disposable service was stopped, the three schema 18 actor columns were removed from that disposable database and its version set to 17. Startup migrated it to 18 and preserved the existing citation. Both fresh and migrated SQLite databases passed full integrity and foreign-key checks.
- Checked workspace JavaScript with `node --check`, compiled Python with `python3 -m compileall -q navigator evaluation scripts`, and ran `git diff --check`. No local models, OCR, live inference or live academic-provider operations ran.

The final clean application regression repeated the same full-suite command and passed 118 tests with two OCR skips and zero warnings in 59.42 s. A separate run of `pytest -q tests/test_backup.py tests/test_pdf_confinement.py tests/test_workspace_security.py tests/test_live_contracts.py --tb=short` passed all 15 checks in 21.29 s.

`pytest -q tests/test_backup.py --durations=2` passed both recovery tests in 4.62 s. The authenticated two-workspace drill took 2.87 s, including the simulated interrupt, retry, integrity checks and session verification. The local drill took 1.06 s. These are fixture test durations, not production recovery objectives.

## Release sign-off defects and regression

- At clean `4796841`, repeated the locked environment `python -m evaluation.retrieval_timing /tmp/rpn-public-rc`. The fixed retrieval no longer loses the numbered project-layout title. Repeated `python -m evaluation.public_pdfs /tmp/rpn-public-rc` and `python -m evaluation.public_pdfs /tmp/rpn-public-rc --materials`. Both lexical profiles recovered six of six gold passages at rank ten, with 223/223 total returned references resolved. Materials Figure 2 changed to overlapping candidates. [Replay](REAL_DATA_EVALUATION.md)
- Repeated the offline `evaluation.research_retrieval`, `evaluation.comparison_fixture`, `evaluation.gap_revision`, `evaluation.reproducibility_fixture`, `evaluation.stress_fixture`, and `evaluation.scifact_lexical /tmp/rpn-public-rc/scifact.tar.gz` commands. All exited successfully. These commands use published evidence annotations or authored fixtures depending on the task. Live semantic validation remains pending.
- The initial full test run had 119 passes, two OCR skips and a failure in a new assertion that assumed a fixed rank in a tied fixture. The corrected assertion checks the caption immediately follows its observed anchor. `env -i PATH=/usr/bin:/bin PYTHONDONTWRITEBYTECODE=1 timeout 155 /tmp/rpn-dev-lock-q2rFZQ/bin/python -m pytest -q --tb=short` passed 120 tests and skipped the two intended OCR cases in 44.60 s, with no test warnings.
- The same credential-free and mocked-provider Chromium commands passed again, including table and figure previews. `tests/browser_workspace_security.py --tls-proxy` also passed against the disposable authenticated deployment. A genuine fixture screenshot was captured at `/tmp/rpn-signoff-workspace.png`.
- `pip-audit --disable-pip --no-deps --progress-spinner off -r requirements-dev.lock` reported no known Python advisories and repeated the lockfile hash warning. Native and image OS dependency review remains an intended-host acceptance item.
- Exported the private source candidate from `cf79291` with `git archive HEAD`. Ran `python3 scripts/audit_repository_privacy.py --export "$source_dir"` and `python3 scripts/source_manifest.py "$source_dir"`. The archive contains 144 files, including 143 checked text files and the fixture PNG. There were zero findings under the bounded checks. A fresh extraction matched all paths, sizes and content hashes. The archive SHA-256 is `6251419f6a2b25f8b33489062b8127d034283132c6812081bfde5e2115c2dc37`.
- Ran `pytest -q -p no:cacheprovider tests/test_retrieval.py tests/test_structure.py tests/test_backup.py tests/test_pdf_confinement.py tests/test_live_contracts.py --tb=short` from the freshly extracted source with the locked Python. All 23 passed in 8.84 s.
- From the fresh extraction ran `docker compose --env-file /dev/null -p "$project" -f docker-compose.yml -f "$override" up --build --wait --wait-timeout 75` on a disposable loopback port and new volume. Readiness, `pip check`, UID 10001, SQLite integrity and foreign keys passed. Imported a generated paper, stopped the service, prepared schema 17 in the disposable volume by removing the three schema 18 actor columns, then restarted. Schema 18, stable citation, integrity and foreign keys all passed. The intended production host and independently annotated scientific accuracy remain open.

## Render Free portfolio profile

Base repository `63c4a3f`. The recorded source candidate from `cf79291` was reused after checking its recorded SHA-256. The intervening verified revision changes only this validation log. The original repository, local deployment command, parser confinement and persistent workspace storage were preserved.

| Command or check | Observed result |
| --- | --- |
| `env -u RPN_TEST_TESSDATA -u RPN_OCR_LANGUAGE python -m pytest -q` in the locked Python 3.12 environment | 122 passed and two OCR tests skipped in 51.68 seconds. New cases covered fresh seeding, exact citations and coordinates, all exports, denied bodies and restricted routes, host rejection, HTTPS-bound cookies, Origin checks and workspace membership. The restricted runner stalled at the local HTTP connection boundary. The completed run used approved local socket access. |
| `docker build --pull=false -t rpn-render-demo:63c4a3f <reviewed-source-directory>` | Built the existing pinned Dockerfile from the private candidate. The earlier network-disabled build could resolve the base image but could not install the pinned wheels with its dependency layer uncached. |
| Two fresh containers with `--cpus=.1 --memory=512m --memory-swap=512m --read-only --tmpfs /tmp:rw,nosuid,nodev,noexec,size=16m --cap-drop ALL --security-opt no-new-privileges` | Readiness on custom port 18120 after 36.544 and 34.200 seconds including Docker startup. The earlier 20-second retry window expired before startup. UID 10001. Cgroup peak 71,921,664 and 71,774,208 bytes (68.6 and 68.4 MiB). CPU consumption through the browser checks was 3.87 and 3.62 CPU-seconds with a 10,000 µs quota per 100,000 µs. Temporary usage was 756 KiB in each container. |
| `python tests/browser_render_demo.py <loopback-url> --browser-executable /usr/bin/google-chrome` | Both fresh containers passed at 1280 px and 390 px. Paper library, ranked text, exact passage, highlighted page, analysis records, JSON report download and horizontal fit verified. |
| `docker stop -t 15 <disposable-container>` and inspect | Uvicorn logged completion of graceful application shutdown. Exit 0, no OOM kill. |
| `python -m evaluation.gemini_contract` | Offline query-refinement request/response fixture passed, including bounded usage and invalid-response rejection. Zero provider requests. |
| `python3 scripts/audit_repository_privacy.py --export <candidate>` and `python3 scripts/source_manifest.py <candidate>` | Deployment candidate assembled from the verified history-free archive and the explicit demo overlay. The candidate audit and digest manifest are generated before any transfer. |

Render and Vercel account authorization, distribution rights and private source transfer are pending. There is no live URL, production HTTPS smoke or measured Render cold start yet. Render parser confinement and invite-only proxy trust remain unverified on the intended host. No OCR, model download, local inference, live provider request or billable resource ran. See [Render deployment](RENDER_DEPLOYMENT.md) for the gated deployment and live acceptance procedure.

### Existing-repository deployment handoff

The service name is `research-paper-navigator`. The dedicated deployment ref is `deployment/render-demo` in the existing private GitHub repository. The local deployment ref is assembled from the previously audited history-free candidate and checked for a single parentless commit before any push. The application runtime is byte-for-byte identical to the tested Docker candidate. The recorded source clearance excludes unresolved PyMuPDF hosting and source-offer obligations. The Render GitHub integration's repository-level access also requires review before granting access to the repository containing legacy history. See the [deployment runbook](RENDER_DEPLOYMENT.md).

### Private GHCR image route

GitHub's API reported the sole repository as public. The owner elected to leave it public, retain the local deployment ref, and use a private image. Repository-level Render GitHub App access is outside this route. Render documents a Free web service from a prebuilt image and supports private GHCR credentials. GitHub documents that GHCR image storage and transfer are currently free and that new CLI-published packages default to Private. The intended package lookup returned HTTP 404 under the current GitHub CLI authorization, which lacks package scopes. Confirm package visibility with package access before uploading. The Render Hobby workspace's no-payment condition still needs account verification. [Image deployment and authorization](RENDER_DEPLOYMENT.md)

The AGPL review verified the PyMuPDF 1.28.2 source distribution (87,903,557 bytes) against the upstream SHA-256 and identified the installed PDF library and bundled MuPDF as 1.28.2. The hosted image addresses the Artifex component boundary by leaving it in the local build stage. The builder exports only authored synthetic output. The shipped image uses a separate runtime stage with no PDF engine or parser sources and a fresh fixture database with zero PDF payload bytes. The persistent Dockerfile and local requirements lock still support their original PDF behavior. No licensing or repository visibility change was made.

| Command or check | Observed result |
| --- | --- |
| `env -u RPN_TEST_TESSDATA -u RPN_OCR_LANGUAGE PYTHONDONTWRITEBYTECODE=1 python -m pytest -q -p no:cacheprovider` in the audited image-source export | 123 passed and two OCR tests skipped in 64.17 seconds. The first run exposed that seven stored passages per paper outnumbered the initial eight total previews. The fixture now renders all fourteen preview regions and the snapshot acceptance test verifies the hosted retrieval path. |
| `docker build --platform linux/amd64 -f Dockerfile.render -t rpn-render-image:local <audited-source>` and final-image inventory | Built a 139,294,143-byte local image (Docker uncompressed size), `linux/amd64`, UID 10001. `pip check` passed. PyMuPDF, fitz, the PDF parser source, and PDF files are absent. Fixture SQLite quick and foreign-key checks passed and the sum of PDF payload bytes was zero. |
| Two fresh image containers with `--cpus=.1 --memory=512m --memory-swap=512m --read-only --tmpfs /tmp:rw,nosuid,nodev,noexec,size=16m --cap-drop ALL --security-opt no-new-privileges` | Ready on port 18120 in 23.458 and 25.762 seconds including Docker startup. Peak cgroup memory was 48,500,736 and 48,218,112 bytes (46.3 and 46.0 MiB), with 700 KiB temporary storage. Both stopped gracefully with exit 0 and no OOM kill. |
| `python tests/browser_render_demo.py <loopback-url> --browser-executable /usr/bin/google-chrome` and local HTTP probes | Both containers passed desktop and mobile evidence search, exact highlighting and report downloads. Foreign Host rejected. Forwarded headers ignored in public mode. Upload body rejected and account/private routes absent. The full offline suite covers all six report formats and optional workspace cookies. Use the runbook for live HTTPS and cold-start checks. |

No Docker image, source or Git branch was uploaded. No Render service was created, and no charges were incurred. Registry write and Render account authorization are pending.

### Supabase Management API and Auth staging

- `python3 -m evaluation.supabase_migrations status` stopped locally because no authorized Management token had been provided. The HTTPS runner restricts the project and migration hashes, refuses partial or inconsistent state, and verifies schema after each write. No hosted write was attempted.
- `python -m pytest -q tests/test_supabase_migrations.py tests/test_cloud_auth.py tests/test_cloud_workspaces.py tests/test_cloud_pdf_storage.py` passed 14 tests against injected transports. The staged Auth client is wired into the two-account smoke test for password sign-in, session renewal and local sign-out. User-facing sessions and authenticated hosted validation remain pending.
- `bash tests/postgres/run_cloud_workspace_test.sh` passed the preflight, forced RLS, workspace, citation, Storage and restart checks in disposable PostgreSQL 16. The existing Render `/readyz` returned HTTP 200 with verified HTTPS. No deployment or billing settings were changed.

### Confined PDFium citation geometry

- Ran `timeout 10 env -i PATH=/usr/bin:/bin PYTHONDONTWRITEBYTECODE=1 "$probe_python" -m evaluation.pdfium_probe extract < "$fixture_pdf"` and the corresponding `preview` command with the previously reviewed pypdfium2 5.15.2 and Pillow 13.0.0. A generated ReportLab page and five derivatives exercised the upright page, a nonzero crop, clockwise rotations of 90, 180 and 270 degrees, and a crop that clipped text. All five visible cases preserved the exact first-line quote and rejected filesystem and socket access. The clipped case was rejected.
- `pdftoppm -cropbox -r 72 -png -singlefile "$fixture_pdf" "$reference_prefix"` produced the independent raster. The four cropped/rotated preview outlines matched the reported coordinate box within one pixel, and Poppler's dark glyph pixels were inside the box within one pixel. The preview montage was visually inspected. Extract took 0.076–0.090 seconds and reported peak RSS of 26,200–26,332 KiB on the five local fixtures.
- Five geometry regression tests plus the 14 cloud transport tests passed. This tests a single visible ASCII line. No new parser was enabled in Render, and Unicode, document structure, durable ingestion and live host confinement remain open.
- The full suite collected 146 tests and timed out on the first FastAPI `TestClient` entry. A targeted run with `-o faulthandler_timeout=8` showed the caller waiting in AnyIO's blocking portal while the event-loop thread remained in `select`. A six-second standalone `anyio.from_thread.start_blocking_portal()` round-trip reproduced the stall without application imports. The host-level rerun could not start because automatic approval timed out. Automatic approval also rejected the geometry commit because workspace credits were exhausted. The geometry changes and test remain saved in the working tree.

### Apply reviewed migrations on Supabase Free

- `python3 -m evaluation.supabase_migrations status` reported all three versions pending and `bucket_ready=true`. `python3 -m evaluation.supabase_migrations apply` applied and postflight-verified versions `202612030001`, `202612030002` and `202612030003` on the existing hosted project.
- The read-only [Management API audit](../supabase/checks/staging_access_audit.sql) confirmed six authenticated-only workspace/evidence RPC grants, forced RLS on all four application tables, all five restrictive Storage policies, anonymous schema denial and authenticated evidence write denial. The project had fewer than two confirmed accounts at the time of the check.
- `python -m pytest -q tests/test_supabase_acceptance.py tests/test_supabase_migrations.py tests/test_cloud_auth.py tests/test_cloud_workspaces.py tests/test_cloud_pdf_storage.py tests/test_pdfium_probe_geometry.py` passed 22 tests in 0.31 seconds. The new hosted acceptance runner uses two disposable Auth accounts and generated fixtures and requires separate temporary Auth Admin credentials. No Render service or billing changes were made.
- `env -u RPN_TEST_TESSDATA -u RPN_OCR_LANGUAGE PYTHONDONTWRITEBYTECODE=1 /tmp/rpn-dev-lock-q2rFZQ/bin/python -m pytest -q -p no:cacheprovider` completed using the approved host runtime. **147 passed, 2 OCR tests skipped** in 68.05 seconds. This run includes the pre-existing working-tree changes as well as the staging and geometry slices.

### Diagnose hosted Supabase acceptance RuntimeError

- The old runner printed the class name for uncaught exceptions. Its explicit bare `RuntimeError` paths were an unexpected successful initial owner read, cross-account download or upload, or post-deletion read; mismatched owner download bytes; a successful anonymous public URL response; or an unexpected HTTP status on the public URL. The separately invoked two-account staging CLI had additional workspace-list/update and session-renewal assertions, which the disposable runner did not call. Auth, workspace transport, Storage transport and Management explicitly raise named subclasses. The historical output cannot distinguish the bare errors.
- The hosted read-only fixture audit found zero matching disposable users, workspaces, papers, enrollments and owned objects. It also found zero leftover named workspaces, zero orphaned bucket objects and zero enrollments in acceptance slot 1. No deletion was necessary. The token received HTTP 403 for hosted Auth configuration. It already verified the installed schema and bucket. No schema, policy, billing or Render changes were made.
- Diagnostics now show each test operation, the transport status and allowlisted error code. Verified key placement against the current Supabase API docs. A publishable key health probe runs before any accounts are created. Account proof checks the Auth response ID against the user JWT subject. The Storage test checks both public URL modes, rejects conflicts as access-control proof, and rejects unrelated HTTP 400 responses as evidence of MIME and size enforcement. A cleanup error reports alongside the original failure instead of hiding it. Hosted replay requires the publishable key and temporary Auth Admin key at local hidden prompts.
- The offline suite passed 151 tests with two OCR skips in 65.43 seconds. The 27 focused acceptance, auth, storage, PDF geometry and mocked Gemini tests also passed. No live external AI requests were sent.

### Verify PDF deletion from Storage and the authenticated CDN endpoint

- The prior replay reached the post-delete owner read. This establishes that the old runner accepted an affected-list entry for the exact key and subsequently received bytes beginning with a PDF signature. The old report did not capture the CDN headers or query Storage metadata at the time of the read. A hosted Management query afterward returned zero disposable accounts, workspaces, papers, citations, enrollments, and zero objects in `rpn-staging-pdfs`. No cleanup writes were necessary.
- Verified the HTTP contract against the Supabase SDK and Storage implementation. Upload targets `/storage/v1/object/rpn-staging-pdfs/<workspace-id>/slot-4.pdf`, download uses the corresponding authenticated endpoint, and `DELETE /storage/v1/object/rpn-staging-pdfs` sends one exact relative path in `prefixes`. The updated client explicitly requests no-store for uploads and no-cache/no-store for reads, validates a single exact delete receipt, and recognizes an empty list only in the explicit repeated-delete check.
- The corrected runner tests the previous and fresh authenticated URLs, cross-account access, both anonymous access modes and the exact Storage metadata row. It reports recognized CDN status if a response still serves PDF bytes and fails even if the fresh URL or metadata query indicates absence. SQL cleanup remains gated on an empty Storage workspace prefix and removes the fixture enrollment and paper, with cascading passage deletion. No migration or security policy was changed. Hosted replay requires local Auth key prompts.
- The full offline suite passed 157 tests, with two OCR skips, in 67.35 seconds. The final focused Storage and hosted runner suite passed 17 tests, including an additional fresh URL encoding check. The seven-query offline retrieval replay resolved all 58 returned citations across six profiles, with the same MRR as the prior fixture baseline. No live AI calls ran.

### Backend-only private PDF pilot

- Owner-provided hosted evidence confirmed HTTP 200 for the exact affected-list deletion, no matching `storage.objects` row afterward, and HTTP 200 plus CDN `HIT` on the original authenticated URL. The previous acceptance runner remains in place as a provider-specific regression. [Supabase provider limitation](https://supabase.com/kb/troubleshooting/storage-private-bucket-files-still-accessible-after-remove-access-or-logout)
- Supabase documents S3 as uncached and its project S3 access keys as all-bucket credentials that bypass RLS. Public pricing lists 500 MB database, 1 GB Storage and 5 GB uncached egress for Free. The bounded PostgreSQL pilot uses up to 16 MiB of active PDF bytes and the existing platform; no S3 credential, resource or paid feature was provisioned. [S3 credentials](https://supabase.com/docs/guides/storage/s3/authentication) · [Supabase pricing](https://supabase.com/pricing)
- The hosted Management API confirmed `service_role` lacks direct `auth.sessions` column access and `postgres` can read the required identity columns with RLS bypass. The proposal uses a fixed-search-path, backend-only boolean helper owned by `postgres` and keeps the session table ungranted.
- `bash tests/postgres/run_private_pdf_delivery_test.sh` passed on isolated PostgreSQL 16, including immutable IDs, current session and owner checks, direct authenticated RPC and Storage denial, interrupted transaction rollback, immediate post-delete denial, repeated deletion and account cascade. The migration is a proposal and was not applied remotely. The full offline suite reported 160 passes and two OCR skips in 79.13 seconds. Dedicated staging tests still need the actual Auth and Data API, citation binding and hosted resource acceptance. No Render service or billing changes were made.

### Private PDF staging cutover, native manifest and capacity

- `python3 -m evaluation.private_pdf_cutover --apply` applied the exact SHA-256-pinned `202612030004` transaction through the authorized staging Management API. The preflight confirmed no partial rollout and an empty legacy bucket. Postflight confirmed the forced-RLS byte table, four backend-only functions with a fixed search path, the restricted session helper owner, and the restrictive legacy Storage policy. It did not test legacy URL cache invalidation. No earlier migration was reapplied. The authenticated acceptance runner still requires secure local key entry.
- `timeout 10 env -i PATH=/usr/bin:/bin PYTHONDONTWRITEBYTECODE=1 "$probe" -m evaluation.pdfium_probe manifest < "$fixture"` extracted four exact lines and two section headings from a generated two-page PDF, including `café`. The SHA-256 matched the source bytes. Independent 72 DPI Poppler rasters confirmed all dark glyph pixels lay within the reported boxes with two pixels of tolerance. Visually inspected the outlined rasters. Elapsed time was 0.21 s and peak RSS 30,372 KiB on the local fixture. The manifest cap is 512 lines and 1 MiB, and it remains offline and unbound to persistent evidence. Scientific table extraction, durable ingestion and actual Render confinement are pending.
- Hosted `pg_database_size` measured 11,941,555 bytes. The empty PDF table used 32,768 bytes total. In a disposable PostgreSQL 16 relation a deterministic incompressible fixture of 16,777,216 bytes grew the relation by 17,457,152 bytes and produced 17,957,888 bytes of insert WAL. Clearing the payloads produced 473,304 additional WAL bytes and did not shrink the allocated relation. These are local measurements, not hosted WAL retention guarantees. A separate quota proposal keeps the existing per-document and global caps, limits each account to two active PDFs across workspaces, and inhibits PDF inserts at 350 MB of database size. It is not applied. Free file storage can offer more capacity through uncached S3, but project S3 credentials bypass bucket RLS and a subsequent design would need an authorization gate and durable object cleanup and measurements of egress, retries and WAL.
- `bash tests/postgres/run_private_pdf_delivery_test.sh` passed the exact-cutover postflight plus cross-workspace quota and released-slot tests. `env -u RPN_TEST_TESSDATA -u RPN_OCR_LANGUAGE PYTHONDONTWRITEBYTECODE=1 /tmp/rpn-dev-lock-q2rFZQ/bin/python -m pytest -q -p no:cacheprovider` passed 165 tests with two OCR skips in 67.89 s. No live AI requests, production deployment or billing changes occurred.
- The owner ran `python -m evaluation.private_pdf_delivery_acceptance` against the existing Supabase Free staging project and reported: `Hosted backend PDF delivery, exact bytes, range, authorization, deletion and cleanup passed.` This verifies the backend-only path with hosted Auth and PostgreSQL. It does not establish invalidation of previously cached legacy Storage CDN URLs or hosted PDF parser safety.

### Same-origin workspace web app and private evidence binding

- The opt-in FastAPI staging app connects browser sign-in, persistent workspace CRUD and theme settings, and the backend PDF catalogue, reader links, and deletion. It uses a secure HttpOnly cookie, Origin and CSRF checks, a server-side provider session and a database-backed session-revocation check for workspace routes. The SQL catalogue proposal is unapplied. This browser integration does not enable arbitrary PDF uploads or registration.
- `python3 tests/browser_cloud_workspace.py https://localhost:19448 --screenshots /tmp/rpn-cloud-web.8Uabqptf/screenshots` passed Chromium acceptance at 1440, 768 and 390 pixels on a disposable loopback TLS server with fixture Auth, workspace and PDF transports. It verified sign-in, workspace creation, a PDF byte range, dark theme after reload, no horizontal overflow and sign-out. Inspected screenshots. The browser run used a self-signed certificate only for that fixture server. No browser checks ran against the live Render service for this slice.
- `bash tests/postgres/run_private_pdf_delivery_test.sh` passed with the candidate catalogue and evidence migrations, including direct RPC denial, stale identity checks, source SHA-256 mismatch rejection, invalid page geometry rejection, safe publication retry, and clearing papers/citations on PDF deletion. The worker invoked the actual confined PDFium interpreter on the generated two-page fixture and returned four exact source lines. Durable retry orchestration and intended-host parser confinement remain pending. No schema proposal was applied remotely in this slice.
- The authenticated SQL reader resolved the published fixture's exact quote, page and coordinates using its source hash, parser version and passage ordinal. The full offline suite passed **171 tests**, with two OCR skips, in 68.01 s. Live AI and arbitrary hosted uploads were not exercised.

### Hosted follow-up cutover, durable ingestion and discovery

- `python3 -m evaluation.private_pdf_followups --apply` applied the pinned quota, catalogue and evidence changes `202612030005`–`007` to the existing Free staging project. Each version passed postflight in order. Enabled the two-PDF account quota and 350 MB insert guard while retaining the 2 MiB document and 16 MiB global limits. The earlier legacy CDN cache hit remains unresolved. No cache purge or production change was made.
- `bash tests/postgres/run_private_pdf_delivery_test.sh` exercised the unapplied queue and lexical proposals. It checked duplicate submission, expired lease recovery, stale worker rejection, retry exhaustion, deletion cleanup, a pending job after PostgreSQL restart, and exclusive concurrent claiming. The lexical index returned an exact stored citation in the selected workspace. The database ranking is PostgreSQL `ts_rank_cd`. The local BM25 implementation remains separate. The PostgreSQL restart is a local test, and the actual Render parser and restart gates remain open.
- One bounded search per provider for the public phrase `gravitational waves` through `CloudDiscovery` returned `ok` from both Crossref and arXiv, with two normalized DOI records. The staging app requires workspace ownership and explicit egress consent. Gemini pricing, terms, and rate limits were reviewed. No live Gemini calls ran.
- The full offline suite passed **174 tests**, with two OCR skips, in 105.41 seconds. The final isolated PostgreSQL suite passed after adding PDF document IDs to lexical results. Chromium passed at 1440, 768 and 390 pixels with the consent and result-link flow enabled against local fixture transports. The browser fixture's TLS bypass was confined to the disposable self-signed loopback server.

### Staging pipeline cutover and exact citation highlights

- The owner reported that hosted evidence publication and private PDF acceptance passed after the reviewed follow-ups. `python3 -m evaluation.private_pdf_pipeline --apply` applied the original checksum-pinned queue and lexical migrations to Supabase Free staging and passed both postflights. It checked the forced-RLS queue, upload and cleanup RPC grants, and valid lexical index. No quota or production settings changed.
- `bash tests/postgres/run_private_pdf_delivery_test.sh` passed with the new audit and the migration order used in staging. It verifies durable state after a PostgreSQL restart, leased retries, duplicate handling, concurrent claim exclusion and deletion cleanup. This does not measure a Render restart.
- A direct Python run of `confined_manifest` followed by `render_stored_citation` produced a 5,760-byte PNG highlighting the second-page source line on the generated local two-page fixture. Inspected the rendered page. The web preview uses owner-scoped stored citations, compares the source SHA-256, limits rendering to one worker at a time, and sends private no-store responses.
- The consolidated acceptance runner exercises the actual cookie-session web endpoints against Supabase with two disposable accounts, plus existing byte delivery, range, and revocation checks. The new combined run is pending hidden local key entry. Neither the local parser results nor the earlier hosted Supabase acceptance constitute confinement testing on Render.
- Full offline regression: **176 passed, 2 OCR tests skipped** in 65.86 seconds. The local Chromium fixture passed at 1440, 768, and 390 pixels using `tests/browser_cloud_workspace.py --pipeline`. It exercised approved upload controls, status, search, PDF navigation and the highlight image. The browser transport was a fixture.
- Built a separate local parser-only image from the pinned Render Python base and the previously reviewed pypdfium2 5.15.2 and Pillow 13.0.0 wheels. `docker run --rm --network none --memory 512m --memory-swap 512m --cpus .1 --read-only --cap-drop ALL --security-opt no-new-privileges rpn-pdfium-confinement-check:local` exited successfully as UID 10001 and returned two pages and four exact lines. No image was uploaded, and no Render runtime test was performed. Free Render does not expose shell or one-off job execution. The platform documents separately deployed image previews with compute-plan-dependent billing. [Render Free](https://render.com/docs/free) · [Image previews](https://render.com/docs/service-previews#billing-for-image-previews)

### Parser probe and research intelligence

- The owner reported that the consolidated hosted acceptance runner passed after `e30d238`. This covers hosted Supabase Auth, durable fixture ingestion, lexical search, citation preview, denial and cleanup through a locally run application. It does not establish Render parser confinement or invalidate previously cached legacy CDN URLs.
- The isolated PostgreSQL suite passed the unapplied Gemini quota and vector proposals. It verified current session and workspace checks, burst and account budget enforcement, exclusion of private passages, exact citation IDs and vector deletion with a source. The bounded vector scan is exact over at most 64 approved fixture passages per workspace. Hybrid mode reuses the existing reciprocal rank fusion. Adaptive mode keeps lexical evidence when it returns at least three results. These tests measure contract behavior, with no live Gemini requests or hosted vector storage.
- The final full offline suite reported 181 passes and two OCR skips in 44.09 s before the synthetic fixture helper was relocated. Chromium passed the credential-free assistant, queue and highlight flow on local fixtures at 1440, 768 and 390 px. Browser-side arbitrary PDF extraction and hosted scientific workflow integration were not part of this slice.
- The local probe passed under 512 MiB RAM and 0.1 CPU using a read-only root, an 8 MiB temporary filesystem, no external network, no capabilities and no new privileges. It verified failed filesystem/network/fork operations, address space enforcement, CPU termination, a separately confirmed wall-timeout kill and reap, malformed rejection, scratch cleanup, and two simultaneous submissions through a single parser slot. Earlier local runs hit startup and parser deadline failures under polling or concurrent parses. No production timeout or confinement rule was relaxed.
- A disposable Singapore Render Free web service pulled the pinned fixture probe from the existing private GHCR package. Its HTTPS `/readyz` returned `status=passed`, `malformed=rejected`, `concurrency=2` and successful process, filesystem, network, memory, CPU, wall-timeout and temporary-cleanup checks. The CLI confirmed deletion and a fresh service listing showed only the production service among the two IDs checked. Authenticated registry access confirmed the fixture digest and existing rollback digest. An anonymous registry check received HTTP 401. The probe served generated fixtures only. The full authenticated application and arbitrary upload resource and security acceptance are still required.

### Authenticated Render fixture candidate

- The final assistant slice passed **182 tests with two OCR skips** in 46.11 s and the isolated PostgreSQL suite passed. Semantic-only results now include the resolved PDF document identifier with exact page geometry. The fixture-only app received standalone overview, library, assistant, discovery and settings panels, mobile workspace collapse, an announced focus target and stored PDF and pending-ingestion counts. Chromium acceptance uses `tests/browser_cloud_workspace.py --pipeline` on the local fixture transport.
- `python -m evaluation.private_pdf_delivery_acceptance --render-origin <disposable-origin>` adds authenticated HTTPS acceptance without redirects or a TLS override. Run it only once the disposable service is pinned to the reviewed image and has staging credentials. No new migrations or live AI requests ran.
- A clean export of `916ddbf` passed **181 regression tests with two OCR skips** in 41.42 seconds. The earlier 182-test run used the working tree, which included unrelated existing changes. Final Chromium fixture checks and reviewed screenshots covered 1440, 768 and 390 px, panel focus, the mobile workspace selector, accurate counts, persisted theme, and exact citation navigation.
- Built the staging image from source commit `34730be` with pinned dependencies, without copying development history, PDFs or credentials. The local smoke test at 512 MiB RAM and 0.1 CPU passed non-root startup, dynamic port, readiness, fixture capability flags, static assets and anonymous denial. Docker reported 41.8 MiB memory and 0.18% CPU in a post-startup snapshot. Initial startup attempts exposed a competing local cold-start deadline and a mistaken two-page expectation. The staged fixture is one page. The worker now preloads Pillow for image rendering alone. Worker timeout and confinement limits were retained.
- GHCR verified the staging digest `sha256:46982ce5962ad6060681266a4f7cd9ecc17537d45b0fb8f074802471bdcc496c` and the existing rollback digest as private. Anonymous manifest requests returned HTTP 401. Render provisioned `rpn-cloud-staging-34730be` on Free Singapore with the pinned digest. Only non-secret environment values were set. Hosted Auth, PDF, restart, and resource tests await secure staging key configuration. The existing production HTTPS `/readyz` returned `{"status":"ready"}`.
- The staging deploy reports `update_failed`. Filtered Render startup logs identify `RPN_STAGING_SUPABASE_PUBLISHABLE_KEY` as the first missing variable. The executable checks this variable only after confined extraction verifies the exact one-page synthetic quote, so the integrated parser startup fixture passed on Render. This verifies startup confinement on that fixture and leaves authenticated ingestion and rendering pending.
