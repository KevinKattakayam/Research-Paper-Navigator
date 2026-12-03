# Performance report

## Generated 12-paper local fixture

Measured on Linux x86-64 with eight logical CPUs, Python 3.12.3 and SQLite 3.45.1. The workload used 12 generated single-page PDFs totaling 9,715 bytes, an empty temporary corpus, offline application settings and the production PDF subprocess code. It timed application HTTP calls through Starlette TestClient and excluded browser layout and real network latency. The cold and warm values each reflect one lifespan start, excluding Python import time. The warm start reopened the same database. [Raw samples](PERFORMANCE_FIXTURE_RESULTS.json)

| Operation | Samples | Median ms |
| --- | ---: | ---: |
| First application lifespan start | 1 | 93.299 |
| Application lifespan with existing database | 1 | 18.738 |
| Upload and index four PDFs | 3 | 1,450.382 |
| List papers | 12 | 13.582 |
| Scoped keyword retrieval | 12 | 13.939 |
| Render highlighted citation PNG | 3 | 378.462 |
| Query claim graph with no extracted claims | 3 | 16.096 |
| Trace upstream dependencies | 4 | 12.611 |
| Execute comparison workflow including polling | 1 | 149.766 |
| Create literature review protocol | 1 | 16.950 |
| Attach local corpus candidates | 1 | 13.963 |
| Compose a report | 1 | 24.075 |
| Export report Markdown | 4 | 14.321 |
| Delete paper and apply dependencies | 1 | 13.438 |

Peak RSS reached 101,616 KiB for the Python process and 98,416 KiB for the largest child. These values are separate maxima and do not represent simultaneous memory use. The database measured 716,800 bytes after initialization and 737,280 bytes after indexing and artifact creation. File size remained 737,280 bytes after deleting one paper. SQLite retains unused pages for reuse.

The largest sampled costs were PDF subprocess boundaries for ingestion and rendering. Keep their isolation and resource limits. A representative corpus with varied file sizes and page counts, independent repeats, concurrent sessions, and browser performance profiling is needed before setting latency or throughput targets.

```bash
env -i PATH=/usr/bin:/bin PYTHONDONTWRITEBYTECODE=1 timeout 65 .venv/bin/python -m evaluation.performance --papers 12
```

The first restricted-shell attempt timed out with exit 124 before emitting measurements. The same bounded command with subprocess and test-transport permissions completed. Only that completed run supplies the results above.

## Published PDF and SciFact runs

Three licensed publisher PDFs spanning 33 pages produced 456 passages. Single-paper ingestion took 0.745–2.483 s, and checked cited PNGs took 365–418 ms. Median search latency was 4.872 ms for BM25 and 24.016 ms for adaptive lexical retrieval in this small corpus. These results use the confined worker after the larger-input fix.

The independent SciFact development run used 5,183 abstracts and 300 claims. Median query time for claims with labeled evidence was 14.158 ms for title-and-abstract BM25. The SciFact evaluator peaked at 53,724 KiB RSS. This measures a standalone SQLite workload. [Commands, scope and raw results](REAL_DATA_EVALUATION.md)
