# Competitive analysis and research hypotheses

Public documentation reviewed December 3, 2026. These are documented product capabilities. No controlled product trial was run.

| System | Existing approach | Navigator differentiation to evaluate |
| --- | --- | --- |
| Elicit | Systematic review workflow with screening and evidence extraction backed by quotations. [Systematic Literature Reviews](https://elicit.com/solutions/systematic-review) | Preserve reviewer revisions and test whether page-region provenance reduces evidence verification time. |
| SciSpace | PDF chat, paper search, review and extraction workflows. [SciSpace tools](https://scispace.com/) | Independently assess exact quote and citation validity on uploaded files with manually annotated hard negatives. |
| Scite | Citation-context classification and source sentences indicating citation intent. [Scite paper](https://doi.org/10.1162/qss_a_00146) | Compare the claims themselves using explicit experimental conditions and record reviewer corrections. |
| Consensus | Groups returned evidence by stance and provides study characteristics. [Consensus Meter](https://help.consensus.app/en/articles/10069920-the-consensus-meter), [Study Snapshot](https://help.consensus.app/en/articles/10065008-using-the-study-snapshot) | Show why specific result pairs are comparable, partially comparable or unresolved and let researchers inspect both exact passages. |
| ResearchRabbit | Seed-based recommendations, collections and citation network exploration. [Citation map guide](https://learn.researchrabbit.ai/en/articles/17309356-how-to-read-the-citation-map-in-researchrabbit) | Use discovery to challenge a proposed gap and preserve the searched scope, counterexamples and stopping conditions. |
| Connected Papers | Similarity graph derived from co-citation and bibliographic coupling. [Graph methodology](https://www.connectedpapers.com/about) | Link claim-level relationships to full-text evidence and distinguish graph similarity from empirical comparability. |
| Semantic Scholar | Academic Graph for paper metadata, authors and citations. [Academic Graph API](https://api.semanticscholar.org/api-docs/), [Platform paper](https://arxiv.org/abs/2301.10140) | Keep metadata provenance separate from extracted text and measured claim verification. |
| NotebookLM | Source-based chat with citations to source material. [Google Help](https://support.google.com/gemininotebook/answer/16269187?hl=en) | Make citation resolution and provenance checks reproducible offline and record scientific assumptions explicitly. |

## Workflow gaps to investigate

Product documentation suggests that reviewing comparability, challenging corpus-level gaps and tracing reproducibility judgments merit a dedicated evaluation. Documentation alone cannot establish that a competitor lacks these workflows. The strongest proposed contribution combines experiment context, exact bidirectional evidence, reviewer decisions and a replayable evaluation suite. Novelty, priority and superiority remain unestablished.

| Hypothesis | Control | Evaluation |
| --- | --- | --- |
| Region-level provenance makes verification faster while preserving accuracy. | Document or page citations | Randomized reviewer crossover with time to verify, correctness and agreement. Include rotated, multicolumn and scanned layouts. |
| Context checks reduce false contradictions caused by domain shifts. | Embedding similarity and NLI on the same passage pairs | Held-out study families, adjudicated sample/dataset/unit mismatches, per-class precision/recall, macro-F1 and abstention. |
| Targeted counterexample search improves the defensibility of corpus gap candidates. | Same pipeline without counterexample search | Blinded reviewers judge exact evidence, scope and missed counterexamples using fixed query budgets. |
| Explicit reproducibility evidence leads to more consistent decisions. | Direct model-generated rubric ratings | Compare per-item precision/recall, weighted agreement and missing/inaccessible/not-applicable confusion. |
| Hybrid retrieval improves evidence recall within CPU latency constraints. | BM25 and dense retrieval separately | Same corpus and splits, Recall@K, MRR, nDCG, latency and memory. Replay with and without fusion, reranking and context selection. |

## Known related work and evaluation inputs

- SciFact provides scientific claim labels and rationale evidence. It is a candidate for claim verification and has limited coverage of experimental comparability. [SciFact paper](https://aclanthology.org/2020.emnlp-main.609/)
- QASPER links questions and answers to NLP papers and relevant evidence. Check corpus and paper redistribution terms before using or packaging it. [QASPER paper](https://aclanthology.org/2021.naacl-main.365/)
- PubMedQA evaluates yes, no and maybe reasoning over biomedical abstracts. It does not directly measure full-text PDF page or bounding-box fidelity. [PubMedQA paper](https://aclanthology.org/D19-1259/)

Use independent annotation and adjudication for critical labels. Split by paper family, prevent annotation leakage into prompts and tuning, archive exact configurations, and compare abstention at matched coverage. Published or licensed datasets require artifact-level license and redistribution review. Use human assessment for scientific interpretation and optional model judges for exploratory triage.

## Experimental evidence and potential publication

See the validation log for synthetic software acceptance evidence. No comparative product measurements, representative benchmark results or reviewer measurements exist yet. A reproducible annotation and evaluation study focused on comparability could support an empirical information retrieval or scholarly-document-processing submission after a larger related-work review and external validation.

## Retrieval continuation

SciFact's upstream task identifies scientific claim verification labels and evidence rationales. QASPER's upstream task concerns paragraph-level evidence for questions over NLP papers. These differ from PDF layout and OCR evaluation and should be reported as separate tracks. A representative retrieval run still needs a frozen split, adjudicated paragraph-to-passage mappings, document redistribution review, an authorized provider and an agreed spend limit. [SciFact project](https://github.com/allenai/scifact), [QASPER baseline project](https://github.com/allenai/qasper-led-baseline)

The current A–D workflow comparison uses prescribed vectors on three original synthetic PDFs. It measures deterministic scope, ranking and citation handling under controlled inputs. It supplies no evidence of semantic model quality or scientific superiority. [Raw workflow results](HYBRID_FIXTURE_RESULTS.json)

## Context-aware comparison and counterexample baselines

SciFact tests claim support and refutation against abstracts with rationale annotations. SciFact-Open expands the search corpus and uses pooled relevance judgments. SciREX represents document-level relations between scientific entities. These are useful ingredients, while experiment-level comparability and review need separately annotated evidence for dataset version, protocol, population, metric definition and uncertainty. [SciFact](https://aclanthology.org/2020.emnlp-main.609/), [SciFact-Open](https://aclanthology.org/2022.findings-emnlp.347/), [SciREX](https://aclanthology.org/2020.acl-main.670/)

The comparison fixture contrasts a deliberately simple context-free numeric rule with literal context gating. It includes a known direct contradiction on which the offline gate abstains. A stronger future comparison should use the same held-out, researcher-adjudicated pairs across a context-free semantic classifier, context gate only, and context gate plus semantic classifier, with per-class precision, recall, abstention and agreement. The synthetic sample provides a regression check and no representative superiority claim. [Comparison fixture results](COMPARISON_FIXTURE_RESULTS.json)

Literature-based discovery has precedent in Swanson's synthesis of disconnected literature. Graph recovery later reconstructed the path with recorded predicates and source evidence. The proposed gap work tests the opposite question as well: whether a plausible within-corpus gap survives targeted searches for contrary studies. Compare limitations-only candidate generation with a counterexample-guided approach using identical corpora, bounded provider requests, reviewer-blinded false-gap scoring, search coverage, and explicit abstract/full-text scope. [Swanson's 1986 study](https://pubmed.ncbi.nlm.nih.gov/3797213/), [Context-driven literature discovery study](https://pmc.ncbi.nlm.nih.gov/articles/PMC4888806/)

## Discovery provider selection

Crossref supports deposited metadata filtering and references, with separate public request classes. arXiv offers queryable Atom metadata, including journal references and author-supplied DOI links, under a single-connection rule. This slice deliberately leaves Europe PMC, OpenAlex, Semantic Scholar, and Unpaywall as follow-on adapters. Europe PMC provides a citation network and full-text metadata. OpenAlex has distinct keyed access and pagination conditions. Semantic Scholar and Unpaywall would need their own request budget, provenance and access-policy tests before integration. [Crossref access and limits](https://www.production.crossref.org/documentation/retrieve-metadata/rest-api/access-and-authentication/), [arXiv API manual](https://info.arxiv.org/help/api/user-manual.html), [arXiv API terms](https://info.arxiv.org/help/api/tou.html), [Europe PMC API](https://dev.europepmc.org/RestfulWebService), [OpenAlex authentication](https://help.openalex.org/api/authentication/), [Semantic Scholar API](https://api.semanticscholar.org/api-docs/graph), [Unpaywall API](https://unpaywall.org/products/api)

## Counterexample challenge replay

The implemented limitations-only baseline emits hypotheses from the same exact source disclosures as the challenge workflow. The latter adds two inspectable literature queries, returned-source access flags, and human screening before drawing a corpus-scoped revision. An authored replay of seven audit states checks state transitions, including unreviewed results, direct and partial counterexamples, and expired approval after a new search. The limitations-only policy matched one authored state and the challenge policy matched all seven. The expected transitions were specified by the policy design. The experiment measures replay correctness, while real counterexample recall, false gap rates, reviewer agreement and cost remain unmeasured. [Raw fixture results](GAP_REVISION_FIXTURE_RESULTS.json)

For a research evaluation, have independent reviewers select source disclosures and establish an adjudicated pool of available counterexamples with recorded access levels. Hold the corpus and query budgets fixed. Compare limitation-only, targeted search, and targeted search with full-text provenance gates. Report the number of proposed, reviewed, narrowed and disproven gaps, missed counterexamples, query counts and inter-reviewer agreement. Preserve timing and access limitations so corpus coverage can be reproduced.

## Reproducibility assessment evaluation

The NeurIPS reproducibility program describes author reporting checklists, code submission, and a reproducibility challenge as distinct mechanisms. ACM's artifact policy describes separate checks for artifacts and for whether results were independently obtained. Navigator preserves this distinction by showing reporting, citation coverage and review separately from artifact access and experiment execution. These publications inform rubric evaluation and do not establish scientific superiority. [Pineau et al.](https://www.jmlr.org/papers/v22/20-303.html), [ACM artifact review and badging](https://www.acm.org/publications/policies/artifact-review-badging-current)

An authored replay matched five of seven reporting states and resolved all three returned citations. It exposes a topic-only false positive and a paraphrased seed false negative. Compare this indicator baseline with a direct model-only rubric and citation-constrained extraction using identical, independently labeled paper families. Record state confusion, exact citation precision, review time, reviewer agreement, abstention and access barriers. For a representative corpus, confirm artifact-level redistribution terms before collection, retain only permitted evidence, and adjudicate missing and inapplicable cases separately. [Raw fixture results](REPRODUCIBILITY_FIXTURE_RESULTS.json)

## Numerical verification and synthesis evaluation

Use a frozen annotated corpus with exact operand spans or table regions, original precision, units, direction, comparator group, dataset version, evaluation protocol, and matched or incompatible study pairs. Record separate scores for source selection, numeric parsing, compatibility rejection, rounded arithmetic and source resolution. Compare a string-only numeric extraction baseline, the deterministic calculator without context, and the full gated workflow. Include zero baselines, ambiguous headers and incompatible populations. Independently verify redistributable material before adding it to the repository.

For synthesis and conclusion stress testing, build an adjudicated evidence matrix with supporting and conflicting passages and explicit unknown cells. Use matched retrieval budgets to compare a supporting-evidence-only baseline and active contradiction retrieval. Report missing context, unsupported conclusions, counterexample recall and false cross-study comparisons separately.

## Directional conclusion stress-test replay

SciFact annotates support and refutation with rationales. SciFact-Open pools candidate evidence from multiple retrieval systems, including cases with both supporting and refuting evidence. The local stress test adds explicit methodological compatibility, uncertainty and reviewer decisions to directional passage selection. A representative study would compare equally sized BM25 candidate pools and the directional pipeline, plus separate ablations for lexical cues, graph links and compatibility gating. Independently annotate agreement, conflict, qualification, study comparability and unresolved evidence. Report evidence precision, counterevidence recall, false support, unsupported conclusions, qualification accuracy, adjudicator agreement, API calls and latency. [SciFact](https://aclanthology.org/2020.emnlp-main.609/), [SciFact-Open](https://aclanthology.org/2022.findings-emnlp.347/)

The authored eight-paper fixture has one designed opposing passage. The topical support lane found zero of one and the conflict lane found one of one. This checks directional retrieval plumbing and supplies no representative scientific performance estimate. No external data was redistributed. For future SciFact evaluation, review the upstream license and verify the rights of the specific released annotations and underlying abstracts before redistributing artifacts. [Raw fixture results](STRESS_FIXTURE_RESULTS.json), [Upstream license](https://github.com/allenai/scifact/blob/master/LICENSE.md)

## Dependency-aware evidence impact

W3C PROV describes entities, activities, derivation, revision and invalidation. VisTrails records change-based provenance for evolving scientific workflows. Navigator applies versioned provenance to research artifacts with exact passage and table-cell identifiers and review events. Its design separates source-changing edges from history navigation and retains identity-only tombstones after source removal. Compare it with flat citation links and direct-neighbor invalidation using authored graphs and, later, reviewer-labeled derived claims and workflows. Measure dependency coverage, missed and unnecessary stale results, isolation, and traversal cost. Current evidence is deterministic software acceptance on scoped fixtures. Scientific efficacy and cross-product superiority remain unmeasured. [W3C PROV Data Model](https://www.w3.org/TR/prov-dm/), [VisTrails Provenance Challenge paper](https://doi.org/10.1002/cpe.1237)

## Auditable study selection

PRISMA 2020 describes reporting of the identification, screening and selection process, including reviewer roles and automation. The local review records protocol versions, human decisions, recorded search scope and exact full-text extraction citations. Fixture and mock acceptance validate state transitions and traceability. Evaluating reproducibility would require independent reviewers applying frozen inclusion criteria and comparing reviewer agreement, screening trace completeness and extraction citation integrity across assisted and manual review. No formal PRISMA compliance, reviewer performance or scientific advantage is claimed. [PRISMA 2020 statement](https://www.bmj.com/content/372/bmj.n71), [PRISMA explanation and examples](https://www.bmj.com/content/372/bmj.n160)

## Reproducible report provenance

Reports make earlier scientific workflow outputs inspectable through a revision-specific chain of artifacts and source references. The software evaluation checks exact citation resolution, stale export rejection, and source erasure. Context-aware contradiction, retrieval and conclusion robustness still need the separate comparative scientific evaluations specified above. Report composition and workflow recovery were exercised as engineering behavior using authored fixtures.

## Held-out provenance and redistribution

Ai2's SciFact license distinguishes claim and evidence annotations (CC BY 4.0), the S2ORC-derived abstract corpus (ODC-By 1.0) and repository code (Apache 2.0). The QASPER dataset card labels its annotated release CC BY 4.0. Check the terms of the specific artifact before reuse, including the separate terms of any PDF used for page coordinates or repackaging. This milestone imported neither dataset. [SciFact upstream license](https://github.com/allenai/scifact/blob/master/LICENSE.md), [Ai2 QASPER dataset card](https://huggingface.co/datasets/allenai/qasper), [QASPER paper](https://aclanthology.org/2021.naacl-main.365/)

The retrieval CLI accepts a separate provenance document containing dataset and version, license and terms URL, held-out split, annotation procedure, and the exact judgment-manifest SHA-256. It refuses a changed manifest and checks that every gold passage belongs to the declared corpus scope. Use checksummed JSONL judgments and a frozen corpus to compare BM25 and adaptive lexical retrieval offline. Dense, hybrid and reranking profiles on real annotated corpora still require separately authorized model runs. Existing fixture profiles use prescribed responses.

```bash
.venv/bin/python -m evaluation.research_retrieval --corpus approved.sqlite3 \
  --manifest held-out.jsonl --provenance held-out-provenance.json
```

## Real-data retrieval evidence

The strongest measured result is deterministic ranking on SciFact's labeled development claims. Adding title terms to abstract BM25 raised document Recall@10 from .914 to .936. The PDF smoke run found the same five of six gold passages at ten with BM25 and adaptive lexical ranking. Adaptive lexical improved early ranking on that small sample and took more query time. Neither result establishes scientific novelty. The benchmark rates documents and passages rather than evidence entailment, and both corpus sizes and question sources matter. The existing context-aware comparison, counterexample, stress and invalidation experiments still require independent paired scientific judgments to establish their effects. [Methods and results](REAL_DATA_EVALUATION.md)

The adaptive context lookup optimization preserved the exact ranking and context IDs in the publisher PDF replay while reducing measured latency. The SciFact misses and the evidence-sufficiency protocol are documented separately. Future comparison schedules remain independent of the code-level tests. Context-aware contradiction, counterexample-driven gaps and multi-direction stress testing have authored fixtures, while dependency invalidation has lifecycle tests. Representative comparative scientific accuracy and the held-out sufficiency protocol remain unmeasured. [Failure analysis](BENCHMARK_FAILURE_ANALYSIS.md)

The sign-off patch follows explicit inline references to adjacent titled passages and routes adaptive source-location questions through literal ranking. It recovered the missing publisher passage in both profiles. The 6/6 replay was intentionally diagnostic and remains separate from representative generalization claims. Independent evidence-span, entailment, and scientific accuracy measurements are still pending. [Real-data replay](REAL_DATA_EVALUATION.md)
