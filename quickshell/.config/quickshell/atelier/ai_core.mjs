import { randomBytes } from "node:crypto";
import { mkdir, readFile, writeFile, rename, realpath, stat, access, lstat } from "node:fs/promises";
import { constants } from "node:fs";
import { homedir } from "node:os";
import path from "node:path";
import { isDeepStrictEqual } from "node:util";
import { AskHistory, HistoryError, RETENTION_DAYS } from "./ask_history.mjs";

export class InputError extends Error {}
export class AIError extends InputError {
    constructor(code, message, recovery = "refresh") {
        super(message); this.code = code; this.recovery = recovery;
    }
}
export function publicError(error) {
    // Only our authored InputErrors may supply UI text. Never forward provider
    // bodies, URLs, stack traces or transport messages containing credentials.
    if (error instanceof InputError || error instanceof HistoryError)
        return { code: error.code || "input", message: error.message, recovery: error.recovery || "review" };
    const status = error?.status ?? error?.statusCode ?? error?.response?.status;
    if (status === 401 || status === 403)
        return { code: "service-auth", message: "OpenCode service authentication failed. Check its registered credentials in OpenCode, then refresh.", recovery: "refresh" };
    if (status === 429 || error?.name === "RateLimitError")
        return { code: "rate-limit", message: "The provider or service is rate-limited. Wait before explicitly sending again. Nothing was retried.", recovery: "wait" };
    if (["TimeoutError", "AbortError"].includes(error?.name))
        return { code: "timeout", message: "OpenCode did not respond in time. The outcome is unknown. Refresh or open the session before sending again.", recovery: "refresh" };
    if (error?.name === "InvalidRequestError")
        return { code: "invalid-request", message: "OpenCode rejected the request (InvalidRequestError). Refresh or open the session to check it; nothing was resubmitted.", recovery: "refresh" };
    if (error?.name === "ProviderAuthError")
        return { code: "provider-auth", message: "The provider needs authentication. Connect it through OpenCode, then refresh.", recovery: "connect" };
    return { code: "unavailable", message: "OpenCode unavailable or incompatible. Refresh its status or review AI setup. Any submitted action has an unknown outcome; nothing was resubmitted.", recovery: "refresh" };
}
const bounded = () => ({ signal: AbortSignal.timeout(15000) });
export const NO_TOOLS_PERMISSIONS = [{ action: "*", resource: "*", effect: "deny" }];
export const ASK_PERMISSIONS = [...NO_TOOLS_PERMISSIONS,
    { action: "websearch", resource: "*", effect: "allow" },
    { action: "webfetch", resource: "https://*", effect: "allow" },
    { action: "webfetch", resource: "http://*", effect: "allow" }];
