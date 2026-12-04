"use strict";

const reproStatus = byId("repro-status");
let reproVersion = 0;
let reproSelection = [];
let reproRuns = [];

const reportingLabels = {
  fully_reported: "Fully reported",
  partially_reported: "Partially reported",
  not_found: "Not found in available evidence",
  not_applicable: "Not applicable",
  unverifiable: "Unverifiable",
};

function reproPost(path, data) {
  return request(`/api/research/reproducibility${path}`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data),
  });
}

function reproButton(text) {
  const button = node("button", text);
  button.type = "button";
  return button;
}

function reproField(label, input) {
  const wrapper = node("label", label + " ");
  wrapper.append(input);
  return wrapper;
}

function forgetReproducibilityPaper(paperId) {
  if (!reproSelection.includes(paperId)) return;
  reproVersion += 1;
  reproRuns = [];
  byId("repro-results").replaceChildren();
  byId("repro-history").replaceChildren();
  reproStatus.textContent = "Paper removed. Choose the remaining papers to assess.";
}

async function editReproRubric() {
  const area = byId("repro-rubric-fields");
  if (area.children.length) return;
  try {
    const rubric = await request("/api/research/reproducibility/rubric");
    for (const item of rubric.dimensions) {
      const row = node("fieldset");
      row.dataset.dimension = item.key;
      const included = node("input");
      included.type = "checkbox";
      included.checked = true;
      const weight = node("input");
      weight.type = "number";
      weight.min = 1;
      weight.max = 20;
      weight.value = item.weight;
      const requirement = node("input");
      requirement.type = "text";
      requirement.value = item.requirement;
      requirement.maxLength = 240;
      const applicability = node("select");
      applicability.append(graphOption("reviewer_decides", "Reviewer may mark inapplicable"),
        graphOption("required", "Required"));
      row.append(node("legend", item.label), reproField("Include dimension", included),
        reproField("Weight", weight), reproField("Required evidence", requirement),
        reproField("Applicability", applicability));
      area.append(row);
    }
  } catch (error) {
    reproStatus.textContent = error.message;
  }
}

function reproRubric() {
  const fields = [...byId("repro-rubric-fields").querySelectorAll("fieldset")];
  if (!fields.length) return {};
  const dimensions = fields.filter((field) => field.querySelector("input[type=checkbox]").checked).map((field) => ({
    key: field.dataset.dimension, weight: field.querySelector("input[type=number]").valueAsNumber,
    requirement: field.querySelector("input[type=text]").value, applicability: field.querySelector("select").value,
  }));
  const partial = byId("repro-partial").valueAsNumber;
  if (!dimensions.length || !Number.isInteger(partial) || partial < 0 || partial > 100 ||
      dimensions.some((item) => !Number.isInteger(item.weight) || item.weight < 1 || item.weight > 20 || !item.requirement.trim())) {
    throw new Error("Select a dimension and enter valid weights, required evidence and partial credit.");
  }
  return { rubric: { dimensions, partial_credit: partial, missing_policy: byId("repro-policy").value } };
}

async function runReproAssessment(historyOnly) {
  const paper_ids = [...selected];
  if (!paper_ids.length || paper_ids.length > 5) {
    reproStatus.textContent = "Select one to five papers in the library.";
    return;
  }
  const version = ++reproVersion;
  reproSelection = paper_ids;
  reproRuns = [];
  const results = byId("repro-results");
  const history = byId("repro-history");
  results.replaceChildren();
  history.replaceChildren();
  reproStatus.textContent = historyOnly ? "Loading assessment history…" : "Inspecting available evidence…";
  try {
    if (!historyOnly) {
      const runs = await reproPost("", { paper_ids, ...reproRubric() });
      if (version !== reproVersion) return;
      reproRuns = runs;
      renderReproAssessment();
    }
    const prior = await reproPost("/history", { paper_ids });
    if (version !== reproVersion) return;
    if (!prior.length) reproStatus.textContent = "No saved assessment for the selected papers.";
    for (const run of prior) {
      const button = reproButton(`${run.filename} · ${run.created_at} · ${run.id.slice(0, 8)}`);
      button.addEventListener("click", async () => {
        const inspection = ++reproVersion;
        try {
          const report = await reproPost(`/${run.id}/inspect`, { paper_ids });
          if (inspection !== reproVersion) return;
          reproRuns = [report];
          renderReproAssessment();
        } catch (error) {
          if (inspection === reproVersion) reproStatus.textContent = error.message;
        }
      });
      history.append(node("li"));
      history.lastChild.append(button);
    }
    if (historyOnly && prior.length) reproStatus.textContent = `${prior.length} saved assessments.`;
  } catch (error) {
    if (version === reproVersion) reproStatus.textContent = error.message;
  }
}

