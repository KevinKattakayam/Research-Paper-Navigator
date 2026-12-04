const button = document.querySelector("#account-google");
const status = document.querySelector("#account-status");

async function enableGoogle() {
  try {
    const response = await fetch("/api/cloud/capabilities");
    if (!response.ok) return;
    const capabilities = await response.json();
    if (!capabilities.oauth_providers?.includes("google")) return;
    button.hidden = false;
    status.textContent = new URLSearchParams(location.search).get("auth") === "retry"
      ? "Google sign-in could not be completed. Please try again."
      : "";
  } catch {
    status.textContent = "Sign-in is temporarily unavailable. Please try again later.";
  }
}

button.addEventListener("click", async () => {
  button.disabled = true;
  status.textContent = "Opening Google…";
  try {
    const response = await fetch("/api/cloud/oauth/start", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({provider: "google"}),
    });
    if (!response.ok) {
      status.textContent = response.status === 429
        ? "Sign-in is busy. Please wait a minute and try again."
        : "Google sign-in is temporarily unavailable. Please try again.";
      return;
    }
    const {url} = await response.json();
    location.assign(url);
  } catch {
    status.textContent = "Could not reach Google sign-in. Please try again.";
  } finally {
    button.disabled = false;
  }
});

enableGoogle();
