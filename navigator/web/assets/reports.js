"use strict";

const reportEndpoint = "/api/reports";
const reportStatus = byId("report-status");
const reportPreview = byId("report-preview");
const reportForm = byId("report-form");
let reportConfig;
let reportOrder = [];
let reportSections = new Set();
let reportArtifactChoices = new Map();
let reportCitationChoices = new Map();
let reportLoaded = null;
let reportEditing = null;
let reportRequestVersion = 0;

function reportOptions(body) {
  return {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)};
}

function reportPost(path, body) {
  return request(reportEndpoint + path, reportOptions(body));
}

function reportButton(label, callback) {
  const button = node("button", label);
  button.type = "button";
  button.addEventListener("click", async () => {
    button.disabled = true;
    try {
      await callback();
    } catch (error) {
      reportStatus.textContent = error.message;
    } finally {
      button.disabled = false;
    }
  });
  return button;
}

function renderReportSections() {
  const field = byId("report-sections");
  const legend = field.querySelector("legend");
  field.replaceChildren(legend);
  for (const [index, key] of reportOrder.entries()) {
    const name = reportConfig.sections[key];
    const row = node("div");
    row.className = "paper-actions";
    const checkbox = node("input");
    checkbox.type = "checkbox";
    checkbox.checked = reportSections.has(key);
    checkbox.disabled = ["scope", "evidence", "bibliography"].includes(key);
    checkbox.addEventListener("change", () => {
      if (checkbox.checked) reportSections.add(key);
      else reportSections.delete(key);
    });
    const label = node("label");
    label.append(checkbox, " " + name);
    row.append(label);
    if (index > 0) {
      const move = reportButton(`Move ${name} earlier`, () => {
        const before = reportOrder[index - 1];
        reportOrder[index - 1] = key;
        reportOrder[index] = before;
        renderReportSections();
        const choices = Array.from(field.querySelectorAll("button"));
        (choices.find((item) => item.textContent === `Move ${name} earlier`) ?? choices[0])?.focus();
      });
      row.append(move);
    }
    field.append(row);
  }
}

function renderReportChoices(field, entries, kind) {
  const legend = field.querySelector("legend");
  field.replaceChildren(legend);
  for (const [id, entry] of entries) {
    const label = node("label");
    const checkbox = node("input");
    checkbox.type = "checkbox";
    checkbox.checked = entry.checked;
    checkbox.addEventListener("change", () => {
      if (checkbox.checked && [...entries.values()].filter((value) => value.checked).length >= (kind === "artifact" ? 3 : 12)) {
        checkbox.checked = false;
        reportStatus.textContent = kind === "artifact" ? "Choose up to three saved artifacts." : "Choose up to twelve source citations.";
        return;
      }
      entries.set(id, {...entry, checked: checkbox.checked});
    });
    label.append(checkbox, " " + entry.label);
    field.append(label);
  }
}

function startNewReport() {
  reportEditing = null;
  reportForm.reset();
  byId("report-create").textContent = "Save report draft";
  byId("report-reset").hidden = true;
  reportArtifactChoices = new Map();
  reportCitationChoices = new Map();
  reportOrder = Object.keys(reportConfig.sections);
  reportSections = new Set(reportOrder);
  renderReportChoices(byId("report-artifacts"), reportArtifactChoices, "artifact");
  renderReportChoices(byId("report-citations"), reportCitationChoices, "citation");
  renderReportSections();
}

function editReport(report) {
  startNewReport();
  reportEditing = report;
  byId("report-template").value = report.template;
  byId("report-title").value = report.title;
  byId("report-objective").value = report.objective;
  byId("report-interpretation").value = report.interpretation;
  byId("report-create").textContent = "Save report revision";
  byId("report-reset").hidden = false;
  reportOrder = [...report.sections, ...reportOrder.filter((key) => !report.sections.includes(key))];
  reportSections = new Set(report.sections);
  reportArtifactChoices = new Map(report.artifacts.map((item) =>
    [item.kind + ":" + item.id, {kind: item.kind, id: item.id, label: item.label, checked: true}]));
  reportCitationChoices = new Map(report.explicit_citations.map((id) => {
    const source = report.citations.find((item) => item.id === id);
    return [id, {id, label: source ? `${source.filename} · Page ${source.page}` : id, checked: true}];
  }));
  renderReportChoices(byId("report-artifacts"), reportArtifactChoices, "artifact");
  renderReportChoices(byId("report-citations"), reportCitationChoices, "citation");
  renderReportSections();
  byId("report-title").focus();
}

function reportScope() {
  if (reportEditing) return reportEditing.paper_ids;
  const scope = [...selected];
  if (scope.length < 1 || scope.length > 5) throw new Error("Select one to five papers in the library.");
  return scope;
}

