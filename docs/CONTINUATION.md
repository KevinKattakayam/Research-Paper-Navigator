# Continuation

Phase 0 and the first local CPU foundation are complete. Phase 2 added opt-in image-page OCR with rotation-aware source boxes and schema 2 provenance. The workspace supports synchronous single/batch ingestion with isolated persistent storage, indexed text and captions, lexical evidence search, and clickable page-region citations. The original Streamlit components and checked-in artifacts remain available in the checkout, and V2 never uses the legacy index implicitly.

Resume Phase 2 with parser isolation and durable ingestion jobs. First reproduce the current acceptance suite:

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.lock
RPN_TEST_TESSDATA=/usr/share/tesseract-ocr/5/tessdata .venv/bin/python -m pytest -q
```

The next reviewable task is moving PDF extraction to a bounded child process while preserving atomic writes and stable citation IDs. Verify that a parser timeout leaves the existing corpus intact and that a healthy import can follow a failed one. Then add durable job states with cancellation and interrupted-run recovery. Structured table cells, reindexing and broader layout fixtures remain separate Phase 2 slices.

See [acceptance coverage](FEATURE_MATRIX.md), [validation commands](VALIDATION_LOG.md), [decisions](DECISIONS.md) and the [implementation plan](MASTER_IMPLEMENTATION_PLAN.md) before extending into hybrid retrieval, scientific reasoning, discovery or multi-user deployment.
