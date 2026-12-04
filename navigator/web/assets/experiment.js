"use strict";

const experimentEndpoint = "/api/research/experiments";
const experimentStatus = byId("experiment-status");
const experimentResult = byId("experiment-result");
const experimentQuestion = byId("experiment-question");
let experimentScope = [];
let experimentVersion = 0;
let experimentOrigin = null;
let experimentLabels = {};

function experimentOptions(body) {
  return { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
}

function setExperimentOrigin(id, text) {
  experimentOrigin = id;
  experimentQuestion.value = text;
  experimentQuestion.readOnly = Boolean(id);
  const info = byId("experiment-gap-context");
  info.textContent = "Using the selected reviewed gap and its cited source.";
  info.hidden = !id;
  byId("experiment-clear-origin").hidden = !id;
}

function experimentGapButton(id, text) {
  const button = node("button", "Plan an experiment for this gap");
  button.type = "button";
  button.addEventListener("click", () => {
    setExperimentOrigin(id, text);
    revealResearchPanel("experiment-title");
  });
  return button;
}

function forgetExperimentPaper(paperId) {
  if (!experimentScope.includes(paperId)) return;
  experimentVersion += 1;
  experimentScope = [];
  setExperimentOrigin(null, "");
  experimentResult.replaceChildren();
  byId("experiment-history").replaceChildren();
  experimentStatus.textContent = "A source paper was removed. Reopen an available plan.";
}

function experimentPaperScope() {
  const scope = [...selected];
  if (scope.length >= 1 && scope.length <= 8) return scope;
  experimentStatus.textContent = "Select one to eight papers.";
  return null;
}

async function experimentAction(path, body) {
  const version = ++experimentVersion;
  experimentScope = body.paper_ids;
  experimentStatus.textContent = "Loading experiment design…";
  try {
    const plan = await request(experimentEndpoint + path, experimentOptions(body));
    if (version !== experimentVersion) return;
    if (!Object.keys(experimentLabels).length) {
      experimentLabels = await request(experimentEndpoint + "/fields");
    }
    if (version === experimentVersion) renderExperiment(plan);
  } catch (error) {
    if (version === experimentVersion) experimentStatus.textContent = error.message;
  }
}

function experimentSource(item, label = "") {
  const line = node("li");
  line.append(sourceLink(`${label}${item.filename} · Page ${item.page}`, item), node("blockquote", item.quote));
  return line;
}

function experimentEditor(plan) {
  const details = node("details");
  details.append(node("summary", "Edit experimental design"));
  const form = node("form");
  const fields = new Map();
  const adopted = new Map();
  for (const [key, label] of Object.entries(experimentLabels)) {
    const input = node("textarea");
    input.maxLength = 900;
    input.rows = 2;
    input.value = plan.fields[key]?.text ?? "";
    form.append(reproField(label, input));
    fields.set(key, input);
    if (plan.fields[key]?.kind === "evidence_derived_suggestion") {
      const check = node("input");
      check.type = "checkbox";
      form.append(reproField(`Adopt suggested ${label.toLowerCase()} unchanged`, check));
      adopted.set(key, check);
    }
  }
  const sources = node("fieldset");
  sources.append(node("legend", "Additional premises from the last evidence search"));
  const saved = new Set(plan.researcher_evidence.map((item) => item.id));
  for (const item of graphSources) {
    if (!plan.paper_ids.includes(item.paper_id) || saved.has(item.id)) continue;
    const flag = node("input");
    flag.type = "checkbox";
    flag.value = item.id;
    sources.append(reproField(`${item.filename} · Page ${item.page} · ${item.quote.slice(0, 90)}`, flag));
  }
  if (!sources.querySelector("input")) sources.append(node("p", "Search the selected papers to make more passages available."));
  const save = node("button", "Save experiment revision");
  form.append(sources, save);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const fieldsToSave = Object.fromEntries([...fields].map(([key, input]) => [key, input.value]));
    const adopt_fields = [...adopted].filter(([key, check]) => check.checked && fieldsToSave[key] === plan.fields[key].text)
      .map(([key]) => key);
    const premise_ids = Array.from(sources.querySelectorAll("input:checked"), (input) => input.value);
    if (premise_ids.length + saved.size > 8) {
      experimentStatus.textContent = "Save up to eight selected premise citations per plan.";
      return;
    }
    save.disabled = true;
    try {
      await experimentAction("", { paper_ids: plan.paper_ids, previous_id: plan.id, fields: fieldsToSave, adopt_fields, premise_ids });
    } finally {
      save.disabled = false;
    }
  });
  details.append(form);
  return details;
}

function experimentReview(plan) {
  const form = node("form");
  const choice = node("select");
  for (const value of ["changes_requested", "approve_design", "reject_design"]) {
    choice.append(graphOption(value, value.replaceAll("_", " ")));
  }
  const note = node("textarea");
  note.maxLength = 800;
  note.required = true;
  const save = node("button", "Save experiment review");
  form.append(reproField("Plan review decision", choice), reproField("Plan review rationale", note), save);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    save.disabled = true;
    try {
      await experimentAction(`/${plan.id}/reviews`, { paper_ids: plan.paper_ids, decision: choice.value, note: note.value });
    } finally {
      save.disabled = false;
    }
  });
  return form;
}