async function loadReportArtifacts() {
  const scope = reportScope();
  const type = byId("report-template").value;
  const search = reportConfig.artifact_kinds[type] ? type : "";
  const response = await impactRequest("/catalogue" + (search ? `?kind=${encodeURIComponent(search)}` : ""), {paper_ids: scope});
  const choices = [...response.items].filter((item) => !item.retired && reportConfig.artifact_kinds[item.kind]);
  const picked = new Map([...reportArtifactChoices].filter(([, item]) => item.checked));
  for (const item of choices) {
    const key = item.kind + ":" + item.native_id;
    if (!picked.has(key)) picked.set(key, {id: item.native_id, kind: item.kind,
      label: `${reportConfig.artifact_kinds[item.kind]} · ${item.native_id.slice(0, 16)}`, checked: false});
  }
  reportArtifactChoices = picked;
  renderReportChoices(byId("report-artifacts"), picked, "artifact");
  reportStatus.textContent = choices.length ? "Choose up to three artifacts." : "No matching saved artifacts in the selected papers.";
}

async function loadReportSources() {
  const scope = reportScope();
  const response = await impactRequest("/catalogue?kind=passage", {paper_ids: scope});
  const picked = new Map([...reportCitationChoices].filter(([, item]) => item.checked));
  const choices = response.items.filter((item) => item.navigation?.type === "passage");
  for (const item of choices) {
    if (!picked.has(item.native_id)) picked.set(item.native_id, {id: item.native_id,
      label: `${item.navigation.filename} · Page ${item.navigation.page} · ${item.native_id.split(".").at(-1)}`, checked: false});
  }
  reportCitationChoices = picked;
  renderReportChoices(byId("report-citations"), picked, "citation");
  reportStatus.textContent = choices.length ? "Choose up to twelve passages." : "No indexed passages in the selected papers.";
}

async function downloadReport(id, scope, format) {
  const response = await workspaceFetch(`${reportEndpoint}/${id}/export/${format}`, reportOptions({paper_ids: scope}));
  if (!response.ok) {
    const error = await response.json();
    throw new Error(error.detail || "The report could not be exported.");
  }
  receiveDownload(await response.blob(), `research-report.${format}`);
}

function renderReportReview(report) {
  const box = node("details");
  box.append(node("summary", "Review this report"));
  const label = node("label", "Report review note ");
  const note = node("textarea");
  note.maxLength = 800;
  label.append(note);
  box.append(label);
  for (const [decision, title] of [["reviewed", "Confirm report reviewed"], ["request_revision", "Request report revision"]]) {
    box.append(reportButton(title, async () => {
      if (!note.value.trim()) throw new Error("Enter a review note.");
      const result = await reportPost(`/${report.id}/review`, {
        paper_ids: report.paper_ids, confirmed: true, decision, note: note.value,
      });
      if (reportLoaded?.id === report.id) renderReport(result);
    }));
  }
  return box;
}

