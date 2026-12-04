"use strict";

const discoveryStatus = byId("discovery-status");
const discoveryResults = byId("discovery-results");
let discoveryPage = 1;
let discoveryRun = null;
let discoveryVersion = 0;
const discoveryFields = { query: "query", title: "title", author: "author", venue: "venue", topic: "topic" };

function discoveryAllowed() {
  if (!byId("discovery-consent").checked) {
    discoveryStatus.textContent = "Allow sending search terms to the metadata providers.";
    return false;
  }
  return true;
}

function discoveryPost(path, data) {
  return request(path, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data),
  });
}

function paperRecord(group) {
  const item = group.primary;
  const card = node("li");
  const title = node("a", item.title);
  // The API generates these URLs from validated identifiers on fixed public hosts.
  if (item.landing_url.startsWith("https://doi.org/") || item.landing_url.startsWith("https://arxiv.org/abs/")) {
    title.href = item.landing_url;
    title.target = "_blank";
    title.rel = "noopener noreferrer";
  }
  card.append(node("h3"), node("p", [...item.authors, item.publication_year, item.venue].filter(Boolean).join(" · ")),
    node("small", `${item.access.replaceAll("_", " ")} · ${group.sources.map((source) => source.provider).join(", ")}`));
  card.querySelector("h3").append(title);
  if (item.editorial_status !== "unknown") card.append(node("p", item.editorial_status.replaceAll("_", " ")));
  if (item.abstract) {
    const details = node("details");
    details.append(node("summary", "Abstract"), node("p", item.abstract));
    card.append(details);
  }
  const referenceSource = group.sources.find((source) => source.reference_dois.length);
  if (referenceSource) {
    const details = node("details");
    details.append(node("summary", "Deposited references"));
    const refs = node("ul");
    for (const doi of referenceSource.reference_dois.slice(0, 16)) {
      const reference = node("li");
      const action = node("button", doi);
      action.type = "button";
      action.addEventListener("click", () => lookupDiscovery("doi", doi));
      reference.append(action);
      refs.append(reference);
    }
    details.append(refs);
    card.append(details);
  }
  const countSource = group.sources.find((source) => source.citation_count !== null);
  if (countSource) card.append(node("small", `${countSource.provider} citation count: ${countSource.citation_count}`));
  const actions = node("div");
  actions.className = "paper-actions";
  if (item.doi) {
    const related = node("button", "Find related title keywords");
    related.type = "button";
    related.addEventListener("click", () => lookupDiscovery("related", item.doi));
    actions.append(related);
  }
  if (item.pdf_id) {
    const download = node("button", "Queue public preprint PDF");
    download.type = "button";
    download.addEventListener("click", async () => {
      if (!window.confirm("Download this public arXiv preprint only if you are authorized to use it?")) return;
      download.disabled = true;
      discoveryStatus.textContent = "Downloading the authorized preprint…";
      try {
        const job = await discoveryPost("/api/discovery/import", { arxiv_id: item.pdf_id, confirm_authorized_download: true });
        discoveryStatus.textContent = `Ingestion job ${job.status.replaceAll("_", " ")}. Follow it in the paper library.`;
        await loadJobs();
      } catch (error) {
        discoveryStatus.textContent = error.message;
      } finally {
        download.disabled = false;
      }
    });
    actions.append(download);
  }
  card.append(actions);
  return card;
}

function showDiscovery(data, search) {
  discoveryResults.replaceChildren(...data.records.map(paperRecord));
  const base = data.records.length ? `${data.records.length} records on this page.` : "No records returned.";
  const states = data.providers.map((item) => `${item.provider}: ${item.status.replaceAll("_", " ")}`);
  discoveryStatus.textContent = `${base} ${states.join(" · ")}`;
  discoveryRun = search ? data.history_id : null;
  byId("discovery-save").hidden = !search;
  byId("discovery-pagination").hidden = !search || (discoveryPage === 1 && !data.has_more);
  byId("discovery-prev").disabled = discoveryPage === 1;
  byId("discovery-next").disabled = !data.has_more;
}

async function runDiscovery(pageNumber) {
  if (!discoveryAllowed()) return;
  const version = ++discoveryVersion;
  const filters = Object.fromEntries(Object.entries(discoveryFields).map(([key, field]) =>
    [key, byId(`discovery-${field}`).value.trim()]));
  const providers = [...byId("discovery-providers").querySelectorAll("input:checked")].map((field) => field.value);
  if (!Object.values(filters).some(Boolean) || !providers.length) {
    discoveryStatus.textContent = "Enter a search term and select at least one provider.";
    return;
  }
  discoveryStatus.textContent = "Searching academic metadata…";
  try {
    const data = await discoveryPost("/api/discovery/search", { ...filters, providers, page: pageNumber,
      from_year: Number(byId("discovery-start").value) || null,
      to_year: Number(byId("discovery-end").value) || null, open_only: byId("discovery-open").checked, allow_external: true });
    if (version !== discoveryVersion) return;
    discoveryPage = pageNumber;
    showDiscovery(data, true);
  } catch (error) {
    if (version === discoveryVersion) discoveryStatus.textContent = error.message;
  }
}

