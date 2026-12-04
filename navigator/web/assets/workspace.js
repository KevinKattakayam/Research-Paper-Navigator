"use strict";

const byId = (id) => document.getElementById(id);
const workspacePrefix = location.pathname.match(/^\/w\/[a-f0-9]{32}(?=\/|$)/)?.[0] ?? "";
let workspaceSession;
const hostedWorkspace = document.body.hasAttribute("data-hosted-workspace");

if (hostedWorkspace) {
  byId("hosted-mode-warning").hidden = false;
  byId("workspace-sign-out").textContent = "End workspace";
  for (const id of ["upload-form", "ingestion", "claim-extraction-form", "answer-consent-label", "comparison-semantic-label"]) {
    byId(id).hidden = true;
  }
  const notice = document.createElement("p");
  notice.textContent = "These authored claim candidates support real evidence inspection and review. Provider extraction is disabled.";
  byId("claim-extraction-form").after(notice);
}

function workspaceURL(path) {
  return path.startsWith("/api/") ? workspacePrefix + path : path;
}

async function accountSession() {
  workspaceSession ||= fetch("/api/account/session").then(async (response) => {
    if (response.status === 401) location.replace("/");
    if (!response.ok) throw new Error("The workspace session could not be verified.");
    return response.json();
  }).catch((error) => {
    workspaceSession = undefined;
    throw error;
  });
  return workspaceSession;
}

async function workspaceFetch(path, options = {}) {
  const verb = options.method ?? "GET";
  if (workspacePrefix && !["GET", "HEAD", "OPTIONS"].includes(verb.toUpperCase())) {
    const session = await accountSession();
    const headers = new Headers(options.headers);
    headers.set("X-RPN-CSRF", session.csrf);
    options = {...options, headers};
  }
  const response = await fetch(workspaceURL(path), options);
  if (workspacePrefix && response.status === 401) location.replace("/");
  return response;
}

function workspaceAccountError(error) {
  const status = byId("workspace-account-error");
  status.hidden = false;
  status.textContent = error.message;
}

if (workspacePrefix) {
  byId("workspace-mode").textContent = "Authenticated workspace";
  byId("local-mode-warning").hidden = true;
  accountSession().then((session) => {
    const workspace = session.workspaces.find((item) => workspacePrefix.endsWith("/" + item.id));
    if (workspace) byId("workspace-mode").textContent = `${workspace.title} · ${workspace.role}`;
    byId("workspace-sign-out").hidden = false;
  }).catch(workspaceAccountError);
  byId("workspace-sign-out").addEventListener("click", async () => {
    try {
      const session = await accountSession();
      const response = await fetch("/api/account/logout", {method: "POST",
        headers: {"X-RPN-CSRF": session.csrf, "Content-Type": "application/json"}, body: "{}"});
      if (!response.ok && response.status !== 401) throw new Error("Sign-out could not be completed.");
      location.replace("/");
    } catch (error) {
      workspaceAccountError(error);
    }
  });
  window.addEventListener("pageshow", (event) => {
    if (event.persisted) location.reload();
  });
}
const libraryStatus = byId("library-status");
const searchStatus = byId("search-status");
const sourceStatus = byId("source-status");
const selected = new Set();
const pageSize = 12;
let offset = 0;
let previewVersion = 0;
let searchVersion = 0;
let structureVersion = 0;
let jobTimer;
let jobsVersion = 0;
const seenCompletions = new Set();
const activeJob = (job) => job.status === "queued" || job.status === "processing";
const stageLinks = [...document.querySelectorAll("[data-stage-link]")];
const researchPanels = [...document.querySelectorAll("[data-research-stage]")];
let currentStage;

function updateSelectedCount() {
  const count = selected.size;
  const message = count === 1 ? "1 paper selected." : count ? `${count} papers selected.` : "No papers selected.";
  byId("overview-selection").textContent = message;
}

function showResearchStage(stage, focus = false) {
  const title = byId("workspace-stage-title");
  if (currentStage !== stage) {
    currentStage = stage;
    const active = stageLinks.find((link) => link.dataset.stageLink === stage);
    title.textContent = active.textContent;
    for (const link of stageLinks) {
      if (link === active) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    }
    const list = byId("research-tools");
    list.replaceChildren();
    for (const panel of researchPanels) {
      panel.hidden = panel.dataset.researchStage !== stage;
      if (!panel.hidden) {
        const heading = byId(panel.getAttribute("aria-labelledby"));
        const link = node("a", heading.textContent);
        link.href = "#" + panel.id;
        link.addEventListener("click", (event) => {
          if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
          event.preventDefault();
          revealResearchPanel(panel.id);
        });
        list.append(link);
      }
    }
    list.hidden = list.children.length < 2;
    if (stage === "settings") loadProviderSettings();
  }
  if (focus) title.focus();
}