function reproReviewForm(run, item) {
  const details = node("details");
  details.append(node("summary", `Review ${item.label}`));
  const form = node("form");
  const state = node("select");
  for (const [value, label] of Object.entries(reportingLabels)) {
    if (value === "not_applicable" && item.applicability === "required") continue;
    state.append(graphOption(value, label));
  }
  state.value = item.state;
  const note = node("textarea");
  note.required = true;
  note.maxLength = 800;
  const sources = new Map();
  if (item.evidence) sources.set(item.evidence.passage_id, item.evidence);
  for (const evidence of graphSources) {
    if (evidence.paper_id === run.paper_id && !sources.has(evidence.id)) sources.set(evidence.id, evidence);
  }
  const source = node("select");
  source.append(graphOption("", "Select a citation"));
  for (const [id, evidence] of sources) source.append(graphOption(id, `Page ${evidence.page} · ${evidence.quote.slice(0, 80)}`));
  const quote = node("textarea");
  quote.maxLength = 900;
  const sourceLabel = reproField("Source passage", source);
  const quoteLabel = reproField("Exact source quote", quote);
  function updateSource() {
    quote.value = (sources.get(source.value)?.quote ?? "").slice(0, 900);
  }
  function updateState() {
    const positive = ["fully_reported", "partially_reported"].includes(state.value);
    sourceLabel.hidden = quoteLabel.hidden = !positive;
    source.required = quote.required = positive;
  }
  source.value = item.evidence?.passage_id ?? "";
  updateSource();
  updateState();
  source.addEventListener("change", updateSource);
  state.addEventListener("change", updateState);
  const submit = node("button", "Save reproducibility review");
  form.append(reproField("Assessment state", state), reproField("Review rationale", note), sourceLabel, quoteLabel,
    node("small", "Run an evidence search to add passages from this paper to the citation choices."), submit);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const version = reproVersion;
    submit.disabled = true;
    try {
      const revised = await reproPost(`/${run.id}/reviews`, {
        paper_ids: reproSelection, dimension: item.key, state: state.value, note: note.value,
        passage_id: source.required ? source.value : null, quote: quote.required ? quote.value : null,
      });
      if (version !== reproVersion) return;
      reproRuns = reproRuns.map((current) => current.id === revised.id ? revised : current);
      renderReproAssessment();
      reproStatus.textContent = `Saved review for ${item.label}.`;
    } catch (error) {
      if (version === reproVersion) reproStatus.textContent = error.message;
    } finally {
      submit.disabled = false;
    }
  });
  details.append(form);
  return details;
}

function reproMatrix(runs) {
  const shell = node("div");
  shell.className = "comparison-table";
  const table = node("table");
  const heading = node("tr");
  for (const title of ["Dimension", ...runs.map((run) => run.filename)]) {
    const cell = node("th", title);
    cell.scope = "col";
    heading.append(cell);
  }
  const head = node("thead");
  head.append(heading);
  const body = node("tbody");
  for (const [key, label] of new Map(runs.flatMap((run) => run.items.map((item) => [item.key, item.label])))) {
    const row = node("tr");
    const header = node("th", label);
    header.scope = "row";
    row.append(header);
    for (const run of runs) {
      const item = run.items.find((entry) => entry.key === key);
      const cell = node("td", item ? reportingLabels[item.state] : "Outside rubric");
      if (item?.evidence) cell.append(node("br"), reproCitation(run, item.evidence));
      row.append(cell);
    }
    body.append(row);
  }
  table.append(node("caption", "Reproducibility comparison"), head, body);
  shell.append(table);
  return shell;
}

