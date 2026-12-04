"use strict";

const reviewEndpoint = "/api/research/literature";
const reviewStatus = byId("review-status");
const reviewWork = byId("review-work");
const reviewSelect = byId("review-select");
const reviewProtocolForm = byId("review-protocol-form");
let reviewData = null;
let reviewVersion = 0;

const reviewLabel = (value) => value.replaceAll("_", " ");
const reviewList = (value) => value.split("\n").map((line) => line.trim()).filter(Boolean);

function reviewButton(label, action) {
  const button = node("button", label);
  button.type = "button";
  button.addEventListener("click", action);
  return button;
}

function reviewOptions(value) {
  return { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(value) };
}

function reviewField(label, control) {
  const field = node("label", label + " ");
  control.setAttribute("aria-label", label);
  field.append(control);
  return field;
}

function reviewControl(tag, value = "") {
  const control = node(tag);
  control.value = value;
  return control;
}

function reviewChoices(options) {
  const select = node("select");
  for (const [value, label] of options) select.append(graphOption(value, label));
  return select;
}

async function reviewListSaved(active) {
  try {
    const records = await request(reviewEndpoint);
    reviewSelect.replaceChildren(graphOption("", "Choose a review"));
    for (const record of records) reviewSelect.append(graphOption(String(record.id), record.title));
    reviewSelect.value = active ? String(active) : "";
    if (!records.length) reviewStatus.textContent = "No saved literature reviews.";
  } catch (error) {
    reviewStatus.textContent = error.message;
  }
}

async function openReview(id) {
  const version = ++reviewVersion;
  reviewStatus.textContent = "Loading literature review…";
  try {
    const result = await request(`${reviewEndpoint}/${id}`);
    if (version !== reviewVersion) return;
    const expansion = reviewData?.current.review_id === id ?
      new Map([...reviewWork.querySelectorAll("details[data-review-section]")].map((item) =>
        [item.dataset.reviewSection, item.open])) : new Map();
    reviewData = result;
    reviewSelect.value = String(id);
    reviewStatus.textContent = `Protocol version ${result.current.revision} · ${result.flow.candidates} candidates.`;
    renderReview();
    for (const item of reviewWork.querySelectorAll("details[data-review-section]")) {
      if (expansion.has(item.dataset.reviewSection)) item.open = expansion.get(item.dataset.reviewSection);
    }
  } catch (error) {
    if (version === reviewVersion) reviewStatus.textContent = error.message;
  }
}

async function reviewAction(path, changes, success, reload = true) {
  const current = reviewData.current;
  const version = reviewVersion;
  reviewStatus.textContent = "Saving review records…";
  try {
    const result = await request(`${reviewEndpoint}/${current.review_id}${path}`,
      reviewOptions({ protocol_id: current.id, ...changes }));
    if (version !== reviewVersion) return;
    if (reload) await openReview(current.review_id);
    if (reviewData?.current.review_id === current.review_id) reviewStatus.textContent = success;
    return result;
  } catch (error) {
    if (version === reviewVersion) reviewStatus.textContent = error.message;
    return null;
  }
}

function refreshLiteratureAfterRemoval(paperId) {
  if (reviewData?.candidates.some((candidate) => candidate.paper_id === paperId)) {
    reviewWork.replaceChildren();
    openReview(reviewData.current.review_id);
  }
}

