"use strict";

let stressVersion = 0;
let stressScope = [];
let stressSource = null;
let stressPrevious = null;
const stressInput = byId("stress-input");
const stressStatus = byId("stress-status");
const stressResult = byId("stress-result");
const stressHistory = byId("stress-history");
const stressLabels = {
  support: "Supporting evidence candidates",
  conflict: "Potential counterevidence",
  qualification: "Qualifying evidence",
  alternative: "Possible alternative explanations",
  limitations: "Methodological limitations",
};

function stressPost(path, body) {
  return request(`/api/research/stress${path}`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
}

function setStressSource(text, source) {
  stressInput.value = text;
  stressInput.readOnly = Boolean(source);
  stressOrigin.textContent = "Using the selected saved research artifact.";
  stressOrigin.hidden = !source;
  byId("stress-clear").hidden = !source;
  stressSource = source;
}

const stressOrigin = byId("stress-origin");

function stressSourceButton(label, text, source) {
  const button = node("button", label);
  button.type = "button";
  button.addEventListener("click", () => {
    stressPrevious = null;
    setStressSource(text, source);
    revealResearchPanel("stress-title");
  });
  return button;
}

byId("stress-clear").addEventListener("click", () => {
  setStressSource(stressInput.value, null);
  stressInput.focus();
});

function forgetStressPaper(paperId) {
  if (!stressScope.includes(paperId)) return;
  stressVersion += 1;
  stressPrevious = null;
  setStressSource("", null);
  stressResult.replaceChildren();
  stressHistory.replaceChildren();
  stressStatus.textContent = "A source paper was removed. Choose the remaining papers and run a new assessment.";
}

function stressCitation(item) {
  return sourceLink(`${item.filename} · Page ${item.page}`, item);
}

async function loadStressHistory(paper_ids, token) {
  const history = await stressPost("/history", { paper_ids });
  if (token !== stressVersion) return;
  stressHistory.replaceChildren();
  for (const item of history) {
    const row = node("li");
    const button = node("button", `${item.conclusion.slice(0, 130)} · ${item.created_at}`);
    button.type = "button";
    button.addEventListener("click", () => stressAction(`/${item.id}/inspect`, { paper_ids }));
    row.append(button);
    stressHistory.append(row);
  }
  return history.length;
}

async function stressAction(path, body) {
  const token = ++stressVersion;
  stressScope = [...body.paper_ids];
  stressStatus.textContent = path === "" ? "Searching selected papers in both directions…" : "Loading saved assessment…";
  try {
    const result = await stressPost(path, body);
    if (token !== stressVersion) return;
    renderStress(result);
    await loadStressHistory(body.paper_ids, token);
    return true;
  } catch (error) {
    if (token === stressVersion) stressStatus.textContent = error.message;
  }
}

function stressReviewForm(result) {
  const form = node("form");
  const choice = node("select");
  choice.setAttribute("aria-label", "Stress-test outcome");
  for (const state of ["requires_further_investigation", "supported_within_reviewed_evidence", "partially_supported",
    "requires_qualification", "conflicting_evidence_exists", "not_scientifically_comparable", "insufficient_evidence"]) {
    choice.append(graphOption(state, state.replaceAll("_", " ")));
  }
  const note = node("textarea");
  note.setAttribute("aria-label", "Stress-test review rationale");
  note.required = true;
  note.maxLength = 800;
  const fieldset = node("fieldset");
  fieldset.append(node("legend", "Cite up to eight reviewed passages"));
  const sources = new Map();
  for (const [lane, values] of Object.entries(result.panels)) {
    for (const item of values) {
      const reference = sources.get(item.id) ?? { item, lanes: [] };
      reference.lanes.push(stressLabels[lane]);
      sources.set(item.id, reference);
    }
  }
  for (const [id, { item, lanes }] of sources) {
    const label = node("label");
    const checkbox = node("input");
    checkbox.type = "checkbox";
    checkbox.value = id;
    label.append(checkbox, ` ${item.filename} · Page ${item.page} · ${lanes.join(", ")} · ${item.quote.slice(0, 85)}`);
    fieldset.append(label);
  }
  const save = node("button", "Save stress-test review");
  form.append(choice, note, fieldset, save);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const ids = Array.from(fieldset.querySelectorAll("input:checked"), (check) => check.value);
    if (ids.length > 8) {
      stressStatus.textContent = "Select at most eight citations.";
      return;
    }
    save.disabled = true;
    try {
      await stressAction(`/${result.id}/reviews`, { paper_ids: result.paper_ids, outcome: choice.value,
        note: note.value, evidence_ids: ids });
    } finally {
      save.disabled = false;
    }
  });
  return form;
}

