"use strict";

const compareStatus = byId("comparison-status");
const compareResult = byId("comparison-result");
const classifications = [
  "supports", "direct_contradiction", "apparent_contradiction", "context_dependent_difference",
  "methodological_difference", "numerical_disagreement", "partial_agreement", "qualifies",
  "extends", "replicates", "not_comparable", "insufficient_evidence",
];
let comparisonVersion = 0;
let comparisonScope = [];

const readable = (value) => value.replaceAll("_", " ");

function forgetComparisonPaper(paperId) {
  if (!comparisonScope.includes(paperId)) return;
  comparisonVersion += 1;
  compareResult.replaceChildren();
  byId("comparison-pairs").replaceChildren();
  setComparisonChoices([]);
  compareStatus.textContent = "Paper removed. Reload comparisons for the remaining papers.";
}

function scopeForComparison() {
  const scope = [...selected];
  if (scope.length < 1 || scope.length > 20) {
    compareStatus.textContent = "Select 1 to 20 papers before comparing claims.";
    return null;
  }
  comparisonScope = scope;
  return scope;
}

async function comparisonPost(url, body) {
  return request(url, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
}

function claimColumn(claim) {
  const column = node("section");
  column.append(node("h3", claim.filename), node("p", claim.statement),
    node("small", `Claim review: ${readable(claim.review_status)}`));
  const evidence = node("ul");
  for (const item of claim.evidence) {
    const entry = node("li");
    entry.append(sourceLink(`Page ${item.page} · ${readable(item.role)}`,
      { ...item, id: item.passage_id, filename: claim.filename }), node("blockquote", item.quotation));
    evidence.append(entry);
  }
  column.append(evidence);
  return column;
}

function contextTable(findings, left, right) {
  const table = node("table");
  const heading = node("tr");
  for (const label of ["Context", "Left paper", "Right paper", "Compatibility"]) {
    const header = node("th", label);
    header.scope = "col";
    heading.append(header);
  }
  const thead = node("thead");
  thead.append(heading);
  table.append(thead);
  const body = node("tbody");
  for (const item of findings) {
    const row = node("tr");
    const values = (side, claim) => {
      const cell = node("td");
      for (const value of item[side]) {
        const cited = claim.evidence.find((source) => source.passage_id === value.passage_id);
        const entry = cited ? sourceLink(value.exact_value, { ...cited, id: cited.passage_id, filename: claim.filename })
          : node("span", value.exact_value);
        if (cell.childNodes.length) cell.append(" · ");
        cell.append(entry);
      }
      if (!cell.childNodes.length) cell.textContent = "Unreported";
      return cell;
    };
    const name = node("th", readable(item.facet));
    name.scope = "row";
    row.append(name, values("left", left), values("right", right), node("td", readable(item.state)));
    body.append(row);
  }
  table.append(body);
  const container = node("div");
  container.className = "comparison-table";
  container.append(table);
  return container;
}

function comparisonReviewForm(comparison, scope) {
  const form = node("form");
  const decision = node("select");
  const relationship = node("select");
  const note = node("input");
  decision.setAttribute("aria-label", "Comparison review decision");
  relationship.setAttribute("aria-label", "Corrected classification");
  note.setAttribute("aria-label", "Comparison review note");
  decision.append(...["needs_review", "confirmed", "corrected", "rejected"].map((value) => graphOption(value, readable(value))));
  relationship.append(...classifications.map((value) => graphOption(value, readable(value))));
  note.placeholder = "Review note";
  note.maxLength = 800;
  relationship.hidden = true;
  decision.addEventListener("change", () => {
    relationship.hidden = decision.value !== "corrected";
    note.required = decision.value === "corrected";
  });
  const submit = node("button", "Save comparison review");
  form.append(decision, relationship, note, submit);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const version = ++comparisonVersion;
    submit.disabled = true;
    try {
      const result = await comparisonPost(`/api/research/comparisons/${comparison.id}/reviews`, {
        paper_ids: scope, decision: decision.value,
        relationship: decision.value === "corrected" ? relationship.value : null, note: note.value,
      });
      if (version === comparisonVersion) showComparison(result, scope);
    } catch (error) {
      if (version === comparisonVersion) compareStatus.textContent = error.message;
    } finally {
      submit.disabled = false;
    }
  });
  return form;
}