function protocolEditor(current = null) {
  const protocol = current?.protocol ?? {};
  reviewProtocolForm.replaceChildren();
  const inputs = {};
  const fields = {
    title: "Review title", objectives: "Research objectives", questions: "Research questions (one per line)",
    inclusion: "Inclusion criteria (one per line)", exclusion: "Exclusion criteria (one per line)",
    search_terms: "Search terms (one per line)", strategy: "Search strategy", categories: "Study categories (one per line)",
    extraction_fields: "Evidence extraction fields (one per line)", notes: "Review notes",
  };
  const lines = new Set(["questions", "inclusion", "exclusion", "search_terms", "categories", "extraction_fields"]);
  for (const [key, label] of Object.entries(fields)) {
    const value = protocol[key] ?? (key === "extraction_fields" ? ["Methodology", "Dataset", "Numerical outcomes"] : "");
    const input = reviewControl(key === "title" ? "input" : "textarea", lines.has(key) && Array.isArray(value) ? value.join("\n") : value);
    input.required = ["title", "objectives", "questions", "inclusion", "exclusion", "extraction_fields"].includes(key);
    input.maxLength = key === "title" ? 160 : 6000;
    inputs[key] = input;
    reviewProtocolForm.append(reviewField(label, input));
  }
  for (const [key, name] of [["from_year", "First publication year"], ["to_year", "Last publication year"]]) {
    const input = reviewControl("input", protocol[key] ?? "");
    input.type = "number";
    input.min = 1600;
    input.max = 2100;
    inputs[key] = input;
    reviewProtocolForm.append(reviewField(name, input));
  }
  const stage = reviewChoices([["title", "Title"], ["abstract", "Abstract"], ["full_text", "Full text"]]);
  stage.value = protocol.final_stage ?? "full_text";
  const providers = node("fieldset");
  providers.append(node("legend", "Academic providers"));
  for (const [value, label] of [["crossref", "Crossref"], ["arxiv", "arXiv"]]) {
    const input = node("input");
    input.type = "checkbox";
    input.value = value;
    input.checked = (protocol.providers ?? ["crossref", "arxiv"]).includes(value);
    providers.append(reviewField(label, input));
  }
  const save = node("button", current ? "Save protocol revision" : "Create literature review");
  reviewProtocolForm.append(reviewField("Final inclusion stage", stage), providers, save);
  reviewProtocolForm.onsubmit = async (event) => {
    event.preventDefault();
    const values = Object.fromEntries(Object.entries(inputs).map(([key, input]) => [key,
      lines.has(key) ? reviewList(input.value) : key.endsWith("_year") ? (input.value ? Number(input.value) : null) : input.value]));
    values.providers = [...providers.querySelectorAll("input:checked")].map((input) => input.value);
    values.final_stage = stage.value;
    if (current) values.previous_protocol_id = current.id;
    const version = reviewVersion;
    save.disabled = true;
    try {
      const result = await request(current ? `${reviewEndpoint}/${current.review_id}/protocol` : reviewEndpoint, reviewOptions(values));
      if (version !== reviewVersion) return;
      await reviewListSaved(result.review_id);
      if (version !== reviewVersion) return;
      await openReview(result.review_id);
      byId("review-protocol").open = false;
    } catch (error) {
      if (version === reviewVersion) reviewStatus.textContent = error.message;
    } finally {
      save.disabled = false;
    }
  };
}

function reviewCitationOptions(candidate) {
  const available = graphSources.filter((source) => source.paper_id === candidate.paper_id);
  return [reviewChoices([["", "Choose a passage from the last evidence search"],
    ...available.map((item) => [item.id, `Page ${item.page} · ${item.quote.slice(0, 90)}`])]), available];
}

