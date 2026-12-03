"use strict";

const accountStatus = document.getElementById("account-status");
const signIn = document.getElementById("sign-in");
const signOut = document.getElementById("sign-out");
const choices = document.getElementById("account-workspaces");

async function showAccount() {
  const response = await fetch("/api/account/session");
  if (response.status === 401) {
    signIn.hidden = false;
    signOut.hidden = true;
    choices.replaceChildren();
    accountStatus.textContent = "Sign in with the account supplied by your administrator.";
    return;
  }
  if (!response.ok) throw new Error("The workspace list is unavailable.");
  const session = await response.json();
  signIn.hidden = true;
  signOut.hidden = false;
  accountStatus.textContent = session.workspaces.length
    ? `Signed in as ${session.username}. Choose a workspace.` : "Your account has no active workspaces.";
  choices.replaceChildren();
  for (const workspace of session.workspaces) {
    const item = document.createElement("li");
    const link = document.createElement("a");
    link.href = "/w/" + encodeURIComponent(workspace.id) + "/";
    link.textContent = workspace.title;
    item.append(link, " · " + workspace.role);
    choices.append(item);
  }
  signOut.onclick = async () => {
    try {
      const result = await fetch("/api/account/logout", {method: "POST", headers: {"X-RPN-CSRF": session.csrf}});
      if (!result.ok && result.status !== 401) throw new Error("Sign-out could not be completed.");
      await showAccount();
    } catch (error) {
      accountStatus.textContent = error.message;
    }
  };
}

signIn.addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = signIn.querySelector("button");
  const password = document.getElementById("password");
  button.disabled = true;
  try {
    const response = await fetch("/api/account/login", {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({username: document.getElementById("username").value, password: password.value}),
    });
    if (!response.ok) {
      const result = await response.json();
      throw new Error(result.detail);
    }
    await showAccount();
  } catch (error) {
    accountStatus.textContent = error.message;
  } finally {
    password.value = "";
    button.disabled = false;
  }
});

showAccount().catch((error) => { accountStatus.textContent = error.message; });
