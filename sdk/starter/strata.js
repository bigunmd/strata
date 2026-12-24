// Strata SDK v1. One native action at a time, owned by this page.
window.Strata = (() => {
    "use strict";
    const bridge = window.webkit?.messageHandlers?.strata;
    const records = new Map();
    let next = 0, running = null, initialized = false;
    let receiveReady, pendingUpdate;
    const ready = new Promise(resolve => { receiveReady = resolve; });
    const post = message => bridge.postMessage(JSON.stringify(message));

    function fail(code, message) {
        return Object.assign(new Error(message), {code});
    }

    function settle(error, job) {
        const task = running;
        running = null;
        if (task.ticket) post({type: "finish", ticket: task.ticket});
        if (error) task.reject(error);
        else task.resolve(Uint8Array.from(atob(job.data), c => c.charCodeAt(0)));
    }

    function receive(job) {
        if (!running || (running.id && job.id && running.id !== job.id)) return;
        if (job.id) running.id = job.id;
        if (job.state === "cancelled") settle(fail("STOPPED", "Calculation stopped."));
        else if (job.error || job.state === "failed") settle(fail("NATIVE", job.error || "Calculation failed."));
        else if (job.state === "done") settle(null, job);
        else if (job.event) window.dispatchEvent(new CustomEvent("strata-progress", {detail: job.event}));
    }

    window.onStrataResult = message => {
        if ("restore" in message && !initialized) {
            initialized = true;
            const job = message.restore;
            const supported = message.actionAPI === 1;
            let restored = null;
            if (job) {
                const result = new Promise((resolve, reject) => { running = {resolve, reject, id: job.id}; });
                result.catch(() => {}); // A restored failure may precede application initialization.
                restored = {mode: job.mode, input: job.input, result};
                receive(job);
            }
            receiveReady({supported, restored, storage: message.storageAPI === 1,
                updates: message.updateAPI === 1, version: message.version});
        } else if (message.update) {
            if (!pendingUpdate) return;
            const {resolve, reject} = pendingUpdate;
            pendingUpdate = null;
            if (message.update.error) reject(fail("UPDATE", message.update.error));
            else resolve(message.update);
        } else if (message.storage) {
            const reply = message.storage, request = records.get(reply.id);
            if (!request) return;
            records.delete(reply.id);
            if (reply.error) request.reject(fail("STORAGE", reply.error));
            else request.resolve(reply.value);
        } else if (message.action && running) {
            const {ticket, modes, error} = message.action;
            if (error) return settle(fail("NATIVE", error));
            if (!ticket || !modes.includes(running.mode)) return settle(fail("DENIED", "Native access declined."));
            running.ticket = ticket;
            post({type: "run", mode: running.mode, input: running.input, ticket});
        } else if (!message.permissions) receive(message);
    };

    async function run(mode, input) {
        if (!(await ready).supported) throw fail("UNAVAILABLE", "Open this app in Strata with SDK v1.");
        if (running || pendingUpdate) throw fail("BUSY", "Another action is pending.");
        if (typeof mode !== "string" || typeof input !== "string" || !input ||
            new TextEncoder().encode(input).length > 1024) throw fail("INPUT", "Expected 1–1024 UTF-8 bytes.");
        return new Promise((resolve, reject) => {
            running = {mode, input, resolve, reject};
            post({type: "authorize", modes: [mode], input});
        });
    }

    async function record(op, slot, value) {
        if (!(await ready).storage) throw fail("UNAVAILABLE", "App storage unavailable.");
        if (!["data", "cache"].includes(slot) || (op === "put" && typeof value !== "string"))
            throw fail("INPUT", "Choose data or cache and write text.");
        return new Promise((resolve, reject) => {
            const id = ++next;
            records.set(id, {resolve, reject});
            post({type: "storage", id, op, slot, value});
        });
    }

    async function update(action) {
        if (!(await ready).updates) throw fail("UNAVAILABLE", "No update channel is configured.");
        if (pendingUpdate || running) throw fail("BUSY", "Another action is pending.");
        return new Promise((resolve, reject) => {
            pendingUpdate = {resolve, reject};
            post({type: "updates", action});
        });
    }

    if (bridge) post({type: "ready"});
    else receiveReady({supported: false, restored: null, storage: false, updates: false});
    return Object.freeze({version: 1, ready, run,
        checkForUpdates: () => update("check"), requestUpdate: () => update("review"),
        get: slot => record("get", slot),
        put: (slot, value) => record("put", slot, value)});
})();
