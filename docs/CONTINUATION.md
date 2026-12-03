# Continuation

The API-first policy is enforced by the reduced lockfile and ordinary CI. The local workspace supports synchronous ingestion, a native document inspector with hierarchical section links and ruled table grids, lexical search, and citations that preserve original page regions. Legacy files remain separate from V2.

Reproduce the current baseline:

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.lock
env -u RPN_TEST_TESSDATA -u RPN_OCR_LANGUAGE .venv/bin/python -m pytest -q
.venv/bin/python -m evaluation.run
```

Resume Phase 2 by running untrusted parsing in resource-bounded child processes, then persist ingestion jobs with cancellation and restart recovery. Tests must verify that interrupted jobs and malformed documents cannot corrupt the corpus or change existing citation IDs. Continue with API-based embeddings only after the ingestion acceptance gate, using mocked transport first. The APIs require explicit configuration, document consent and bounded usage. Live calls require separate approval and a budget.

See [acceptance coverage](FEATURE_MATRIX.md), [validation](VALIDATION_LOG.md) and [decisions](DECISIONS.md).
