"use strict";

let gapVersion = 0;
let gapScope = [];
const gapStatus = byId("gaps-status");
const gapResult = byId("gap-result");

const gapLabel = (value) => value.replaceAll("_", " ");

function forgetGapPaper(paperId) {
  if (!gapScope.includes(paperId)) return;
  gapVersion += 1;
  gapScope = [];
  gapResult.replaceChildren();
  byId("gap-list").replaceChildren();
  gapStatus.textContent = "Paper removed. Reload gap hypotheses for the remaining selection.";
}

async function gapPost(path, data) {
  return request(`/api/research/gaps${path}`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data),
  });
}

async function browseGaps(create) {
  const scope = [...selected];
  if (!scope.length || scope.length > 20) {
    gapStatus.textContent = "Select 1 to 20 papers before opening the gap explorer.";
    return;
  }
  gapScope = scope;
  const version = ++gapVersion;
  gapResult.replaceChildren();
  const listing = byId("gap-list");
  listing.replaceChildren();
  gapStatus.textContent = create ? "Checking cited limitations…" : "Loading gap hypotheses…";
  try {
    const generated = create ? await gapPost("/generate", { paper_ids: scope }) : null;
    const gaps = await gapPost("", { paper_ids: scope });
    if (version !== gapVersion) return;
    for (const gap of gaps) {
      const item = node("li");
      const open = node("button", "Inspect gap hypothesis");
      open.type = "button";
      open.addEventListener("click", () => gapAction(gap.id, "/inspect", scope));
      item.append(node("p", gap.reported_wording), open);
      listing.append(item);
    }
    gapStatus.textContent = gaps.length ? `${gaps.length} scoped hypotheses available.` :
      "No cited limitation or future-work field was found in the selected claims.";
    if (generated?.sample_truncated) gapStatus.textContent += " Claim sampling was capped.";
  } catch (error) {
    if (version === gapVersion) gapStatus.textContent = error.message;
  }
}

async function gapAction(id, action, scope, fields = {}) {
  const version = ++gapVersion;
  gapStatus.textContent = action.endsWith("challenge") ? "Searching for counterexamples…" : "Loading hypothesis evidence…";
  try {
    const data = await gapPost(`/${id}${action}`, { paper_ids: scope, ...fields });
    if (version === gapVersion) showGap(data, scope);
  } catch (error) {
    if (version === gapVersion) gapStatus.textContent = error.message;
  }
}

function gapReviewForm(hypothesis, scope) {
  const form = node("form");
  const choice = node("select");
  choice.setAttribute("aria-label", "Hypothesis decision");
  for (const value of ["needs_review", "approve_within_scope", "narrow_scope", "reject"]) {
    choice.append(graphOption(value, gapLabel(value)));
  }
  const notes = node("input");
  notes.setAttribute("aria-label", "Hypothesis review note");
  notes.maxLength = 800;
  notes.required = true;
  const button = node("button", "Save hypothesis review");
  form.append(choice, notes, button);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    button.disabled = true;
    try {
      await gapAction(hypothesis.id, "/reviews", scope, { decision: choice.value, note: notes.value });
    } finally {
      button.disabled = false;
    }
  });
  return form;
}

function screenCandidate(hypothesis, candidate, scope) {
  const form = node("form");
  const verdict = node("select");
  verdict.setAttribute("aria-label", `Screening verdict ${candidate.id}`);
  for (const value of ["requires_full_text_review", "insufficient_information", "related_but_different",
    "not_relevant", "partial_counterexample", "direct_counterexample"]) {
    verdict.append(graphOption(value, gapLabel(value)));
  }
  const note = node("input");
  note.setAttribute("aria-label", `Screening note ${candidate.id}`);
  note.maxLength = 800;
  note.required = true;
  const proof = node("select");
  proof.setAttribute("aria-label", `Full-text evidence ${candidate.id}`);
  proof.append(graphOption("", "Select a passage from the last evidence search"));
  const sample = candidate.discovery_record.primary.sample_evidence;
  const available = sample ? [sample, ...graphSources.filter((source) => source.paper_id === sample.paper_id && source.id !== sample.id)]
    : graphSources.filter((source) => scope.includes(source.paper_id));
  for (const passage of available) {
    proof.append(graphOption(passage.id, `${passage.filename} · Page ${passage.page} · ${passage.quote.slice(0, 70)}`));
  }
  function updateProof() {
    proof.hidden = !["partial_counterexample", "direct_counterexample"].includes(verdict.value);
    proof.required = !proof.hidden;
  }
  updateProof();
  verdict.addEventListener("change", updateProof);
  const button = node("button", "Save screening review");
  form.append(verdict, note, proof, button);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    button.disabled = true;
    try {
      await gapAction(hypothesis.id, `/counterexamples/${candidate.id}/reviews`, scope,
        { verdict: verdict.value, note: note.value, passage_id: proof.hidden ? null : proof.value });
    } finally {
      button.disabled = false;
    }
  });
  return form;
}

