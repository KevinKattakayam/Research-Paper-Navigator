"use strict";

const guestLinks = [...document.querySelectorAll(".guest-nav a")];
const guestTheme = document.getElementById("guest-theme");
const emptyInspector = document.getElementById("guest-empty");
const sourceInspector = document.getElementById("citation");
const themes = ["system", "light", "dark"];

function openGuestView(id, focus = false) {
  const selected = guestLinks.find((link) => link.hash === id) || guestLinks[0];
  for (const link of guestLinks) {
    const panel = document.getElementById(link.hash.slice(1));
    panel.hidden = link !== selected;
    if (link === selected) {
      link.setAttribute("aria-current", "page");
      if (focus) panel.querySelector("h2").focus();
    } else {
      link.removeAttribute("aria-current");
    }
  }
}

window.addEventListener("hashchange", () => openGuestView(location.hash, true));
document.addEventListener("rpn-guest-citation", () => {
  if (sourceInspector.closest("section").hidden) {
    history.pushState(null, "", "#evidence");
    openGuestView("#evidence");
  }
  emptyInspector.hidden = true;
});
guestTheme.addEventListener("change", () => {
  document.documentElement.dataset.theme = guestTheme.value;
  try { localStorage.setItem("rpn-guest-theme", guestTheme.value); } catch {}
});
try {
  const theme = localStorage.getItem("rpn-guest-theme");
  if (themes.includes(theme)) {
    guestTheme.value = theme;
    document.documentElement.dataset.theme = theme;
  }
} catch {}
openGuestView(location.hash);
