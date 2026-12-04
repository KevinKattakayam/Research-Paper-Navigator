"use strict";

const byId = (id) => document.getElementById(id);
const root = location.pathname.replace(/\/$/, "");
const route = (path) => `${root}/demo/${path}`;
const text = (tag, value) => {
  const item = document.createElement(tag);
  item.textContent = value;
  return item;
};

async function get(path) {
  const response = await fetch(route(path));
  if (!response.ok) throw new Error("The sample could not be loaded. Try again after the service starts.");
  return response.json();
}

function sourceButton(id, label) {
  const button = text("button", label);
  button.type = "button";
  button.addEventListener("click", async () => {
    try {
      const item = await get(`evidence/${encodeURIComponent(id)}`);
      byId("citation-label").textContent = `${item.filename} · page ${item.page}`;
      byId("quotation").textContent = item.quote;
      byId("highlight").src = route(`evidence/${encodeURIComponent(id)}/page.png`);
      const figure = byId("citation");
      figure.hidden = false;
      document.dispatchEvent(new Event("rpn-guest-citation"));
      figure.tabIndex = -1;
      figure.focus();
    } catch (error) {
      byId("status").textContent = error.message;
    }
  });
  return button;
}

async function search(event) {
  event?.preventDefault();
  try {
    const value = byId("query").value;
    const hits = await get(`search?${new URLSearchParams({q: value})}`);
    const matches = hits.map((hit) => {
      const row = document.createElement("li");
      row.append(sourceButton(hit.id, `${hit.filename}, p. ${hit.page} · ${hit.quote}`));
      return row;
    });
    byId("matches").replaceChildren(...(matches.length ? matches : [text("li", "No matching sample evidence.")]));
    byId("status").textContent = "";
  } catch (error) {
    byId("status").textContent = error.message;
  }
}

function render(sample) {
  for (const paper of sample.papers) byId("papers").append(text("li", paper.title));
  const result = sample.comparison.result;
  const runs = [
    ["Claim–evidence graph", "Inspect the two authored claims and their evidence links.", sample.graph],
    ["Contradiction analysis", result.explanation + " The semantic relationship remains open to review.", sample.comparison],
    ["Research gap analysis", sample.gap.hypothesis.hypothesis, sample.gap],
    ["Reproducibility assessment", "Review reporting indicators and the passages behind them.", sample.assessment],
    ["Numerical verification", "The exact reported token 20% converts to a fraction of " + sample.calculation.result.value + ".", sample.calculation],
    ["Conclusion stress test", "Inspect scoped searches for evidence that challenges the decrease in drift.", sample.stress],
    ["Experiment planning", "An independent bench comparison tests whether the decrease replicates.", sample.plan],
    ["Literature review", `${sample.review.flow.included} sample papers passed the recorded full-text screening.`, sample.review],
    ["Research workflow", "See the completed offline evidence-retrieval checkpoint.", sample.workflow],
  ];
  for (const [title, description, data] of runs) {
    const step = document.createElement("details");
    step.append(text("summary", title), text("p", description));
    if (title === "Claim–evidence graph") {
      const nodes = document.createElement("ul");
      for (const claim of sample.graph.claims) {
        const node = text("li", claim.statement + " → ");
        const evidence = claim.evidence.find((item) => item.quotation === claim.statement);
        if (evidence) node.append(sourceButton(evidence.passage_id, "Open supporting passage"));
        nodes.append(node);
      }
      step.append(nodes, text("p", sample.graph.relationships[0].rationale));
    }
    const record = document.createElement("details");
    record.append(text("summary", "Inspect recorded output"), text("pre", JSON.stringify(data, null, 2)));
    step.append(record);
    byId("runs").append(step);
  }

  byId("report-title").textContent = sample.report.title;
  byId("interpretation").textContent = sample.report.interpretation;
  for (const citation of sample.report.citations) {
    const row = document.createElement("li");
    row.append(sourceButton(citation.id, `${citation.filename}, p. ${citation.page} · ${citation.quote}`));
    byId("report-citations").append(row);
  }
  const formats = {md: "Markdown", html: "HTML", json: "JSON", csv: "CSV", bib: "BibTeX", ris: "RIS"};
  for (const [kind, label] of Object.entries(formats)) {
    const link = text("a", label);
    link.href = route("report/" + kind);
    byId("exports").append(link);
  }
}

byId("search").addEventListener("submit", search);
get("sample").then((sample) => { render(sample); return search(); }).catch((error) => {
  byId("status").textContent = error.message;
});