function reviewCollection(data) {
  const section = node("details");
  section.dataset.reviewSection = "collection";
  section.open = data.candidates.length === 0;
  section.append(node("summary", "Collect studies and inspect search history"));
  const local = reviewButton("Add selected local papers", () => {
    const paper_ids = [...selected];
    if (paper_ids.length < 1 || paper_ids.length > 10) {
      reviewStatus.textContent = "Select one to ten library papers.";
      return;
    }
    reviewAction("/papers", { paper_ids }, "Selected local papers collected.");
  });
  section.append(local);
  const searchForm = node("form");
  const terms = reviewChoices(data.current.protocol.search_terms.map((term, index) => [String(index), term]));
  const page = reviewChoices([1, 2, 3, 4, 5].map((value) => [String(value), String(value)]));
  const consent = node("input");
  consent.type = "checkbox";
  consent.required = true;
  const run = node("button", "Search configured academic providers");
  const provider = node("p", "Checking provider availability…");
  run.disabled = true;
  request("/api/discovery/status").then((status) => {
    provider.textContent = status.enabled ? "Academic discovery available." :
      "Academic discovery is disabled. You can add local papers or collect saved search records.";
    run.disabled = !status.enabled || !terms.options.length;
  }).catch((error) => { provider.textContent = error.message; });
  searchForm.append(provider, reviewField("Protocol search term", terms), reviewField("Search result page", page),
    reviewField("Authorize sending the protocol search term", consent), run);
  searchForm.onsubmit = async (event) => {
    event.preventDefault();
    run.disabled = true;
    try {
      await reviewAction("/search", { term: Number(terms.value), page: Number(page.value), allow_external: consent.checked },
        "Search recorded with provider coverage.");
    } finally {
      run.disabled = false;
    }
  };
  section.append(searchForm);
  const saved = reviewChoices([["", "Load saved search strategies"]]);
  section.append(reviewButton("Load saved search strategies", async () => {
    try {
      const rows = await request("/api/discovery/history?saved=true&limit=30");
      saved.replaceChildren(graphOption("", rows.length ? "Choose a saved search" : "No saved searches"));
      for (const item of rows) saved.append(graphOption(String(item.id), `${item.strategy} · ${item.created_at}`));
    } catch (error) {
      reviewStatus.textContent = error.message;
    }
  }), reviewField("Saved discovery search", saved),
  reviewButton("Collect saved search results", () => {
    if (!saved.value) { reviewStatus.textContent = "Choose a saved search first."; return; }
    reviewAction("/collect", { history_id: Number(saved.value) }, "Saved search results recorded.");
  }));
  const history = node("ul");
  for (const record of data.searches) {
    const providers = record.coverage.providers.map((item) => `${item.provider} ${reviewLabel(item.status)}`).join(" · ");
    const query = ["query", "title", "author", "venue", "topic"].filter((field) => record.filters[field])
      .map((field) => `${field}: ${record.filters[field]}`).join(", ");
    history.append(node("li", `${record.searched_at} · ${query} · page ${record.filters.page} · ${record.found} records · ${record.reused} already collected · ${providers}${record.coverage.has_more ? " · more pages available" : ""}`));
  }
  if (history.children.length) section.append(history);
  return section;
}

function reviewScreening(data, candidate) {
  const form = node("form");
  const stages = ["title", "abstract", "full_text"];
  const allowed = stages.slice(0, stages.indexOf(data.current.protocol.final_stage) + 1)
    .filter((stage) => stage === "title" || (stage === "abstract" ? candidate.abstract : candidate.paper_id));
  const stage = reviewChoices(allowed.map((value) => [value, reviewLabel(value)]));
  stage.value = allowed.at(-1);
  const decision = reviewChoices(["unresolved", "included", "excluded", "duplicate", "requires_full_text"]
    .map((value) => [value, reviewLabel(value)]));
  const duplicate = reviewChoices([["", "Choose the matching candidate"],
    ...data.candidates.filter((item) => item.id !== candidate.id).map((item) => [String(item.id), item.title])]);
  const reason = reviewControl("textarea");
  reason.required = true;
  reason.maxLength = 1200;
  const info = reviewControl("textarea");
  info.maxLength = 1200;
  const [passage] = reviewCitationOptions(candidate);
  const confirm = node("input");
  confirm.type = "checkbox";
  confirm.required = true;
  const save = node("button", "Save screening decision");
  const duplicateField = reviewField("Matching candidate", duplicate);
  const passageField = reviewField("Supporting source passage", passage);
  const categories = node("fieldset");
  categories.append(node("legend", "Study categories"));
  for (const category of data.current.protocol.categories) {
    const checkbox = node("input");
    checkbox.type = "checkbox";
    checkbox.value = category;
    checkbox.checked = candidate.screening?.categories.includes(category) ?? false;
    categories.append(reviewField(category, checkbox));
  }
  function mode() {
    passageField.hidden = stage.value !== "full_text";
    duplicate.required = decision.value === "duplicate";
    duplicateField.hidden = !duplicate.required;
  }
  stage.addEventListener("change", mode);
  decision.addEventListener("change", mode);
  mode();
  form.append(reviewField("Screening stage", stage), reviewField("Screening outcome", decision), reviewField("Screening reason", reason),
    reviewField("Supporting information", info), duplicateField, passageField);
  if (data.current.protocol.categories.length) form.append(categories);
  form.append(reviewField("Confirm this researcher decision", confirm), save);
  form.onsubmit = async (event) => {
    event.preventDefault();
    save.disabled = true;
    try {
      await reviewAction(`/candidates/${candidate.id}/screen`, { stage: stage.value, decision: decision.value, reason: reason.value,
        supporting_information: info.value, duplicate_of: duplicate.required ? Number(duplicate.value) : null,
        categories: [...categories.querySelectorAll("input:checked")].map((input) => input.value),
        passage_id: passageField.hidden ? null : passage.value || null, confirm: confirm.checked },
      "Screening decision saved.");
    } finally { save.disabled = false; }
  };
  return form;
}

