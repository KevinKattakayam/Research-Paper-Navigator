"use strict";

let graphSources = [];
let graphScope = [];
let graphOffset = 0;
let graphRequest = 0;
const graphPageSize = 20;
const graphStatus = byId("graph-status");

function setGraphCandidates(items) {
  graphSources = items;
  const inputs = byId("claim-inputs");
  inputs.replaceChildren(node("legend", "Candidate passages from the last search"));
  for (const item of items) {
    const label = node("label");
    const input = node("input");
    input.type = "checkbox";
    input.value = item.id;
    label.append(input, ` ${item.filename} · Page ${item.page} · ${item.quote.slice(0, 85)}`);
    inputs.append(label);
  }
  if (!items.length) inputs.append(node("small", "Run a search to choose source passages."));
}

function forgetGraphPaper(paperId) {
  forgetComparisonPaper(paperId);
  forgetGapPaper(paperId);
  forgetReproducibilityPaper(paperId);
  setGraphCandidates(graphSources.filter((item) => item.paper_id !== paperId));
  if (!graphScope.includes(paperId)) return;
  graphRequest += 1;
  graphScope = [];
  graphOffset = 0;
  byId("claim-graph").replaceChildren();
  byId("graph-pages").hidden = true;
  graphStatus.textContent = "Paper removed. Load the graph for the remaining selection.";
}

function graphOption(value, text) {
  const option = node("option", text);
  option.value = value;
  return option;
}

function prepareReview(claim, scope, index) {
  const form = node("form");
  const decision = node("select");
  decision.setAttribute("aria-label", `Review decision for claim ${index}`);
  decision.append(graphOption("needs_review", "Needs review"), graphOption("confirmed", "Confirmed"),
    graphOption("rejected", "Rejected"));
  const note = node("input");
  note.setAttribute("aria-label", `Review note for claim ${index}`);
  note.placeholder = "Review note (optional)";
  note.maxLength = 800;
  const save = node("button", "Save review");
  form.append(decision, note, save);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    save.disabled = true;
    try {
      await request(`/api/research/claims/${claim.id}/reviews`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ paper_ids: scope, decision: decision.value, note: note.value }),
      });
      await loadClaimGraph(scope, graphOffset);
    } catch (error) {
      graphStatus.textContent = error.message;
    } finally {
      save.disabled = false;
    }
  });
  return form;
}

function claimCard(claim, scope, index) {
  const card = node("li");
  card.id = `claim-${claim.id}`;
  card.append(node("h3", claim.statement),
    node("small", `${claim.filename} · Candidate with validated citations · ${claim.review_status.replaceAll("_", " ")}`));
  const refs = node("ul");
  for (const item of claim.evidence) {
    const child = node("li");
    const label = `Page ${item.page} · ${item.role.replaceAll("_", " ")}`;
    child.append(sourceLink(label, { ...item, id: item.passage_id, filename: claim.filename }),
      node("blockquote", item.quotation));
    refs.append(child);
  }
  card.append(refs);
  if (claim.context.length) {
    const context = node("dl");
    for (const entry of claim.context) {
      context.append(node("dt", entry.kind.replaceAll("_", " ")), node("dd", entry.exact_value));
    }
    card.append(context);
  }
  if (claim.review_history.length) {
    const history = node("details");
    const notes = node("ul");
    for (const entry of claim.review_history) {
      notes.append(node("li", `${entry.decision.replaceAll("_", " ")}${entry.note ? `: ${entry.note}` : ""}`));
    }
    history.append(node("summary", "Recent review history"), notes);
    card.append(history);
  }
  if (claim.review_status !== "rejected") {
    card.append(stressSourceButton("Stress-test this claim", claim.statement, { claim_id: claim.id }));
  }
  card.append(impactButton("Trace claim dependencies", "claim", claim.id, scope));
  card.append(prepareReview(claim, scope, index));
  return card;
}