function renderReport(report) {
  reportLoaded = report;
  const scope = report.paper_ids;
  const wrapper = node("article");
  wrapper.append(node("h3", report.title), node("p", `Revision ${report.revision} · ${workflowText(report.review_status)} · ${report.created_at}`));
  const state = report.dependency_status.state;
  reportStatus.textContent = report.available ? "Saved report preview." : `Evidence status · ${workflowText(state)}. Select current inputs in a new revision.`;
  if (state !== "current") wrapper.append(node("p", `Dependency status · ${workflowText(state)}`));
  wrapper.append(impactButton("Trace report dependencies", "report", report.id, scope));
  if (report.revisions[0].id === report.id) wrapper.append(reportButton("Edit as next revision", () => editReport(report)));
  if (report.revisions.length > 1) {
    const history = node("details");
    history.append(node("summary", "Report revisions"));
    for (const row of report.revisions) {
      if (row.id !== report.id) history.append(reportButton(`Open revision ${row.revision}`, () => openReport(row.id, scope)));
    }
    wrapper.append(history);
  }
  if (report.available) {
    for (const key of report.sections) {
      const section = node("section");
      section.append(node("h4", reportConfig.sections[key]));
      if (key === "scope") section.append(node("p", report.objective), node("p", `${scope.length} selected papers.`));
      if (key === "interpretation") {
        if (!report.interpretation) continue;
        const note = node("p", report.interpretation);
        note.className = "report-interpretation";
        section.append(note);
      }
      if (key === "bibliography") for (const paper of report.papers) {
        section.append(node("p", [paper.title || paper.filename, paper.authors, paper.filename].filter(Boolean).join(" · ")));
      }
      if (key === "limitations") for (const limitation of report.limitations) section.append(node("p", limitation));
      if (key === "evidence") {
        if (!report.citations.length) section.append(node("p", "No eligible excerpts in the selected evidence."));
        for (const source of report.citations) {
          const item = node("div");
          item.append(sourceLink(`[${source.number}] ${source.filename} · Page ${source.page}`, source, source.preview),
            node("blockquote", source.quote));
          if (source.excerpt_truncated) item.append(node("small", "Excerpt shortened for this report."));
          section.append(item);
        }
      }
      if (key === "artifacts") {
        if (!report.artifacts.length) continue;
        for (const artifact of report.artifacts) {
          section.append(node("h5", artifact.label), impactButton("Trace artifact evidence", artifact.kind, artifact.id, scope));
          if (artifact.coverage_limited) section.append(node("p", "Evidence coverage is limited to sampled sources."));
          if (artifact.citation_numbers.length) section.append(node("p", artifact.citation_numbers.map((n) => `[${n}]`).join(" ")));
          for (const item of artifact.findings) {
            const refs = report.citations.filter((citation) => item.evidence.includes(citation.id)).map((citation) => `[${citation.number}]`);
            section.append(node("p", [item.label, item.text, refs.join(" "), item.model, item.review].filter(Boolean).join(" · ")));
          }
        }
      }
      wrapper.append(section);
    }
    if (state === "current") wrapper.append(renderReportReview(report));
    const exports = node("div");
    exports.className = "paper-actions";
    for (const [format, label] of Object.entries({md: "Markdown", html: "HTML", json: "JSON", csv: "CSV", bib: "BibTeX", ris: "RIS"})) {
      exports.append(reportButton(`Export report ${label}`, () => downloadReport(report.id, scope, format)));
    }
    wrapper.append(exports);
  }
  if (report.reviews.length) {
    const reviewEvents = node("details");
    reviewEvents.append(node("summary", "Report review history"));
    for (const entry of report.reviews) {
      reviewEvents.append(node("p", [entry.reviewed_at, workflowText(entry.decision), entry.note].filter(Boolean).join(" · ")));
    }
    wrapper.append(reviewEvents);
  }
  reportPreview.replaceChildren(wrapper);
}

async function openReport(id, scope) {
  const version = ++reportRequestVersion;
  revealResearchPanel("reports-title");
  reportStatus.textContent = "Loading report…";
  try {
    const data = await reportPost(`/${id}/preview`, {paper_ids: scope});
    if (version === reportRequestVersion) renderReport(data);
  } catch (error) {
    if (version === reportRequestVersion) reportStatus.textContent = error.message;
  }
}

function forgetReportPaper(id) {
  byId("report-history").replaceChildren();
  if (reportEditing?.paper_ids.includes(id)) startNewReport();
  if (reportLoaded?.paper_ids.includes(id)) {
    reportRequestVersion += 1;
    reportLoaded = null;
    reportPreview.replaceChildren();
    reportStatus.textContent = "A report source was removed.";
  }
}

byId("report-load-artifacts").addEventListener("click", () => loadReportArtifacts().catch((error) => {
  reportStatus.textContent = error.message;
}));
byId("report-load-sources").addEventListener("click", () => loadReportSources().catch((error) => {
  reportStatus.textContent = error.message;
}));
byId("report-reset").addEventListener("click", startNewReport);
byId("report-history-load").addEventListener("click", async () => {
  try {
    const scope = reportScope();
    const records = await reportPost("/history", {paper_ids: scope});
    byId("report-history").replaceChildren(...records.map((item) =>
      reportButton(`${item.title} · Revision ${item.revision}`, () => openReport(item.id, scope))));
    if (!records.length) reportStatus.textContent = "No saved reports in the selected papers.";
  } catch (error) {
    reportStatus.textContent = error.message;
  }
});

reportForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = byId("report-create");
  button.disabled = true;
  const version = ++reportRequestVersion;
  try {
    const scope = reportScope();
    const result = await reportPost("", {
      paper_ids: scope, previous_id: reportEditing?.id,
      title: byId("report-title").value, objective: byId("report-objective").value,
      interpretation: byId("report-interpretation").value, template: byId("report-template").value,
      sections: reportOrder.filter((key) => reportSections.has(key)),
      artifacts: [...reportArtifactChoices.values()].filter((item) => item.checked).map(({id, kind}) => ({id, kind})),
      citations: [...reportCitationChoices.values()].filter((item) => item.checked).map((item) => item.id),
    });
    if (version === reportRequestVersion) {
      startNewReport();
      renderReport(result);
    }
  } catch (error) {
    if (version === reportRequestVersion) reportStatus.textContent = error.message;
  } finally {
    button.disabled = false;
  }
});

request(reportEndpoint + "/templates").then((config) => {
  reportConfig = config;
  byId("report-template").replaceChildren(...Object.entries(config.templates).map(([key, label]) => graphOption(key, label)));
  startNewReport();
  byId("report-create").disabled = false;
}).catch((error) => { reportStatus.textContent = error.message; });