function reproCitation(run, source) {
  return sourceLink(`Inspect reported evidence · Page ${source.page}`,
    { ...source, id: source.passage_id, filename: run.filename });
}

function renderReproAssessment() {
  const results = byId("repro-results");
  results.replaceChildren();
  reproStatus.textContent = `Showing ${reproRuns.length} reporting assessments.`;
  if (reproRuns.length > 1) results.append(reproMatrix(reproRuns));
  for (const run of reproRuns) {
    const article = node("article");
    const scope = run.scope;
    article.append(node("h3", run.filename), node("p",
      `Reviewed by the scanner: ${scope.passages_examined} passages across ${scope.pages_examined.length} of ${scope.paper_page_count} pages.`));
    if (!scope.native_passages || scope.passages_truncated || scope.pages_examined.length < scope.paper_page_count) {
      article.append(node("p", "Available text is incomplete. Check missing dimensions against the paper and any supplements."));
    }
    if (run.stale_dimensions.length) article.append(node("p", "Source claim review changed. Check the affected dimensions before relying on them."));
    const totals = node("ul");
    for (const [category, score] of Object.entries(run.reporting_scores)) {
      const points = score.possible_points ? `${score.earned_points / 100}/${score.possible_points / 100} reporting points` : "no scored items";
      totals.append(node("li", `${category} · ${points} · citation coverage ${score.citation_covered_weight}/${score.applicable_weight} by weight · human reviewed ${score.reviewed_weight}/${score.applicable_weight}`));
    }
    article.append(node("h4", "Reporting and evidence coverage"), totals,
      node("p", "Practical reproducibility requires access and execution checks. Independent reproduction has not been assessed."));
    for (const item of run.items) {
      const block = node("details");
      block.append(node("summary", `${item.label} · ${reportingLabels[item.state]}`),
        node("p", item.requirement), node("small", `Weight ${item.weight} · ${item.review_id ? "Human reviewed" : "Automatic candidate"}`));
      if (item.evidence) {
        block.append(node("blockquote", item.evidence.quote), reproCitation(run, item.evidence),
          node("small", ` ${item.evidence.extraction} · ${item.evidence.signal.replaceAll("_", " ")}`));
      }
      block.append(reproReviewForm(run, item));
      if (item.review_history.length) {
        const history = node("ol");
        for (const event of item.review_history) {
          const row = node("li", `${event.created_at} · ${reportingLabels[event.state]} · ${event.note}`);
          if (event.evidence) row.append(node("br"), reproCitation(run, event.evidence));
          history.append(row);
        }
        block.append(node("h5", "Review history"), history);
      }
      article.append(block);
    }
    const plan = node("details");
    const missing = node("ul");
    for (const item of run.replication_plan.clarifications) missing.append(node("li", item.question));
    plan.append(node("summary", "Replication prerequisites and open questions"),
      node("p", "Cited checklist entries above record the reported prerequisites. Confirm their availability and clarify the items below."), missing);
    article.append(plan);
    results.append(article);
  }
  const download = reproButton("Export reproducibility JSON");
  download.addEventListener("click", () => {
    const file = new Blob([JSON.stringify(reproRuns, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(file);
    const link = node("a");
    link.href = url;
    link.download = "reproducibility-assessments.json";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  });
  results.append(download);
}

byId("repro-config").addEventListener("toggle", (event) => {
  if (event.currentTarget.open) editReproRubric();
});
byId("assess-repro").addEventListener("click", () => runReproAssessment(false));
byId("load-repro").addEventListener("click", () => runReproAssessment(true));
