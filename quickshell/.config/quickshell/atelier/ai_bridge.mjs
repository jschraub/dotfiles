#!/usr/bin/env node
import { pathToFileURL } from "node:url";
import path from "node:path";
import { homedir } from "node:os";
import { createInterface } from "node:readline";
import { spawn } from "node:child_process";
import { AIController, AIError, publicError } from "./ai_core.mjs";

const emit = (type, data) => process.stdout.write(JSON.stringify({ type, data }) + "\n");
const runtime = path.join(process.env.XDG_DATA_HOME || path.join(homedir(), ".local/share"), "atelier/ai-runtime");
let OpenCode, Service;
try {
    ({ OpenCode, Service } = await import(pathToFileURL(path.join(runtime, "client.mjs")).href));
} catch {
    // Report a durable runtime issue through the catalog on initialization.
}
let client, clientKey, connecting, events;
async function serviceCall(task) {
    let timer;
    try {
        return await Promise.race([task, new Promise((_, reject) => {
            timer = setTimeout(() => reject(new AIError("timeout",
                "OpenCode service discovery timed out. Refresh its status; no prompt was submitted.")), 15000);
        })]);
    } finally { clearTimeout(timer); }
}
async function connect(start) {
    if (!Service) throw new AIError("runtime-missing",
        "The pinned AI client is missing or could not be loaded. Review and apply AI setup in Desktop updates.", "setup");
    if (connecting) {
        const existing = connecting;
        const result = await existing.promise;
        if (result || !start || existing.start) return result;
    }
    const operation = { start };
    operation.promise = (async () => {
        const endpoint = await serviceCall(Service.discover());
        const selected = endpoint || (start ? await serviceCall(Service.ensure()) : null);
        if (!selected) return null;
        const url = new URL(selected.url);
        if (url.hostname === "0.0.0.0") url.hostname = "127.0.0.1";
        if (!["127.0.0.1", "localhost", "[::1]"].includes(url.hostname))
            throw new AIError("service-location", "Only the registered local OpenCode service is supported. Review the service configuration in OpenCode.", "review");
        const headers = Service.headers(selected);
        const key = JSON.stringify({ url: url.toString(), headers });
        const instance = client && key === clientKey ? client : OpenCode.make({ baseUrl: url.toString(), headers });
        const info = await instance.server.info({ signal: AbortSignal.timeout(5000) });
        if (!/^2\.4\./.test(info.version)) throw new AIError("incompatible",
            "This OpenCode service is not compatible with the pinned 2.4 client. Review AI setup before sending.", "setup");
        if (client !== instance) events?.abort();
        clientKey = key;
        client = instance;
        return client;
    })();
    connecting = operation;
    try { return await operation.promise; }
    catch (error) { client = null; clientKey = ""; events?.abort(); throw error; }
    finally { if (connecting === operation) connecting = null; }
}
function detached(argv) {
    const child = spawn(argv[0], argv.slice(1), { detached: true, stdio: "ignore" });
    child.on("error", () => emit("notice", { level: "error", message: "Could not open the external application." }));
    child.on("exit", code => { if (code) emit("notice", { level: "error", message: "The external application could not be opened." }); });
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
    emit("live-status", { state: "connecting" });
    try {
        for await (const event of client.event.subscribe({ signal: current.signal, types: [
            "session.created", "session.renamed", "session.archived", "session.unarchived", "session.deleted", "session.execution.started",
            "session.execution.succeeded", "session.execution.failed", "session.execution.interrupted",
            "permission.asked", "permission.replied", "form.created", "form.replied", "model.updated"
         ] })) {
            if (!visible || current.signal.aborted) break;
            emit("live-status", { state: "live" });
            clearTimeout(refreshTimer);
            refreshTimer = setTimeout(refresh, 250);
        }
    } catch {
        // A closed iterator and a transport exception both require a resync.
    } finally {
        if (events === current) {
            events = null;
            if (current.signal.aborted) emit("live-status", { state: "idle" });
            else emit("live-status", { state: "disconnected" });
        }
    }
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
    }).catch(error => {
        const issue = publicError(error);
        emit("result", { action: request.action, requestId: request.requestId, ok: false,
            message: issue.message, issue });
    });
}
events?.abort();
clearTimeout(refreshTimer);
controller.askPending?.abort();