function reviewExtraction(data, candidate) {
  const form = node("form");
  const field = reviewChoices(data.current.protocol.extraction_fields.map((value) => [value, value]));
  const state = reviewChoices([["reported", "Reported with exact citation"], ["unavailable", "Unavailable in the selected full text"]]);
  const [passage, sources] = reviewCitationOptions(candidate);
  const quote = reviewControl("textarea");
  quote.maxLength = 1200;
  const sourceField = reviewField("Extraction source passage", passage);
  const quoteField = reviewField("Exact extraction quote", quote);
  const save = node("button", "Save extracted evidence");
  function mode() {
    const hidden = state.value !== "reported";
    sourceField.hidden = quoteField.hidden = hidden;
    passage.required = quote.required = !hidden;
  }
  passage.addEventListener("change", () => {
    quote.value = sources.find((entry) => entry.id === passage.value)?.quote.slice(0, 1200) ?? "";
  });
  state.addEventListener("change", mode);
  mode();
  form.append(reviewField("Extraction field", field), reviewField("Extraction state", state), sourceField, quoteField, save);
  form.onsubmit = async (event) => {
    event.preventDefault();
    save.disabled = true;
    try {
      await reviewAction(`/candidates/${candidate.id}/extract`, { field: field.value, state: state.value,
        passage_id: passage.required ? passage.value : null, quote: quote.required ? quote.value : null }, "Extracted evidence saved.");
    } finally { save.disabled = false; }
  };
  return form;
}

function reviewCandidate(data, candidate) {
  const card = node("details");
  card.className = "review-candidate";
  card.dataset.reviewSection = `candidate-${candidate.id}`;
  card.append(node("summary", `${candidate.title} · ${reviewLabel(candidate.status)}`),
    node("p", `${reviewLabel(candidate.access)}${candidate.doi ? " · DOI " + candidate.doi : ""}`));
  if (candidate.abstract) card.append(node("blockquote", candidate.abstract));
  if (candidate.needs_reassessment) card.append(node("p", "Reassess this record against the current protocol or available full text."));
  if (candidate.paper_id) {
    card.append(reviewButton("Inspect linked paper", () => openStructure(candidate.paper_id)));
  } else {
    const actions = node("div");
    actions.className = "paper-actions";
    actions.append(reviewButton("Attach selected paper", () => {
      if (selected.size !== 1) { reviewStatus.textContent = "Select exactly one matching library paper."; return; }
      if (window.confirm("Confirm that the selected paper is this candidate's full text.")) {
        reviewAction(`/candidates/${candidate.id}/attach`, { paper_id: [...selected][0], confirm_match: true }, "Full text linked.");
      }
    }));
    if (candidate.has_import) {
      actions.append(reviewButton("Queue public preprint import", () => {
        if (window.confirm("Confirm that you are authorized to download and use this public preprint.")) {
          reviewAction(`/candidates/${candidate.id}/import`, { confirm_authorized_download: true },
            "Preprint queued. Link it after the ingestion job completes.", false);
        }
      }), reviewButton("Link completed preprint import", () =>
        reviewAction(`/candidates/${candidate.id}/link-import`, {}, "Verified preprint linked.")));
    }
    card.append(actions);
  }
  if (candidate.screening) card.append(node("p", `Latest decision: ${reviewLabel(candidate.screening.decision)} · ${candidate.screening.reason}`));
  const history = node("ol");
  card.append(reviewButton("Load candidate screening history", async () => {
    try {
      const events = await request(`${reviewEndpoint}/${data.current.review_id}/candidates/${candidate.id}/history`);
      const versions = new Map(data.revisions.map((revision) => [revision.id, revision.revision]));
      history.replaceChildren();
      for (const entry of events) {
        const item = node("li", `Protocol version ${versions.get(entry.protocol_id)} · ${reviewLabel(entry.stage)} · ${reviewLabel(entry.decision)} · ${entry.reason} · ${entry.created_at}`);
        if (entry.supporting_information) item.append(node("p", entry.supporting_information));
        for (const metadata of entry.source_basis) {
          item.append(node("small", `${metadata.provider} · ${metadata.title}`));
          if (metadata.abstract) item.append(node("blockquote", metadata.abstract));
        }
        history.append(item);
      }
      if (!events.length) history.append(node("li", "No screening decisions saved."));
    } catch (error) { reviewStatus.textContent = error.message; }
  }), history, reviewScreening(data, candidate));
  if (candidate.status === "included" && candidate.paper_id) {
    const extraction = node("details");
    extraction.dataset.reviewSection = `extraction-${candidate.id}`;
    extraction.append(node("summary", "Extract evidence from the linked paper"), reviewExtraction(data, candidate));
    card.append(extraction);
  }
  return card;
}

