const byId = (id) => document.getElementById(id);
const status = byId("status");
const settings = byId("workspace-settings");
const uuid = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/;
let csrf = null;
let selected = null;
let libraryRequest = 0;
let discoveryRequest = 0;
let evidenceRequest = 0;
let numberRequest = 0;
let capabilities = {};
let evidenceReport = null;
let reader = null;
let library = [];
let reportingRequest = 0;
let conversation = null;
let conversationSequence = 0;
const toolLinks = [...byId("workspace-tools").querySelectorAll("a")];
const compactLayout = matchMedia("(max-width: 43rem)");
const sidebarToggle = byId("sidebar-toggle");

function setSidebar(open) {
  sidebarToggle.setAttribute("aria-expanded", String(open));
  byId("workspace-sidebar").hidden = !open;
  byId("dashboard").classList.toggle("sidebar-closed", !open);
}

const commandDialog = byId("command-dialog");
const commandFilter = byId("command-filter");
const commandResults = byId("command-results");

function renderCommandResults(query = "") {
  const needle = query.trim().toLocaleLowerCase();
  commandResults.replaceChildren();
  for (const link of toolLinks.filter((item) => !item.hidden && item.textContent.toLocaleLowerCase().includes(needle))) {
    const target = document.createElement("a");
    target.href = link.hash;
    target.textContent = link.textContent.trim();
    const hint = document.createElement("small");
    hint.textContent = link.closest("details")?.querySelector("summary")?.textContent || "Research";
    target.append(hint);
    target.addEventListener("click", () => commandDialog.close());
    commandResults.append(target);
  }
  if (capabilities.lexical && "search evidence".includes(needle)) {
    const search = document.createElement("a");
    search.href = "#evidence-search";
    search.textContent = "Search evidence";
    const hint = document.createElement("small");
    hint.textContent = "Ask your papers";
    search.append(hint);
    search.addEventListener("click", () => {
      commandDialog.close();
      queueMicrotask(() => byId("evidence-form").elements.query.focus());
    });
    commandResults.append(search);
  }
}

function openCommandMenu() {
  if (byId("dashboard").hidden) return;
  commandFilter.value = "";
  renderCommandResults();
  commandDialog.showModal();
  commandFilter.focus();
}

byId("command-open").addEventListener("click", openCommandMenu);
byId("command-close").addEventListener("click", () => commandDialog.close());
commandFilter.addEventListener("input", () => renderCommandResults(commandFilter.value));
commandDialog.addEventListener("click", (event) => {
  if (event.target === commandDialog) commandDialog.close();
});
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && commandDialog.open) {
    commandDialog.close();
    return;
  }
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k" && !byId("dashboard").hidden) {
    event.preventDefault();
    if (commandDialog.open) commandDialog.close(); else openCommandMenu();
  }
});

function applyTheme(theme) {
  document.documentElement.dataset.theme = theme;
  if (settings.elements.theme) settings.elements.theme.value = theme;
  const next = theme === "dark" ? "light" : "dark";
  byId("theme-toggle").setAttribute("aria-label", `Switch to ${next} theme`);
  byId("theme-toggle").title = `Switch to ${next} theme`;
}

byId("theme-toggle").addEventListener("click", async () => {
  const current = document.documentElement.dataset.theme || "system";
  const next = current === "dark" ? "light" : "dark";
  applyTheme(next);
  if (!selected) return;
  const workspace = selected;
  try {
    await api(`/workspaces/${workspace}`, "PATCH", {title: settings.elements.title.value, theme: next});
    status.textContent = `Theme changed to ${next}.`;
  } catch (error) {
    status.textContent = `Theme changed for this session. ${error.message}`;
  }
});

sidebarToggle.addEventListener("click", () => setSidebar(sidebarToggle.getAttribute("aria-expanded") !== "true"));
byId("start-workspace").addEventListener("click", () => {
  setSidebar(true);
  byId("workspace-selector").open = true;
  byId("workspace-name").focus();
});

function closeWorkspaceSelector() {
  byId("workspace-selector").open = false;
  if (!compactLayout.matches) return;
  setSidebar(false);
  byId("workspace-title").focus();
}

function showTool(focus = false) {
  const active = toolLinks.find((link) => !link.hidden && link.hash === location.hash) || toolLinks[0];
  byId("workspace-location").textContent = active.textContent.trim().replace(/^\S+\s+/, "");
  if (focus) active.closest("details").open = true;
  for (const link of toolLinks) {
    const activePanel = link === active;
    if (activePanel) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
    const panel = byId(link.hash.slice(1));
    panel.hidden = !activePanel;
    if (activePanel && focus && selected) {
      panel.querySelector("h2").focus();
      if (compactLayout.matches) setSidebar(false);
    }
  }
}

window.addEventListener("hashchange", () => {
  if (location.hash !== "#main") showTool(true);
});

function clearPreview() {
  byId("citation-preview").hidden = true;
  byId("inspection-empty").hidden = false;
  byId("citation-image").removeAttribute("src");
  byId("citation-pdf").removeAttribute("href");
  byId("research-answer").hidden = true;
  byId("research-answer-text").textContent = "";
  evidenceReport = null;
  byId("evidence-export").hidden = true;
}

function clearNumbers() {
  numberRequest += 1;
  byId("number-results").hidden = true;
  byId("number-values").replaceChildren();
  byId("numbers-status").textContent = "Search for evidence, then choose a passage to inspect its reported numbers.";
}

async function inspectNumbers(workspace, item) {
  clearNumbers();
  const sequence = numberRequest;
  location.hash = "numerical-verification";
  const message = byId("numbers-status");
  message.textContent = "Checking the stored passage…";
  try {
    const result = await api(`/workspaces/${workspace}/evidence/${encodeURIComponent(item.id)}/numbers`);
    if (sequence !== numberRequest || workspace !== selected) return;
    message.textContent = result.tokens.length ? (result.truncated ? "Showing the first 30 values." : "")
      : "No written numbers were found in the verified passage.";
    byId("numbers-caption").textContent = `Numerical tokens on page ${result.page}`;
    for (const token of result.tokens) {
      const row = document.createElement("tr");
      row.insertCell().textContent = token;
      byId("number-values").append(row);
    }
    byId("number-results").hidden = !result.tokens.length;
  } catch (error) {
    if (sequence === numberRequest) message.textContent = error.message;
  }
}