function relationshipForm(claims, scope) {
  const form = node("form");
  const source = node("select");
  const target = node("select");
  const relationship = node("select");
  const rationale = node("input");
  source.setAttribute("aria-label", "Source claim");
  target.setAttribute("aria-label", "Target claim");
  relationship.setAttribute("aria-label", "Relationship classification");
  rationale.setAttribute("aria-label", "Relationship rationale");
  rationale.placeholder = "Explain the relationship";
  rationale.required = true;
  rationale.maxLength = 800;
  source.append(graphOption("", "Choose source claim"));
  target.append(graphOption("", "Choose target claim"));
  source.required = target.required = true;
  for (const claim of claims) {
    source.append(graphOption(claim.id, claim.statement));
    target.append(graphOption(claim.id, claim.statement));
  }
  for (const kind of ["supports", "contradicts", "qualifies", "extends", "replicates", "partially_supports",
    "not_comparable", "insufficient_evidence"]) {
    relationship.append(graphOption(kind, kind.replaceAll("_", " ")));
  }
  const save = node("button", "Record reviewed relationship");
  form.append(source, relationship, target, rationale, save);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    save.disabled = true;
    try {
      await request("/api/research/relationships", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ paper_ids: scope, source_id: source.value, target_id: target.value,
          relationship: relationship.value, rationale: rationale.value }),
      });
      await loadClaimGraph(scope, graphOffset);
    } catch (error) {
      graphStatus.textContent = error.message;
    } finally {
      save.disabled = false;
    }
  });
  return form;
}

async function loadClaimGraph(scope, offset = 0, claim_id = null) {
  if (!scope.length || scope.length > 20) {
    graphStatus.textContent = "Select 1 to 20 papers to view their claim graph.";
    return;
  }
  const version = ++graphRequest;
  graphScope = scope;
  graphOffset = offset;
  graphStatus.textContent = "Loading claim graph…";
  const panel = byId("claim-graph");
  panel.replaceChildren();
  byId("graph-pages").hidden = true;
  try {
    const graph = await request("/api/research/graph", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ paper_ids: scope, limit: graphPageSize, offset, claim_id }),
    });
    if (version !== graphRequest) return;
    graphStatus.textContent = graph.claims.length ? "Claim candidates linked to exact source passages." : "No claims in the selected papers.";
    if (graph.relationships_truncated) graphStatus.textContent += " Showing the latest 100 relationships.";
    const list = node("ol");
    list.className = "matches";
    list.append(...graph.claims.map((claim, index) => claimCard(claim, scope, offset + index + 1)));
    panel.append(list);
    if (graph.claims.length > 1) {
      panel.append(node("h3", "Researcher-reviewed relationships"));
      const labels = new Map(graph.claims.map((claim) => [claim.id, claim.statement]));
      const relationships = node("ul");
      for (const edge of graph.relationships) {
        const item = node("li");
        const from = node("a", labels.get(edge.source_id));
        const to = node("a", labels.get(edge.target_id));
        from.href = `#claim-${edge.source_id}`;
        to.href = `#claim-${edge.target_id}`;
        item.append(from, ` → ${edge.relationship.replaceAll("_", " ")} → `, to, node("p", edge.rationale));
        relationships.append(item);
      }
      panel.append(relationships, relationshipForm(graph.claims, scope));
    }
    byId("graph-pages").hidden = !offset && !graph.has_more;
    byId("graph-prev").disabled = !offset;
    byId("graph-next").disabled = !graph.has_more;
    setComparisonChoices(graph.claims);
  } catch (error) {
    if (version === graphRequest) graphStatus.textContent = error.message;
  }
}

byId("claim-extraction-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const ids = [...byId("claim-inputs").querySelectorAll("input:checked")].map((item) => item.value);
  const sources = graphSources.filter((item) => ids.includes(item.id));
  const scope = [...new Set(sources.map((item) => item.paper_id))];
  if (!ids.length || ids.length > 8 || scope.length !== 1 || !byId("claim-consent").checked) {
    graphStatus.textContent = "Check 1 to 8 passages from one paper and allow external extraction.";
    return;
  }
  const button = event.currentTarget.querySelector("button");
  button.disabled = true;
  graphStatus.textContent = "Extracting claim candidates…";
  try {
    const result = await request("/api/research/claims/extract", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ paper_id: scope[0], passage_ids: ids, allow_external: true }),
    });
    await loadClaimGraph(scope);
    graphStatus.textContent = `Saved ${result.created.length} new claim candidates. ${result.warnings.length} validation warnings.`;
  } catch (error) {
    graphStatus.textContent = error.message;
  } finally {
    button.disabled = false;
  }
});

byId("load-graph").addEventListener("click", () => loadClaimGraph([...selected]));
byId("graph-prev").addEventListener("click", () => loadClaimGraph(graphScope, Math.max(0, graphOffset - graphPageSize)));
byId("graph-next").addEventListener("click", () => loadClaimGraph(graphScope, graphOffset + graphPageSize));
setGraphCandidates([]);