async function lookupDiscovery(operation, doi) {
  if (!discoveryAllowed()) return;
  const version = ++discoveryVersion;
  discoveryStatus.textContent = "Looking up academic metadata…";
  try {
    const data = await discoveryPost(`/api/discovery/${operation}`, { doi, allow_external: true });
    if (version === discoveryVersion) showDiscovery(data, false);
  } catch (error) {
    if (version === discoveryVersion) discoveryStatus.textContent = error.message;
  }
}

async function loadDiscoveryHistory(saved) {
  const version = ++discoveryVersion;
  discoveryStatus.textContent = "Loading history…";
  try {
    const rows = await request(`/api/discovery/history?saved=${saved}`);
    if (version !== discoveryVersion) return;
    discoveryResults.replaceChildren();
    byId("discovery-pagination").hidden = true;
    byId("discovery-save").hidden = true;
    for (const entry of rows) {
      const item = node("li");
      const title = entry.strategy || entry.filters.query || entry.filters.title || entry.filters.author ||
        entry.filters.venue || entry.filters.topic || entry.filters.doi;
      const action = node("button", title || "Open discovery run");
      action.type = "button";
      action.addEventListener("click", () => {
        discoveryVersion += 1;
        for (const key of Object.keys(discoveryFields)) byId(`discovery-${key}`).value = entry.filters[key] || "";
        byId("discovery-start").value = entry.filters.from_year || "";
        byId("discovery-end").value = entry.filters.to_year || "";
        byId("discovery-open").checked = !!entry.filters.open_only;
        for (const field of byId("discovery-providers").querySelectorAll("input")) {
          field.checked = (entry.filters.providers || ["crossref", "arxiv"]).includes(field.value);
        }
        discoveryPage = entry.filters.page || 1;
        showDiscovery(entry.results, false);
      });
      item.append(action, node("small", entry.created_at));
      discoveryResults.append(item);
    }
    discoveryStatus.textContent = rows.length ? "" : "No discovery runs saved.";
  } catch (error) {
    if (version === discoveryVersion) discoveryStatus.textContent = error.message;
  }
}

byId("discovery-search").addEventListener("submit", (event) => { event.preventDefault(); runDiscovery(1); });
byId("discovery-resolve").addEventListener("submit", (event) => {
  event.preventDefault();
  lookupDiscovery("doi", byId("discovery-doi").value.trim());
});
byId("discovery-prev").addEventListener("click", () => runDiscovery(discoveryPage - 1));
byId("discovery-next").addEventListener("click", () => runDiscovery(discoveryPage + 1));
byId("discovery-history").addEventListener("click", () => loadDiscoveryHistory(false));
byId("discovery-saved").addEventListener("click", () => loadDiscoveryHistory(true));
byId("discovery-save").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!discoveryRun) return;
  try {
    const result = await discoveryPost(`/api/discovery/history/${discoveryRun}/save`, { name: byId("discovery-name").value.trim() });
    discoveryStatus.textContent = `Saved strategy: ${result.strategy}`;
  } catch (error) {
    discoveryStatus.textContent = error.message;
  }
});

request("/api/discovery/status").then((info) => {
  byId("discovery-actions").hidden = !info.enabled;
  discoveryStatus.textContent = info.enabled ? "Search Crossref and arXiv metadata." :
    info.detail || "Academic discovery is disabled in server configuration.";
}).catch((error) => { discoveryStatus.textContent = error.message; });


if (hostedWorkspace) {
  byId("sample-catalog").hidden = false;
  byId("literature-discovery").open = true;
  byId("sample-catalog-search").addEventListener("submit", async (event) => {
    event.preventDefault();
    const status = byId("sample-catalog-status");
    const list = byId("sample-catalog-results");
    const button = event.currentTarget.querySelector("button");
    button.disabled = true;
    status.textContent = "Searching the sample corpus…";
    list.replaceChildren();
    try {
      const result = await discoveryPost("/api/evidence/search", {
        query: byId("sample-catalog-query").value,
        limit: 25
      });
      const papers = new Map();
      for (const match of result.matches) {
        if (!papers.has(match.paper_id)) papers.set(match.paper_id, match);
      }
      for (const match of papers.values()) {
        const item = node("li");
        item.append(sourceLink(match.filename, match), node("p", match.quote));
        list.append(item);
      }
      status.textContent = papers.size ? `${papers.size} sample papers match.` : "No sample papers match.";
    } catch (error) {
      status.textContent = error.message;
    } finally {
      button.disabled = false;
    }
  });
}
