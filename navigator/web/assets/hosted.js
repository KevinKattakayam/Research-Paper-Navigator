"use strict";

const start = document.getElementById("start-workspace");
const status = document.getElementById("start-status");
start.addEventListener("click", async () => {
  start.disabled = true;
  status.textContent = "Opening a temporary workspace…";
  try {
    const response = await fetch("/api/demo/session", {method: "POST", headers: {"Content-Type": "application/json"}, body: "{}"});
    const body = await response.json();
    if (!response.ok) throw new Error(body.detail || "The workspace could not be opened.");
    location.assign(body.url);
  } catch (error) {
    status.textContent = error.message;
    start.disabled = false;
  }
});
