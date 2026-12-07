# V2.1 scientific result comparability evaluation

## Reviewed corpus and ground truth

| ID | CC BY publisher article | Reviewed location | Local PDF SHA-256 |
| --- | --- | --- | --- |
| A | [A General Framework for Activation Function Optimization Based on Mollification Theory](https://www.mdpi.com/2227-7390/14/1/72), *Mathematics* 14(1), 72 (2026) | Table 1, PDF page 12/23 | `aca82137bc1626ea8cebbe8be6d9b7526921dd37f243ff79a4b2a60c753be2a8` |
| B | [Probabilistic Attention Map: A Probabilistic Attention Mechanism for Convolutional Neural Networks](https://www.mdpi.com/1424-8220/24/24/8187), *Sensors* 24(24), 8187 (2024) | Tables 3–4, PDF page 12/16 | `f54efc05b502d7076f2ea3e3cbfdece6a56f958da32103215b1fe2b5365ad039` |
| C | [Analyzing Parameter-Efficient Convolutional Neural Network Architectures for Visual Classification](https://www.mdpi.com/1424-8220/25/24/7663), *Sensors* 25(24), 7663 (2025) | Table 4, PDF page 26/33 | `dc400478e4747643d3686b51414995e2f6545d716a9d64d1254aaee9c52f8498` |

The ten pairs cover matched conditions, different datasets and metric labels, test versus validation, architecture changes and uncertain baseline execution. The user independently inspected the PDF table-page captures, confirmed all 20 numerical entries and pagination, and approved the frozen verdicts in order: Comparable; Not directly comparable; Not directly comparable; Comparable; Comparable; Not directly comparable; Insufficient evidence; Not directly comparable; Not directly comparable; Not directly comparable. Case 7 retains uncertainty about whether the referenced baseline was rerun. Paper B reports means ± standard deviations over five trials. In cases 8 and 9, C's `94.68` is the ResNet-26 cell in Table 4, not the identically valued WRN-28-10 cell in Table 5.

This is **AI-assisted independent source verification followed by user approval of the captures**, not independent human peer review. The selection manifest, annotations, PDFs, captures and predictions stay outside Git. The application never reads gold values or verdicts during prediction. One CIFAR-100 split field was excluded from scoring because its value was not established by the approved review; no numerical or verdict label changed.

## Method and measured result

`evaluation.result_replay` takes private paper paths and result selectors (paper, PDF page, table, row, column, optional group and dataset), without expected scores or verdicts. It runs the existing PDFium worker, exact-glyph table subpassages, geometric row/column/caption association and deterministic comparison engine. Each extracted field retains its own citation. B's reported mean, standard deviation and five-trial interpretation require three linked passages. Ambiguity abstains; no performance winner is emitted. The existing `evaluation.result_comparability` scorer compares predictions to the reviewed private JSONL.

```bash
/tmp/rpn-v21-venv/bin/python -m evaluation.result_replay \
  /tmp/rpn-v21-benchmark-input.json /tmp/rpn-v21-predictions.jsonl
/tmp/rpn-v21-venv/bin/python -m evaluation.result_comparability \
  /tmp/rpn-v21-reviewed-gold.jsonl /tmp/rpn-v21-predictions.jsonl
```

For another corpus, the private manifest has a `papers` map of IDs to authorized PDF paths and `pairs` with unique `pair_id` and two `results` selectors. Gold JSONL needs the same pair IDs, an approved verdict and two profiles. Each profile lists only independently reviewed `fields` and may include `citation` criteria (`page`, `table`, `row`, `column`, `score_quote`). Omit unassessed fields; never fill them from predictions. The replay makes no model or provider call.

| Check | Correct / assessed |
| --- | ---: |
| Reported numerical entries | 20 / 20 |
| Dataset labels | 20 / 20 |
| Metric labels | 20 / 20 |
| Exact PDF page, table, row, column and score quote | 20 / 20 |
| All reviewed field strings | 139 / 139 |
| Explicitly missing table fields | 44 / 44 |
| Comparability verdict | 10 / 10 |
| Unsupported winner declarations | 0 / 10 pairs |

The 20 entries repeat some cells across pairs. Selectors supply row, column, table and sometimes dataset hints, so dataset and metric scores measure correct association with selected results, not blind open-domain identification. Citation checks compare the reviewed table identity and exact text; they do not establish that every hosted PDF highlight has been visually checked. The first replay missed 11 split fields because B's CIFAR-10 testing description is in Section 4.1, away from its tables. A bounded same-paper context window corrected ten; the remaining CIFAR-100 split was excluded from scored ground truth because it lacked independent annotation. Final replay has no scored failures and one unassessed split.

## Limits and hosted gate

Three related papers and ten selected pairs cannot establish broad scientific accuracy. Literal metric labels can differ while representing similar calculations. A shared table supports descriptive comparison, never statistical superiority. Reference markers do not establish baseline execution provenance. Only native cells with unique geometry are suggested; image-only and ambiguous tables abstain. C has 33 PDF pages, beyond the existing 24-page hosted upload limit, so its benchmark was local. A and B fit the bounded hosted profile after the passage-ceiling adjustment. Staging migration 039–040, deployment, authenticated use and production acceptance remain separate gates. Synthetic regressions are excluded from these real-paper counts.
