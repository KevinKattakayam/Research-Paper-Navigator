"use strict";

let synthesisScope = [];
let synthesisVersion = 0;
const synthesisStatus = byId("synthesis-status");
const synthesisResult = byId("synthesis-result");
const synthesisDimensions = byId("synthesis-dimensions");
const synthesisEndpoint = "/api/research/synthesis";

function forgetSynthesisPaper(id) {
  if (!synthesisScope.includes(id)) return;
  synthesisVersion += 1;
  synthesisScope = [];
  synthesisResult.replaceChildren();
  synthesisStatus.textContent = "A source paper was removed. Rebuild the evidence matrix.";
}

byId("synthesis-options").addEventListener("toggle", async (event) => {
  if (!event.currentTarget.open || synthesisDimensions.querySelector("input")) return;
  try {
    const dimensions = await request(synthesisEndpoint + "/dimensions");
    if (synthesisDimensions.querySelector("input")) return;
    for (const [key, name] of Object.entries(dimensions)) {
      const input = node("input");
      input.type = "checkbox";
      input.checked = true;
      input.value = key;
      const label = node("label");
      label.append(input, " " + name);
      synthesisDimensions.append(label);
    }
  } catch (error) {
    synthesisStatus.textContent = error.message;
  }
});

function matrixEntry(item, paperScope, paperId, dimension) {
  const detail = node("details");
  detail.append(node("summary", item.text), node("small", item.kind.replaceAll("_", " ")));
  for (const itemSource of item.citations) {
    const source = node("div");
    source.append(sourceLink(`${itemSource.filename} · Page ${itemSource.page}`, itemSource,
      itemSource.preview ?? `/api/evidence/${encodeURIComponent(itemSource.id)}/page.png`),
      node("blockquote", itemSource.quote));
    detail.append(source);
  }
  if (item.provenance.formula) detail.append(node("p", item.provenance.formula));
  if (item.citations.length && ["claims", "objectives", "methods", "architecture", "results", "limitations",
    "datasets", "conditions", "metrics"].includes(dimension) && item.text.length >= 6 && item.text.length <= 500) {
    detail.append(stressSourceButton("Stress-test this finding", item.text,
      { matrix: { paper_id: paperId, dimension, text: item.text } }));
  }
  if (item.provenance.comparison_id) {
    const inspect = node("button", "Open reviewed claim comparison");
    inspect.type = "button";
    inspect.addEventListener("click", () => {
      comparisonScope = paperScope;
      openComparison(`/api/research/comparisons/${item.provenance.comparison_id}/inspect`, { paper_ids: paperScope });
      byId("claim-comparison").scrollIntoView();
    });
    detail.append(inspect);
  }
  if (item.provenance.gap_id) {
    const inspect = node("button", "Open gap hypothesis");
    inspect.type = "button";
    inspect.addEventListener("click", () => {
      gapScope = paperScope;
      gapAction(item.provenance.gap_id, "/inspect", paperScope);
      byId("research-gaps").scrollIntoView();
    });
    detail.append(inspect);
  }
  return detail;
}

function receiveDownload(data, filename) {
  const url = URL.createObjectURL(data);
  const link = node("a");
  link.href = url;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function renderEvidenceMatrix(matrix, options) {
  synthesisResult.append(node("p", matrix.interpretation));
  if (!matrix.papers.length) {
    synthesisStatus.textContent = "No selected papers matched the dataset and metric filters.";
    return;
  }
  synthesisStatus.textContent = `Evidence matrix for ${matrix.papers.length} papers.`;
  if (matrix.filtered_out.length) synthesisResult.append(node("p", `${matrix.filtered_out.length} selected papers did not match the evidence filters.`));
  if (Object.values(matrix.sampled).some((item) => item.claim_limit_reached)) {
    synthesisResult.append(node("p", "Some papers reached the claim sampling limit."));
  }
  const shell = node("div");
  shell.className = "comparison-table";
  const table = node("table");
  const head = node("thead");
  const headers = node("tr");
  for (const label of ["Study dimension", ...matrix.papers.map((paper) => paper.filename)]) {
    const cell = node("th", label);
    cell.scope = "col";
    headers.append(cell);
  }
  head.append(headers);
  const body = node("tbody");
  for (const dimension of matrix.rows) {
    const row = node("tr");
    const title = node("th", dimension.label);
    title.scope = "row";
    row.append(title);
    for (const data of dimension.cells) {
      const cell = node("td");
      if (!data.entries.length) cell.append(node("small", "Unavailable in sampled evidence"));
      for (const item of data.entries) cell.append(matrixEntry(item, matrix.papers.map((paper) => paper.id), data.paper_id, dimension.key));
      if (data.truncated) cell.append(node("small", "Additional entries omitted from this view."));
      row.append(cell);
    }
    body.append(row);
  }
  table.append(node("caption", "Multi-paper evidence matrix"), head, body);
  shell.append(table);
  const json = node("button", "Export evidence matrix JSON");
  json.type = "button";
  json.addEventListener("click", () => receiveDownload(new Blob([JSON.stringify(matrix, null, 2)],
    { type: "application/json" }), "research-evidence-matrix.json"));
  const csv = node("button", "Export current evidence matrix CSV");
  csv.type = "button";
  csv.addEventListener("click", async () => {
    const version = synthesisVersion;
    csv.disabled = true;
    try {
      const response = await workspaceFetch(synthesisEndpoint + "?format=csv", options);
      if (!response.ok) throw new Error("The evidence matrix could not be exported. Rebuild the current selection.");
      const result = await response.blob();
      if (version === synthesisVersion) receiveDownload(result, "research-evidence-matrix.csv");
    } catch (error) {
      if (version === synthesisVersion) synthesisStatus.textContent = error.message;
    } finally {
      csv.disabled = false;
    }
  });
  const actions = node("div");
  actions.className = "paper-actions";
  actions.append(json, csv);
  if (matrix.id) actions.append(impactButton("Trace matrix dependencies", "synthesis", matrix.id, matrix.scope));
  synthesisResult.append(actions, shell);
}

byId("synthesis-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const paper_ids = [...selected];
  if (paper_ids.length < 2 || paper_ids.length > 5) {
    synthesisStatus.textContent = "Select two to five papers first.";
    return;
  }
  const configured = synthesisDimensions.querySelector("input");
  const dimensions = Array.from(synthesisDimensions.querySelectorAll("input:checked"), (input) => input.value);
  if (configured && !dimensions.length) {
    synthesisStatus.textContent = "Choose at least one matrix dimension.";
    return;
  }
  synthesisScope = paper_ids;
  const version = ++synthesisVersion;
  synthesisResult.replaceChildren();
  synthesisStatus.textContent = "Gathering cited evidence for the selected papers…";
  const options = {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ paper_ids, dimensions: configured ? dimensions : undefined,
      dataset: byId("synthesis-dataset").value.trim() || null, metric: byId("synthesis-metric").value.trim() || null }),
  };
  try {
    const matrix = await request(synthesisEndpoint, options);
    if (version === synthesisVersion) renderEvidenceMatrix(matrix, options);
  } catch (error) {
    if (version === synthesisVersion) synthesisStatus.textContent = error.message;
  }
});
