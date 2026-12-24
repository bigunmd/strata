const button = document.getElementById("action"), note = document.getElementById("notice");
async function refresh() {
    const status = await fetch("/status").then(r => r.json());
    button.textContent = status.action === "open" ? "Open in Strata" : "Install in Strata";
    button.disabled = status.state === "pending";
    note.textContent = ({
        pending: "Check Strata for the review dialog.",
        cancelled: "Cancelled. No changes made.",
        failed: "Could not open this release. Check connectivity and the demo library.",
        opened: "Opened in Strata.",
        busy: "Close the other Strata dialog before continuing."
    })[status.state] || "";
    if (button.disabled) setTimeout(refresh, 600);
    button.onclick = async () => {
        button.disabled = true;
        await fetch("/" + status.action, {method: "POST", headers: {"X-Strata-Token": status.token}});
        refresh();
    };
}
refresh();
window.addEventListener("focus", () => { if (!button.disabled) refresh(); });