function panelForHash(hash) {
  return byId(hash)?.closest("[data-research-stage]");
}

function syncResearchStage() {
  const hash = location.hash.slice(1);
  const stage = hash.startsWith("stage-") ? hash.slice(6) : panelForHash(hash)?.dataset.researchStage;
  if (hash && !stage && currentStage) return;
  showResearchStage(stageLinks.some((link) => link.dataset.stageLink === stage) ? stage : "overview");
}

function revealResearchPanel(id) {
  const target = byId(id);
  const stage = target.closest("[data-research-stage]")?.dataset.researchStage;
  if (stage && stage !== currentStage) {
    history.pushState(null, "", "#stage-" + stage);
    showResearchStage(stage);
  }
  const heading = target.matches("h2,h3") ? target : byId(target.getAttribute("aria-labelledby"));
  if (heading) {
    heading.tabIndex = -1;
    heading.focus();
  } else {
    target.scrollIntoView();
  }
}

for (const link of stageLinks) {
  link.addEventListener("click", (event) => {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    if (location.hash !== link.hash) history.pushState(null, "", link.hash);
    showResearchStage(link.dataset.stageLink, true);
  });
}
window.addEventListener("hashchange", syncResearchStage);
window.addEventListener("popstate", syncResearchStage);

async function loadRetrievalStatus() {
  const target = byId("retrieval-status");
  try {
    const config = await request("/api/retrieval/status");
    if (config.embedding_status === "configured") {
      byId("semantic-controls").hidden = false;
      byId("external-consent-label").hidden = false;
      target.textContent = `${config.provider} · ${config.model}`;
    } else {
      target.textContent = config.detail || "Semantic search requires an embedding API configuration.";
    }
  } catch (error) {
    target.textContent = error.message;
  }
}

async function loadResearchStatus() {
  const target = byId("research-status");
  try {
    const config = await request("/api/research/status");
    if (config.status === "configured") {
      byId("research-controls").hidden = false;
      byId("external-consent-label").hidden = false;
      target.textContent = `Research API · ${config.model}`;
    } else {
      target.textContent = config.detail || "External research tasks require configuration.";
    }
  } catch (error) {
    target.textContent = error.message;
  }
}

async function request(path, options) {
  const response = await workspaceFetch(path, options);
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(typeof error.detail === "string" ? error.detail : "The request could not be completed.");
  }
  return response.status === 204 ? null : response.json();
}

function node(tag, text) {
  const element = document.createElement(tag);
  if (text !== undefined) element.textContent = text;
  return element;
}

async function loadLibrary() {
  const papers = await request(`/api/papers?limit=${pageSize + 1}&offset=${offset}`);
  if (!papers.length && offset > 0) {
    offset -= pageSize;
    return loadLibrary();
  }
  byId("library").replaceChildren(...papers.slice(0, pageSize).map(makePaper));
  if (offset === 0) {
    const recent = byId("overview-papers");
    recent.replaceChildren();
    for (const paper of papers.slice(0, 5)) {
      const item = node("li");
      const inspect = node("button", paper.title && paper.title !== paper.filename
        ? `${paper.title} (${paper.filename})` : paper.filename);
      inspect.type = "button";
      inspect.addEventListener("click", () => openStructure(paper.id));
      item.append(inspect);
      recent.append(item);
    }
    if (!papers.length) recent.append(node("li", "Upload a PDF to start the library."));
  }
  byId("pagination").hidden = offset === 0 && papers.length <= pageSize;
  byId("previous").disabled = offset === 0;
  byId("next").disabled = papers.length <= pageSize;
  if (!papers.length && !libraryStatus.textContent) libraryStatus.textContent = "Your library is empty.";
}