// Exact previous generated profile, used only for a non-destructive upgrade.
export const LEGACY_ASK_PROFILE = {
    "$schema": "https://opencode.ai/config.json",
    default_agent: "atelier-ask",
    warming: false,
    agents: {
        "atelier-ask": {
            mode: "primary", steps: 1, description: "Quick questions without project or tool access",
            system: "Answer the user's questions clearly. This is a conversation, not a coding task. "
                + "No tools, file access, web research or desktop controls are available. "
                + "Be explicit when current information requires research.",
            permissions: NO_TOOLS_PERMISSIONS
        },
        "atelier-research": {
            mode: "primary", steps: 8, description: "Short research using web tools only",
            system: "Answer the user's research question using web search and web fetch when useful. Cite source URLs. "
                + "No local files, shell commands, desktop controls or other tools are available.",
            permissions: ASK_PERMISSIONS
        }
    }
};
export const ASK_PROFILE = {
    ...LEGACY_ASK_PROFILE,
    agents: {
        "atelier-ask": {
            mode: "primary", steps: 8, description: "Questions and short research, with web access when needed",
            system: "Answer the user's question directly when you can. Use web search or HTTP(S) web fetch when "
                + "current information, verification or research is needed. Cite source URLs when you use them. "
                + "No local files, shell commands, MCP tools or desktop controls are available.",
            permissions: ASK_PERMISSIONS
        },
        // Keep the old ID resolvable for conversations already running.
        "atelier-research": { ...LEGACY_ASK_PROFILE.agents["atelier-research"], hidden: true }
    }
};
export function text(value, max = 32000) {
    if (typeof value !== "string" || !value.trim() || value.length > max || value.includes("\0"))
        throw new InputError("Enter non-empty text of at most " + max + " characters.");
    return value.trim();
}
export function sessionID(value) {
    if (typeof value !== "string" || !/^ses[A-Za-z0-9_-]+$/.test(value))
        throw new InputError("Choose an available OpenCode session.");
    return value;
}
export function modelRef(value) {
    if (!value || typeof value.id !== "string" || !value.id || value.id.length > 200
            || typeof value.providerID !== "string" || !value.providerID || value.providerID.length > 100)
        throw new InputError("Choose an available model.");
    return { id: value.id, providerID: value.providerID };
}
export function publicModel(model) {
    return { id: model.id, providerID: model.providerID, name: model.name,
        label: model.providerID + " / " + model.name, enabled: model.enabled !== false };
}
export function publicSession(session, active = {}, attention = new Set()) {
    return { id: session.id, title: session.title || "Untitled session",
        directory: session.location?.directory || "", model: session.model || null,
        agent: session.agent || "", updated: session.time?.updated || 0,
        status: attention.has(session.id) ? "Needs attention" : active[session.id] ? "Working"
            : session.outcome === "failed" ? "Failed" : session.outcome === "interrupted" ? "Interrupted" : "Idle" };
}
export async function privateJSON(file, data) {
    await mkdir(path.dirname(file), { recursive: true, mode: 0o700 });
    const tmp = file + "." + randomBytes(8).toString("hex");
    await writeFile(tmp, JSON.stringify(data, null, 2) + "\n",
        { mode: 0o600, flag: constants.O_WRONLY | constants.O_CREAT | constants.O_EXCL | constants.O_NOFOLLOW });
    await rename(tmp, file);
}
export async function loadJSON(file, fallback) {
    try {
        const info = await stat(file);
        if (info.size > 2_000_000) throw new InputError("Stored AI settings are too large.");
        return JSON.parse(await readFile(file, "utf8"));
    } catch (error) {
        if (error.code === "ENOENT") return fallback;
        throw new InputError("AI settings could not be read. The file was preserved.");
    }
}

