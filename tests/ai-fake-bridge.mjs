// Protocol fixture only. Never imports a provider/client or makes network requests.
import { createInterface } from "node:readline";
import { appendFileSync } from "node:fs";
const emit = (type, data) => process.stdout.write(JSON.stringify({ type, data }) + "\n");
const model = { id: "fixture", providerID: "fixture", name: "Fixture", label: "Fixture" };
let questions = 0;
const mode = process.env.ATELIER_FAKE_AI_MODE;
let retentionDays = mode?.startsWith("history") ? 30 : 0;
let historyItems = [
    { id: "sesHistoryOne", title: "First saved question", updated: Date.now() - 60 * 86400000,
      archived: false, active: false, managed: true },
    { id: "sesHistoryTwo", title: "Second saved question", updated: Date.now() - 86400000,
      archived: false, active: false, managed: true }
];
let historyFilter = "active", historyMore = true, plan = null;
function history() {
    emit("ask-history", { items: historyItems.filter(item => historyFilter === "all"
        || item.archived === (historyFilter === "archived")), filter: historyFilter,
        more: historyMore, limited: false, checkedAt: "2026-11-29T12:00:00Z" });
}
function catalog(online) {
    emit("catalog", { connected: online, models: online && mode !== "no-models" ? [model] : [],
        defaultModel: online && mode !== "no-models" ? model : null,
        checkedAt: online ? "2026-11-29T12:00:00Z" : "", stale: false,
        message: online ? "" : "OpenCode unavailable. No question was submitted.",
        issue: online ? null : { code: "service-offline", recovery: "start", message: "OpenCode unavailable." },
        asks: [], sessions: [], projects: [], providers: [] });
}
for await (const line of createInterface({ input: process.stdin })) {
    const request = JSON.parse(line);
    if (process.env.ATELIER_FAKE_AI_RECORD)
        appendFileSync(process.env.ATELIER_FAKE_AI_RECORD, JSON.stringify(request) + "\n");
    if (request.action === "init") {
        emit("preferences", { model: null, allowWeb: true, retentionDays });
        emit("chat", { id: "", messages: [] });
        catalog(!["offline", "recover"].includes(mode));
        if (mode === "live-disconnect") emit("live-status", { state: "disconnected" });
    } else if (["refresh", "start"].includes(request.action)) {
        catalog(mode !== "offline");
        emit("live-status", { state: "live" });
    } else if (request.action === "load") {
        emit("chat", { id: request.id, model, messages: [
            { role: "user", text: "Recovered question" }, { role: "assistant", text: "Recovered answer" }
        ] });
    } else if (request.action === "new") {
        emit("chat", { id: "", messages: [] });
    } else if (request.action === "history-list") {
        historyFilter = request.filter || historyFilter;
        if (!request.reset && historyMore) {
            historyMore = false;
            historyItems.push({ id: "sesHistoryOlder", title: "Older loaded question",
                updated: Date.now() - 90 * 86400000, archived: false, active: false, managed: true });
        }
        history();
    } else if (request.action === "history-plan") {
        plan = { token: "fixture-history-token", items: historyItems.filter(item =>
            request.id ? item.id === request.id : item.id === "sesHistoryOne"), skipped: [] };
        emit("ask-history-plan", plan);
    } else if (request.action === "history-cancel") {
        plan = null; emit("ask-history-plan", null);
    } else if (request.action === "history-delete") {
        if (mode === "history-disconnect") process.exit(1);
        if (mode === "history-expired") {
            plan = null; emit("ask-history-plan", null);
            emit("result", { action: request.action, requestId: request.requestId, ok: false,
                message: "Deletion review expired. Review again; nothing was deleted." });
            continue;
        }
        historyItems = historyItems.filter(item => !plan.items.some(candidate => candidate.id === item.id));
        plan = null; emit("ask-history-plan", null); history();
    } else if (request.action === "history-archive") {
        historyItems.find(item => item.id === request.id).archived = request.archived;
        history();
    } else if (request.action === "preferences") {
        retentionDays = request.retentionDays ?? retentionDays;
        emit("preferences", { model: request.model || null, allowWeb: request.allowWeb !== false, retentionDays });
    } else if (request.action === "prompt" && mode === "work-reject") {
        emit("result", { action: request.action, requestId: request.requestId, ok: false,
            message: "Work request outcome is unknown. Nothing was resubmitted.",
            issue: { code: "timeout", recovery: "refresh", message: "Work request outcome is unknown. Nothing was resubmitted." } });
        continue;
    } else if (request.action === "ask") {
        questions++;
        if (process.env.ATELIER_FAKE_AI_MODE === "disconnect") process.exit(1);
        if (mode === "invalid") { process.stdout.write("{broken-json\n"); continue; }
        if (mode === "disconnect-after-chat") {
            emit("chat", { id: "sesRecovered", model, messages: [{ role: "user", text: request.prompt }] });
            process.exit(1);
        }
        if (process.env.ATELIER_FAKE_AI_MODE === "reject") {
            emit("result", { action: request.action, requestId: request.requestId, ok: false,
                message: "OpenCode rejected the Ask request (InvalidRequestError). Nothing was resubmitted." });
            continue;
        }
        emit("ask-busy", { busy: true });
        emit("chat", { id: "sesFixture" + questions, model, messages: [
            { role: "user", text: request.prompt }, { role: "assistant", text: "Fixture reply" }
        ] });
        emit("ask-busy", { busy: false });
    }
    emit("result", { action: request.action, requestId: request.requestId, ok: true });
}