function makePaper(paper) {
  const row = node("li");
  const checkbox = node("input");
  checkbox.type = "checkbox";
  checkbox.checked = selected.has(paper.id);
  checkbox.addEventListener("change", () => {
    if (checkbox.checked) selected.add(paper.id);
    else selected.delete(paper.id);
    updateSelectedCount();
  });
  const title = paper.title || paper.filename;
  const displayName = paper.title && paper.title !== paper.filename ? `${title} (${paper.filename})` : title;
  checkbox.setAttribute("aria-label", displayName);
  const label = node("label");
  label.append(checkbox, node("span", title));
  const emptyCount = paper.pages_without_text.length;
  const suffix = emptyCount ? ` · ${emptyCount} without extractable text` : "";
  const filename = displayName !== title ? `${paper.filename} · ` : "";
  const metadata = node("small", `${filename}${paper.page_count} ${paper.page_count === 1 ? "page" : "pages"}${suffix}`);
  const ocrCount = paper.ocr.pages.length;
  const skippedCount = Object.keys(paper.ocr.issues).length;
  if (ocrCount) metadata.textContent += ` · OCR on ${ocrCount} ${ocrCount === 1 ? "page" : "pages"}`;
  if (skippedCount) metadata.textContent += ` · OCR incomplete on ${skippedCount} ${skippedCount === 1 ? "page" : "pages"}`;
  const remove = node("button", "Remove");
  remove.type = "button";
  remove.setAttribute("aria-label", `Remove ${displayName}`);
  remove.addEventListener("click", async () => {
    if (!window.confirm(`Remove "${title}" and its indexed passages?`)) return;
    remove.disabled = true;
    try {
      await request(`/api/papers/${paper.id}`, { method: "DELETE" });
      selected.delete(paper.id);
      updateSelectedCount();
      forgetGraphPaper(paper.id);
      forgetNumericalPaper(paper.id);
      forgetSynthesisPaper(paper.id);
      forgetStressPaper(paper.id);
      forgetExperimentPaper(paper.id);
      refreshImpactAfterRemoval(paper.id);
      forgetWorkflowPaper(paper.id);
      forgetReportPaper(paper.id);
      refreshLiteratureAfterRemoval(paper.id);
      searchVersion += 1;
      byId("matches").replaceChildren();
      searchStatus.textContent = "Library updated. Run a new search to refresh results.";
      clearSource();
      structureVersion += 1;
      byId("structure").hidden = true;
      libraryStatus.textContent = `Removed ${title}.`;
      await loadLibrary();
      byId("pdfs").focus();
    } catch (error) {
      libraryStatus.textContent = error.message;
      remove.disabled = false;
    }
  });
  const inspect = node("button", "Inspect");
  inspect.type = "button";
  inspect.setAttribute("aria-label", `Inspect ${displayName}`);
  inspect.addEventListener("click", () => openStructure(paper.id));
  const actions = node("div");
  actions.className = "paper-actions";
  actions.append(inspect);
  if (!hostedWorkspace) actions.append(remove);
  row.append(label, metadata, actions);
  return row;
}

function clearSource(message = "Open a citation to inspect its location in the paper.") {
  previewVersion += 1;
  byId("source").hidden = true;
  byId("source-image").removeAttribute("src");
  sourceStatus.textContent = message;
}

function openSource(result, url) {
  clearSource("Rendering the cited page…");
  const version = previewVersion;
  byId("inspector-title").focus();
  const image = node("img");
  image.alt = `Page ${result.page}, with the cited passage outlined`;
  image.id = "source-image";
  image.addEventListener("load", () => {
    if (version !== previewVersion) return;
    byId("source-image").replaceWith(image);
    byId("source-caption").textContent = `${result.filename} · Page ${result.page}`;
    byId("source").hidden = false;
    sourceStatus.textContent = result.extraction === "ocr" ? "Verify the OCR transcription against the source image." : "";
  });
  image.addEventListener("error", () => {
    if (version === previewVersion) sourceStatus.textContent = "The cited page could not be loaded.";
  });
  image.src = workspaceURL(url);
}

function makeMatch(result) {
  const line = node("li");
  const excerpt = node("blockquote", result.quote);
  const extraction = result.extraction === "ocr" ? "OCR transcription" : null;
  const label = [result.filename, `Page ${result.page}`, result.section, extraction].filter(Boolean).join(" · ");
  const link = sourceLink(label, result);
  line.append(excerpt, link);
  if (result.selection?.length) {
    line.append(node("small", `Selected by ${result.selection.map((step) => step.stage.replaceAll("_", " ")).join(", ")}`));
  }
  return line;
}

