const byId = (id) => document.getElementById(id);
const status = byId("status");
const settings = byId("workspace-settings");
const uuid = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/;
let csrf = null;
let selected = null;
let libraryRequest = 0;

function showSession(signedIn) {
  byId("sign-in").hidden = signedIn;
  byId("dashboard").hidden = !signedIn;
  byId("sign-out").hidden = !signedIn;
  if (!signedIn) {
    libraryRequest += 1;
    selected = null;
    document.documentElement.removeAttribute("data-theme");
    byId("papers").replaceChildren();
    byId("workspaces").replaceChildren();
    byId("workspace-title").textContent = "Research dashboard";
    byId("workspace-detail").hidden = true;
  }
}

async function api(path, method = "GET", data) {
  const headers = {};
  if (csrf && method !== "GET") headers["X-RPN-CSRF"] = csrf;
  if (data) headers["Content-Type"] = "application/json";
  const response = await fetch(`/api/cloud${path}`, {
    method, headers, cache: "no-store", ...(data && {body: JSON.stringify(data)}),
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
  try {
    const {documents} = await api(`/workspaces/${id}/pdfs`);
    if (sequence !== libraryRequest || selected !== id) return;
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
        await loadLibrary(id);
        status.textContent = "PDF deleted.";
      }));
      row.append(open, remove);
      byId("papers").append(row);
    });
  } catch (error) {
    if (sequence === libraryRequest) throw error;
  }
}

async function selectWorkspace(workspace) {
  selected = workspace.id;
  byId("workspace-title").textContent = workspace.title;
  byId("workspace-detail").hidden = false;
  byId("empty-workspaces").hidden = true;
  settings.elements.title.value = workspace.title;
  settings.elements.theme.value = workspace.theme;
  document.documentElement.dataset.theme = workspace.theme;
  byId("workspaces").querySelectorAll("button").forEach((button) => {
    if (button.dataset.id === selected) button.setAttribute("aria-current", "true");
    else button.removeAttribute("aria-current");
  });
  await loadLibrary(selected);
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
    button.addEventListener("click", run(button, () => selectWorkspace(item)));
    nav.append(button);
  });
  const item = workspaces.find(({id}) => id === selected) || workspaces[0];
  if (item) await selectWorkspace(item);
  else {
    selected = null;
    libraryRequest += 1;
    byId("workspace-title").textContent = "Research dashboard";
    byId("workspace-detail").hidden = true;
    byId("empty-workspaces").hidden = false;
  }
}

function submit(form, action) {
  const button = form.querySelector('button[type="submit"]');
  form.addEventListener("submit", run(button, () => action(Object.fromEntries(new FormData(form)))));
}

const login = byId("sign-in-form");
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
  status.textContent = "Workspace created.";
});
submit(settings, async (data) => {
  await api(`/workspaces/${selected}`, "PATCH", data);
  await dashboard();
  status.textContent = "Settings saved.";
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
  }
}));

try {
  ({csrf} = await api("/session"));
  showSession(Boolean(csrf));
  if (csrf) await dashboard();
} catch (error) {
  if (!csrf) showSession(false);
  status.textContent = error.message;
}