function renderExperiment(plan) {
  experimentResult.replaceChildren();
  experimentStatus.textContent = `Experiment plan · ${plan.review_status.replaceAll("_", " ")}`;
  experimentResult.append(node("h3", plan.fields.question.text));
  if (plan.stale) experimentResult.append(node("p", "The gap or screening history changed. Save a new revision before review."));
  if (plan.previous_id) {
    const previous = node("button", "Open previous experiment version");
    previous.type = "button";
    previous.addEventListener("click", () => experimentAction(`/${plan.previous_id}/inspect`, { paper_ids: plan.paper_ids }));
    experimentResult.append(previous);
  }
  const design = node("dl");
  for (const [id, label] of Object.entries(experimentLabels)) {
    const entry = plan.fields[id];
    if (entry) design.append(node("dt", label), node("dd", `${entry.text} · ${entry.kind.replaceAll("_", " ")}`));
  }
  const checklist = node("ul");
  for (const item of plan.checklist) checklist.append(node("li", `${experimentLabels[item.field] ?? item.field.replaceAll("_", " ")} · ${item.state.replaceAll("_", " ")}`));
  const reported = node("ul");
  for (const item of plan.gap_evidence) reported.append(experimentSource(item, "Gap source · "));
  for (const item of [...plan.researcher_evidence, ...plan.reported_context.map((entry) => entry.citation)]) {
    reported.append(experimentSource(item));
  }
  experimentResult.append(design, node("h4", "Design checklist"), checklist, node("h4", "Reported evidence"),
    reported.children.length ? reported : node("p", "No source premises have been attached."));
  if (plan.related_studies.length) {
    const related = node("ul");
    for (const item of plan.related_studies) {
      const line = node("li", `${item.title} · ${item.access.replaceAll("_", " ")} · ${item.status.replaceAll("_", " ")}`);
      if (item.citation) {
        const citations = node("ul");
        citations.append(experimentSource(item.citation));
        line.append(citations);
      }
      related.append(line);
    }
    experimentResult.append(node("h4", "Related studies and counterexample screening"), related);
  }
  const suggestions = node("details");
  const tips = node("ul");
  for (const item of plan.suggestions) tips.append(node("li", item.text));
  suggestions.append(node("summary", "Unverified design suggestions"), tips);
  experimentResult.append(suggestions, node("p", plan.limitations.join(" ")), experimentEditor(plan));
  if (!plan.stale) experimentResult.append(experimentReview(plan));
  if (plan.reviews.length) {
    const reviews = node("ul");
    for (const event of plan.reviews) reviews.append(node("li", `${event.decision.replaceAll("_", " ")} · ${event.note}`));
    experimentResult.append(node("h4", "Plan review history"), reviews);
  }
  const json = node("button", "Export experiment JSON");
  json.type = "button";
  json.addEventListener("click", () => receiveDownload(new Blob([JSON.stringify(plan, null, 2)],
    { type: "application/json" }), "experimental-research-plan.json"));
  const markdown = node("button", "Export experiment Markdown");
  markdown.type = "button";
  markdown.addEventListener("click", async () => {
    const version = experimentVersion;
    markdown.disabled = true;
    try {
      const response = await workspaceFetch(`${experimentEndpoint}/${plan.id}/inspect?format=markdown`,
        experimentOptions({ paper_ids: plan.paper_ids }));
      if (!response.ok) throw new Error("The plan is unavailable for export.");
      const content = await response.blob();
      if (version === experimentVersion) receiveDownload(content, "experimental-research-plan.md");
    } catch (error) {
      if (version === experimentVersion) experimentStatus.textContent = error.message;
    } finally {
      markdown.disabled = false;
    }
  });
  const actions = node("div");
  actions.className = "paper-actions";
  actions.append(json, markdown, impactButton("Trace experiment dependencies", "experiment", plan.id, plan.paper_ids));
  experimentResult.append(actions);
}

byId("experiment-new").addEventListener("submit", (event) => {
  event.preventDefault();
  const paper_ids = experimentPaperScope();
  if (!paper_ids) return;
  if (!experimentOrigin && !experimentQuestion.value.trim()) {
    experimentStatus.textContent = "Enter a research question or choose a reviewed gap.";
    return;
  }
  experimentAction("", { paper_ids, ...(experimentOrigin ? { gap_id: experimentOrigin } :
    { fields: { question: experimentQuestion.value.trim() } }) });
});

byId("experiment-clear-origin").addEventListener("click", () => {
  setExperimentOrigin(null, experimentQuestion.value);
  experimentQuestion.focus();
});

byId("experiment-history-button").addEventListener("click", async () => {
  const paper_ids = experimentPaperScope();
  if (!paper_ids) return;
  experimentScope = paper_ids;
  const version = ++experimentVersion;
  const history = byId("experiment-history");
  history.replaceChildren();
  experimentStatus.textContent = "Loading saved designs…";
  try {
    const results = await request(experimentEndpoint + "/history", experimentOptions({ paper_ids }));
    if (version !== experimentVersion) return;
    experimentStatus.textContent = results.length ? `${results.length} saved plan versions.` : "No saved plans for this scope.";
    for (const item of results) {
      const row = node("li");
      const button = node("button", `${item.question.slice(0, 130)} · ${item.created_at}`);
      button.type = "button";
      button.addEventListener("click", () => experimentAction(`/${item.id}/inspect`, { paper_ids }));
      row.append(button);
      history.append(row);
    }
  } catch (error) {
    if (version === experimentVersion) experimentStatus.textContent = error.message;
  }
});