async function loadJobs() {
  clearTimeout(jobTimer);
  const version = ++jobsVersion;
  const status = byId("job-status");
  try {
    const jobs = await request("/api/ingestion/jobs?limit=24");
    if (version !== jobsVersion) return;
    byId("jobs").replaceChildren(...jobs.map(makeJob));
    status.textContent = jobs.length ? "" : "No background jobs yet.";
    const active = jobs.filter(activeJob).length;
    byId("overview-jobs").textContent = active === 1 ? "1 active ingestion job." :
      active ? `${active} active ingestion jobs.` : "No active ingestion jobs.";
    if (jobs.some(activeJob)) jobTimer = setTimeout(loadJobs, 800);
    const completed = jobs.filter((job) => ["completed", "partially_completed"].includes(job.status)
      && !seenCompletions.has(job.id));
    if (completed.length) {
      await loadLibrary();
      completed.forEach((job) => seenCompletions.add(job.id));
    }
  } catch (error) {
    if (version === jobsVersion) {
      status.textContent = error.message;
      byId("overview-jobs").textContent = "Ingestion activity is unavailable.";
    }
  }
}

function makeJob(job) {
  const line = node("li");
  const state = job.status.replaceAll("_", " ");
  const attempts = `${job.attempts} ${job.attempts === 1 ? "attempt" : "attempts"}`;
  line.append(node("strong", job.filename), node("small", `${state} · ${attempts}`));
  if (job.error) line.append(node("small", job.error));
  if (activeJob(job)) {
    const cancel = node("button", "Cancel");
    cancel.type = "button";
    cancel.setAttribute("aria-label", `Cancel ${job.filename}`);
    cancel.addEventListener("click", async () => {
      cancel.disabled = true;
      try {
        await request(`/api/ingestion/jobs/${job.id}`, { method: "DELETE" });
        await loadJobs();
        byId("refresh-jobs").focus();
      } catch (error) {
        byId("job-status").textContent = error.message;
        cancel.disabled = false;
      }
    });
    line.append(cancel);
  }
  return line;
}

function sourceLink(label, result, url = `/api/evidence/${encodeURIComponent(result.id)}/page.png`) {
  const link = node("a", label);
  link.href = workspaceURL(url);
  link.addEventListener("click", (event) => {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    openSource(result, link.href);
  });
  return link;
}