function candidateCard(hypothesis, candidate, scope) {
  const paper = candidate.discovery_record.primary;
  const item = node("li");
  const title = paper.sample_evidence
    ? sourceLink(paper.title, paper.sample_evidence)
    : node("a", paper.title);
  if (!paper.sample_evidence) {
    title.href = paper.landing_url;
    title.rel = "noopener noreferrer";
    title.target = "_blank";
  }
  const reviewed = candidate.latest_screening;
  item.append(title, node("p", `${paper.provider} · ${paper.sample_evidence ? "Sample full text" : paper.access === "metadata_only" ? "Metadata only" : "Abstract available"}`));
  if (paper.abstract) {
    const abstract = node("details");
    abstract.append(node("summary", "Abstract for screening"), node("p", paper.abstract));
    item.append(abstract);
  }
  if (candidate.matched_terms.length) item.append(node("small", `Matched terms: ${candidate.matched_terms.join(", ")}.`));
  item.append(node("p", reviewed ? `Reviewed: ${gapLabel(reviewed.verdict)} · ${reviewed.note}`
    : `Screening hint: ${gapLabel(candidate.screening_hint)}. Researcher review is pending.`));
  if (reviewed?.passage_id) {
    item.append(sourceLink(`Reviewed full-text evidence · Page ${reviewed.evidence_page}`,
      { id: reviewed.passage_id, filename: reviewed.evidence_filename, page: reviewed.evidence_page,
        extraction: reviewed.evidence_extraction }));
  }
  if (candidate.review_history.length > 1) {
    const history = node("details");
    const events = node("ol");
    events.append(...candidate.review_history.map((event) => node("li", `${gapLabel(event.verdict)} · ${event.note}`)));
    history.append(node("summary", "Screening review history"), events);
    item.append(history);
  }
  item.append(screenCandidate(hypothesis, candidate, scope));
  return item;
}

function showGap(data, scope) {
  gapStatus.textContent = `Hypothesis status: ${gapLabel(data.revision)}.`;
  gapResult.replaceChildren();
  const hypothesis = data.hypothesis;
  gapResult.append(node("h3", hypothesis.hypothesis), node("p", hypothesis.uncertainty),
    node("p", `Selected corpus: ${data.scope.length} papers · ${gapLabel(hypothesis.basis)}`),
    node("blockquote", hypothesis.reported_wording),
    sourceLink(`Cited limitation or future work · Page ${data.source.page}`, { ...data.source, id: data.source.passage_id }),
    node("h4", "Research question"), node("p", hypothesis.research_question));
  const details = node("details");
  details.append(node("summary", "Suggested study design and missing evidence"));
  for (const [label, values] of [["Suggested method", hypothesis.proposed_methods], ["Reported methods", hypothesis.reported_methods],
    ["Candidate datasets", hypothesis.dataset_candidates], ["Candidate metrics", hypothesis.candidate_metrics],
    ["Feasibility", hypothesis.feasibility_constraints], ["Missing context", hypothesis.missing_information]]) {
    details.append(node("p", `${label}: ${values.length ? values.map(gapLabel).join(" · ") : "Unreported"}`));
  }
  gapResult.append(details, node("h4", "Counterexample search plan"));
  const plan = node("ol");
  if (hostedWorkspace) {
    plan.append(node("li", "Search the other selected sample papers for candidate full-text passages. This does not search external indexes."));
  } else {
    plan.append(...hypothesis.search_plan.map((item) => node("li", `${item.provider} · ${item.query}`)));
  }
  gapResult.append(plan);
  const run = node("button", hostedWorkspace ? "Search selected samples" : "Authorize and run this search");
  run.type = "button";
  run.disabled = data.source_claim_review === "rejected";
  run.addEventListener("click", async () => {
    run.disabled = true;
    try {
      await gapAction(data.id, hostedWorkspace ? "/sample-challenge" : "/challenge", scope,
        hostedWorkspace ? {} : { allow_external: true });
    } finally {
      run.disabled = false;
    }
  });
  gapResult.append(run);
  if (data.runs.length) {
    const history = node("details");
    const list = node("ol");
    for (const item of data.runs) {
      const entry = node("li", `Run ${item.id} · ${gapLabel(item.status)}`);
      for (const search of item.searches) {
        const status = search.provider_outcomes?.map((value) => gapLabel(value.status)).join(", ") || "outcome pending";
        entry.append(node("p", `${search.provider} · ${search.query} · ${status}`));
      }
      list.append(entry);
    }
    history.append(node("summary", "Search and coverage history"), list);
    gapResult.append(history);
  }
  gapResult.append(node("h4", "Potential counterexamples"));
  if (data.counterexamples.length) {
    const list = node("ol");
    list.className = "matches";
    list.append(...data.counterexamples.map((candidate) => candidateCard(data, candidate, scope)));
    gapResult.append(list);
  } else {
    gapResult.append(node("p", "No counterexample candidates recorded. Search coverage may be insufficient."));
  }
  gapResult.append(gapReviewForm(data, scope));
  if (!["source_claim_rejected", "rejected_by_researcher"].includes(data.revision)) {
    gapResult.append(stressSourceButton("Stress-test this gap", hypothesis.reported_wording, { gap_id: data.id }));
  }
  if (["narrow_scope", "approve_within_scope"].includes(data.reviews[0]?.decision) &&
      !["source_claim_rejected", "contradicted_by_existing_evidence"].includes(data.revision)) {
    gapResult.append(experimentGapButton(data.id, hypothesis.research_question));
  }
  if (data.reviews.length) {
    const audit = node("ol");
    audit.append(...data.reviews.map((review) => node("li", `${gapLabel(review.decision)} · ${review.note}`)));
    gapResult.append(audit);
  }
  const exportButton = node("button", "Export hypothesis and provenance");
  exportButton.type = "button";
  exportButton.addEventListener("click", () => {
    const link = node("a");
    const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
    link.href = url;
    link.download = `research-gap-${data.id.slice(0, 12)}.json`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  });
  gapResult.append(exportButton);
}

byId("generate-gaps").addEventListener("click", () => browseGaps(true));
byId("load-gaps").addEventListener("click", () => browseGaps(false));