function renderStress(result) {
  stressResult.replaceChildren();
  const stage = result.stale_reasons.length ? "Requires review" : result.review_status === "unreviewed" ?
    result.automated_status.replaceAll("_", " ") : result.review_status.replaceAll("_", " ");
  stressStatus.textContent = `Assessment status · ${stage}`;
  stressResult.append(node("h3", result.conclusion), node("p",
    `${result.coverage.retrieved_papers.length} of ${result.coverage.paper_count} selected papers supplied candidate passages.`));
  if (result.stale_reasons.length) {
    stressResult.append(node("p", `Sources changed · ${result.stale_reasons.map((item) => item.replaceAll("_", " ")).join(", ")}.`));
  }
  if (result.original_sources.length) {
    const original = node("ul");
    for (const item of result.original_sources) {
      const entry = node("li");
      entry.append(stressCitation(item));
      original.append(entry);
    }
    stressResult.append(node("h4", "Original conclusion sources"), original);
  }
  for (const [lane, label] of Object.entries(stressLabels)) {
    const panel = node("details");
    panel.open = lane === "support" || lane === "conflict";
    const items = result.panels[lane];
    panel.append(node("summary", label));
    if (!items.length) panel.append(node("p", "No candidates were retrieved in this lane."));
    for (const item of items) {
      panel.append(node("blockquote", item.quote), stressCitation(item));
      if (item.relationship_id) panel.append(node("small", " · Linked by a reviewed claim relationship"));
    }
    stressResult.append(panel);
  }
  if (result.comparisons.length) {
    const comparisons = node("details");
    comparisons.append(node("summary", "Experimental compatibility"));
    for (const pair of result.comparisons) {
      comparisons.append(node("h4", pair.statement), node("p", pair.explanation));
      const facets = node("ul");
      if (pair.numeric.status === "compared") {
        comparisons.append(node("p", `Reported point-value difference · ${pair.numeric.absolute_difference} ${pair.numeric.unit.replaceAll("_", " ")}. ${pair.numeric.limitation}`));
      }
      for (const facet of pair.findings) {
        facets.append(node("li", `${facet.facet.replaceAll("_", " ")} · ${facet.state} · ${facet.left.map((entry) => entry.exact_value).join(", ") || "unavailable"} / ${facet.right.map((entry) => entry.exact_value).join(", ") || "unavailable"}`));
      }
      comparisons.append(facets);
    }
    stressResult.append(comparisons);
  }
  if (result.reporting_assessments.length) {
    const reporting = node("details");
    reporting.append(node("summary", "Reproducibility limitations"));
    for (const record of result.reporting_assessments) {
      reporting.append(node("h4", record.filename));
      for (const item of record.limitations) {
        const line = node("p", `${item.label} · ${item.state.replaceAll("_", " ")} `);
        if (item.citation) line.append(stressCitation(item.citation));
        reporting.append(line);
      }
    }
    stressResult.append(reporting);
  }
  const execution = node("details");
  execution.append(node("summary", "Search trace and scope"));
  for (const [lane, trace] of Object.entries(result.retrieval_trace)) {
    execution.append(node("p", `${stressLabels[lane]} · ${trace.state} · ${(trace.executed_queries ?? [trace.query]).join(" / ")}`));
    for (const step of trace.stages) execution.append(node("small", ` ${step.stage} · ${step.state}`));
  }
  stressResult.append(execution);
  const checks = node("ul");
  for (const step of result.verification_steps) checks.append(node("li", step));
  stressResult.append(node("h4", "Verification steps"), checks, node("p", result.limitations.join(" ")));
  if (!result.stale_reasons.length) stressResult.append(stressReviewForm(result));
  if (result.reviews.length) {
    const audit = node("ul");
    for (const event of result.reviews) audit.append(node("li", `${event.outcome.replaceAll("_", " ")} · ${event.note} · ${event.created_at}`));
    stressResult.append(node("h4", "Review history"), audit);
  }
  const revise = node("button", "Revise conclusion");
  revise.type = "button";
  revise.addEventListener("click", () => {
    stressPrevious = result.id;
    setStressSource(result.conclusion, null);
    stressInput.focus();
  });
  const download = node("button", "Export stress-test JSON");
  download.type = "button";
  download.addEventListener("click", () => receiveDownload(new Blob([JSON.stringify(result, null, 2)], {
    type: "application/json",
  }), "conclusion-stress-test.json"));
  const actions = node("div");
  actions.className = "paper-actions";
  actions.append(revise, download, impactButton("Trace stress-test dependencies", "stress_test", result.id, result.paper_ids));
  stressResult.append(actions);
}

function selectedStressPapers() {
  const paper_ids = [...selected];
  if (paper_ids.length < 1 || paper_ids.length > 8) {
    stressStatus.textContent = "Select one to eight papers in the library.";
    return null;
  }
  return paper_ids;
}

byId("stress-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const paper_ids = selectedStressPapers();
  if (!paper_ids) return;
  const hybrid = byId("stress-hybrid").checked;
  const decompose = byId("stress-decompose").checked;
  const allow_external = byId("stress-consent").checked;
  if ((hybrid || decompose) && !allow_external) {
    stressStatus.textContent = "Confirm external query processing to enable provider search options.";
    return;
  }
  const revision = stressPrevious;
  const saved = await stressAction("", { paper_ids, hybrid, decompose, allow_external, previous_id: revision,
    ...(stressSource ?? { conclusion: stressInput.value.trim() }) });
  if (saved && stressPrevious === revision) stressPrevious = null;
});

byId("stress-history-button").addEventListener("click", async () => {
  const paper_ids = selectedStressPapers();
  if (!paper_ids) return;
  const token = ++stressVersion;
  stressScope = paper_ids;
  stressStatus.textContent = "Loading stress-test history…";
  try {
    const count = await loadStressHistory(paper_ids, token);
    if (token === stressVersion) stressStatus.textContent = count ? `${count} saved stress tests.` : "No saved stress tests in this scope.";
  } catch (error) {
    if (token === stressVersion) stressStatus.textContent = error.message;
  }
});