async function openStructure(paperId) {
  const version = ++structureVersion;
  const status = byId("structure-status");
  const results = byId("structure-results");
  const title = byId("structure-title");
  byId("structure").hidden = false;
  title.textContent = "Document structure";
  title.focus();
  status.textContent = "Loading document structure…";
  results.replaceChildren();
  try {
    const data = await request(`/api/papers/${paperId}/structure`);
    if (version !== structureVersion) return;
    title.textContent = data.paper.title || data.paper.filename;
    const evidence = new Map(data.elements.map((item) => [item.id, { ...item, filename: data.paper.filename }]));
    const sections = node("ul");
    const groups = new Map([[null, sections]]);
    for (const section of data.sections) {
      const line = node("li");
      line.append(sourceLink(section.title, evidence.get(section.id)));
      (groups.get(section.parent_id) ?? sections).append(line);
      const children = node("ul");
      line.append(children);
      groups.set(section.id, children);
    }
    results.append(node("h3", "Sections"), data.sections.length ? sections : node("p", "No headings recognized."));
    results.append(node("h3", "Tables"));
    setNumericalTables(data.tables, data.paper.filename);
    data.tables.forEach((item, index) => {
      const caption = item.caption_id ? evidence.get(item.caption_id)?.quote : null;
      const table = node("table");
      const body = node("tbody");
      let row;
      for (const cell of item.cells) {
        if (cell.column === 1) {
          row = node("tr");
          body.append(row);
        }
        const entry = node("td", cell.text ?? "Unavailable");
        row.append(entry);
      }
      table.append(node("caption", caption || `Detected grid on page ${item.page}`), body);
      const scroll = node("div");
      scroll.className = "table-scroll";
      scroll.append(table);
      results.append(scroll, sourceLink(`Inspect table on page ${item.page}`,
        { page: item.page, filename: data.paper.filename }, `/api/papers/${paperId}/tables/${index + 1}/page.png`));
    });
    if (!data.tables.length) results.append(node("p", "No ruled tables extracted."));
    if (data.table_regions?.length) {
      results.append(node("h4", "Table regions for manual review"));
      for (const region of data.table_regions) {
        const caption = evidence.get(region.caption_id);
        const fragments = node("ul");
        for (const id of region.fragment_ids) {
          const entry = node("li");
          entry.append(sourceLink(`Inspect table text on page ${region.page}`, evidence.get(id)));
          fragments.append(entry);
        }
        const detail = node("details");
        detail.append(node("summary", caption.quote),
          node("p", "The table region is unverified and has no extracted cells."), fragments);
        results.append(detail);
      }
    }
    if (data.figures.length) {
      const figures = node("ul");
      for (const figure of data.figures) {
        const caption = evidence.get(figure.caption_id);
        const entry = node("li");
        entry.append(sourceLink(caption.quote, caption));
        const labels = {
          candidate: "One candidate image region",
          overlapping_candidates: "Overlapping image placements. Verify against the page.",
          ambiguous: "Multiple possible associations. Verify against the page.",
          unresolved: "No image region could be associated.",
        };
        entry.append(node("p", labels[figure.status]));
        const regions = node("ul");
        for (const [position, region] of figure.regions.entries()) {
          const item = node("li");
          const index = region.id.split(".").at(-1);
          item.append(sourceLink(`Inspect image region ${position + 1} on page ${region.page}`,
            { ...region, filename: data.paper.filename },
            `/api/papers/${paperId}/images/${region.page}/${index}/page.png`));
          regions.append(item);
        }
        if (figure.regions.length) entry.append(regions);
        figures.append(entry);
      }
      results.append(node("h3", "Figure captions"), figures);
    }
    const notes = [];
    if (data.quality.native_layout === "not_recorded") notes.push("Native layout is unavailable for this import.");
    if (data.quality.unresolved_table_caption_ids.length) notes.push("Some captions could not be linked to a ruled table.");
    if (data.quality.grid_uninspected_pages.length || data.quality.grid_incomplete_pages.length) notes.push("Table extraction was incomplete.");
    status.textContent = notes.join(" ");
  } catch (error) {
    if (version === structureVersion) status.textContent = error.message;
  }
}

byId("upload-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const background = event.submitter?.value === "background";
  const buttons = [...form.querySelectorAll("button")];
  const files = Array.from(byId("pdfs").files);
  if (files.length > 4 || files.some((file) => file.size > 12 * 1024 * 1024)) {
    libraryStatus.textContent = "Select at most four PDFs, with up to 12 MiB per file.";
    return;
  }
  buttons.forEach((button) => { button.disabled = true; });
  libraryStatus.textContent = background ? "Submitting PDFs…" : "Importing PDFs…";
  try {
    const path = background ? "/api/ingestion/jobs" : "/api/papers";
    const results = await request(path, { method: "POST", body: new FormData(form) });
    libraryStatus.textContent = results.map((result) =>
      `${result.filename} · ${result.error || (background ? "submitted" : result.status)}`
    ).join("\n");
    form.reset();
    offset = 0;
    if (background) await loadJobs();
    else await loadLibrary();
  } catch (error) {
    libraryStatus.textContent = error.message;
  } finally {
    buttons.forEach((button) => { button.disabled = false; });
  }
});