export class AIController {
    constructor({ connect, emit, spawn, home = homedir(), stateDir }) {
        this.connect = connect; this.emit = emit; this.spawn = spawn;
        this.home = home; this.stateDir = path.resolve(stateDir);
        this.askDirectory = path.join(this.stateDir, "ask");
        this.client = null; this.models = []; this.defaultModel = null;
        this.projects = []; this.sessions = [];
        this.chat = { id: "", messages: [] };
        this.askPending = null; this.askSessionID = ""; this.workPending = false;
        this.prefs = { model: null, allowWeb: true, retentionDays: 0 };
        this.catalog = null; this.refreshPending = null;
        this.history = new AskHistory({
            connect: () => this.clientFor(), directory: () => this.askDirectory,
            verify: session => this.verifyAsk(session, true), emit: (kind, data) => this.send(kind, data),
            retention: () => this.prefs.retentionDays, current: () => this.chat.id,
            running: () => !!this.askPending || this.workPending,
            removed: id => { if (this.chat.id === id) { this.chat = { id: "", messages: [] }; this.send("chat", this.chat); } }
        });
    }
    send(kind, data) { this.emit(kind, data); }
    async init() {
        try {
            this.stateDir = await realpath(this.stateDir);
            this.askDirectory = path.join(this.stateDir, "ask");
        } catch (error) { if (error.code !== "ENOENT") throw error; }
        await this.reloadPreferences(true);
        this.send("chat", this.chat);
        await this.refresh(false);
    }
    async reloadPreferences(force = false) {
        const prefs = await loadJSON(path.join(this.stateDir, "ai-settings.json"), this.prefs);
        if (!prefs || typeof prefs !== "object" || Array.isArray(prefs))
            throw new InputError("AI settings are invalid. The file was preserved.");
        if (prefs.allowWeb !== undefined && typeof prefs.allowWeb !== "boolean")
            throw new InputError("Ask allowWeb must be true or false. The settings file was preserved.");
        if (prefs.retentionDays !== undefined && !RETENTION_DAYS.includes(prefs.retentionDays))
            throw new InputError("Ask retention must be 0, 7, 30 or 90 days. The settings file was preserved.");
        const next = { model: prefs.model ? modelRef(prefs.model) : null, allowWeb: prefs.allowWeb !== false,
            retentionDays: prefs.retentionDays ?? 0 };
        const changed = !isDeepStrictEqual(next, this.prefs);
        this.prefs = next;
        if (force || changed) this.send("preferences", this.prefs);
    }
    async clientFor(start = false) {
        this.client = await this.connect(start);
        if (!this.client) throw new AIError("service-offline", "OpenCode is not running. Choose Start OpenCode.", "start");
        return this.client;
    }
    async refresh(start = false) {
        if (this.refreshPending) {
            await this.refreshPending;
            if (!start) return;
        }
        const pending = this.refreshCatalog(start);
        this.refreshPending = pending;
        try { await pending; }
        finally { if (this.refreshPending === pending) this.refreshPending = null; }
    }
    async refreshCatalog(start = false) {
        this.send("connection", { state: "checking" });
        try {
            const client = await this.clientFor(start);
            const [models, defaultModel, providers, sessions, active, projects, asks] = await Promise.all([
                client.model.list(undefined, bounded()), client.model.default(undefined, bounded()), client.provider.list(undefined, bounded()),
                client.session.list({ limit: 100, parentID: null, archived: false }, bounded()),
                client.session.active(bounded()), client.project.list(undefined, bounded()),
                client.session.list({ limit: 60, parentID: null, archived: false, directory: this.askDirectory }, bounded())
            ]);
            this.models = models.data.filter(m => m.enabled !== false).map(publicModel);
            this.defaultModel = defaultModel.data ? publicModel(defaultModel.data) : null;
            this.projects = projects.filter(p => p.canonical !== this.askDirectory)
                .map(p => ({ id: p.id, name: p.name || path.basename(p.canonical), directory: p.canonical }));
            const work = sessions.data.filter(s => s.metadata?.["atelier-kind"] !== "ask");
            // Never activate every old project's plugins/MCP servers to render a dashboard.
            const runningLocations = [...new Set(work.filter(s => active[s.id]).map(s => s.location?.directory).filter(Boolean))];
            const attention = new Set();
            let attentionComplete = runningLocations.length <= 30;
            await Promise.all(runningLocations.slice(0, 30).map(async directory => {
                try {
                    const [permissions, forms] = await Promise.all([
                        client.permission.request.list({ location: { directory } }, bounded()),
                        client.form.list({ location: { directory } }, bounded())
                    ]);
                    for (const item of [...permissions.data, ...forms.data]) attention.add(item.sessionID);
                } catch { attentionComplete = false; }
            }));
            this.sessions = work.map(s => publicSession(s, active, attention));
            this.catalog = { connected: true, models: this.models, defaultModel: this.defaultModel,
                projects: this.projects,
                providers: providers.data.map(p => ({ id: p.id, name: p.name, activation: p.activation })),
                sessions: this.sessions, more: !!sessions.cursor?.next, attentionComplete,
                asks: asks.data.filter(s => s.metadata?.["atelier-kind"] === "ask").map(s => publicSession(s, active)),
                stale: false, checkedAt: new Date().toISOString(), issue: null };
            this.send("catalog", this.catalog);
        } catch (error) {
            const issue = publicError(error);
            this.send("catalog", { models: [], defaultModel: null, providers: [],
                projects: [], sessions: [], asks: [], ...this.catalog,
                connected: false, stale: !!this.catalog, issue, message: issue.message });
        }
    }
    selectedModel(value) {
        const model = modelRef(value);
        if (!this.models.some(m => m.id === model.id && m.providerID === model.providerID))
            throw new AIError("model-unavailable", "Model is no longer available. Refresh and choose it again. No fallback was used.", "settings");
        return model;
    }
    async preferences(request) {
        if (this.askPending) throw new InputError("Wait for the current answer before changing Ask settings.");
        if (request.allowWeb !== undefined && typeof request.allowWeb !== "boolean")
            throw new InputError("Web access must be enabled or disabled.");
        if (request.retentionDays !== undefined && !RETENTION_DAYS.includes(request.retentionDays))
            throw new InputError("Choose keep forever, 7, 30 or 90 days.");
        const prefs = { model: request.model ? this.selectedModel(request.model) : null,
            allowWeb: request.allowWeb === undefined ? this.prefs.allowWeb : request.allowWeb,
            retentionDays: request.retentionDays ?? this.prefs.retentionDays };
        await privateJSON(path.join(this.stateDir, "ai-settings.json"), prefs);
        this.prefs = prefs;
        this.send("preferences", prefs);
    }
    async ensureAskProfile() {
        try {
            if ((await lstat(this.askDirectory)).isSymbolicLink())
                throw new InputError("The neutral Ask directory cannot be a symlink to another location.");
        } catch (error) { if (error.code !== "ENOENT") throw error; }
        const file = path.join(this.askDirectory, "opencode.json");
        const existing = await loadJSON(file, undefined);
        const legacy = isDeepStrictEqual(existing, LEGACY_ASK_PROFILE);
        if (existing !== undefined && !legacy && !isDeepStrictEqual(existing, ASK_PROFILE))
            throw new InputError("The neutral Ask profile has local changes. Review it before continuing; it was not overwritten.");
        if (legacy) await privateJSON(file + ".pre-unified-ask-" + randomBytes(8).toString("hex"), existing);
        if (existing === undefined || legacy) await privateJSON(file, ASK_PROFILE);
        this.askDirectory = await realpath(this.askDirectory);
    }
    verifyAsk(session, legacy = false) {
        const expected = this.prefs.allowWeb ? ASK_PERMISSIONS : NO_TOOLS_PERMISSIONS;
        if (session.metadata?.["atelier-kind"] !== "ask"
                || session.location?.directory !== this.askDirectory
                || (session.agent !== "atelier-ask" && !(legacy && session.agent === "atelier-research"))
                || (legacy
                    ? !isDeepStrictEqual(session.permissions, ASK_PERMISSIONS)
                        && !(session.agent === "atelier-ask" && isDeepStrictEqual(session.permissions, NO_TOOLS_PERMISSIONS))
                    : !isDeepStrictEqual(session.permissions, expected)))
            throw new InputError("This Ask session's profile or permissions changed. Open it in OpenCode or start a new question.");
    }
    async prepareAskSession(client, session) {
        this.verifyAsk(session, true);
        const permissions = this.prefs.allowWeb ? ASK_PERMISSIONS : NO_TOOLS_PERMISSIONS;
        const upgrade = session.agent !== "atelier-ask" || !isDeepStrictEqual(session.permissions, permissions)
            || Object.hasOwn(session.metadata, "atelier-research");
        if (!upgrade) return session;
        if ((await client.session.active(bounded()))[session.id])
            throw new InputError("Wait for this Ask conversation to finish, then refresh to apply its web-access setting.");
        const metadata = { ...session.metadata };
        delete metadata["atelier-research"];
        // Only exact, known Atelier policies are upgraded. Work/custom rules
        // are never changed. Neither operation starts or resends a prompt.
        await client.session.update({ sessionID: session.id, permissions, metadata }, bounded());
        if (session.agent !== "atelier-ask")
            await client.session.switchAgent({ sessionID: session.id, agent: "atelier-ask" }, bounded());
        const updated = await client.session.get({ sessionID: session.id }, bounded());
        this.verifyAsk(updated);
        return updated;
    }
    async readChat(client, id) {
        await this.reloadPreferences();
        await this.ensureAskProfile();
        const session = await this.prepareAskSession(client, await client.session.get({ sessionID: sessionID(id) }, bounded()));
        const response = await client.message.list({ sessionID: id, limit: 100, order: "desc" }, bounded());
        let truncated = !!(response.cursor?.next || response.cursor?.previous);
        const messages = response.data.slice().reverse().flatMap(m => {
            const value = m.type === "user" ? m.text : m.type === "assistant"
                ? m.content.filter(c => c.type === "text").map(c => c.text).join("\n") : "";
            if (!value) return [];
            if (value.length > 100000) truncated = true;
            return [{ role: m.type, text: value.slice(0, 100000) }];
        });
        this.chat = { id, model: session.model,
            title: session.title || "Ask conversation", messages, truncated };
        this.send("chat", this.chat);
    }
    async ask(request) {
        if (this.history.busy) throw new InputError("Wait for the history action before submitting a question.");
        if (this.askPending) throw new InputError("A question is already running.");
        const prompt = text(request.prompt);
        const chosen = request.model ? this.selectedModel(request.model) : this.defaultModel ? this.selectedModel(this.defaultModel) : null;
        if (!chosen) throw new InputError("Choose a model or configure OpenCode's default model.");
        if (!request.fresh && this.chat.id && JSON.stringify(modelRef(this.chat.model)) !== JSON.stringify(chosen))
            throw new InputError("Start a new question before changing this conversation's model.");
        const controller = new AbortController();
        this.askPending = controller;
        this.send("ask-busy", { busy: true });
        try {
            const client = await this.clientFor(true);
            await this.reloadPreferences();
            await this.ensureAskProfile();
            if (controller.signal.aborted) return;
            let id = !request.fresh ? this.chat.id : "";
            if (id) {
                await this.prepareAskSession(client, await client.session.get({ sessionID: id }, bounded()));
            } else {
                const session = await client.session.create({
                    id: "ses" + randomBytes(16).toString("hex"),
                    location: { directory: this.askDirectory }, agent: "atelier-ask",
                    model: chosen, permissions: this.prefs.allowWeb ? ASK_PERMISSIONS : NO_TOOLS_PERMISSIONS,
                    metadata: { "atelier-kind": "ask" }, title: prompt.slice(0, 100)
                }, bounded());
                id = session.id;
                this.chat = { id, model: chosen, messages: [] };
            }
            this.askSessionID = id;
            if (controller.signal.aborted) return;
            this.chat = { ...this.chat, messages: [...this.chat.messages, { role: "user", text: prompt }] };
            this.send("chat", this.chat);
            // The API acknowledges queuing. No retry after an ambiguous disconnect.
            await client.session.prompt({ sessionID: id, text: prompt,
                id: "msg_" + randomBytes(16).toString("hex"), delivery: "queue" }, bounded());
            await client.experimental.session.wait({ sessionID: id }, { signal: controller.signal });
            if (!controller.signal.aborted) {
                await this.readChat(client, id);
                if (this.chat.messages.at(-1)?.role !== "assistant")
                    this.send("notice", { message: "No completed answer is available yet. Refresh this conversation or open OpenCode to check its state." });
            }
        } catch (error) {
            if (error instanceof InputError) throw error;
            if (controller.signal.aborted) return;
            // Raw provider/API errors can contain prompts, headers and credentials.
            // Reject the action so the bridge reports ok:false, never silent success.
            const issue = publicError(error);
            throw new AIError(issue.code, issue.message, issue.recovery);
        } finally {
            this.askPending = null; this.askSessionID = "";
            this.send("ask-busy", { busy: false });
            await this.refresh();
        }
    }
    newChat() {
        if (this.askPending) throw new InputError("Interrupt the current answer before starting a new question.");
        this.chat = { id: "", messages: [] };
        this.send("chat", this.chat);
    }
    async cancelAsk() {
        if (!this.askPending) return;
        const pending = this.askPending;
        if (this.askSessionID) {
            const client = await this.clientFor();
            await client.session.interrupt({ sessionID: this.askSessionID, resume: false }, bounded());
        }
        pending.abort();
    }
    async work(request) {
        if (this.history.busy) throw new InputError("Wait for the history action before starting another AI action.");
        if (this.workPending) throw new InputError("A work action is already in progress.");
        this.workPending = true;
        this.send("work-busy", { busy: true });
        try {
            const client = await this.clientFor(request.action === "create");
            if (request.action === "create") {
                const chosen = text(request.directory, 4096);
                if (!path.isAbsolute(chosen)) throw new InputError("Use an absolute project directory.");
                const directory = await realpath(chosen);
                if (!(await stat(directory)).isDirectory()) throw new InputError("Choose an existing project directory.");
                const model = request.model ? this.selectedModel(request.model) : undefined;
                const session = await client.session.create({
                    id: "ses" + randomBytes(16).toString("hex"),
                    location: { directory }, model, metadata: { "atelier-created": true }
                }, bounded());
                this.send("selected-session", publicSession(session));
                this.send("notice", { message: "Session created. Open it or send instructions to begin work." });
                await this.refresh();
                return;
            }
            const id = sessionID(request.id);
            const session = await client.session.get({ sessionID: id }, bounded());
            if (request.action === "open") {
                const args = ["ghostty", "-e", "opencode", "--session", id];
                if (session.location?.directory) args.push(session.location.directory);
                this.spawn(args);
            } else if (request.action === "prompt") {
                if (session.metadata?.["atelier-kind"] === "ask")
                    throw new InputError("Use Ask to continue this conversation.");
                await client.session.prompt({ sessionID: id, text: text(request.prompt),
                    id: "msg_" + randomBytes(16).toString("hex"), delivery: "steer" }, bounded());
                this.send("notice", { message: "Message queued in OpenCode. It was not sent to any other session." });
            } else if (request.action === "interrupt") {
                const result = await client.session.interrupt({ sessionID: id, resume: false }, bounded());
                this.send("notice", { message: result.interrupted
                    ? "Interrupt requested. Previous edits and tool effects are not undone." : "No running agent was found in this service." });
            } else throw new InputError("Choose an available work action.");
            await this.refresh();
        } finally {
            this.workPending = false;
            this.send("work-busy", { busy: false });
        }
    }
    async handle(request) {
        switch (request.action) {
        case "init": return this.init();
        case "refresh": return this.refresh(false);
        case "start": return this.refresh(true);
        case "preferences": return this.preferences(request);
        case "history-list": return this.history.list({ reset: request.reset === true, filter: request.filter });
        case "history-archive":
            try { return await this.history.archive(sessionID(request.id), request.archived); }
            finally { await this.refresh(); }
        case "history-plan":
            await this.reloadPreferences();
            return this.history.review(request.id === undefined ? null : sessionID(request.id));
        case "history-delete":
            await this.reloadPreferences();
            try { return await this.history.remove(request.token); }
            finally { await this.refresh(); }
        case "history-cancel": return this.history.cancel();
        case "ask": return this.ask(request);
        case "new": return this.newChat();
        case "cancel": return this.cancelAsk();
        case "load": {
            if (this.askPending) throw new InputError("Interrupt the current answer before opening another conversation.");
            return this.readChat(await this.clientFor(), sessionID(request.id));
        }
        case "create": case "open": case "prompt": case "interrupt": return this.work(request);
        case "connect": this.spawn(["ghostty", "-e", "opencode", "auth", "login"]); return;
        case "provider-config": this.spawn(["xdg-open", "https://opencode.ai/docs/providers"]); return;
        case "edit-config": {
            const base = process.env.XDG_CONFIG_HOME || path.join(this.home, ".config");
            for (const name of ["opencode.jsonc", "opencode.json"]) {
                const file = path.join(base, "opencode", name);
                try { await access(file); } catch { continue; }
                this.spawn(["xdg-open", file]); return;
            }
            throw new InputError("No OpenCode configuration exists yet. Use Connect providers or the provider guide.");
        }
        default: throw new InputError("Unknown AI action.");
        }
    }
}