function downloadReport(report) {
  const payload = new Blob([JSON.stringify(report, null, 2) + "\n"], {type: "application/json"});
  const url = URL.createObjectURL(payload);
  const link = document.createElement("a");
  link.href = url;
  link.download = "research-evidence.json";
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

byId("evidence-export").addEventListener("click", () => {
  if (evidenceReport) downloadReport(evidenceReport);
});

function showSession(signedIn) {
  const wasSignedIn = !byId("dashboard").hidden;
  byId("sign-in").hidden = signedIn;
  byId("dashboard").hidden = !signedIn;
  byId("sign-out").hidden = !signedIn;
  byId("account-menu").hidden = !signedIn;
  byId("command-open").hidden = !signedIn;
  byId("theme-toggle").hidden = !signedIn;
  sidebarToggle.hidden = !signedIn;
  byId("workspace-search").hidden = !signedIn || !capabilities.lexical;
  if (signedIn && !wasSignedIn) {
    setSidebar(!compactLayout.matches);
    byId("workspace-selector").open = false;
  }
  if (!signedIn) {
    byId("evidence-form").reset();
    setResearchAvailability(false);
    closeReader();
    clearDesk();
    libraryRequest += 1;
    discoveryRequest += 1;
    evidenceRequest += 1;
    clearPreview();
    clearNumbers();
    byId("evidence-results").replaceChildren();
    selected = null;
    byId("workspace-selector").open = true;
    document.documentElement.removeAttribute("data-theme");
    byId("papers").replaceChildren();
    byId("saved-reports").replaceChildren();
    byId("workspaces").replaceChildren();
    byId("workspace-title").textContent = "Research dashboard";
    byId("workspace-detail").hidden = true;
  }
}

function setResearchAvailability(enabled) {
  capabilities.gemini = enabled;
  byId("external-research").hidden = !enabled;
  byId("research-mode").hidden = !enabled;
  byId("evidence-submit").textContent = enabled ? "Ask Gemini" : "Find cited evidence";
  byId("provider-indicator").hidden = !enabled;
  byId("assistant-mode").textContent = enabled
    ? "Ask questions across your selected papers. Gemini uses retrieved public excerpts only after you explicitly approve external processing."
    : "Search indexed passages and inspect exact source citations. External AI assistance is not available for this account right now.";
}

function closeReader() {
  reader = null;
  byId("reader-image").removeAttribute("src");
  byId("reader-image").hidden = true;
  byId("pdf-reader").hidden = true;
}

function showReaderPage(page) {
  const limit = reader?.pageCount || capabilities.pdf_upload?.max_pages || 12;
  if (!reader || reader.workspace !== selected || !Number.isInteger(page) || page < 1 || page > limit) return;
  reader.page = page;
  const image = byId("reader-image");
  const message = byId("reader-status");
  byId("reader-page").max = limit;
  byId("reader-page").value = page;
  byId("reader-next").disabled = page === limit;
  byId("reader-previous").disabled = page === 1;
  message.textContent = `Loading page ${page}…`;
  image.hidden = true;
  image.alt = `PDF page ${page}`;
  image.onload = () => {
    image.hidden = false;
    message.textContent = `Page ${page}`;
  };
  image.onerror = () => {
    message.textContent = `Page ${page} could not be displayed. Try another page or open the original PDF.`;
  };
  image.src = `/api/cloud/workspaces/${reader.workspace}/pdfs/${reader.document}/pages/${page}/preview`;
}

byId("reader-page-form").addEventListener("submit", (event) => {
  event.preventDefault();
  showReaderPage(byId("reader-page").valueAsNumber);
});
byId("reader-previous").addEventListener("click", () => showReaderPage(reader?.page - 1));
byId("reader-next").addEventListener("click", () => showReaderPage(reader?.page + 1));
byId("reader-close").addEventListener("click", () => {
  closeReader();
  byId("library-heading").focus();
});

async function api(path, method = "GET", data) {
  const headers = {};
  if (csrf && method !== "GET") headers["X-RPN-CSRF"] = csrf;
  const file = data instanceof File;
  if (data) headers["Content-Type"] = file ? "application/pdf" : "application/json";
  const response = await fetch(`/api/cloud${path}`, {
    method, headers, cache: "no-store", ...(data && {body: file ? data : JSON.stringify(data)}),
  });
  if (!response.ok) {
    if (response.status === 401) {
      csrf = null;
      showSession(false);
    }
    const body = await response.json().catch(() => ({}));
    const detail = body.error || body.detail;
    throw new Error(typeof detail === "string" ? detail : `Request failed (${response.status}).`);
  }
  return response.status === 204 ? null : response.json();
}

function run(control, action) {
  return async (event) => {
    event?.preventDefault();
    control.disabled = true;
    status.textContent = "Working…";
    try {
      status.textContent = "";
      await action();
    } catch (error) {
      status.textContent = error.message;
    } finally {
      control.disabled = false;
    }
  };
}

async function loadLibrary(id) {
  const sequence = ++libraryRequest;
  byId("papers").replaceChildren();
  byId("empty-library").hidden = true;
  byId("document-count").textContent = "—";
  if (capabilities.paper_library === false) {
    byId("library-policy").hidden = true;
    byId("empty-library").textContent = "PDF library access is unavailable in this deployment.";
    byId("empty-library").hidden = false;
    byId("document-count").removeAttribute("aria-busy");
    return;
  }
  byId("document-count").setAttribute("aria-busy", "true");
  try {
    const endpoint = `/workspaces/${id}`;
    const [{documents}, papers] = await Promise.all([
      api(`${endpoint}/pdfs`),
      capabilities.research_desk ? api(`${endpoint}/research-papers`) : [],
    ]);
    if (sequence !== libraryRequest || selected !== id) return;
    const metadata = new Map(papers.filter(({document_id}) => document_id).map((paper) => [paper.document_id, paper]));
    library = documents.filter((id) => uuid.test(id)).map((id, index) => ({
      document: id, number: index + 1, paper: metadata.get(id),
    }));
    byId("document-count").textContent = library.length;
    byId("document-count").removeAttribute("aria-busy");
    renderLibrary();
    renderDeskSources();

  } catch (error) {
    if (sequence === libraryRequest) {
      byId("document-count").removeAttribute("aria-busy");
      throw error;
    }
  }
}

function displayTitle(entry) {
  return entry.paper?.title || (entry.paper?.filename && entry.paper.filename !== "document.pdf"
    ? entry.paper.filename : `PDF ${entry.number}`);
}

function openReader(entry, workspace) {
  reader = {workspace, document: entry.document, page: 1, pageCount: entry.paper?.page_count};
  byId("pdf-reader").hidden = false;
  byId("reader-heading").focus();
  showReaderPage(1);
}

function renderLibrary() {
  const list = byId("papers");
  list.replaceChildren();
  const filter = byId("library-filter").value.trim().toLocaleLowerCase();
  const filtered = library.filter((entry) => [displayTitle(entry), entry.paper?.authors, entry.paper?.doi]
    .some((value) => value?.toLocaleLowerCase().includes(filter)));
  if (byId("library-sort").value === "title") {
    filtered.sort((a, b) => displayTitle(a).localeCompare(displayTitle(b), undefined, {numeric: true}));
  } else {
    filtered.sort((a, b) => (b.paper?.created_at || "").localeCompare(a.paper?.created_at || "") || b.number - a.number);
  }
  byId("library-filters").hidden = library.length === 0;
  const empty = byId("empty-library");
  empty.hidden = filtered.length > 0;
  empty.textContent = filter ? "No papers match your search." : "This workspace has no PDFs yet.";
  const workspace = selected;
  for (const entry of filtered) {
    const row = document.createElement("li");
    if (entry.paper) {
      const record = document.createElement("div");
      record.className = "paper-record";
      const title = document.createElement("strong");
      title.textContent = displayTitle(entry);
      const detail = document.createElement("small");
      detail.textContent = [entry.paper.authors, `${entry.paper.page_count} pages`, entry.paper.doi].filter(Boolean).join(" · ");
      record.append(title, detail);
      row.append(record);
    }
    const actions = document.createElement("div");
    actions.className = "actions";
    const original = document.createElement("a");
    original.href = `/api/cloud/workspaces/${workspace}/pdfs/${entry.document}`;
    original.target = "_blank";
    original.rel = "noopener";
    original.textContent = `Open PDF ${entry.number}`;
    actions.append(original);
    if (capabilities.pdf_reader) {
      const read = document.createElement("button");
      read.type = "button";
      read.textContent = "Read here";
      read.setAttribute("aria-label", `Read PDF ${entry.number} here`);
      read.addEventListener("click", () => openReader(entry, workspace));
      actions.append(read);
    }
    const remove = document.createElement("button");
    remove.type = "button";
    remove.textContent = "Delete PDF";
    remove.addEventListener("click", run(remove, async () => {
      if (!window.confirm("Permanently delete this PDF?")) return;
      await api(`/workspaces/${workspace}/pdfs/${entry.document}`, "DELETE");
      if (reader?.document === entry.document) closeReader();
      if (selected === workspace) {
        clearReporting();
        evidenceRequest += 1;
        clearPreview();
        clearNumbers();
        byId("evidence-results").replaceChildren();
        byId("evidence-status").textContent = "";
        byId("conversation-transcript").replaceChildren();
        await loadLibrary(workspace);
        if (capabilities.research_conversations) await loadConversationHistory(workspace);
        if (capabilities.ingestion) await loadJobs(workspace);
      }
      status.textContent = "PDF deleted.";
    }));
    actions.append(remove);
    row.append(actions);
    list.append(row);
  }
}

byId("library-filter").addEventListener("input", renderLibrary);
byId("library-sort").addEventListener("change", renderLibrary);

function sourceChoice(value, title) {
  const label = document.createElement("label");
  const input = document.createElement("input");
  input.type = "checkbox";
  input.value = value;
  label.append(input, document.createTextNode(title));
  return label;
}

function renderDeskSources() {
  const recent = byId("recent-papers");
  const sourceList = byId("assistant-source-list");
  const reportingList = byId("reporting-papers");
  const previous = new Set([...sourceList.querySelectorAll(":checked")].map((input) => input.value));
  recent.replaceChildren();
  sourceList.replaceChildren();
  reportingList.replaceChildren();
  byId("recent-papers-empty").hidden = library.length > 0;
  byId("assistant-scope").hidden = !capabilities.research_desk || !library.length;
  byId("assistant-source-note").textContent = library.length
    ? (capabilities.research_desk ? "Search the whole library, or select papers for a narrower private search."
      : "Search the whole library.")
    : "Upload a paper to search its evidence.";
  for (const entry of [...library].sort((a, b) => (b.paper?.created_at || "").localeCompare(a.paper?.created_at || "") || b.number - a.number)) {
    const title = displayTitle(entry);
    if (recent.children.length < 4) {
      const item = document.createElement("li");
      const link = document.createElement("a");
      link.href = "#library";
      link.textContent = title;
      if (capabilities.pdf_reader) link.addEventListener("click", () => {
        location.hash = "library";
        showTool();
        openReader(entry, selected);
      });
      item.append(link);
      recent.append(item);
    }
    const choice = sourceChoice(entry.document, title);
    choice.firstChild.checked = previous.has(entry.document);
    sourceList.append(choice);
    if (entry.paper?.provenance === "server_verified") reportingList.append(sourceChoice(entry.paper.id, title));
  }
  byId("reporting-form").querySelector("button").disabled = !reportingList.children.length;
}

function clearReporting() {
  reportingRequest += 1;
  byId("reporting-status").textContent = "";
  byId("reporting-results").replaceChildren();
  byId("reporting-results").hidden = true;
  byId("reporting-preview").hidden = true;
  byId("reporting-image").removeAttribute("src");
}

function clearDesk() {
  conversationSequence += 1;
  conversation = null;
  byId("conversation-list").replaceChildren();
  byId("conversation-transcript").replaceChildren();
  byId("conversation-transcript").hidden = true;
  library = [];
  clearReporting();
  byId("library-filter").value = "";
  byId("recent-reports").replaceChildren();
  byId("assistant-source-list").replaceChildren();
  renderDeskSources();
}

function startDeskSearch(query) {
  const form = byId("evidence-form");
  form.elements.query.value = query;
  location.hash = "evidence-search";
  showTool();
  form.requestSubmit();
}

submit(byId("workspace-search"), async ({query}) => startDeskSearch(query));
submit(byId("overview-question"), async ({query}) => startDeskSearch(query));

submit(byId("reporting-form"), async () => {
  clearReporting();
  const scope = reportingRequest;
  const workspace = selected;
  const paper_ids = [...byId("reporting-papers").querySelectorAll(":checked")].map((input) => input.value);
  const message = byId("reporting-status");
  if (!paper_ids.length || paper_ids.length > 4) {
    message.textContent = "Select one to four papers to compare.";
    return;
  }
  message.textContent = "Checking the selected papers…";
  try {
    const {comparisons} = await api(`/workspaces/${workspace}/reporting-comparison`, "POST", {paper_ids});
    if (scope !== reportingRequest || workspace !== selected) return;
    renderReporting(comparisons, workspace);
    message.textContent = comparisons.map(({coverage}, index) =>
      `Paper ${index + 1}: ${coverage.passages_examined} passages checked${coverage.passages_truncated ? " (sampled)" : ""}`).join(" · ");
  } catch (error) {
    if (scope === reportingRequest) message.textContent = error.message;
  }
});

function renderReporting(comparisons, workspace) {
  const container = byId("reporting-results");
  const table = document.createElement("table");
  const headings = table.createTHead().insertRow();
  for (const title of ["Reporting criterion", ...comparisons.map(({paper}, index) => paper.title ||
        displayTitle(library.find((entry) => entry.document === paper.document_id) || {number: index + 1}))]) {
    const th = document.createElement("th");
    th.scope = "col";
    th.textContent = title;
    headings.append(th);
  }
  const body = table.createTBody();
  const labels = {partially_reported: "Reporting signal found", not_found: "No signal in sampled text", unverifiable: "Unverified"};
  for (const [index, item] of comparisons[0].items.entries()) {
    const row = body.insertRow();
    const header = document.createElement("th");
    header.scope = "row";
    header.textContent = item.label;
    row.append(header);
    for (const {paper, items} of comparisons) {
      const result = items[index];
      const cell = row.insertCell();
      cell.textContent = labels[result.state] || "Unverified";
      const source = result.evidence;
      if (!source) continue;
      const details = document.createElement("details");
      const summary = document.createElement("summary");
      summary.textContent = `Evidence · page ${source.page}`;
      const quote = document.createElement("p");
      quote.textContent = source.quote;
      details.append(summary, quote);
      if (uuid.test(paper.document_id) && capabilities.citation_preview) {
        const open = document.createElement("button");
        open.type = "button";
        open.textContent = "Show exact highlight";
        open.addEventListener("click", () => {
          const figure = byId("reporting-preview");
          byId("reporting-quote").textContent = `Page ${source.page} · ${source.quote}`;
          byId("reporting-image").src = `/api/cloud/workspaces/${workspace}/pdfs/${paper.document_id}/citations/${encodeURIComponent(source.passage_id)}/preview`;
          figure.hidden = false;
          figure.scrollIntoView({block: "nearest"});
        });
        details.append(open);
      }
      cell.append(details);
    }
  }
  container.replaceChildren(table);
  container.hidden = false;
}

async function selectWorkspace(workspace) {
  if (workspace.id !== selected) {
    closeReader();
    clearDesk();
  }
  discoveryRequest += 1;
  evidenceRequest += 1;
  clearPreview();
  clearNumbers();
  byId("evidence-results").replaceChildren();
  byId("evidence-status").textContent = "";
  byId("discovery-results").replaceChildren();
  byId("discovery-status").textContent = "";
  byId("saved-reports").replaceChildren();
  byId("empty-reports").hidden = true;
  byId("evidence-report-form").reset();
  selected = workspace.id;
  byId("pending-count").textContent = "—";
  byId("workspace-title").textContent = workspace.title;
  byId("workspace-switch-title").textContent = workspace.title;
  byId("workspace-switch-title-inline").textContent = workspace.title;
  byId("workspace-search").hidden = !capabilities.lexical;
  byId("workspace-detail").hidden = false;
  byId("workspace-tools").hidden = false;
  byId("empty-workspaces").hidden = true;
  settings.elements.title.value = workspace.title;
  settings.elements.theme.value = workspace.theme;
  applyTheme(workspace.theme);
  byId("workspaces").querySelectorAll("button").forEach((button) => {
    if (button.dataset.id === selected) button.setAttribute("aria-current", "true");
    else button.removeAttribute("aria-current");
  });
  const tasks = [loadLibrary(workspace.id)];
  if (capabilities.ingestion) tasks.push(loadJobs(workspace.id));
  if (capabilities.saved_reports) tasks.push(loadReports(workspace.id));
  if (capabilities.research_conversations) tasks.push(loadConversationHistory(workspace.id));
  await Promise.all(tasks);
}

async function loadReports(workspace) {
  const endpoint = `/workspaces/${workspace}/evidence-reports`;
  const rows = await api(endpoint);
  if (workspace !== selected) return;
  byId("empty-reports").hidden = rows.length > 0;
  byId("recent-reports-empty").hidden = rows.length > 0;
  byId("recent-reports").replaceChildren(...rows.slice(0, 4).map((report) => {
    const item = document.createElement("li");
    const link = document.createElement("a");
    link.href = "#evidence-reports";
    link.textContent = report.title;
    item.append(link);
    return item;
  }));
  const list = byId("saved-reports");
  list.replaceChildren();
  for (const report of rows) {
    const row = document.createElement("li");
    const title = document.createElement("p");
    title.textContent = report.title;
    const download = document.createElement("button");
    download.type = "button";
    download.textContent = "Download JSON";
    download.addEventListener("click", run(download, async () => {
      const current = await api(`${endpoint}/${report.id}`);
      if (workspace !== selected) return;
      downloadReport({schema_version: 1, workspace_id: workspace, ...current,
                      missing_sources: current.source_count - current.evidence.length});
    }));
    const remove = document.createElement("button");
    remove.type = "button";
    remove.textContent = "Delete report";
    remove.addEventListener("click", run(remove, async () => {
      if (!window.confirm("Permanently delete this evidence report?")) return;
      await api(`${endpoint}/${report.id}`, "DELETE");
      await loadReports(workspace);
    }));
    const actions = document.createElement("div");
    actions.className = "actions";
    actions.append(download, remove);
    row.append(title, actions);
    list.append(row);
  }
}

async function loadJobs(workspace) {
  const list = byId("ingestion-jobs");
  list.replaceChildren();
  const result = await api(`/workspaces/${workspace}/pdfs/ingestion`);
  if (workspace !== selected) return;
  byId("pending-count").textContent = result.jobs.filter(({state}) => state === "queued" || state === "processing").length;
  for (const job of result.jobs) {
    const item = document.createElement("li");
    const states = {queued: "Queued", processing: "Processing", ready: "Ready", failed: "Failed"};
    item.textContent = `PDF ${job.document.slice(0, 8)} · ${states[job.state] || "Unknown"} · ${job.attempts} of 3 attempts`;
    list.append(item);
  }
  if (!result.jobs.length) list.textContent = "No ingestion jobs for this workspace.";
}

async function dashboard() {
  const workspaces = (await api("/workspaces")).filter((workspace) => uuid.test(workspace.id));
  const nav = byId("workspaces");
  nav.replaceChildren();
  workspaces.forEach((item) => {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = item.title;
    button.dataset.id = item.id;
    button.addEventListener("click", run(button, async () => {
      await selectWorkspace(item);
      closeWorkspaceSelector();
    }));
    nav.append(button);
  });
  const item = workspaces.find(({id}) => id === selected) || workspaces[0];
  if (item) await selectWorkspace(item);
  else {
    selected = null;
    byId("workspace-search").hidden = true;
    libraryRequest += 1;
    byId("workspace-title").textContent = "Research dashboard";
    byId("workspace-detail").hidden = true;
    byId("workspace-tools").hidden = true;
    byId("empty-workspaces").hidden = false;
  }
}

function submit(form, action) {
  const button = form.querySelector('button[type="submit"]');
  form.addEventListener("submit", run(button, () => action(Object.fromEntries(new FormData(form)))));
}

const login = byId("sign-in-form");
for (const provider of ["google", "github"]) {
  const control = byId(`oauth-${provider}`);
  control.addEventListener("click", run(control, async () => {
    const {url} = await api("/oauth/start", "POST", {provider});
    const authorize = new URL(url);
    if (authorize.protocol !== "https:" || !/^[a-z0-9]{20}\.supabase\.co$/.test(authorize.hostname)
        || authorize.pathname !== "/auth/v1/authorize" || authorize.username || authorize.password || authorize.port) {
      throw new Error("This sign-in request could not be verified.");
    }
    location.assign(authorize.href);
  }));
}
submit(login, async (credentials) => {
  try {
    ({csrf} = await api("/sign-in", "POST", credentials));
    setResearchAvailability((await api("/capabilities")).gemini === true);
    showSession(true);
    await dashboard();
  } finally {
    login.elements.password.value = "";
  }
});
submit(byId("create-workspace"), async (data) => {
  const workspace = await api("/workspaces", "POST", data);
  selected = workspace.id;
  byId("create-workspace").reset();
  await dashboard();
  closeWorkspaceSelector();
  status.textContent = "Workspace created.";
});
submit(settings, async (data) => {
  await api(`/workspaces/${selected}`, "PATCH", data);
  await dashboard();
  status.textContent = "Settings saved.";
});
submit(byId("evidence-report-form"), async (data) => {
  const workspace = selected;
  await api(`/workspaces/${workspace}/evidence-reports`, "POST", data);
  if (workspace !== selected) return;
  byId("evidence-report-form").reset();
  await loadReports(workspace);
  status.textContent = "Evidence report saved.";
});
const deleteWorkspace = byId("delete-workspace");
deleteWorkspace.addEventListener("click", run(deleteWorkspace, async () => {
  if (!window.confirm("Permanently delete this empty workspace?")) return;
  await api(`/workspaces/${selected}`, "DELETE");
  await dashboard();
  status.textContent = "Workspace deleted.";
}));
const signOut = byId("sign-out");
signOut.addEventListener("click", run(signOut, async () => {
  try {
    await api("/sign-out", "POST");
  } finally {
    csrf = null;
    byId("account-menu").open = false;
    showSession(false);
    if (capabilities.account_entry) location.replace("/sign-in");
  }
}));

const uploadForm = byId("fixture-upload");
const pdfInput = byId("pdf-input");
const uploadButton = uploadForm.querySelector("button[type=submit]");
const uploadProgress = byId("pdf-transfer");
const uploadStatus = byId("pdf-upload-status");
const uploadErrors = byId("pdf-upload-errors");
let uploadRunning = false;

function transferPdf(workspace, file) {
  return new Promise((resolve, reject) => {
    const request = new XMLHttpRequest();
    request.open("POST", `/api/cloud/workspaces/${workspace}/pdfs`);
    request.setRequestHeader("Content-Type", "application/pdf");
    request.setRequestHeader("X-RPN-CSRF", csrf);
    request.timeout = 45000;
    request.upload.addEventListener("progress", (event) => {
      if (event.lengthComputable) uploadProgress.value = 100 * event.loaded / event.total;
    });
    request.addEventListener("load", () => {
      if (request.status === 202 || request.status === 201) {
        resolve();
        return;
      }
      if (request.status === 401) {
        csrf = null;
        showSession(false);
      }
      let message;
      try { message = JSON.parse(request.responseText).error; } catch { /* Edge errors may use HTML. */ }
      reject(new Error(message || (request.status === 413
        ? `This PDF exceeds the upload limit of ${pdfUploadLimit()}.`
        : `Upload failed (HTTP ${request.status}).`)));
    });
    request.addEventListener("error", () => reject(new Error("Network error. Select the PDF to retry.")));
    request.addEventListener("timeout", () => reject(new Error("Upload timed out. Select the PDF to retry.")));
    request.send(file);
  });
}

function pdfUploadLimit() {
  return `${(capabilities.pdf_upload?.max_bytes || 2 * 1024 * 1024) / (1024 * 1024)} MiB`;
}

async function uploadPdfs(files) {
  if (uploadRunning || !selected || !csrf || !files.length) return;
  const workspace = selected;
  if (files.length > 10) {
    uploadStatus.textContent = "Choose up to 10 PDFs at a time.";
    return;
  }
  uploadRunning = true;
  uploadButton.disabled = true;
  pdfInput.disabled = true;
  uploadErrors.replaceChildren();
  let queued = 0;
  try {
    for (const [index, file] of files.entries()) {
      if (!csrf || selected !== workspace) break;
      uploadStatus.textContent = `Uploading ${index + 1} of ${files.length}: ${file.name}`;
      uploadProgress.value = 0;
      uploadProgress.hidden = false;
      try {
        if (!file.name.toLowerCase().endsWith(".pdf") && file.type !== "application/pdf") {
          throw new Error("Select a PDF document.");
        }
        if (file.size > (capabilities.pdf_upload?.max_bytes || 2 * 1024 * 1024)) {
          throw new Error(`PDFs must be ${pdfUploadLimit()} or smaller.`);
        }
        await transferPdf(workspace, file);
        queued += 1;
      } catch (error) {
        const item = document.createElement("li");
        item.textContent = `${file.name}: ${error.message}`;
        uploadErrors.append(item);
      }
    }
    const accepted = queued === 1 ? "1 upload accepted." : `${queued} uploads accepted.`;
    uploadStatus.textContent = queued ? `${accepted} Check ingestion status below.` : "No uploads accepted.";
    if (queued && csrf && selected === workspace) {
      try {
        await loadJobs(workspace);
        await loadLibrary(workspace);
      } catch (error) {
        uploadStatus.textContent += ` Status refresh failed: ${error.message}`;
      }
    }
  } finally {
    uploadProgress.hidden = true;
    uploadButton.disabled = false;
    pdfInput.disabled = false;
    pdfInput.value = "";
    uploadRunning = false;
  }
}

uploadForm.addEventListener("submit", (event) => {
  event.preventDefault();
  uploadPdfs([...pdfInput.files]);
});
const dropZone = byId("pdf-drop");
dropZone.addEventListener("dragover", (event) => event.preventDefault());
dropZone.addEventListener("drop", (event) => {
  event.preventDefault();
  uploadPdfs([...event.dataTransfer.files]);
});
const refreshIngestion = byId("refresh-ingestion");
refreshIngestion.addEventListener("click", run(refreshIngestion, async () => {
  await loadJobs(selected);
  await loadLibrary(selected);
}));

submit(byId("discovery-form"), async ({query, provider, consent, author, from_year, to_year, open_only}) => {
  const sequence = ++discoveryRequest;
  const list = byId("discovery-results");
  const message = byId("discovery-status");
  list.replaceChildren();
  message.textContent = "Searching publications…";
  try {
    const result = await api(`/workspaces/${selected}/discovery`, "POST", {
      filters: {query, author, from_year: from_year ? Number(from_year) : null,
        to_year: to_year ? Number(to_year) : null, open_only: open_only === "on", providers: [provider]},
      allow_external: consent === "on",
    });
    if (sequence !== discoveryRequest) return;
    for (const {primary: item} of result.records) {
      const row = document.createElement("li");
      const title = document.createElement("a");
      const url = new URL(item.landing_url);
      if (url.protocol !== "https:" || !["arxiv.org", "doi.org"].includes(url.hostname)) continue;
      title.href = url.href;
      title.rel = "noopener noreferrer";
      title.target = "_blank";
      title.textContent = item.title;
      const metadata = document.createElement("p");
      metadata.textContent = [item.authors.join(", "), item.publication_year, item.venue, item.doi].filter(Boolean).join(" · ");
      row.append(title, metadata);
      if (item.abstract) {
        const detail = document.createElement("details");
        const summary = document.createElement("summary");
        const abstract = document.createElement("p");
        summary.textContent = "Abstract";
        abstract.textContent = item.abstract;
        detail.append(summary, abstract);
        row.append(detail);
      }
      list.append(row);
    }
    const available = result.providers.some(({status}) => status === "ok" || status === "partial");
    message.textContent = available ? (result.records.length ? "" : "No matching publications.") : "The provider is unavailable. Try again later.";
  } catch (error) {
    if (sequence === discoveryRequest) message.textContent = error.message;
  }
});

function displayConversation(rows, workspace) {
  const transcript = byId("conversation-transcript");
  transcript.replaceChildren();
  for (const turn of [...rows].reverse()) {
    const entry = document.createElement("li");
    const question = document.createElement("strong");
    question.textContent = turn.question;
    const answer = document.createElement("p");
    answer.textContent = turn.answer ? `Gemini interpretation · ${turn.answer}` : "Evidence search";
    entry.append(question, answer);
    for (const citation of turn.citation_ids) {
      const paper = library.find(({paper}) => paper?.id === citation.split(".")[0]);
      if (!paper || !capabilities.citation_preview) continue;
      const link = document.createElement("a");
      link.href = `/api/cloud/workspaces/${workspace}/pdfs/${paper.document}/citations/${encodeURIComponent(citation)}/preview`;
      link.target = "_blank";
      link.rel = "noopener";
      link.textContent = `Exact citation ${entry.querySelectorAll("a").length + 1}`;
      entry.append(link);
    }
    transcript.append(entry);
  }
  transcript.hidden = !transcript.children.length;
}

function renderRecentConversations(rows, workspace) {
  const list = byId("recent-conversations");
  const empty = byId("recent-conversations-empty");
  if (!list || !empty) return;
  list.replaceChildren();
  const threads = new Map();
  for (const turn of rows) {
    if (!threads.has(turn.thread_id)) threads.set(turn.thread_id, []);
    threads.get(turn.thread_id).push(turn);
  }
  const recent = [...threads.entries()].sort((left, right) =>
    (right[1][0]?.created_at || "").localeCompare(left[1][0]?.created_at || "")
  ).slice(0, 4);
  for (const [thread, turns] of recent) {
    const item = document.createElement("li");
    const open = document.createElement("button");
    open.type = "button";
    open.className = "recent-conversation-open";
    open.textContent = turns[0].question;
    open.addEventListener("click", () => {
      if (selected !== workspace) return;
      conversation = thread;
      byId("evidence-form").elements.external.checked = false;
      displayConversation(turns, workspace);
      location.hash = "evidence-search";
      showTool();
      void loadConversationHistory(workspace);
    });
    const detail = document.createElement("small");
    const timestamp = Date.parse(turns[0].created_at || "");
    detail.textContent = Number.isFinite(timestamp)
      ? new Intl.DateTimeFormat(undefined, {dateStyle: "medium"}).format(timestamp)
      : `${turns.length} ${turns.length === 1 ? "turn" : "turns"}`;
    item.append(open, detail);
    list.append(item);
  }
  empty.hidden = recent.length > 0;
}

async function loadConversationHistory(workspace) {
  const sequence = ++conversationSequence;
  const message = byId("conversation-status");
  try {
    const rows = await api(`/workspaces/${workspace}/research-history`);
    if (sequence !== conversationSequence || selected !== workspace) return;
    renderRecentConversations(rows, workspace);
    const groups = Map.groupBy(rows, (row) => row.thread_id);
    byId("conversation-list").replaceChildren();
    for (const [id, turns] of groups) {
      const entry = document.createElement("li");
      const open = document.createElement("button");
      open.type = "button";
      open.textContent = turns.at(-1).question;
      open.setAttribute("aria-pressed", String(conversation === id));
      open.addEventListener("click", () => {
        evidenceRequest += 1;
        conversation = id;
        clearPreview();
        byId("evidence-results").replaceChildren();
        byId("evidence-status").textContent = "";
        byId("evidence-form").elements.external.checked = false;
        displayConversation(turns, workspace);
        void loadConversationHistory(workspace);
      });
      const remove = document.createElement("button");
      remove.type = "button";
      remove.textContent = "Delete";
      remove.setAttribute("aria-label", `Delete conversation: ${turns.at(-1).question}`);
      remove.addEventListener("click", run(remove, async () => {
        if (!confirm("Delete this saved conversation?")) return;
        await api(`/workspaces/${workspace}/research-history/${id}`, "DELETE");
        if (selected !== workspace) return;
        if (conversation === id) conversation = null;
        await loadConversationHistory(workspace);
      }));
      entry.append(open, remove);
      byId("conversation-list").append(entry);
    }
    displayConversation(groups.get(conversation) || [], workspace);
    message.textContent = rows.length ? "" : "Your saved questions will appear here.";
  } catch (error) {
    if (sequence === conversationSequence && selected === workspace) message.textContent = error.message;
  }
}

byId("new-conversation").addEventListener("click", () => {
  evidenceRequest += 1;
  conversation = null;
  clearPreview();
  byId("evidence-results").replaceChildren();
  byId("evidence-status").textContent = "";
  byId("evidence-form").reset();
  byId("evidence-form").elements.query.focus();
  displayConversation([], selected);
  void loadConversationHistory(selected);
});

submit(byId("evidence-form"), async ({query, external, retrieval}) => {
  const sequence = ++evidenceRequest;
  const workspace = selected;
  const list = byId("evidence-results");
  const message = byId("evidence-status");
  list.replaceChildren();
  clearPreview();
  message.textContent = "Searching workspace evidence…";
  const document_ids = capabilities.research_desk
    ? [...byId("assistant-source-list").querySelectorAll(":checked")].map((input) => input.value) : [];
  const consent = external === "on" && capabilities.gemini === true;
  if (external === "on" && capabilities.gemini === true && !document_ids.length) {
    message.textContent = "Select one or more papers before sending evidence to Gemini.";
    return;
  }
  try {
    const result = await api(`/workspaces/${workspace}/research-assistant`, "POST", {
      query, allow_external: consent, retrieval: consent ? retrieval : "lexical", document_ids,
      ...(capabilities.research_conversations && {save_turn: true, thread_id: conversation}),
    });
    if (sequence !== evidenceRequest) return;
    const items = result.evidence;
    if (items.length) {
      evidenceReport = {
        schema_version: 1,
        workspace_id: workspace,
        query,
        retrieval: result.retrieval || "lexical",
        evidence: items,
        provider_interpretation: result.mode === "external" ? result.answer : null,
      };
      byId("evidence-export").hidden = false;
    }
    if (result.mode === "external") {
      byId("research-answer-text").textContent = result.answer;
      byId("research-answer").hidden = false;
    }
    for (const item of items) {
      const row = document.createElement("li");
      const quote = document.createElement("blockquote");
      const actions = document.createElement("div");
      actions.className = "actions evidence-actions";
      quote.textContent = item.quote;
      row.append(quote);
      if (item.provenance === "server_verified") {
        const numbers = document.createElement("button");
        numbers.type = "button";
        numbers.textContent = "Inspect numbers";
        numbers.addEventListener("click", () => inspectNumbers(workspace, item));
        actions.append(numbers);
      }
      if (uuid.test(item.document_id) && Number.isInteger(item.page) && item.page > 0) {
        const open = document.createElement("a");
        open.href = `/api/cloud/workspaces/${workspace}/pdfs/${item.document_id}#page=${item.page}`;
        open.target = "_blank";
        open.rel = "noopener";
        open.textContent = `Open PDF at page ${item.page}`;
        actions.append(open);
        if (capabilities.citation_preview) {
          const highlight = document.createElement("button");
          highlight.type = "button";
          highlight.textContent = "Show exact highlight";
          highlight.addEventListener("click", () => {
            const figure = byId("citation-preview");
            const image = byId("citation-image");
            byId("inspection-empty").hidden = true;
            byId("citation-label").textContent = `Page ${item.page} · Exact passage`;
            byId("citation-pdf").href = open.href;
            image.onerror = () => {
              figure.hidden = true;
              byId("inspection-empty").hidden = false;
              message.textContent = "Citation preview could not be loaded.";
            };
            image.src = `/api/cloud/workspaces/${workspace}/pdfs/${item.document_id}/citations/${encodeURIComponent(item.id)}/preview`;
            figure.hidden = false;
            byId("inspector-heading").focus();
          });
          actions.append(highlight);
        }
      }
      if (consent && item.provenance === "server_verified") {
        const index = document.createElement("button");
        index.type = "button";
        index.textContent = "Index excerpt for semantic search";
        index.addEventListener("click", run(index, async () => {
          if (!byId("evidence-form").elements.external.checked || workspace !== selected) {
            throw new Error("Approve external processing before indexing this excerpt.");
          }
          await api(`/workspaces/${workspace}/embeddings`, "POST", {citation_id: item.id, allow_external: true});
          status.textContent = "Excerpt indexed for semantic search.";
        }));
        actions.append(index);
      }
      row.append(actions);
      list.append(row);
    }
    const states = {
      candidates_available: "Retrieved passages are evidence candidates; scientific support has not been assessed.",
      insufficient: "Evidence is insufficient in the selected papers. No scientific conclusion was established.",
      support_unverified: "Gemini returned a cited interpretation. Scientific support has not been independently verified.",
    };
    const state = states[result.evidence_state] || (items.length
      ? "Retrieved passages are candidates; scientific support has not been assessed."
      : "Evidence is insufficient in the selected papers.");
    const retrievalLabels = {
      lexical: "BM25 keyword retrieval",
      dense: "Dense semantic retrieval",
      hybrid: "Hybrid lexical and semantic retrieval",
      adaptive_lexical: "Adaptive retrieval using its lexical path",
    };
    const retrievalLabel = retrievalLabels[result.retrieval];
    message.textContent = result.external_unavailable
      ? `External assistance is unavailable. Showing stored evidence. ${state}`
      : `${retrievalLabel ? `${retrievalLabel}. ` : ""}${result.mode === "external" ? "Gemini returned a cited interpretation. " : ""}${state}`;
    if (result.history_unavailable) message.textContent += " This turn could not be saved.";
    if (result.thread_id) {
      conversation = result.thread_id;
      await loadConversationHistory(workspace);
    }
  } catch (error) {
    if (sequence === evidenceRequest) message.textContent = error.message;
  }
});

try {
  ({csrf} = await api("/session"));
  showSession(Boolean(csrf));
  capabilities = await api("/capabilities");
  const socialProviders = capabilities.oauth_providers || [];
  byId("oauth-options").hidden = !socialProviders.length;
  if (socialProviders.length) {
    byId("access-mode").textContent = "Create an account or return to your saved work using a supported sign-in provider.";
  }
  for (const provider of ["google", "github"]) {
    byId(`oauth-${provider}`).hidden = !socialProviders.includes(provider);
  }
  if (new URLSearchParams(location.search).get("auth") === "retry" && !csrf) {
    status.textContent = "Sign-in did not finish. Start again from this tab.";
    history.replaceState(null, "", "/workspace");
  }
  showSession(Boolean(csrf));
  toolLinks.find((link) => link.hash === "#reporting-comparison").hidden = !capabilities.research_desk;
  toolLinks.find((link) => link.hash === "#academic-discovery").hidden = !capabilities.discovery;
  toolLinks.find((link) => link.hash === "#evidence-search").hidden = !capabilities.lexical;
  toolLinks.find((link) => link.hash === "#numerical-verification").hidden = !capabilities.lexical;
  toolLinks.find((link) => link.hash === "#evidence-reports").hidden = !capabilities.saved_reports;
  setResearchAvailability(capabilities.gemini === true);
  renderCommandResults();
  byId("conversation-history").hidden = !capabilities.research_conversations;
  byId("conversation-history").open = !compactLayout.matches;
  byId("ingestion-status").hidden = !capabilities.ingestion;
  const uploadsAvailable = capabilities.pdf_upload || capabilities.fixture_uploads;
  uploadForm.hidden = !uploadsAvailable;
  const maxPages = capabilities.pdf_upload?.max_pages;
  byId("pdf-limit").textContent = `Maximum ${pdfUploadLimit()} per PDF${maxPages ? ` and ${maxPages} pages` : ""}. Uploads are processed one at a time.`;
  if (capabilities.pdf_upload?.approved_files_only === false) {
    byId("library-policy").textContent = "Upload text-based research PDFs to search evidence and inspect citations.";
  } else if (capabilities.pdf_upload?.approved_files_only === true) {
    byId("library-policy").textContent = "This deployment accepts only explicitly approved PDF files.";
  } else if (capabilities.fixture_uploads) {
    byId("library-policy").textContent = "This deployment accepts approved demonstration PDFs only.";
  } else {
    byId("library-policy").textContent = "PDF upload is unavailable in this deployment.";
  }
  byId("processing-metric").hidden = !capabilities.ingestion;
  for (const shortcut of document.querySelectorAll("[data-needs]")) {
    shortcut.hidden = !capabilities[shortcut.dataset.needs];
  }
  for (const group of document.querySelectorAll("#workspace-tools .nav-group")) {
    group.hidden = ![...group.querySelectorAll("a")].some((link) => !link.hidden);
  }
  showTool();
  if (csrf) await dashboard();
} catch (error) {
  if (!csrf) showSession(false);
  status.textContent = error.message;
}