byId("search-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = event.currentTarget.querySelector("button[type=submit]");
  const paperIds = byId("scope").value === "selected" ? Array.from(selected) : null;
  const mode = byId("retrieval-mode").value;
  const consent = byId("external-consent").checked;
  const options = { adaptive: byId("adaptive").checked, parent: byId("expand").checked,
    balanced: byId("balance").checked, decompose: byId("decompose").checked, rerank: byId("rerank").checked };
  const title = byId("title-filter").value.trim() || null;
  const advanced = title || Object.values(options).some(Boolean);
  if ((options.decompose || options.rerank) && (!consent || !paperIds?.length)) {
    searchStatus.textContent = "Select papers and allow external processing before using the research API.";
    return;
  }
  options.neighbors = options.parent ? 1 : 0;
  options.section_priority = options.caption_priority = options.deduplicate = options.adaptive;
  if (paperIds?.length === 0 || paperIds?.length > 100) {
    searchStatus.textContent = "Select between 1 and 100 papers in the library.";
    return;
  }
  if (mode !== "lexical" && !consent) {
    searchStatus.textContent = "Allow sending the search query before using external embeddings.";
    return;
  }
  button.disabled = true;
  const version = ++searchVersion;
  searchStatus.textContent = "Searching the corpus…";
  byId("matches").replaceChildren();
  byId("context-details").hidden = true;
  byId("context-matches").replaceChildren();
  setGraphCandidates([]);
  clearSource();
  try {
    const path = advanced ? "/api/retrieval/orchestrate" : mode === "lexical" ? "/api/evidence/search" : "/api/retrieval/search";
    const data = await request(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query: byId("query").value.trim(), paper_ids: paperIds,
        section: byId("section-filter").value.trim() || null, mode, allow_external: consent, title, options }),
    });
    if (version !== searchVersion) return;
    byId("matches").replaceChildren(...data.matches.map(makeMatch));
    setGraphCandidates(data.matches);
    if (data.context?.length) {
      byId("context-matches").replaceChildren(...data.context.map(makeMatch));
      byId("context-details").hidden = false;
    }
    searchStatus.textContent = data.matches.length
      ? `${data.matches.length} matching ${data.matches.length === 1 ? "passage" : "passages"}`
      : "No matching evidence in the selected corpus.";
    if (data.reason) {
      const explanations = {
        no_indexed_passages: "The search scope has no external embeddings.",
        vector_scope_too_large: "Select fewer papers for semantic search.",
        provider_unavailable: "The embedding provider is unavailable.",
        budget_exhausted: "The embedding budget is exhausted.",
        configuration_required: "Semantic search requires an embedding API configuration.",
      };
      const fallback = data.effective_mode === "lexical" ? " Showing keyword results." : "";
      searchStatus.textContent = `${explanations[data.reason] || "Semantic retrieval was unavailable."}${fallback}`;
    }
    if (data.sufficiency === "partial") searchStatus.textContent += " Comparison evidence covers one paper.";
    if (data.stages?.some((stage) => stage.state === "unavailable")) searchStatus.textContent += " An external refinement was unavailable.";
  } catch (error) {
    if (version === searchVersion) searchStatus.textContent = error.message;
  } finally {
    button.disabled = false;
  }
});

byId("index-selected").addEventListener("click", async (event) => {
  const button = event.currentTarget;
  const status = byId("retrieval-status");
  const paperIds = Array.from(selected);
  if (!byId("external-consent").checked || !paperIds.length || paperIds.length > 20) {
    status.textContent = "Select 1 to 20 papers and allow sending their passages before indexing.";
    return;
  }
  button.disabled = true;
  status.textContent = "Indexing selected passages…";
  try {
    const result = await request("/api/retrieval/index", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ paper_ids: paperIds, allow_external: true }),
    });
    const remaining = result.remaining ? " Run indexing again for the next batch." : "";
    const skipped = result.oversized ? ` Skipped ${result.oversized} oversized passages.` : "";
    status.textContent = `Indexed ${result.indexed} passages.${remaining}${skipped}`;
  } catch (error) {
    status.textContent = error.message;
  } finally {
    button.disabled = false;
  }
});

function presentAnswer(data) {
  const status = byId("answer-status");
  const output = byId("answer-result");
  const messages = {
    insufficient_evidence: "There is insufficient evidence in the selected corpus.",
    configuration_required: "Answer generation requires a research API configuration. Candidate evidence is available below.",
    explicit_papers_and_consent_required: "Select papers and allow external processing to generate an answer.",
    budget_exhausted: "The research API budget is exhausted.",
    provider_unavailable_or_invalid: "The research provider did not return a valid answer.",
    no_claim_passed_support_checks: "No proposed claim passed the support checks.",
  };
  status.textContent = data.abstention_reason ? messages[data.abstention_reason] : "Answer ready. Review the cited sources.";
  const evidenceStates = {
    candidates_available: "Evidence candidates available.",
    insufficient: "Evidence insufficient for an answer.",
    support_unverified: "Scientific support not yet verified.",
    conflict_requires_review: "Conflicting evidence requires review.",
    model_assessed: "Scientific support assessed by a model. Review the cited evidence.",
  };
  output.append(node("p", evidenceStates[data.evidence_state]));
  if (data.answer) {
    const answer = node("p", data.answer);
    answer.className = "answer-text";
    output.append(answer, node("small", data.uncertainty));
  }
  const evidence = new Map(data.evidence.map((item) => [item.id, item]));
  if (data.claims.length) {
    const list = node("ol");
    for (const claim of data.claims) {
      const item = node("li");
      const state = claim.assessment === "exact_quotation" ? "Source quotation" : claim.status.replaceAll("_", " ");
      item.append(node("strong", state), node("p", claim.statement));
      const refs = node("ul");
      for (const [role, citations] of [["Supporting source", claim.supporting], ["Conflicting source", claim.contradictory]]) {
        for (const citation of citations) {
          const source = evidence.get(citation.passage_id);
          const entry = node("li");
          entry.append(sourceLink(`${role} · ${source?.filename || "Paper"} · Page ${citation.page}`,
            { ...citation, id: citation.passage_id, filename: source?.filename || "Paper" }),
            node("blockquote", citation.quotation));
          refs.append(entry);
        }
      }
      item.append(refs);
      list.append(item);
    }
    output.append(list);
  } else if (data.evidence.length) {
    const sources = node("details");
    const list = node("ol");
    list.className = "matches";
    list.append(...data.evidence.map(makeMatch));
    sources.append(node("summary", "Candidate evidence"), list);
    output.append(sources);
  }
  if (data.warnings.length) output.append(node("small", `${data.warnings.length} support or integrity warnings.`));
}

