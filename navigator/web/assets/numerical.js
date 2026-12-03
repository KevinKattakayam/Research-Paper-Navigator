"use strict";

let numericalTables = [];
let numericalClaims = null;
let numericalVersion = 0;
const numericalStatus = byId("numerical-status");
const numericalForm = byId("numerical-form");
const numericUnits = ["number", "count", "%", "fraction", "s", "ms", "min", "g", "mg", "kg", "m", "cm", "mm"];

function setNumericalTables(tables, filename) {
  numericalTables = tables.flatMap((table) => table.cells.filter((cell) => cell.bbox && /\d/.test(cell.text ?? ""))
    .map((cell) => ({ ...cell, filename, quote: cell.text, cell: true })));
  refreshNumericalSources();
}

function refreshNumericalSources() {
  const items = new Map([...graphSources, ...numericalTables, ...(numericalClaims?.sources ?? [])].map((item) => [item.id, item]));
  for (const side of ["baseline", "candidate"]) {
    const control = byId(`numerical-${side}-source`);
    const previous = control.value;
    control.replaceChildren(graphOption("", "Choose a passage or table cell"));
    for (const item of items.values()) {
      if (!selected.has(item.paper_id)) continue;
      const detail = item.cell ? ` · cell ${item.row}, ${item.column}` : "";
      control.append(graphOption(item.id, `${item.filename} · Page ${item.page}${detail} · ${item.quote.slice(0, 75)}`));
    }
    if ([...control.options].some((option) => option.value === previous)) control.value = previous;
  }
  return items;
}

function forgetNumericalPaper(paperId) {
  numericalVersion += 1;
  numericalTables = numericalTables.filter((item) => item.paper_id !== paperId);
  numericalClaims = null;
  byId("numerical-result").replaceChildren();
  byId("numerical-claim-status").textContent = "";
  refreshNumericalSources();
}

for (const side of ["baseline", "candidate", "target"]) {
  byId(`numerical-${side}-unit`).append(...numericUnits.map((unit) => graphOption(unit, unit)));
}

for (const side of ["baseline", "candidate"]) {
  byId(`numerical-${side}-source`).addEventListener("change", (event) => {
    const items = refreshNumericalSources();
    const item = items.get(event.currentTarget.value);
    byId(`numerical-${side}-token`).value = item?.cell && item.quote.length <= 48 ? item.quote : "";
    numericalClaims = null;
    byId("numerical-claim-status").textContent = "";
  });
}

function useNumericalComparison(comparison) {
  const { left, right, result } = comparison;
  const unit = result.findings.find((item) => item.facet === "unit").normalized_left[0];
  if (!numericUnits.includes(unit)) {
    compareStatus.textContent = "This claim uses a unit unavailable in the calculator.";
    return;
  }
  const cited = (claim, side) => {
    const item = claim.evidence.find((entry) => entry.passage_id === result.numeric[side].passage_id);
    return { ...item, id: item.passage_id, quote: item.quotation, filename: claim.filename };
  };
  numericalClaims = { ids: [left.id, right.id], sources: [cited(left, "left"), cited(right, "right")] };
  refreshNumericalSources();
  for (const [side, num, item] of [["baseline", result.numeric.left, numericalClaims.sources[0]],
    ["candidate", result.numeric.right, numericalClaims.sources[1]]]) {
    byId(`numerical-${side}-source`).value = item.id;
    byId(`numerical-${side}-token`).value = num.original;
    byId(`numerical-${side}-unit`).value = unit;
  }
  byId("numerical-operation").value = "absolute_difference";
  syncNumericalOperation();
  byId("numerical-claim-status").textContent = "Using the two cited results and the saved claim context.";
  revealResearchPanel("numerical-title");
}

function syncNumericalOperation() {
  const operation = byId("numerical-operation").value;
  const unary = ["convert", "reported_interval"].includes(operation);
  byId("numerical-pair").hidden = unary;
  byId("numerical-pair").disabled = unary;
  byId("numerical-conversion-target").hidden = operation !== "convert";
}

byId("numerical-operation").addEventListener("change", syncNumericalOperation);
syncNumericalOperation();
byId("numerical-load-sources").addEventListener("click", () => {
  const count = refreshNumericalSources().size;
  numericalStatus.textContent = count ? "Sources updated for the selected papers." :
    "Search evidence or inspect a document table to load source values.";
});

numericalForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const version = ++numericalVersion;
  const output = byId("numerical-result");
  output.replaceChildren();
  const operation = byId("numerical-operation").value;
  const unary = ["convert", "reported_interval"].includes(operation);
  const sides = unary ? ["baseline"] : ["baseline", "candidate"];
  const operands = sides.map((side) => ({
    source_id: byId(`numerical-${side}-source`).value, original: byId(`numerical-${side}-token`).value,
    unit: byId(`numerical-${side}-unit`).value,
  }));
  if (!selected.size || selected.size > 5 || operands.some((item) => !item.source_id || !item.original.trim())) {
    numericalStatus.textContent = "Select one to five papers and enter the exact token for each chosen source.";
    return;
  }
  numericalStatus.textContent = "Validating source values and compatibility…";
  try {
    const result = await request("/api/research/numerical", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        paper_ids: [...selected], operation, operands,
        context_note: unary ? "" : byId("numerical-context").value,
        direction: unary ? "unknown" : byId("numerical-direction").value,
        target_unit: operation === "convert" ? byId("numerical-target-unit").value : null,
        claim_ids: unary ? null : numericalClaims?.ids ?? null,
      }),
    });
    if (version !== numericalVersion) return;
    const value = result.result.value !== undefined ? result.result.value :
      `${result.result.confidence_level_percent}% CI [${result.result.lower}, ${result.result.upper}]`;
    output.append(node("h3", `${value} ${result.result.unit}`), node("p", result.formula));
    if (result.compatibility) {
      output.append(node("p", result.compatibility.status === "matching_claim_context" ?
        "Required cited claim disclosures match." : `Researcher-attested context · ${result.compatibility.note}`));
    }
    if (result.result.direction_outcome) output.append(node("p", `Metric direction · ${result.result.direction_outcome}`));
    const inputs = node("ul");
    for (const item of result.operands) {
      const linked = node("li", `${item.original} · ${item.unit}${item.normalized === undefined ? "" : ` · normalized ${item.normalized}`}`);
      linked.append(node("br"), sourceLink(`${item.source.filename} · Page ${item.source.page}`, item.source, item.source.preview));
      inputs.append(linked);
    }
    output.append(inputs, node("p", result.limitations.join(" ")));
    numericalStatus.textContent = `Saved calculation ${result.id.slice(0, 8)}.`;
  } catch (error) {
    if (version === numericalVersion) numericalStatus.textContent = error.message;
  }
});
