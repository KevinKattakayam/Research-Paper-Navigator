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

## Batched adaptive context lookup

Paired measurements used the same three publisher PDFs, the same eight queries and the same host and Python environment. Each profile had eight first-pass requests and 120 subsequent warm requests. The database was already populated, so “first pass” refers to the first measured query pass and does not describe an OS cold cache or a process startup. Both implementations returned identical ordered ranked and context IDs.

| Profile | First median / p95 before | First median / p95 after | Warm median / p95 before | Warm median / p95 after |
| --- | --- | --- | --- | --- |
| BM25 | 4.43 / 5.79 ms | 4.64 / 4.97 ms | 4.46 / 5.72 ms | 4.48 / 5.44 ms |
| Adaptive | 24.60 / 29.30 ms | 8.98 / 9.67 ms | 24.53 / 27.15 ms | 8.88 / 9.70 ms |

Adaptive warm median fell 64% on this workload. Both configurations still retrieve five of six reviewed passages within ten results. The first-pass p95 reflects the maximum of eight observations. Requests do not include HTTP or provider time. Use `python -m evaluation.retrieval_timing "$PRIVATE_PDF_DIR"` in the verified environment to repeat the timing protocol. [Failure analysis](BENCHMARK_FAILURE_ANALYSIS.md)

## Callout retrieval sign-off

The private publisher replay uses the same three checksummed PDFs and eight queries, same locked Python and Linux x86-64 host, with eight first-pass and 120 warm measurements per profile. Before this change, the repeated warm median/p95 was 4.60/5.71 ms for BM25 and 8.90/10.30 ms for adaptive. The final measured warm median/p95 was 3.46/4.03 ms for BM25 and 6.40/7.51 ms for adaptive. These are local timing observations across separate runs, with process and host-load variance. They do not attribute the difference to the callout change. The historical full publisher replay peaked at 78,312 KiB process RSS and the final replay at 79,200 KiB. No query-count instrumentation was added for this comparison. [Private replay record](PUBLIC_PDF_SIGNOFF_RESULTS.json)
