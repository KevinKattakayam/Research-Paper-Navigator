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
const toolLinks = [...byId("workspace-tools").querySelectorAll("a")];
const compactLayout = matchMedia("(max-width: 43rem)");
const sidebarToggle = byId("sidebar-toggle");

function setSidebar(open) {
  sidebarToggle.setAttribute("aria-expanded", String(open));
  byId("workspace-sidebar").hidden = !open;
  byId("dashboard").classList.toggle("sidebar-closed", !open);
}

sidebarToggle.addEventListener("click", () => setSidebar(sidebarToggle.getAttribute("aria-expanded") !== "true"));
byId("start-workspace").addEventListener("click", () => {
  setSidebar(true);
  byId("workspace-selector").open = true;
  byId("workspace-name").focus();
});

function closeCompactWorkspaceSelector() {
  if (!compactLayout.matches) return;
  byId("workspace-selector").open = false;
  byId("workspace-title").focus();
}

function showTool(focus = false) {
  const active = toolLinks.find((link) => !link.hidden && link.hash === location.hash) || toolLinks[0];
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
  byId("sign-in").hidden = signedIn;
  byId("dashboard").hidden = !signedIn;
  byId("sign-out").hidden = !signedIn;
  sidebarToggle.hidden = !signedIn;
  if (!signedIn) {
    closeReader();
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

function closeReader() {
  reader = null;
  byId("reader-image").removeAttribute("src");
  byId("reader-image").hidden = true;
  byId("pdf-reader").hidden = true;
}

function showReaderPage(page) {
  const limit = capabilities.pdf_upload?.max_pages || 12;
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
    const {documents} = await api(`/workspaces/${id}/pdfs`);
    if (sequence !== libraryRequest || selected !== id) return;
    byId("document-count").textContent = documents.length;
    byId("document-count").removeAttribute("aria-busy");
    byId("empty-library").hidden = documents.length > 0;
    documents.filter((documentId) => uuid.test(documentId)).forEach((documentId, index) => {
      const row = document.createElement("li");
      const open = document.createElement("a");
      const remove = document.createElement("button");
      open.href = `/api/cloud/workspaces/${id}/pdfs/${documentId}`;
      open.target = "_blank";
      open.rel = "noopener";
      open.textContent = `Open PDF ${index + 1}`;
      remove.textContent = "Delete PDF";
      remove.type = "button";
      remove.addEventListener("click", run(remove, async () => {
        if (!window.confirm("Permanently delete this PDF?")) return;
        await api(`/workspaces/${id}/pdfs/${documentId}`, "DELETE");
        if (reader?.document === documentId) closeReader();
        await loadLibrary(id);
        status.textContent = "PDF deleted.";
      }));
      row.append(open, remove);
      if (capabilities.pdf_reader) {
        const read = document.createElement("button");
        read.textContent = "Read here";
        read.type = "button";
        read.setAttribute("aria-label", `Read PDF ${index + 1} here`);
        read.addEventListener("click", () => {
          reader = {workspace: id, document: documentId, page: 1};
          byId("pdf-reader").hidden = false;
          byId("reader-heading").focus();
          showReaderPage(1);
        });
        row.insertBefore(read, remove);
      }
      byId("papers").append(row);
    });
  } catch (error) {
    if (sequence === libraryRequest) {
      byId("document-count").removeAttribute("aria-busy");
      throw error;
    }
  }
}

async function selectWorkspace(workspace) {
  if (workspace.id !== selected) closeReader();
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
  byId("workspace-detail").hidden = false;
  byId("workspace-tools").hidden = false;
  byId("empty-workspaces").hidden = true;
  settings.elements.title.value = workspace.title;
  settings.elements.theme.value = workspace.theme;
  document.documentElement.dataset.theme = workspace.theme;
  byId("workspaces").querySelectorAll("button").forEach((button) => {
    if (button.dataset.id === selected) button.setAttribute("aria-current", "true");
    else button.removeAttribute("aria-current");
  });
  await loadLibrary(selected);
  if (capabilities.ingestion) await loadJobs(workspace.id);
  if (capabilities.saved_reports) await loadReports(workspace.id);
}

async function loadReports(workspace) {
  const endpoint = `/workspaces/${workspace}/evidence-reports`;
  const rows = await api(endpoint);
  if (workspace !== selected) return;
  byId("empty-reports").hidden = rows.length > 0;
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
      closeCompactWorkspaceSelector();
    }));
    nav.append(button);
  });
  const item = workspaces.find(({id}) => id === selected) || workspaces[0];
  if (item) await selectWorkspace(item);
  else {
    selected = null;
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
  closeCompactWorkspaceSelector();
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

submit(byId("discovery-form"), async ({query, provider, consent}) => {
  const sequence = ++discoveryRequest;
  const list = byId("discovery-results");
  const message = byId("discovery-status");
  list.replaceChildren();
  message.textContent = "Searching publications…";
  try {
    const result = await api(`/workspaces/${selected}/discovery`, "POST", {
      filters: {query, providers: [provider]}, allow_external: consent === "on",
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
      metadata.textContent = [item.authors.join(", "), item.publication_year, item.doi].filter(Boolean).join(" · ");
      row.append(title, metadata);
      list.append(row);
    }
    const available = result.providers.some(({status}) => status === "ok" || status === "partial");
    message.textContent = available ? (result.records.length ? "" : "No matching publications.") : "The provider is unavailable. Try again later.";
  } catch (error) {
    if (sequence === discoveryRequest) message.textContent = error.message;
  }
});

submit(byId("evidence-form"), async ({query, external, retrieval}) => {
  const sequence = ++evidenceRequest;
  const workspace = selected;
  const list = byId("evidence-results");
  const message = byId("evidence-status");
  list.replaceChildren();
  clearPreview();
  message.textContent = "Searching workspace evidence…";
  const consent = external === "on" && capabilities.gemini === true;
  try {
    const result = await api(`/workspaces/${workspace}/research-assistant`, "POST", {
      query, allow_external: consent, retrieval: consent ? retrieval : "lexical",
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
      quote.textContent = item.quote;
      row.append(quote);
      if (item.provenance === "server_verified") {
        const numbers = document.createElement("button");
        numbers.type = "button";
        numbers.textContent = "Inspect numbers";
        numbers.addEventListener("click", () => inspectNumbers(workspace, item));
        row.append(numbers);
      }
      if (uuid.test(item.document_id) && Number.isInteger(item.page) && item.page > 0) {
        const open = document.createElement("a");
        open.href = `/api/cloud/workspaces/${workspace}/pdfs/${item.document_id}#page=${item.page}`;
        open.target = "_blank";
        open.rel = "noopener";
        open.textContent = `Open PDF at page ${item.page}`;
        row.append(open);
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
          row.append(highlight);
        }
      }
      if (consent && (item.provenance === "authored_fixture" ||
          (item.provenance === "server_verified" && item.paper_id === capabilities.gemini_fixture))) {
        const index = document.createElement("button");
        index.type = "button";
        index.textContent = "Index approved excerpt";
        index.addEventListener("click", run(index, async () => {
          if (!byId("evidence-form").elements.external.checked || workspace !== selected) {
            throw new Error("Approve external processing before indexing this excerpt.");
          }
          await api(`/workspaces/${workspace}/embeddings`, "POST", {citation_id: item.id, allow_external: true});
          status.textContent = "Excerpt indexed for semantic search.";
        }));
        row.append(index);
      }
      list.append(row);
    }
    message.textContent = result.external_unavailable ? "External assistance is unavailable. Showing stored evidence." :
      (items.length ? "" : "No matching stored evidence.");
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
  toolLinks.find((link) => link.hash === "#academic-discovery").hidden = !capabilities.discovery;
  toolLinks.find((link) => link.hash === "#evidence-search").hidden = !capabilities.lexical;
  toolLinks.find((link) => link.hash === "#numerical-verification").hidden = !capabilities.lexical;
  toolLinks.find((link) => link.hash === "#evidence-reports").hidden = !capabilities.saved_reports;
  byId("external-research").hidden = !capabilities.gemini;
  byId("research-mode").hidden = !capabilities.gemini;
  byId("ingestion-status").hidden = !capabilities.ingestion;
  const uploadsAvailable = capabilities.pdf_upload || capabilities.fixture_uploads;
  uploadForm.hidden = !uploadsAvailable;
  const maxPages = capabilities.pdf_upload?.max_pages;
  byId("pdf-limit").textContent = `Maximum ${pdfUploadLimit()} per PDF${maxPages ? ` and ${maxPages} pages` : ""}. Uploads are processed one at a time.`;
  if (capabilities.pdf_upload?.approved_files_only === false) {
    byId("library-policy").textContent = "Upload text-based research PDFs to search evidence and inspect citations.";
  }
  byId("processing-metric").hidden = !capabilities.ingestion;
  for (const shortcut of document.querySelectorAll("[data-needs]")) {
    shortcut.hidden = !capabilities[shortcut.dataset.needs];
  }
  if (capabilities.gemini) {
    byId("assistant-mode").textContent = "Search your stored evidence or opt into Gemini for approved public samples.";
  }
  showTool();
  if (csrf) await dashboard();
} catch (error) {
  if (!csrf) showSession(false);
  status.textContent = error.message;
}
