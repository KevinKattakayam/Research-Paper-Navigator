"use strict";

const workflowEndpoint = "/api/workflows";
const workflowStatus = byId("workflow-status");
const workflowTemplate = byId("workflow-template");
const workflowResult = byId("workflow-result");
let workflowTemplates = [];
let workflowProvider = null;
let workflowCanApprove = true;
let visibleWorkflow = null;
let workflowTimer;
let workflowVersion = 0;
let workflowDraftKey;

const workflowText = (value) => value.replaceAll("_", " ");
const workflowActive = (run) => ["queued", "running"].includes(run.status);

function workflowPost(path, body) {
  return request(workflowEndpoint + path, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
}

function currentWorkflowTemplate() {
  return workflowTemplates.find((item) => item.id === workflowTemplate.value);
}

function workflowPreview() {
  const template = currentWorkflowTemplate();
  const external = template?.id === "explore" && byId("workflow-external").checked;
  byId("workflow-refinement").hidden = template?.id !== "explore";
  byId("workflow-input-field").hidden = !template?.input_kind;
  byId("workflow-api-limits").hidden = !external;
  const steps = template ? template.operations.map((item) => item.label) : [];
  if (external) steps.push("Refine the objective with the approved research API", "Retrieve evidence with refined queries");
  byId("workflow-preview").textContent = steps.join(" → ");
}

async function loadWorkflowTemplates() {
  try {
    const data = await request(workflowEndpoint + "/templates");
    workflowTemplates = data.templates;
    workflowProvider = data.provider;
    workflowCanApprove = data.can_approve_external;
    workflowTemplate.replaceChildren(...workflowTemplates.map((item) => graphOption(item.id, item.label)));
    byId("workflow-provider").textContent = workflowProvider ?
      `Approval is required to send the objective to ${workflowProvider.model}. Use a non-confidential objective.` :
      workflowCanApprove ? "API refinement requires a server-side research provider configuration." :
        "A workspace owner must approve external query refinement.";
    byId("workflow-create").disabled = false;
    workflowPreview();
  } catch (error) {
    workflowStatus.textContent = error.message;
  }
}

function workflowSelection() {
  const scope = [...selected];
  if (scope.length < 1 || scope.length > 5) throw new Error("Select one to five papers in the library.");
  return scope;
}

function workflowButton(label, handler) {
  const button = node("button", label);
  button.type = "button";
  button.addEventListener("click", async () => {
    button.disabled = true;
    try {
      await handler();
    } catch (error) {
      workflowStatus.textContent = error.message;
    } finally {
      button.disabled = false;
    }
  });
  return button;
}

function showWorkflowMatrix(matrix) {
  const options = {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({paper_ids: matrix.scope, dimensions: matrix.rows.map((row) => row.key)}),
  };
  synthesisVersion += 1;
  synthesisScope = matrix.scope;
  synthesisResult.replaceChildren();
  renderEvidenceMatrix(matrix, options);
  revealResearchPanel("synthesis-title");
}

function renderWorkflowStep(step, scope) {
  const card = node("article");
  card.append(node("h4", step.label), node("p", `${workflowText(step.state)} · ${step.attempts} attempts`));
  const result = step.result;
  if (!result) return card;
  if (result.outcome) card.append(node("p", workflowText(result.outcome)));
  if (result.model) card.append(node("p", `${result.provider} · ${result.model}`));
  if (result.queries?.length) card.append(node("p", result.queries.join(" · ")));
  if (result.sources?.length) {
    const list = node("ul");
    for (const source of result.sources) {
      const item = node("li");
      item.append(sourceLink(`${source.filename} · Page ${source.page}`, source));
      list.append(item);
    }
    card.append(list);
  }
  if (result.matrix) card.append(workflowButton("Open checkpointed evidence matrix", () => showWorkflowMatrix(result.matrix)));
  for (const artifact of result.artifacts ?? []) {
    const open = impactArtifactNavigation({navigation: {type: artifact.kind, id: artifact.id}}, scope);
    if (open) card.append(open);
    card.append(impactButton(`Trace ${workflowText(artifact.kind)} dependencies`, artifact.kind, artifact.id, scope));
  }
  return card;
}

function renderWorkflow(run) {
  visibleWorkflow = run;
  const scope = run.definition.paper_ids;
  const dependency = run.dependency_status.state;
  const reason = run.reason ? ` · ${workflowText(run.reason)}` : "";
  const statusText = workflowText(run.status) + reason;
  if (workflowStatus.textContent !== statusText) workflowStatus.textContent = statusText;
  const view = [node("h3", run.definition.objective)];
  if (dependency !== "current") view.push(node("p", `Dependency status · ${workflowText(dependency)}. Create a fresh run to use updated evidence.`));
  const operations = node("div");
  operations.className = "paper-actions";
  const action = (label, verb, confirmed = false) => workflowButton(label, async () => {
    const version = ++workflowVersion;
    clearTimeout(workflowTimer);
    const updated = await workflowPost(`/${run.id}/${verb}`, {paper_ids: scope, confirmed});
    if (version === workflowVersion) scheduleWorkflow(updated);
  });
  if (run.status === "draft" && dependency === "current") operations.append(action("Start workflow", "start"));
  if (run.status === "awaiting_approval" && dependency === "current") {
    if (workflowCanApprove) {
      operations.append(node("p", `Send only this objective to ${workflowProvider?.model ?? "the configured research provider"}. The approved maximum is ${run.definition.limits.max_microusd} millionths of USD.`),
        action("Approve external refinement", "approve", true));
    } else {
      operations.append(node("p", "Waiting for a workspace owner to approve external refinement."));
    }
  }
  if (workflowActive(run)) operations.append(action("Pause workflow", "pause"));
  if (["paused", "blocked_configuration"].includes(run.status) && dependency === "current") {
    operations.append(action("Resume workflow", "resume"));
  }
  if (["draft", "queued", "running", "paused", "awaiting_approval", "blocked_configuration", "blocked_budget"].includes(run.status)) {
    operations.append(action("Cancel workflow", "cancel"));
  }
  operations.append(impactButton("Trace workflow dependencies", "workflow", run.id, scope));
  view.push(operations, ...run.steps.map((step) => renderWorkflowStep(step, scope)));
  const trace = node("details");
  trace.open = workflowResult.querySelector("details[data-workflow-trace]")?.open ?? false;
  trace.dataset.workflowTrace = "";
  trace.append(node("summary", "Execution trace"));
  for (const event of run.events) {
    trace.append(node("p", `${event.created_at} · ${workflowText(event.event)}${event.detail ? " · " + workflowText(event.detail) : ""}`));
  }
  for (const event of run.usage) {
    trace.append(node("p", `Provider request · input tokens ${event.input_tokens ?? "unreported"} · output tokens ${event.output_tokens ?? "unreported"} · ${event.charged_microusd === null ? "reserved" : "estimated from reported usage"} ${event.charged_microusd ?? event.reserved_microusd} millionths of USD`));
  }
  view.push(trace);
  workflowResult.replaceChildren(...view);
}

function scheduleWorkflow(run) {
  clearTimeout(workflowTimer);
  renderWorkflow(run);
  if (workflowActive(run)) {
    workflowTimer = setTimeout(() => inspectWorkflow(run.id, run.definition.paper_ids, false), 500);
  }
}

async function inspectWorkflow(id, scope, focus = true) {
  const version = ++workflowVersion;
  if (focus) revealResearchPanel("workflows-title");
  try {
    const run = await workflowPost(`/${id}/inspect`, {paper_ids: scope});
    if (version === workflowVersion && JSON.stringify(run) !== JSON.stringify(visibleWorkflow)) scheduleWorkflow(run);
    else if (version === workflowVersion && workflowActive(run)) {
      workflowTimer = setTimeout(() => inspectWorkflow(id, scope, false), 500);
    }
  } catch (error) {
    if (version === workflowVersion) {
      visibleWorkflow = null;
      workflowResult.replaceChildren();
      workflowStatus.textContent = error.message;
    }
  }
}

function forgetWorkflowPaper(id) {
  byId("workflow-history").replaceChildren();
  if (visibleWorkflow?.definition.paper_ids.includes(id)) {
    workflowVersion += 1;
    clearTimeout(workflowTimer);
    visibleWorkflow = null;
    workflowResult.replaceChildren();
    workflowStatus.textContent = "A workflow source was removed.";
  }
}

workflowTemplate.addEventListener("change", () => {
  byId("workflow-input").replaceChildren();
  workflowPreview();
});
byId("workflow-external").addEventListener("change", workflowPreview);
byId("workflow-form").addEventListener("input", () => { workflowDraftKey = null; });
byId("workflow-artifacts").addEventListener("click", async () => {
  try {
    const kind = currentWorkflowTemplate().input_kind;
    const data = await impactRequest("/catalogue?kind=" + encodeURIComponent(kind), {paper_ids: workflowSelection()});
    if (kind !== currentWorkflowTemplate().input_kind) return;
    const candidates = data.items.filter((item) => !item.retired);
    byId("workflow-input").replaceChildren(graphOption("", "Choose a saved artifact"),
      ...candidates.map((item) => graphOption(item.native_id, `${workflowText(kind)} · ${item.native_id.slice(0, 16)}`)));
    workflowStatus.textContent = candidates.length ? "Saved artifacts loaded." : "No matching artifacts in the selected papers.";
  } catch (error) {
    workflowStatus.textContent = error.message;
  }
});

byId("workflow-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = byId("workflow-create");
  button.disabled = true;
  try {
    const paper_ids = workflowSelection();
    const template = currentWorkflowTemplate();
    const input_id = template.input_kind ? byId("workflow-input").value : null;
    if (template.input_kind && !input_id) throw new Error("Load and select a saved artifact.");
    const refine_with_api = template.id === "explore" && byId("workflow-external").checked;
    const number = (key) => Number(byId("workflow-" + key).value);
    const limits = {max_steps: number("steps"), seconds: number("seconds"), retries: number("retries"),
      max_requests: refine_with_api ? number("requests") : 0, max_input_tokens: refine_with_api ? number("in") : 0,
      max_output_tokens: refine_with_api ? number("out") : 0, max_microusd: refine_with_api ? number("cost") : 0};
    const body = {paper_ids, template: template.id, objective: byId("workflow-objective").value,
      input_id, refine_with_api, limits};
    const payload = JSON.stringify(body);
    if (workflowDraftKey?.payload !== payload) {
      workflowDraftKey = {payload, id: crypto.randomUUID().replaceAll("-", "")};
    }
    const version = ++workflowVersion;
    const run = await workflowPost("", {...body, request_key: workflowDraftKey.id});
    if (version === workflowVersion) {
      scheduleWorkflow(run);
      workflowDraftKey = null;
    }
  } catch (error) {
    workflowStatus.textContent = error.message;
  } finally {
    button.disabled = false;
  }
});

byId("workflow-load").addEventListener("click", async () => {
  try {
    const scope = workflowSelection();
    const rows = await workflowPost("/history", {paper_ids: scope});
    byId("workflow-history").replaceChildren(...rows.map((row) =>
      workflowButton(`${row.objective} · ${workflowText(row.status)}`, () => inspectWorkflow(row.id, scope))));
    if (!rows.length) workflowStatus.textContent = "No saved workflows for the selected papers.";
  } catch (error) {
    workflowStatus.textContent = error.message;
  }
});

loadWorkflowTemplates();