byId("answer-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = event.currentTarget.querySelector("button");
  const status = byId("answer-status");
  const paperIds = Array.from(selected);
  const allowExternal = byId("answer-consent").checked;
  if (paperIds.length > 20 || (allowExternal && !paperIds.length)) {
    status.textContent = "Select 1 to 20 papers before sending evidence for an answer.";
    return;
  }
  button.disabled = true;
  status.textContent = "Checking evidence…";
  byId("answer-result").replaceChildren();
  try {
    const data = await request("/api/research/answers", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question: byId("research-question").value.trim(),
        paper_ids: paperIds.length ? paperIds : null, allow_external: allowExternal }),
    });
    presentAnswer(data);
  } catch (error) {
    status.textContent = error.message;
  } finally {
    button.disabled = false;
  }
});

for (const [id, direction] of [["previous", -1], ["next", 1]]) {
  byId(id).addEventListener("click", async () => {
    const prior = offset;
    offset += direction * pageSize;
    try {
      await loadLibrary();
    } catch (error) {
      offset = prior;
      libraryStatus.textContent = error.message;
    }
  });
}
loadLibrary().catch((error) => { libraryStatus.textContent = error.message; });
byId("refresh-jobs").addEventListener("click", loadJobs);
loadJobs();
loadRetrievalStatus();
loadResearchStatus();

async function loadProviderSettings() {
  const button = byId("settings-refresh");
  const status = byId("settings-status");
  const output = byId("settings-providers");
  const items = [
    ["Embeddings", "/api/retrieval/status", (data) => data.embedding_status === "configured"],
    ["Research inference", "/api/research/status", (data) => data.status === "configured"],
    ["Academic discovery", "/api/discovery/status", (data) => data.enabled],
  ];
  button.disabled = true;
  status.textContent = "Checking provider status…";
  const results = await Promise.allSettled(items.map(([, path]) => request(path)));
  const rows = [];
  for (const [index, result] of results.entries()) {
    const [name, , isConfigured] = items[index];
    rows.push(node("dt", name));
    if (result.status !== "fulfilled") {
      rows.push(node("dd", "Status unavailable."));
      continue;
    }
    const data = result.value;
    const provider = data.model || data.providers?.join(", ");
    rows.push(node("dd", isConfigured(data) ? provider : data.detail || "Configuration required."));
    if (data.daily_usage) {
      const {requests, accounted_microusd} = data.daily_usage;
      rows.push(node("dd", `${requests} requests today · ${accounted_microusd} millionths of USD accounted`));
    }
    if (data.limits) {
      const {daily_requests, daily_microusd, workflow_microusd} = data.limits;
      rows.push(node("dd", `Daily limit: ${daily_requests} requests and ${daily_microusd} millionths of USD.`));
      rows.push(node("dd", `Per-operation budget: ${workflow_microusd} millionths of USD.`));
    }
  }
  output.replaceChildren(...rows);
  status.textContent = results.some((result) => result.status === "rejected") ? "Some provider statuses are unavailable." : "";
  button.disabled = false;
}

byId("settings-refresh").addEventListener("click", loadProviderSettings);
byId("workspace-picker").hidden = !workspacePrefix || hostedWorkspace;
syncResearchStage();
