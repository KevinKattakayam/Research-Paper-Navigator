# Offline real-data evaluation

## Published PDFs

The test used the publisher versions of Sandve et al. (2013), Wilson et al. (2017) and Conte et al. (2024). Each article states Creative Commons Attribution terms. Checksums pin the acquired versions. The PDFs and generated highlight images stay outside Git. [Sandve et al.](https://doi.org/10.1371/journal.pcbi.1003285), [Wilson et al.](https://doi.org/10.1371/journal.pcbi.1005510), [Conte et al.](https://doi.org/10.1371/journal.pcbi.1012179)

The three PDFs contained 4, 20 and 9 pages. All 33 pages produced native text, with 456 indexed passages. The 20-page file imported through the rebuilt non-root Docker service. The worker processed the files in 0.745 s, 2.483 s and 1.555 s respectively on the eight-core Linux x86-64 test host. Highlights generated for all six hand-checked anchors took 365–418 ms. Visual checks included a three-column rule heading, a boxed project-layout example and a table caption.

The layout check exposed limitations. The parser split and ordered regions of the multi-column Sandve article imperfectly, treating the sampled numbered rules as text. It detected the Conte table caption on page 4 and returned no structured grid for that table. It instead detected a small grid on page 1. Publisher headers and author-proof marks can appear in extracted passages. The run did not measure an exhaustive reading-order, equation, bibliography, DOI, figure, bounding-box or table accuracy score.

| Retrieval configuration | Recall@1 | Recall@5 | Recall@10 | MRR@10 | nDCG@10 | Precision among returned results | Median query time | Resolved evidence |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| BM25 | .167 | .667 | .833 | .444 | .542 | .083 | 4.872 ms | 70 / 70 |
| Adaptive lexical | .667 | .833 | .833 | .750 | .772 | .083 | 24.016 ms | 154 / 154 |

Six positive anchors and two unsupported questions were selected for a narrow offline checkpoint, with one judged gold passage per positive question. Both methods missed the project-layout anchor and returned candidates for one unsupported question. Citation resolution includes duplicate evidence across queries and context expansion where applicable. This is a small, topic-specific smoke benchmark. The authorship of the judgments is internal, and unjudged results may be relevant. BM25 remains the default. [Raw PDF results](PUBLIC_PDF_RESULTS.json)

```bash
for article in 1003285 1005510 1012179; do
  curl --fail --location --max-time 25 --max-filesize 12582912 \
    "https://journals.plos.org/ploscompbiol/article/file?id=10.1371%2Fjournal.pcbi.${article}&type=printable" \
    -o "$PRIVATE_PDF_DIR/${article}.pdf"
done
.venv/bin/python -m evaluation.public_pdfs "$PRIVATE_PDF_DIR"
```

## SciFact development split

The official release contains 5,183 abstracts and the development split contains 300 claims. Of those, 188 have labeled evidence and 112 have no labeled rationale. The annotations are CC BY 4.0 and the abstract database is ODC-By 1.0 per the upstream license. The archive remains private to the evaluation environment. The raw results contain identifiers and ranks. [SciFact paper](https://aclanthology.org/2020.emnlp-main.609/), [Upstream license](https://github.com/allenai/scifact/blob/master/LICENSE.md), [Results and rankings](SCIFACT_LEXICAL_RESULTS.json)

| Configuration | Recall@1 | Recall@5 | Recall@10 | Precision@10 | MRR@10 | nDCG@10 | Median query time on positives |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Abstract-only BM25 | .686 | .867 | .914 | .098 | .782 | .810 | 14.083 ms |
| Title and abstract BM25 | .702 | .875 | .936 | .101 | .792 | .823 | 14.158 ms |

Every returned document ID resolved in the corpus. There were 3,000 returned results per configuration and zero empty rankings on the 112 negative cases. Empty-ranking rate describes the retrieval stage only. The test works at abstract-document granularity on the published development split. It does not score evidence rationale spans, entailment, abstention thresholds, PDF layout or semantic accuracy. Peak process RSS was 53,724 KiB. The checksummed archive and exact command make the result reproducible with no inference.

```bash
curl --fail --max-time 45 --max-filesize 25165824 \
  https://scifact.s3-us-west-2.amazonaws.com/release/latest/data.tar.gz \
  -o "$PRIVATE_PDF_DIR/scifact.tar.gz"
.venv/bin/python -m evaluation.scifact_lexical "$PRIVATE_PDF_DIR/scifact.tar.gz"
```

## Native layout follow-up

Sandve page 2 has three visibly separated text columns. In the stored passage order the six visible rule titles appeared as 1, 3, 5, 4, 2, 6. The document-structure projection now displays 1 through 6 in order and retains the same quotes, IDs and boxes. It reports the geometry adjustment on pages 2 and 3. FTS ranking, passage ordinals and citations stay stable. Pages without three sustained lanes or with spanning elements inside the body keep their existing order. This does not address arbitrary reading order or merged cross-gutter text blocks.

Conte page 4 Table 1 contains a one-column list between two horizontal rules. It remains unavailable as structured cells. The inspector now exposes an unverified region and links to the native text at the original location. The measured box was `[200.0, 87.631, 576.0, 205.131]` PDF points with one native passage. The original three-PDF retrieval replay retained identical ranks and all 224 returned references resolved across both profiles.

The separate Materials sample expands the layout check to a second publisher and materials science, without changing the retrieval corpus. The 11-page CC BY 4.0 PDF produced 99 passages and native text on all pages. Both manually checked headings were recovered on the expected pages. The page 4 Figure 2 caption was present and its panels remained unresolved. Figure 3 had a candidate placement. These checks cover selected anchors only and do not measure corpus-wide figure association accuracy. [Publisher article and license](https://pmc.ncbi.nlm.nih.gov/articles/PMC11312918/)

```bash
curl --fail --location --max-time 25 --max-filesize 6500000 \
  https://mdpi-res.com/d_attachment/materials/materials-17-03716/article_deploy/materials-17-03716.pdf \
  -o "$PRIVATE_PDF_DIR/materials-mdpi.pdf"
.venv/bin/python -m evaluation.public_pdfs "$PRIVATE_PDF_DIR" --materials
```

## Release sign-off replay

Wilson page 11 contains an explicit reference in a paragraph and an adjacent, separately indexed Box 3 heading above a code-style directory tree. The original literal query ranked the paragraph fourth and the heading 95th. Adaptive keyword reduction pushed the paragraph to rank 14 before paper balancing. The lexical path now checks up to six ranked text passages for an exact numbered callout with a same-page, same-section next passage title. Adaptive source-location questions keep literal terms and use ranked order. Existing segmentation, relevance labels, paper filters and source IDs remain in place.

Both profiles now recover the Wilson heading at rank 5. Recall@10 is 6/6, up from 5/6. BM25 Recall@5 increased from 4/6 to 5/6. Adaptive Recall@5 increased from 5/6 to 6/6. Existing positive first-hit ranks stayed fixed. A lower-ranked BM25 result list for the plot-data question changed, and adaptive context changed for Wilson only. All references resolved, 70 for BM25 and 153 for adaptive. These are targeted replay findings on six manually reviewed anchors, with no inferred population-wide gain. The two unsupported queries retained their previous candidate behavior.

Materials page 4 uses two overlapping placements for Figure 2 and a separate placement for Figure 3. The inspector now preserves and links both Figure 2 candidate rectangles, while Figure 3 still has a single candidate. The original PDF uses clipping and a layered composition. The inspector highlights the recorded native placement on the page and makes no selection between overlapping candidates. Vector-only figures, clipped-image reconstruction, and cross-page association remain unsupported. Conte page 4 displays a bullet list between rules, with no stable row or column cell geometry. It remains an inspectable region with exact native text and no numerical cells.

The private checkout includes runnable publisher replay scripts and the published-dataset result files. The source candidate omits the publisher-anchor scripts and per-item real-data results while retaining these methods and aggregate outcomes.
