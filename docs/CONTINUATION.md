# Continuation

Phase 0 and the first local CPU foundation are complete. The workspace supports synchronous single/batch ingestion with isolated persistent storage, indexed text and captions, lexical evidence search, and clickable page-region citations. The original Streamlit components and checked-in artifacts remain available in the checkout, and V2 never uses the legacy index implicitly.

Resume the Phase 2 ingestion work in `navigator/pdf.py`. Start by running:

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.lock
.venv/bin/python -m pytest -q tests/test_workspace.py
```

The next reviewable task is optional OCR for image-only pages. Add a generated scanned fixture and record the extraction method on each passage so the source inspector can surface OCR uncertainty. Verify one-based page and bbox against both rotated and unrotated image fixtures. Exercise explicit unavailable-language behavior and ensure the text-only path starts without Tesseract. A later slice can move PDF work to an isolated process with durable job states and bounded cancellation.

See [acceptance coverage](FEATURE_MATRIX.md), [validation commands](VALIDATION_LOG.md), [decisions](DECISIONS.md) and the [implementation plan](MASTER_IMPLEMENTATION_PLAN.md) before extending into hybrid retrieval, scientific reasoning, discovery or multi-user deployment.
