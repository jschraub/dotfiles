#!/usr/bin/env node
import { pathToFileURL } from "node:url";
import path from "node:path";
import { homedir } from "node:os";
import { createInterface } from "node:readline";
import { spawn } from "node:child_process";
import { AIController, InputError } from "./ai_core.mjs";

const emit = (type, data) => process.stdout.write(JSON.stringify({ type, data }) + "\n");
const runtime = path.join(process.env.XDG_DATA_HOME || path.join(homedir(), ".local/share"), "atelier/ai-runtime");
let OpenCode, Service;
try {
    ({ OpenCode, Service } = await import(pathToFileURL(path.join(runtime, "client.mjs")).href));
} catch {
    emit("notice", { message: "AI bridge is not installed. Run ./setup.sh ai." });
}
let client, connecting, events;
async function connect(start) {
    if (!Service) return null;
    if (connecting) return connecting;
    connecting = (async () => {
        const endpoint = await Service.discover();
        const selected = endpoint || (start ? await Service.ensure() : null);
        if (!selected) return null;
        const url = new URL(selected.url);
        if (url.hostname === "0.0.0.0") url.hostname = "127.0.0.1";
        if (!["127.0.0.1", "localhost", "[::1]"].includes(url.hostname))
            throw new Error("Only the registered local OpenCode service is supported.");
        const instance = OpenCode.make({ baseUrl: url.toString(), headers: Service.headers(selected) });
        const info = await instance.server.info({ signal: AbortSignal.timeout(5000) });
        if (!/^2\.4\./.test(info.version)) throw new Error("Unsupported OpenCode API version.");
        client = instance;
        return client;
    })();
    try { return await connecting; } finally { connecting = null; }
}
function detached(argv) {
    const child = spawn(argv[0], argv.slice(1), { detached: true, stdio: "ignore" });
    child.on("error", () => emit("notice", { message: "Could not open the external application." }));
    child.on("exit", code => { if (code) emit("notice", { message: "The external application could not be opened." }); });
    child.unref();
}
const controller = new AIController({ connect, emit, spawn: detached,
    stateDir: path.join(process.env.XDG_STATE_HOME || path.join(homedir(), ".local/state"), "atelier") });
let refreshing = false, visible = false, refreshTimer;
async function refresh() {
    if (refreshing || !visible) return;
    refreshing = true;
    try { await controller.refresh(); } finally { refreshing = false; }
}
async function watch() {
    if (events || !client || !visible) return;
    events = new AbortController();
    const current = events;
    try {
        for await (const event of client.event.subscribe({ signal: current.signal, types: [
            "session.created", "session.renamed", "session.execution.started",
            "session.execution.succeeded", "session.execution.failed", "session.execution.interrupted",
            "permission.asked", "permission.replied", "form.created", "form.replied", "model.updated"
        ] })) {
            if (!visible || current.signal.aborted) break;
            clearTimeout(refreshTimer);
            refreshTimer = setTimeout(refresh, 250);
        }
    } catch {
        if (!current.signal.aborted) emit("notice", { message: "Live updates disconnected. Refresh to resync; no prompt was retried." });
    } finally { if (events === current) events = null; }
}
const input = createInterface({ input: process.stdin, crlfDelay: Infinity });
for await (const line of input) {
    // Do not await inference here: refresh, interrupt and cancellation remain usable.
    if (line.length > 150000) { emit("notice", { message: "AI request is too large." }); continue; }
    let request;
    try { request = JSON.parse(line); } catch { emit("notice", { message: "Invalid AI request." }); continue; }
    if (!request || typeof request !== "object" || Array.isArray(request)) continue;
    if (request.action === "visible") {
        visible = request.visible === true;
        if (!visible) { events?.abort(); clearTimeout(refreshTimer); }
        else { refresh().then(watch); }
        continue;
    }
    Promise.resolve().then(() => controller.handle(request)).then(() => {
        emit("result", { action: request.action, requestId: request.requestId, ok: true });
        if (visible) watch();
    }).catch(error => emit("result", { action: request.action, requestId: request.requestId, ok: false,
        message: error instanceof InputError ? error.message
            : "AI action failed or its outcome is unknown. Check the selection or open OpenCode. Nothing was resubmitted." }));
}
events?.abort();
clearTimeout(refreshTimer);
controller.askPending?.abort();
