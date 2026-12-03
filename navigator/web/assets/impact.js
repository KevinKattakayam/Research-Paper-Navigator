"use strict";

const impactEndpoint = "/api/research/impact";
const impactStatus = byId("impact-status");
const impactGraph = byId("impact-graph");
const impactFilter = byId("impact-kind");
const impactSelect = byId("impact-artifact");
const impactDirection = byId("impact-direction");
let impactScope = [];
let impactQuery = null;
let impactVersion = 0;

const impactLabel = (value) => value.replaceAll("_", " ");

function impactRequest(path, body) {
  return request(impactEndpoint + path, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
}

function impactButton(label, kind, native_id, paper_ids) {
  const button = node("button", label);
  button.type = "button";
  button.addEventListener("click", () => {
    byId("impact-title").focus();
    traceImpact({ kind, native_id, paper_ids, direction: "upstream" });
  });
  return button;
}

async function traceImpact(query) {
  const revision = ++impactVersion;
  impactQuery = query;
  impactScope = query.paper_ids;
  impactStatus.textContent = "Tracing persisted dependencies…";
  try {
    const result = await impactRequest("", query);
    if (revision !== impactVersion) return;
    impactQuery = { paper_ids: query.paper_ids, direction: query.direction, node_id: result.root };
    renderImpact(result, query.paper_ids);
  } catch (error) {
    if (revision === impactVersion) {
      impactGraph.replaceChildren();
      impactStatus.textContent = error.message;
    }
  }
}

function refreshImpactAfterRemoval(paperId) {
  if (impactQuery?.paper_ids.includes(paperId)) traceImpact(impactQuery);
  if (impactScope.includes(paperId)) {
    impactSelect.replaceChildren(graphOption("", "Reload artifacts for the current selection"));
  }
}

function impactArtifactNavigation(entry, scope) {
  const target = entry.navigation;
  if (!target) return null;
  if (target.type === "passage") return sourceLink("Open highlighted source", target);
  if (target.type === "table_cell") {
    return sourceLink("Open highlighted table cell", target,
      `/api/research/numerical/cell/${encodeURIComponent(target.id)}/page.png`);
  }
  const destinations = {
    paper: () => openStructure(target.id),
    claim: () => {
      loadClaimGraph(scope, 0, target.id);
      byId("claim-workspace").scrollIntoView();
    },
    comparison: () => {
      comparisonScope = scope;
      openComparison(`/api/research/comparisons/${target.id}/inspect`, { paper_ids: scope });
      byId("claim-comparison").scrollIntoView();
    },
    gap: () => {
      gapScope = scope;
      gapAction(target.id, "/inspect", scope);
      byId("research-gaps").scrollIntoView();
    },
    stress_test: () => {
      stressAction(`/${target.id}/inspect`, { paper_ids: scope });
      byId("conclusion-stress").scrollIntoView();
    },
    experiment: () => {
      experimentAction(`/${target.id}/inspect`, { paper_ids: scope });
      byId("experiment-planning").scrollIntoView();
    },
    reproducibility: async () => {
      reproSelection = scope;
      reproRuns = [await reproPost(`/${target.id}/inspect`, { paper_ids: scope })];
      renderReproAssessment();
      byId("reproducibility").scrollIntoView();
    },
    calculation: async () => {
      const run = await request(`/api/research/numerical/${target.id}/inspect`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ paper_ids: scope }),
      });
      showImpactCalculation(run);
    },
    workflow: () => inspectWorkflow(target.id, scope),
    report: () => openReport(target.id, scope),
  };
  if (!destinations[target.type]) return null;
  const button = node("button", `Open ${impactLabel(target.type)}`);
  button.type = "button";
  button.addEventListener("click", async () => {
    button.disabled = true;
    try {
      await destinations[target.type]();
    } catch (error) {
      impactStatus.textContent = error.message;
    } finally {
      button.disabled = false;
    }
  });
  return button;
}

function showImpactCalculation(run) {
  const result = byId("numerical-result");
  result.replaceChildren(node("h3", "Saved scientific calculation"),
    node("p", Object.values(run.result).filter((value) => value != null).join(" · ")),
    node("p", run.formula));
  if (run.stale_claim_ids.length) result.append(node("p", "A source claim changed after this calculation."));
  if (run.dependency_status && run.dependency_status.state !== "current") {
    result.append(node("p", `Dependency status · ${impactLabel(run.dependency_status.state)}`));
  }
  for (const input of run.operands) {
    result.append(node("blockquote", input.original),
      sourceLink(`${input.source.filename} · Page ${input.source.page}`, input.source, input.source.preview));
  }
  byId("numerical").scrollIntoView();
}

function impactReviewButton(entry, scope, decision) {
  const button = node("button", decision === "reviewed" ? "Acknowledge change" : "Request recomputation review");
  button.type = "button";
  button.addEventListener("click", async () => {
    const revision = impactVersion;
    button.disabled = true;
    try {
      await impactRequest("/review", { paper_ids: scope, node_id: entry.id, event_id: entry.cause.id, decision });
      if (revision === impactVersion) await traceImpact(impactQuery);
    } catch (error) {
      if (revision === impactVersion) impactStatus.textContent = error.message;
    } finally {
      button.disabled = false;
    }
  });
  return button;
}