function reviewEvidenceMatrix(data) {
  const included = data.candidates.filter((item) => item.status === "included");
  const section = node("details");
  section.dataset.reviewSection = "extraction-matrix";
  section.append(node("summary", "Evidence extraction matrix"));
  const table = node("table");
  const row = node("tr");
  for (const label of ["Included study", ...data.current.protocol.extraction_fields]) {
    const field = node("th", label); field.scope = "col"; row.append(field);
  }
  table.append(node("caption", "Extracted evidence by included study"), row);
  for (const item of included) {
    const entry = node("tr");
    const title = node("th", item.title); title.scope = "row"; entry.append(title);
    for (const field of data.current.protocol.extraction_fields) {
      const evidence = item.evidence.find((value) => value.field === field);
      const cell = node("td");
      if (evidence?.citation) {
        cell.append(node("blockquote", evidence.citation.quote),
          sourceLink(`${evidence.citation.filename} · Page ${evidence.citation.page}`, evidence.citation));
      } else cell.append(node("span", evidence ? reviewLabel(evidence.state) : "No extraction recorded"));
      entry.append(cell);
    }
    table.append(entry);
  }
  const scroll = node("div");
  scroll.className = "comparison-table";
  scroll.append(table);
  section.append(included.length ? scroll : node("p", "No papers are included under this protocol yet."));
  return section;
}

function reviewSynthesis(data) {
  const section = node("details");
  section.dataset.reviewSection = "synthesis";
  section.append(node("summary", "Compare included full-text studies"));
  const form = node("form");
  const selectedPapers = data.candidates.filter((item) => item.status === "included" && item.paper_id);
  for (const candidate of selectedPapers) {
    const input = node("input");
    input.type = "checkbox";
    input.value = candidate.paper_id;
    input.checked = selectedPapers.length <= 5;
    form.append(reviewField(candidate.title, input));
  }
  const action = node("button", "Build included-paper synthesis");
  action.disabled = selectedPapers.length < 2;
  const output = node("div");
  form.append(action);
  if (action.disabled) form.append(node("p", "Two included studies with attached full text are required."));
  form.onsubmit = async (event) => {
    event.preventDefault();
    const paper_ids = [...form.querySelectorAll("input:checked")].map((input) => input.value);
    if (paper_ids.length < 2 || paper_ids.length > 5) {
      reviewStatus.textContent = "Select two to five included papers.";
      return;
    }
    action.disabled = true;
    try {
      const result = await reviewAction("/synthesis", { paper_ids }, "Included-paper synthesis registered.", false);
      if (!result) return;
      output.replaceChildren(impactButton("Trace review synthesis dependencies", "literature_synthesis", result.id, paper_ids));
      for (const row of result.matrix.rows) {
        const details = node("details");
        details.append(node("summary", row.label));
        for (const cell of row.cells) {
          details.append(node("h5", result.matrix.papers.find((paper) => paper.id === cell.paper_id)?.filename ?? cell.paper_id));
          for (const item of cell.entries) details.append(matrixEntry(item, paper_ids, cell.paper_id, row.key));
          if (!cell.entries.length) details.append(node("p", "Unavailable in sampled evidence."));
        }
        output.append(details);
      }
      output.append(reviewButton("Export included-paper matrix JSON", () =>
        receiveDownload(new Blob([JSON.stringify(result, null, 2)], { type: "application/json" }), "literature-synthesis.json")));
    } finally { action.disabled = false; }
  };
  const previous = node("ul");
  for (const item of data.syntheses) {
    const line = node("li");
    line.append(node("span", `${item.created_at} · ${reviewLabel(item.state)} `));
    if (item.paper_ids.length) line.append(impactButton("Trace saved review synthesis", "literature_synthesis", item.id, item.paper_ids));
    previous.append(line);
  }
  section.append(form, output, previous);
  return section;
}

