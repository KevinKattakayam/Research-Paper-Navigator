# Architecture

## Local foundation

```mermaid
flowchart LR
  U[Local researcher] --> H[FastAPI]
  H --> I[Bounded PDF ingestion]
  I --> P[PyMuPDF parser]
  I --> S[(SQLite corpus and FTS5)]
  H --> S
  S --> E[Ranked passages and resolvable citations]
  E --> U
```

Use a modular monolith. Separate PDF extraction, storage, retrieval, and HTTP transport. The local workspace runs with one database file and no model or external service. Preserve `src/` as the separate legacy implementation.

A paper ID derives from the SHA-256 digest of its exact upload bytes. A passage carries its parser version, paper identity, one-based PDF page, region coordinates in PDF points, element type, and source text. Database commits persist the original and its passages together. Version grouping across different byte fingerprints will require bibliographic identity and explicit version relationships. Search filters are applied before ranking. An evidence response exposes stored passages as quotations and abstains on an empty result. Matching text alone offers no assurance of scientific entailment.

Optional OCR runs only on image pages with no extracted native text. It recognizes the displayed page orientation, then maps boxes back to original page coordinates for citations. The database stores the extraction method per passage and records which pages exceeded the OCR budget, exceeded raster dimensions or failed recognition. Schema version 2 backfills born-digital passages as native while retaining their original citation IDs.

The HTTP service is for a trusted local user. Network exposure and team deployments depend on identity, workspace isolation, audit and retention controls, abuse limits, and parser isolation. External fetching and model calls require opt-in adapters with their own boundaries. PostgreSQL becomes a candidate when concurrent multi-user workload warrants it. Dense retrieval should be evaluated as a separately configurable adapter before fusion is enabled by default.