function impactCard(entry, result, scope, entries) {
  const article = node("article");
  article.className = "impact-card";
  article.append(node("h4", impactLabel(entry.kind)), node("p", impactLabel(entry.state)));
  const identifier = node("small", entry.native_id);
  identifier.className = "impact-identifier";
  article.append(identifier);
  if (entry.cause) article.append(node("p", `Cause · ${impactLabel(entry.cause.cause)}`));
  if (entry.status_limited) article.append(node("small", "Lifecycle analysis reached the traversal budget."));
  if (entry.review) article.append(node("p", `Dependency review · ${impactLabel(entry.review.decision)}`));
  const links = node("ul");
  for (const edge of result.edges.filter((edge) => edge.child === entry.id || edge.parent === entry.id)) {
    const neighbor = entries.get(edge.child === entry.id ? edge.parent : edge.child);
    const label = edge.child === entry.id ? "Uses" : "Used by";
    const button = node("button", `${label} ${impactLabel(neighbor.kind)} · ${impactLabel(edge.role)}`);
    button.type = "button";
    button.addEventListener("click", () => traceImpact({ paper_ids: scope, node_id: neighbor.id, direction: result.direction }));
    const item = node("li");
    item.append(button);
    links.append(item);
  }
  if (links.children.length) article.append(links);
  const actions = node("div");
  actions.className = "paper-actions";
  const move = node("button", result.direction === "upstream" ? "Trace downstream from here" : "Trace upstream from here");
  move.type = "button";
  move.addEventListener("click", () => traceImpact({ paper_ids: scope, node_id: entry.id,
    direction: result.direction === "upstream" ? "downstream" : "upstream" }));
  actions.append(move);
  const navigate = impactArtifactNavigation(entry, scope);
  if (navigate) actions.append(navigate);
  if (entry.cause?.id && ["stale", "requires_review"].includes(entry.state)) {
    actions.append(impactReviewButton(entry, scope, "reviewed"), impactReviewButton(entry, scope, "recompute_requested"));
  }
  article.append(actions);
  return article;
}

function renderImpact(result, scope) {
  impactGraph.replaceChildren();
  impactStatus.textContent = `${result.nodes.length} artifacts · ${result.edges.length} dependencies · ${result.direction}${result.truncated ?
    " · traversal limited" : ""}`;
  const byId = new Map(result.nodes.map((entry) => [entry.id, entry]));
  for (const distance of new Set(result.nodes.map((entry) => entry.distance))) {
    const layer = node("section");
    layer.append(node("h3", distance === 0 ? "Selected artifact" : `${distance} step${distance === 1 ? "" : "s"} ${result.direction}`));
    const grid = node("div");
    grid.className = "impact-layer";
    for (const entry of result.nodes.filter((entry) => entry.distance === distance)) {
      grid.append(impactCard(entry, result, scope, byId));
    }
    layer.append(grid);
    impactGraph.append(layer);
  }
}

async function loadImpactCatalogue() {
  const scope = [...selected];
  if (scope.length < 1 || scope.length > 20) {
    impactStatus.textContent = "Select one to twenty papers before loading artifacts.";
    return;
  }
  const revision = ++impactVersion;
  impactScope = scope;
  impactStatus.textContent = "Loading artifacts for the selected papers…";
  try {
    const filter = impactFilter.value ? `?kind=${encodeURIComponent(impactFilter.value)}` : "";
    const result = await impactRequest("/catalogue" + filter, { paper_ids: scope });
    if (revision !== impactVersion) return;
    const kind = impactFilter.value;
    impactFilter.replaceChildren(graphOption("", "All artifact kinds"));
    for (const item of result.kinds) impactFilter.append(graphOption(item, impactLabel(item)));
    impactFilter.value = kind;
    impactSelect.replaceChildren(graphOption("", "Choose a scoped artifact"));
    for (const item of result.items) impactSelect.append(graphOption(String(item.id),
      `${impactLabel(item.kind)} · ${item.native_id.slice(0, 16)}${item.retired ? " · retired" : ""}`));
    impactStatus.textContent = result.items.length ? (result.truncated ? "Showing 60 artifacts. Filter by kind to narrow." :
      `${result.items.length} artifacts available.`) : "No artifacts match this paper selection.";
  } catch (error) {
    if (revision === impactVersion) impactStatus.textContent = error.message;
  }
}

byId("impact-catalogue").addEventListener("click", loadImpactCatalogue);
impactFilter.addEventListener("change", loadImpactCatalogue);
byId("impact-form").addEventListener("submit", (event) => {
  event.preventDefault();
  if (impactSelect.value) traceImpact({ paper_ids: impactScope, node_id: Number(impactSelect.value), direction: impactDirection.value });
});