function showComparison(comparison, scope) {
  const result = comparison.result;
  compareResult.replaceChildren();
  const columns = node("div");
  columns.className = "comparison-columns";
  columns.append(claimColumn(comparison.left), claimColumn(comparison.right));
  compareResult.append(node("h3", `Proposed relationship: ${readable(result.relationship)}`),
    node("p", result.explanation), node("small", result.limitation), columns);
  if (comparison.stale) compareResult.append(node("p", "A source claim review changed after this comparison. Run a new comparison to use the updated review state."));
  const context = node("details");
  context.open = true;
  context.append(node("summary", "Experimental context and compatibility"), contextTable(result.findings, comparison.left, comparison.right));
  compareResult.append(context);
  if (result.required_information.length) {
    compareResult.append(node("p", `Required disclosures unavailable or unmatched: ${result.required_information.map(readable).join(", ")}.`));
  }
  if (result.numeric.status === "compared") {
    const number = result.numeric;
    compareResult.append(node("p", `${number.formula}: ${number.left.original} and ${number.right.original} yield ${number.absolute_difference} ${readable(number.unit)}. ${number.limitation}`));
    if (!comparison.stale) {
      const calculate = node("button", "Open cited values in calculator");
      calculate.type = "button";
      calculate.addEventListener("click", () => useNumericalComparison(comparison));
      compareResult.append(calculate);
    }
  }
  if (result.model_provenance) {
    compareResult.append(node("p", `Model judgment · ${result.model_provenance.model}. Deterministic proposal: ${readable(result.deterministic_relationship)}.`));
  } else if (result.semantic_status !== "not_requested") {
    compareResult.append(node("p", `Semantic check: ${readable(result.semantic_status)}.`));
  }
  const audit = node("ul");
  for (const review of comparison.reviews) {
    audit.append(node("li", `${readable(review.decision)}${review.relationship ? ` · ${readable(review.relationship)}` : ""}${review.note ? ` · ${review.note}` : ""}`));
  }
  compareResult.append(node("h3", "Researcher review"), audit, comparisonReviewForm(comparison, scope));
  compareStatus.textContent = `Saved comparison ${comparison.id}. Review: ${readable(comparison.human_review_status)}.`;
}

async function openComparison(path, body) {
  const version = ++comparisonVersion;
  compareStatus.textContent = "Checking the selected claims…";
  compareResult.replaceChildren();
  try {
    const result = await comparisonPost(path, body);
    if (version === comparisonVersion) showComparison(result, body.paper_ids);
  } catch (error) {
    if (version === comparisonVersion) compareStatus.textContent = error.message;
  }
}

function runPair(scope, left, right) {
  const enabled = byId("comparison-semantic").checked;
  return openComparison("/api/research/comparisons", { paper_ids: scope, left_id: left, right_id: right,
    semantic: enabled, allow_external: enabled });
}

function setComparisonChoices(claims) {
  const choices = byId("comparison-choices");
  choices.replaceChildren();
  if (claims.length < 2) {
    choices.append(node("p", "Load a graph with two claims to choose them directly, or find candidate pairs."));
    return;
  }
  const form = node("form");
  const left = node("select");
  const right = node("select");
  left.setAttribute("aria-label", "Left scientific claim");
  right.setAttribute("aria-label", "Right scientific claim");
  for (const item of claims) {
    const label = `${item.filename} · ${item.statement}`;
    left.append(graphOption(item.id, label));
    right.append(graphOption(item.id, label));
  }
  right.selectedIndex = 1;
  const run = node("button", "Compare selected claims");
  form.append(left, right, run);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const scope = scopeForComparison();
    if (scope) await runPair(scope, left.value, right.value);
  });
  choices.append(form);
}

async function browseComparisons(saved) {
  const scope = scopeForComparison();
  if (!scope) return;
  const version = ++comparisonVersion;
  compareStatus.textContent = saved ? "Loading comparison history…" : "Finding candidate pairs…";
  const list = byId("comparison-pairs");
  list.replaceChildren();
  try {
    const data = await comparisonPost(`/api/research/comparisons/${saved ? "history" : "candidates"}`, { paper_ids: scope });
    if (version !== comparisonVersion) return;
    const items = saved ? data : data.candidates;
    for (const pair of items) {
      const row = node("li");
      const action = node("button", saved ? `Open comparison ${pair.id}` : "Compare candidate");
      action.type = "button";
      action.addEventListener("click", () => saved
        ? openComparison(`/api/research/comparisons/${pair.id}/inspect`, { paper_ids: scope })
        : runPair(scope, pair.left_id, pair.right_id));
      row.append(node("p", `${pair.left_statement} ↔ ${pair.right_statement}`), action);
      list.append(row);
    }
    compareStatus.textContent = items.length
      ? `Showing ${items.length} ${saved ? "saved comparisons" : "candidate pairs"}.`
      : saved ? "No saved comparisons for these papers." : "No cross-paper candidates were found in the bounded sample.";
  } catch (error) {
    if (version === comparisonVersion) compareStatus.textContent = error.message;
  }
}

byId("suggest-comparison").addEventListener("click", () => browseComparisons(false));
byId("comparison-history").addEventListener("click", () => browseComparisons(true));
setComparisonChoices([]);