function renderReview() {
  const data = reviewData;
  protocolEditor(data.current);
  const flow = node("section");
  flow.className = "review-flow";
  flow.setAttribute("aria-label", "Persisted study selection flow");
  for (const [stage, counters] of Object.entries({
    Identification: { collected_records: "Search results", deduplicated_at_collection: "Matched on collection", candidates: "Candidates" },
    Screening: { ever_screened: "Ever screened", unscreened: "Unscreened", duplicate: "Manual duplicates" },
    Eligibility: { linked_full_text: "Linked full text", abstract_only: "Abstract only", requires_full_text: "Needs full text" },
    Selection: { included: "Included", excluded: "Excluded", unresolved: "Unresolved" },
  })) {
    const group = node("section");
    group.append(node("h3", stage));
    for (const [key, label] of Object.entries(counters)) group.append(node("p", `${label}: ${data.flow[key]}`));
    flow.append(group);
  }
  const reasons = node("ul");
  for (const [reason, count] of Object.entries(data.exclusion_reasons)) reasons.append(node("li", `${count} · ${reason}`));
  if (reasons.children.length) flow.append(node("h4", "Exclusion reasons"), reasons);
  const categories = node("ul");
  for (const [category, count] of Object.entries(data.included_categories)) categories.append(node("li", `${category} · ${count}`));
  if (categories.children.length) flow.append(node("h4", "Included study categories"), categories);
  reviewWork.replaceChildren(flow, reviewCollection(data));
  const revisions = node("details");
  revisions.dataset.reviewSection = "protocol-history";
  revisions.append(node("summary", "Protocol history"));
  for (const item of data.revisions) {
    revisions.append(node("h4", `Protocol version ${item.revision}`), node("p", item.protocol.objectives),
      node("p", `Inclusion: ${item.protocol.inclusion.join(" · ")}`), node("p", `Exclusion: ${item.protocol.exclusion.join(" · ")}`));
  }
  reviewWork.append(revisions, node("h3", "Screening queue"));
  if (!data.candidates.length) reviewWork.append(node("p", "No candidates collected for this review."));
  for (const candidate of data.candidates) reviewWork.append(reviewCandidate(data, candidate));
  reviewWork.append(reviewEvidenceMatrix(data), reviewSynthesis(data), node("p", data.limitations.join(" ")),
    reviewButton("Export literature review JSON", () =>
      receiveDownload(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }), "literature-review.json")),
    reviewButton("Export extraction CSV", async () => {
      try {
        const response = await workspaceFetch(`${reviewEndpoint}/${data.current.review_id}?format=csv`);
        if (!response.ok) throw new Error("The review export is unavailable.");
        receiveDownload(await response.blob(), "literature-review.csv");
      } catch (error) { reviewStatus.textContent = error.message; }
    }));
}

byId("review-load").addEventListener("click", () => reviewListSaved(reviewData?.current.review_id));
reviewSelect.addEventListener("change", () => { if (reviewSelect.value) openReview(Number(reviewSelect.value)); });
byId("review-new").addEventListener("click", () => {
  reviewVersion += 1;
  reviewData = null;
  reviewSelect.value = "";
  reviewWork.replaceChildren();
  protocolEditor();
  byId("review-protocol").open = true;
  reviewStatus.textContent = "Enter the review protocol.";
});
protocolEditor();
