"use strict";
const byId = id => document.getElementById(id);
const button = byId("action");
const message = byId("message");
let current;
let requested = false;
let timer;

// Draw an illustrative contour map. No calculation or app request on load.
for (const [x, y] of [[150, 172], [410, 268]]) {
  for (let i = 1; i <= 11; i++) {
    const ring = document.createElementNS("http://www.w3.org/2000/svg", "ellipse");
    const r = 12 + i * (6 + i * 0.93);
    ring.setAttribute("cx", x);
    ring.setAttribute("cy", y);
    ring.setAttribute("opacity", Math.min(1, (12 - i) / 5));
    ring.setAttribute("rx", r * 0.76);
    ring.setAttribute("ry", r);
    ring.setAttribute("transform", "rotate(19 " + x + " " + y + ")");
    byId("contours").appendChild(ring);
  }
}

function offline() {
  button.disabled = true;
  message.textContent = "Local service unavailable. Restart the demo and reload this page.";
}

async function refresh() {
  clearTimeout(timer);
  try {
    const response = await fetch("/status");
    if (!response.ok) throw Error();
    current = await response.json();
    const install = current.action === "install";
    const pending = current.state === "pending";
    byId("library").textContent = "Local demo · " + current.library;
    byId("version").textContent = "v" + current.version;
    byId("caption").textContent = install ? "Install in Strata" : "Open in Strata";
    byId("arrow").setAttribute("d", install ? "M12 3v12m-6-6 6 6 6-6M4 16v5h16v-5" : "M5 12h14m-7-7 7 7-7 7");
    button.disabled = pending;
    const hint = install ? "Review the package in Strata before installing." : "Installed locally · Linux x86-64";
    message.textContent = ({
      pending: "Check Strata for a confirmation dialog.",
      cancelled: "Installation cancelled. No changes made.",
      opened: install ? hint : "Opened in Strata. Switch to the app window.",
      busy: "Close the current Strata dialog and try again.",
      failed: "Strata could not verify or open this app. Check the local package and publisher."
    })[requested || pending ? current.state : "idle"] || hint;
    if (pending) timer = setTimeout(refresh, 450);
  } catch {
    offline();
  }
}

button.addEventListener("click", async () => {
  requested = true;
  button.disabled = true;
  message.textContent = "Contacting Strata…";
  try {
    const response = await fetch("/" + current.action, {
      method: "POST", headers: {"X-Strata-Token": current.token}
    });
    if (!response.ok && response.status !== 409) throw Error();
    await refresh();
  } catch {
    offline();
  }
});
window.addEventListener("focus", () => { if (!button.disabled) refresh(); });
refresh();
