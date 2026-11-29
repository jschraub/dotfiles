import test from "node:test";
import assert from "node:assert/strict";
import { mkdtemp, mkdir, readFile, writeFile, stat, rm, readdir } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { homedir } from "node:os";
import http from "node:http";
import { spawn } from "node:child_process";
import { createInterface } from "node:readline";
import { AIController, publicError, AIError, text, sessionID, modelRef, ASK_PROFILE, ASK_PERMISSIONS, NO_TOOLS_PERMISSIONS, LEGACY_ASK_PROFILE } from "../quickshell/.config/quickshell/atelier/ai_core.mjs";

const model = { id: "test-model", providerID: "fixture" };
async function fixture(t) {
    const dir = await mkdtemp(path.join(tmpdir(), "atelier-ai-test-"));
    t.after(() => rm(dir, { recursive: true, force: true }));
    const calls = [], events = [], spawns = [], copies = [];
    const store = new Map([["sesTest", { id: "sesTest", title: "Test work", location: { directory: dir }, time: { updated: 1 } }]]);
    const messages = new Map();
    let serial = 0;
    const client = {
        model: { list: async () => ({ data: [{ ...model, name: "Test model", enabled: true, settings: { secret: "DO_NOT_EMIT" } }] }),
            default: async () => ({ data: { ...model, name: "Test model" } }) },
        provider: { list: async () => ({ data: [{ id: "fixture", name: "Test provider", activation: "enabled", headers: { authorization: "DO_NOT_EMIT" } }] }) },
        project: { list: async () => [{ id: "project", canonical: dir }] },
        permission: { request: { list: async () => ({ data: [{ sessionID: "sesTest" }] }) } },
        form: { list: async () => ({ data: [] }) },
        session: {
            list: async (input = {}) => ({ data: [...store.values()].filter(s =>
                (!input.directory || s.location.directory === input.directory)
                && (input.parentID === null ? !s.parentID : !input.parentID || s.parentID === input.parentID)
                && (input.archived === undefined || !!s.time?.archived === input.archived)), cursor: {} }),
            active: async () => ({ sesTest: { type: "running" } }),
            get: async ({ sessionID }) => {
                if (!store.has(sessionID)) throw Object.assign(new Error("Missing fixture session"), { name: "SessionNotFoundError", status: 404 });
                return store.get(sessionID);
            },
            update: async input => {
                calls.push(["update", structuredClone(input)]);
                const { sessionID, archived, ...values } = input;
                Object.assign(store.get(sessionID), structuredClone(values));
                if (archived !== undefined) {
                    store.get(sessionID).time.archived = archived ? Date.now() : undefined;
                    store.get(sessionID).time.updated = Date.now();
                }
            },
            remove: async input => { calls.push(["remove", input]); store.delete(input.sessionID); },
            switchAgent: async input => {
                calls.push(["switchAgent", input]);
                store.get(input.sessionID).agent = input.agent;
            },
            create: async input => {
                calls.push(["create", structuredClone(input)]);
                const session = { ...input, id: "sesNew" + ++serial, time: { updated: serial } };
                store.set(session.id, session); return session;
            },
            prompt: async input => {
                assert.match(input.id, /^msg_/, "OpenCode requires the msg_ prefix");
                calls.push(["prompt", input]);
                const list = messages.get(input.sessionID) || [];
                list.push({ type: "user", text: input.text, id: input.id },
                    { type: "assistant", content: [{ type: "text", text: "Fixture answer" }] });
                messages.set(input.sessionID, list);
            },
            interrupt: async input => { calls.push(["interrupt", input]); return { interrupted: true }; }
        },
        message: { list: async ({ sessionID }) => ({ data: (messages.get(sessionID) || []).slice().reverse(), cursor: {} }) },
        experimental: { session: { wait: async () => {} } }
    };
    const controller = new AIController({ connect: async start => { calls.push(["connect", start]); return client; },
        emit: (kind, data) => events.push([kind, structuredClone(data)]), spawn: argv => spawns.push(argv),
        clipboard: async value => copies.push(value), home: dir, stateDir: dir });
    return { controller, client, calls, events, spawns, copies, dir, store };
}

test("validation rejects session paths and invalid model references", () => {
    for (const value of ["../session", "ses/other", "", null])
        assert.throws(() => sessionID(value));
    assert.equal(sessionID("ses_fixture-1"), "ses_fixture-1");
    assert.throws(() => modelRef({ id: "x" }));
    assert.throws(() => text(" "));
    assert.throws(() => text("x".repeat(32001)));
});
function addAsk(f, id, ageDays = 0, values = {}) {
    const session = { id, title: "Ask " + id, agent: "atelier-ask", model,
        location: { directory: f.controller.askDirectory }, permissions: structuredClone(ASK_PERMISSIONS),
        metadata: { "atelier-kind": "ask" },
        time: { created: Date.now() - ageDays * 86400000, updated: Date.now() - ageDays * 86400000 },
        ...values };
    f.store.set(id, session);
    return session;
}
test("history listing and saving retention never delete, archive or submit prompts", async t => {
    const f = await fixture(t);
    addAsk(f, "sesOldAsk", 60);
    await f.controller.handle({ action: "history-list", reset: true, filter: "all" });
    assert.deepEqual(f.controller.history.items.map(item => item.id), ["sesOldAsk"]);
    await f.controller.preferences({ retentionDays: 30 });
    assert.equal(f.controller.prefs.retentionDays, 30);
    assert.equal(JSON.parse(await readFile(path.join(f.dir, "ai-settings.json"))).retentionDays, 30);
    assert.ok(!f.calls.some(([name]) => ["remove", "update", "prompt", "create"].includes(name)));
    assert.equal(f.controller.history.plan, null);
    await assert.rejects(f.controller.preferences({ retentionDays: -1 }), /keep forever/);
});
test("single deletion is previewed, token-bound, verified and cannot be replayed", async t => {
    const f = await fixture(t);
    addAsk(f, "sesDelete");
    await f.controller.history.list({ reset: true });
    await f.controller.handle({ action: "history-plan", id: "sesDelete" });
    const plan = f.events.filter(([kind]) => kind === "ask-history-plan").at(-1)[1];
    assert.equal(plan.items[0].id, "sesDelete");
    assert.ok(!f.calls.some(([name]) => name === "remove"));
    await f.controller.handle({ action: "history-delete", token: plan.token });
    assert.ok(!f.store.has("sesDelete"));
    assert.ok(f.store.has("sesTest"), "Work must remain untouched");
    assert.deepEqual(f.calls.filter(([name]) => name === "remove"), [["remove", { sessionID: "sesDelete" }]]);
    await assert.rejects(f.controller.handle({ action: "history-delete", token: plan.token }), /missing or expired/);
    assert.equal(f.calls.filter(([name]) => name === "remove").length, 1);
});
test("cancelled, expired and changed-session deletion reviews do not remove anything", async t => {
    const f = await fixture(t);
    const ask = addAsk(f, "sesKeep");
    await f.controller.history.list({ reset: true });
    await f.controller.history.review(ask.id);
    let token = f.controller.history.plan.token;
    f.controller.history.cancel();
    await assert.rejects(f.controller.history.remove(token), /missing or expired/);
    await f.controller.history.review(ask.id);
    token = f.controller.history.plan.token;
    ask.title = "Changed after review";
    await assert.rejects(f.controller.history.remove(token), /changed after review/);
    await f.controller.history.review(ask.id);
    token = f.controller.history.plan.token;
    f.controller.history.plan.expires = 0;
    await assert.rejects(f.controller.history.remove(token), /missing or expired/);
    assert.ok(!f.calls.some(([name]) => name === "remove"));
});
test("history refuses Work, custom permissions, active Ask and recursive child deletion", async t => {
    const f = await fixture(t);
    const custom = addAsk(f, "sesCustom", 60, { permissions: [] });
    const parent = addAsk(f, "sesParent", 60);
    f.store.set("sesChildWork", { ...f.store.get("sesTest"), id: "sesChildWork", parentID: parent.id });
    const running = addAsk(f, "sesRunning", 60);
    f.client.session.active = async () => ({ [running.id]: {} });
    await f.controller.history.list({ reset: true, filter: "all" });
    for (const id of ["sesTest", custom.id, parent.id, running.id])
        await assert.rejects(f.controller.history.review(id));
    await assert.rejects(f.controller.history.archive("sesTest", true));
    assert.ok(!f.calls.some(([name]) => name === "remove" || name === "update"));
});
test("retention reviews only loaded old idle Ask, excludes the current conversation, and rechecks policy", async t => {
    const f = await fixture(t);
    addAsk(f, "sesOld", 60);
    addAsk(f, "sesRecent", 2);
    addAsk(f, "sesCurrent", 60);
    f.controller.chat = { id: "sesCurrent", messages: [] };
    await f.controller.preferences({ retentionDays: 30 });
    await f.controller.history.list({ reset: true, filter: "all" });
    await f.controller.history.review();
    assert.deepEqual(f.controller.history.plan.snapshots.map(session => session.id), ["sesOld"]);
    const token = f.controller.history.plan.token;
    await f.controller.preferences({ retentionDays: 7 });
    await assert.rejects(f.controller.history.remove(token), /Retention changed/);
    assert.ok(!f.calls.some(([name]) => name === "remove"));
});
test("archive and restore touch only the selected Ask archive flag and verify readback", async t => {
    const f = await fixture(t);
    addAsk(f, "sesArchive");
    await f.controller.history.archive("sesArchive", true);
    assert.ok(f.store.get("sesArchive").time.archived);
    await f.controller.history.archive("sesArchive", false);
    assert.equal(f.store.get("sesArchive").time.archived, undefined);
    assert.deepEqual(f.calls.filter(([name]) => name === "update").map(([, input]) => input),
        [{ sessionID: "sesArchive", archived: true }, { sessionID: "sesArchive", archived: false }]);
    assert.ok(!f.calls.some(([name]) => name === "remove" || name === "prompt"));
});
test("an ambiguous history deletion is never retried or claimed successful", async t => {
    const f = await fixture(t);
    addAsk(f, "sesAmbiguous");
    await f.controller.history.list({ reset: true });
    await f.controller.history.review("sesAmbiguous");
    let attempts = 0;
    f.client.session.remove = async () => { attempts++; throw new Error("DO_NOT_EMIT secret"); };
    await assert.rejects(f.controller.history.remove(f.controller.history.plan.token));
    assert.equal(attempts, 1);
    assert.equal(f.controller.history.plan, null);
    assert.ok(f.controller.history.items.some(item => item.id === "sesAmbiguous"));
});
test("history pagination remains scoped and repeated cursors cannot broaden deletion", async t => {
    const f = await fixture(t);
    const first = addAsk(f, "sesPageOne");
    const second = addAsk(f, "sesPageTwo");
    f.client.session.list = async input => input.cursor
        ? { data: [second, f.store.get("sesTest")], cursor: {} }
        : { data: [first], cursor: { next: "opaque-next" } };
    await f.controller.history.list({ reset: true });
    await f.controller.history.list();
    assert.deepEqual(f.controller.history.items.map(item => item.id), [first.id, second.id]);
    assert.ok(!f.controller.history.items.some(item => item.id === "sesTest"));
    f.client.session.list = async () => ({ data: [first], cursor: { next: "repeated" } });
    await f.controller.history.list({ reset: true });
    await assert.rejects(f.controller.history.list(), /invalid history cursor/);
    assert.ok(!f.calls.some(([name]) => name === "remove"));
});
test("activity or children appearing after review block deletion before the native recursive API", async t => {
    const f = await fixture(t);
    const ask = addAsk(f, "sesChangedActivity");
    await f.controller.history.list({ reset: true });
    await f.controller.history.review(ask.id);
    f.client.session.active = async () => ({ [ask.id]: {} });
    await assert.rejects(f.controller.history.remove(f.controller.history.plan.token), /running/);
    f.client.session.active = async () => ({});
    await f.controller.history.review(ask.id);
    f.store.set("sesLateChild", { ...f.store.get("sesTest"), id: "sesLateChild", parentID: ask.id });
    await assert.rejects(f.controller.history.remove(f.controller.history.plan.token), /child sessions/);
    assert.ok(!f.calls.some(([name]) => name === "remove"));
});
test("partial cleanup failure refreshes actual remaining history and never retries a deletion", async t => {
    const f = await fixture(t);
    addAsk(f, "sesOldOne", 60);
    addAsk(f, "sesOldTwo", 60);
    await f.controller.preferences({ retentionDays: 30 });
    await f.controller.history.list({ reset: true });
    await f.controller.history.review();
    const remove = f.client.session.remove;
    let attempts = 0;
    f.client.session.remove = async request => {
        if (++attempts === 2) throw new Error("Ambiguous network failure");
        return remove(request);
    };
    await assert.rejects(f.controller.history.remove(f.controller.history.plan.token));
    assert.equal(attempts, 2);
    assert.equal(f.controller.history.plan, null);
    assert.ok(!f.controller.history.items.some(item => item.id === "sesOldOne"));
    assert.ok(f.controller.history.items.some(item => item.id === "sesOldTwo"));
    assert.ok(f.store.has("sesTest"));
});
test("opening AI only reads catalog; credentials and model settings never reach QML", async t => {
    const f = await fixture(t);
    await f.controller.init();
    assert.ok(!f.calls.some(([name]) => ["generate", "create", "prompt", "interrupt"].includes(name)));
    assert.equal(f.calls[0][1], false, "Init must not start a server");
    assert.ok(!JSON.stringify(f.events).includes("DO_NOT_EMIT"));
    const catalog = f.events.find(([kind]) => kind === "catalog")[1];
    assert.equal(catalog.sessions[0].status, "Needs attention");
    assert.equal(catalog.models[0].providerID, "fixture");
});
test("catalog failures preserve the last read-only snapshot and expose sanitized recovery", async t => {
    const f = await fixture(t);
    await f.controller.init();
    const checkedAt = f.controller.catalog.checkedAt;
    f.client.model.list = async () => { throw Object.assign(new Error("DO_NOT_EMIT token URL prompt"), { status: 401 }); };
    await f.controller.refresh();
    const catalog = f.events.filter(([kind]) => kind === "catalog").at(-1)[1];
    assert.equal(catalog.connected, false);
    assert.equal(catalog.stale, true);
    assert.equal(catalog.checkedAt, checkedAt);
    assert.equal(catalog.models[0].id, model.id);
    assert.equal(catalog.issue.code, "service-auth");
    assert.equal(catalog.issue.recovery, "refresh");
    assert.ok(!JSON.stringify(f.events).includes("DO_NOT_EMIT"));
    assert.ok(!f.calls.some(([name]) => name === "prompt"));
});
test("concurrent catalog refreshes coalesce without starting the service or replaying a prompt", async t => {
    const f = await fixture(t);
    const list = f.client.model.list;
    let release, reads = 0;
    f.client.model.list = () => {
        reads++;
        return new Promise(resolve => { release = async () => resolve(await list()); });
    };
    const first = f.controller.refresh();
    const second = f.controller.refresh();
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(reads, 1);
    await release();
    await Promise.all([first, second]);
    assert.deepEqual(f.calls.filter(([name]) => name === "connect"), [["connect", false]]);
    assert.ok(!f.calls.some(([name]) => name === "prompt"));
});
test("public failures use authored recovery messages rather than raw provider data", () => {
    const cases = [
        [{ name: "TimeoutError" }, "timeout"], [{ status: 429 }, "rate-limit"],
        [{ status: 403 }, "service-auth"], [{ name: "InvalidRequestError" }, "invalid-request"],
        [{ name: "ProviderAuthError" }, "provider-auth"], [{ name: "OtherError" }, "unavailable"]
    ];
    for (const [fields, code] of cases) {
        const result = publicError(Object.assign(new Error("DO_NOT_EMIT secret prompt"), fields));
        assert.equal(result.code, code);
        assert.ok(result.recovery);
        assert.ok(!JSON.stringify(result).includes("DO_NOT_EMIT"));
    }
    assert.equal(publicError(new AIError("runtime-missing", "Review AI setup.", "setup")).recovery, "setup");
});
test("the real bridge exposes missing runtime, offline, auth and compatibility recovery without secrets", async t => {
    for (const [mode, code, recovery] of [
        ["missing", "runtime-missing", "setup"], ["offline", "service-offline", "start"],
        ["auth", "service-auth", "refresh"], ["version", "incompatible", "setup"]
    ]) {
        const dir = await mkdtemp(path.join(tmpdir(), "atelier-bridge-test-"));
        t.after(() => rm(dir, { recursive: true, force: true }));
        const runtime = path.join(dir, "data/atelier/ai-runtime");
        if (mode !== "missing") {
            await mkdir(runtime, { recursive: true });
            await writeFile(path.join(runtime, "client.mjs"), `
export const Service = {
    discover: async () => (${mode === "offline" ? "null" : '{ url: "http://127.0.0.1:12345" }'}),
    ensure: async () => { throw new Error("DO_NOT_EMIT: must not start implicitly"); },
    headers: () => ({ authorization: "DO_NOT_EMIT secret" })
};
export const OpenCode = { make: () => ({ server: { info: async () => {
    ${mode === "auth" ? 'throw Object.assign(new Error("DO_NOT_EMIT provider payload"), { status: 401 });'
                      : 'return { version: "2.9.0" };'}
} } }) };
`);
        }
        const child = spawn(process.execPath, [new URL("../quickshell/.config/quickshell/atelier/ai_bridge.mjs", import.meta.url).pathname], {
            env: { PATH: process.env.PATH, HOME: dir, XDG_DATA_HOME: path.join(dir, "data"),
                   XDG_STATE_HOME: path.join(dir, "state"), XDG_CONFIG_HOME: path.join(dir, "config") },
            stdio: ["pipe", "pipe", "pipe"]
        });
        t.after(() => child.kill());
        const events = [];
        let stderr = "";
        child.stderr.on("data", data => { stderr += data; });
        child.stdin.write(JSON.stringify({ action: "init", requestId: 1 }) + "\n");
        for await (const line of createInterface({ input: child.stdout })) {
            const event = JSON.parse(line);
            events.push(event);
            if (event.type === "result" && event.data.requestId === 1) break;
        }
        child.stdin.end();
        const catalog = events.find(event => event.type === "catalog").data;
        assert.equal(catalog.connected, false, mode);
        assert.equal(catalog.issue.code, code, mode);
        assert.equal(catalog.issue.recovery, recovery, mode);
        assert.ok(!JSON.stringify(events).includes("DO_NOT_EMIT"), mode);
        assert.ok(!stderr.includes("DO_NOT_EMIT"), mode);
    }
});
test("Ask and followups persist in one web-capable OpenCode session, not a duplicate database", async t => {
    const f = await fixture(t);
    await f.controller.refresh();
    await f.controller.ask({ prompt: "First question", model });
    await f.controller.ask({ prompt: "Follow up", model });
    const calls = f.calls.filter(([name]) => name === "prompt");
    assert.equal(calls.length, 2);
    assert.equal(calls[0][1].text, "First question");
    assert.equal(calls[1][1].text, "Follow up");
    assert.equal(calls[0][1].sessionID, calls[1][1].sessionID);
    assert.equal(calls[0][1].delivery, "queue");
    const create = f.calls.find(([name]) => name === "create")[1];
    assert.equal(create.location.directory, path.join(f.dir, "ask"));
    assert.equal(create.agent, "atelier-ask");
    assert.deepEqual(create.permissions, ASK_PERMISSIONS);
    assert.equal(create.metadata["atelier-kind"], "ask");
    assert.equal(f.controller.chat.messages.length, 4);
    await assert.rejects(f.controller.ask({ prompt: "Secret", model: { id: "missing", providerID: "fixture" } }), /no longer available/);
});
test("double submissions are blocked even while discovering the service", async t => {
    const f = await fixture(t);
    f.controller.models = [model];
    let resolve;
    f.controller.connect = () => new Promise(r => {
        resolve = client => { f.controller.connect = async () => client; r(client); };
    });
    const first = f.controller.ask({ prompt: "Only once", model });
    await assert.rejects(f.controller.ask({ prompt: "Duplicate", model }), /already running/);
    resolve(f.client);
    await first;
    assert.equal(f.calls.filter(([name]) => name === "prompt").length, 1);
});
test("Ask permits web tools by default without a separate research mode or browser handoff", async t => {
    const f = await fixture(t);
    await f.controller.refresh();
    await f.controller.ask({ prompt: "Short research question", model });
    const create = f.calls.find(([name]) => name === "create")[1];
    assert.equal(create.agent, "atelier-ask");
    assert.deepEqual(create.permissions, ASK_PERMISSIONS);
    assert.ok(!Object.hasOwn(create.metadata, "atelier-research"));
    assert.ok(ASK_PERMISSIONS.some(r => r.action === "websearch" && r.effect === "allow"));
    assert.ok(ASK_PERMISSIONS.filter(r => r.effect === "allow").every(r => ["websearch", "webfetch"].includes(r.action)));
    assert.deepEqual(f.spawns, []);
    assert.deepEqual(f.copies, []);
    await assert.rejects(f.controller.handle({ action: "browser", prompt: "No handoff" }), /Unknown AI action/);
});
test("allowWeb persists and applies to new and existing Ask turns without changing Work permissions", async t => {
    const f = await fixture(t);
    await f.controller.init();
    assert.equal(f.controller.prefs.allowWeb, true);
    await f.controller.preferences({ model, allowWeb: false });
    assert.equal(JSON.parse(await readFile(path.join(f.dir, "ai-settings.json"))).allowWeb, false);
    await f.controller.ask({ prompt: "No web please", model });
    const id = f.controller.chat.id;
    assert.deepEqual(f.store.get(id).permissions, NO_TOOLS_PERMISSIONS);
    await f.controller.preferences({ model, allowWeb: true });
    await f.controller.ask({ prompt: "Now web is allowed when needed", model });
    assert.deepEqual(f.store.get(id).permissions, ASK_PERMISSIONS);
    const prompts = f.calls.filter(([name]) => name === "prompt").length;
    await f.controller.preferences({ model, allowWeb: false });
    await f.controller.handle({ action: "load", id });
    assert.deepEqual(f.store.get(id).permissions, NO_TOOLS_PERMISSIONS);
    assert.equal(f.calls.filter(([name]) => name === "prompt").length, prompts, "Changing policy does not replay a question");
    assert.ok(!f.calls.some(([name, value]) => name === "update" && value.sessionID === "sesTest"));
    await assert.rejects(f.controller.preferences({ model, allowWeb: "false" }), /enabled or disabled/);
});
test("known legacy profiles are backed up and legacy research conversations become ordinary Ask", async t => {
    const f = await fixture(t);
    await mkdir(f.controller.askDirectory, { recursive: true });
    await writeFile(path.join(f.controller.askDirectory, "opencode.json"), JSON.stringify(LEGACY_ASK_PROFILE));
    f.store.set("sesLegacy", { id: "sesLegacy", model, agent: "atelier-research", permissions: ASK_PERMISSIONS,
        location: { directory: f.controller.askDirectory }, metadata: { "atelier-kind": "ask", "atelier-research": true, custom: "preserved" } });
    await f.controller.handle({ action: "load", id: "sesLegacy" });
    assert.deepEqual(JSON.parse(await readFile(path.join(f.controller.askDirectory, "opencode.json"))), ASK_PROFILE);
    const backups = (await readdir(f.controller.askDirectory)).filter(n => n.includes(".pre-unified-ask-"));
    assert.equal(backups.length, 1);
    assert.deepEqual(JSON.parse(await readFile(path.join(f.controller.askDirectory, backups[0]))), LEGACY_ASK_PROFILE);
    assert.equal(f.store.get("sesLegacy").agent, "atelier-ask");
    assert.deepEqual(f.store.get("sesLegacy").metadata, { "atelier-kind": "ask", custom: "preserved" });
    assert.ok(!f.calls.some(([name]) => name === "prompt"));
});
test("manual allowWeb edits are re-read before a question and malformed values fail without inference", async t => {
    const f = await fixture(t);
    await f.controller.init();
    const settings = path.join(f.dir, "ai-settings.json");
    await writeFile(settings, JSON.stringify({ model, allowWeb: false }));
    await f.controller.ask({ prompt: "Offline answer", model, allowWeb: true });
    assert.deepEqual(f.store.get(f.controller.chat.id).permissions, NO_TOOLS_PERMISSIONS);
    await writeFile(settings, JSON.stringify({ model, allowWeb: "false" }));
    const count = f.calls.filter(([name]) => name === "prompt").length;
    await assert.rejects(f.controller.ask({ prompt: "Do not send", model }), /allowWeb must be true or false/);
    assert.equal(f.calls.filter(([name]) => name === "prompt").length, count);
});
test("running legacy Ask sessions are not changed mid-turn", async t => {
    const f = await fixture(t);
    f.store.set("sesLegacy", { id: "sesLegacy", model, agent: "atelier-ask", permissions: NO_TOOLS_PERMISSIONS,
        location: { directory: f.controller.askDirectory }, metadata: { "atelier-kind": "ask" } });
    f.client.session.active = async () => ({ sesLegacy: { type: "running" } });
    await assert.rejects(f.controller.handle({ action: "load", id: "sesLegacy" }), /Wait for this Ask conversation/);
    assert.ok(!f.calls.some(([name]) => ["update", "switchAgent", "prompt"].includes(name)));
});
test("work creation and steering stay in OpenCode and do not elevate permissions", async t => {
    const f = await fixture(t);
    await f.controller.refresh();
    await f.controller.work({ action: "create", directory: f.dir, model });
    const create = f.calls.find(([name]) => name === "create")[1];
    assert.equal(create.location.directory, f.dir);
    assert.ok(!("permissions" in create));
    assert.ok(!f.calls.some(([name]) => name === "prompt"), "Creation must not start agent execution");
    await f.controller.work({ action: "prompt", id: "sesTest", prompt: "Continue safely" });
    const prompt = f.calls.find(([name]) => name === "prompt")[1];
    assert.equal(prompt.sessionID, "sesTest");
    assert.equal(prompt.delivery, "steer");
    assert.match(prompt.id, /^msg_/);
    await f.controller.work({ action: "interrupt", id: "sesTest" });
    assert.deepEqual(f.calls.find(([name]) => name === "interrupt")[1], { sessionID: "sesTest", resume: false });
    await f.controller.work({ action: "open", id: "sesTest" });
    assert.deepEqual(f.spawns.at(-1), ["ghostty", "-e", "opencode", "--session", "sesTest", f.dir]);
    assert.ok(!f.spawns.flat().includes("--auto"));
});
test("preferences and neutral profile are private; chat history stays in OpenCode and is reloadable", async t => {
    const f = await fixture(t);
    await f.controller.refresh();
    await f.controller.preferences({ model });
    assert.equal((await stat(path.join(f.dir, "ai-settings.json"))).mode & 0o777, 0o600);
    await f.controller.ask({ prompt: "Remember this answer", model });
    await assert.rejects(readFile(path.join(f.dir, "ask-chats.json")), /ENOENT/);
    assert.equal((await stat(path.join(f.dir, "ask/opencode.json"))).mode & 0o777, 0o600);
    assert.deepEqual(JSON.parse(await readFile(path.join(f.dir, "ask/opencode.json"))), ASK_PROFILE);
    const id = f.controller.chat.id;
    f.controller.newChat();
    await f.controller.handle({ action: "load", id });
    assert.equal(f.controller.chat.messages[0].text, "Remember this answer");
    const catalog = f.events.filter(([kind]) => kind === "catalog").at(-1)[1];
    assert.equal(catalog.asks.length, 1);
    assert.equal(catalog.sessions.length, 1, "Ask history is not mixed into Work");
    f.store.get(id).permissions = [{ action: "*", resource: "*", effect: "allow" }];
    await assert.rejects(f.controller.handle({ action: "load", id }), /permissions changed/);
});
test("failure does not resubmit inference or leak provider error text", async t => {
    const f = await fixture(t);
    await f.controller.refresh();
    let count = 0;
    f.client.session.prompt = async () => { count++; throw new Error("DO_NOT_EMIT"); };
    await assert.rejects(f.controller.ask({ prompt: "Question", model }), error => {
        assert.ok(!error.message.includes("DO_NOT_EMIT"));
        return /failed|unknown/.test(error.message);
    });
    assert.equal(count, 1);
    assert.ok(!JSON.stringify(f.events).includes("DO_NOT_EMIT"));
    assert.equal(f.controller.askPending, null);
});
test("Ask API validation errors are surfaced as failures without exposing raw details", async t => {
    const f = await fixture(t);
    await f.controller.refresh();
    let count = 0;
    f.client.session.prompt = async () => {
        count++;
        throw Object.assign(new Error("DO_NOT_EMIT"), { name: "InvalidRequestError" });
    };
    await assert.rejects(f.controller.ask({ prompt: "Question", model }), error =>
        /rejected.*InvalidRequestError/.test(error.message) && !error.message.includes("DO_NOT_EMIT"));
    assert.equal(count, 1);
    assert.equal(f.controller.askPending, null);
});
test("Ask profile changes are preserved rather than overwritten", async t => {
    const f = await fixture(t);
    await f.controller.refresh();
    await f.controller.ensureAskProfile();
    const file = path.join(f.dir, "ask/opencode.json");
    await writeFile(file, '{"local":"keep this"}');
    await assert.rejects(f.controller.ask({ prompt: "Question", model }), /local changes/);
    assert.equal(await readFile(file, "utf8"), '{"local":"keep this"}');
    assert.ok(!f.calls.some(([name]) => name === "prompt"));
});
test("interrupting Ask addresses only its own native session and does not resume queued input", async t => {
    const f = await fixture(t);
    await f.controller.refresh();
    let waiting;
    const ready = new Promise(resolve => { waiting = resolve; });
    f.client.experimental.session.wait = async (input, { signal }) => new Promise((resolve, reject) => {
        waiting();
        signal.addEventListener("abort", () => reject(new Error("interrupted")), { once: true });
    });
    const request = f.controller.ask({ prompt: "Wait for cancellation", model });
    await ready;
    const own = f.controller.askSessionID;
    await f.controller.cancelAsk();
    await request;
    assert.deepEqual(f.calls.find(([name]) => name === "interrupt")[1], { sessionID: own, resume: false });
    assert.notEqual(own, "sesTest");
    assert.equal(f.calls.filter(([name]) => name === "prompt").length, 1);
    assert.equal(f.controller.askPending, null);
});

test("pinned native client matches the HTTP contract without live credentials or models", async t => {
    let OpenCode;
    try {
        const runtime = process.env.ATELIER_AI_CLIENT || path.join(process.env.XDG_DATA_HOME || path.join(homedir(), ".local/share"), "atelier/ai-runtime/client.mjs");
        ({ OpenCode } = await import(pathToFileURL(runtime).href));
    } catch (error) {
        if (error.code === "ERR_MODULE_NOT_FOUND" && error.url?.endsWith("/ai-runtime/client.mjs")) {
            t.skip("Optional native client runtime is not installed"); return;
        }
        throw error;
    }
    const seen = [];
    const server = http.createServer(async (req, res) => {
        let body = "";
        for await (const part of req) body += part;
        seen.push({ method: req.method, url: req.url, body: body ? JSON.parse(body) : null, auth: req.headers.authorization });
        res.setHeader("Content-Type", "application/json");
        if (req.url === "/api/info") res.end(JSON.stringify({ version: "2.4.1", pid: 1, urls: [], paths: { tmp: "/tmp" } }));
        else if (req.url === "/api/session" && req.method === "POST")
            res.end(JSON.stringify({ data: { id: "sesNative", location: { directory: "/fixture" } } }));
        else if (req.url === "/api/session/sesNative/prompt") res.end(JSON.stringify({ data: { id: "msg_fixture" } }));
        else if ((req.url === "/api/session/sesNative" && req.method === "PATCH")
                || req.url === "/api/session/sesNative/agent") { res.statusCode = 204; res.end(); }
        else if (req.url.startsWith("/api/session/sesNative/interrupt")) res.end(JSON.stringify({ interrupted: true }));
        else if (req.url === "/api/experimental/session/sesNative/wait") { res.statusCode = 204; res.end(); }
        else if (req.url.startsWith("/api/session/sesNative/message")) res.end(JSON.stringify({ data: [], cursor: {} }));
        else { res.statusCode = 404; res.end("{}"); }
    });
    await new Promise(resolve => server.listen(0, "127.0.0.1", resolve));
    t.after(() => { server.closeAllConnections(); server.close(); });
    const client = OpenCode.make({ baseUrl: "http://127.0.0.1:" + server.address().port,
        headers: { authorization: "Bearer FIXTURE_ONLY" } });
    assert.equal((await client.server.info()).version, "2.4.1");
    assert.equal((await client.session.create({ location: { directory: "/fixture" }, model })).id, "sesNative");
    await client.session.prompt({ sessionID: "sesNative", text: "Fixture work", id: "msg_fixture", delivery: "steer" });
    await client.session.update({ sessionID: "sesNative", permissions: ASK_PERMISSIONS, metadata: { "atelier-kind": "ask" } });
    await client.session.switchAgent({ sessionID: "sesNative", agent: "atelier-ask" });
    await client.experimental.session.wait({ sessionID: "sesNative" });
    assert.deepEqual((await client.message.list({ sessionID: "sesNative", order: "desc", limit: 100 })).data, []);
    assert.equal((await client.session.interrupt({ sessionID: "sesNative", resume: false })).interrupted, true);
    assert.ok(seen.every(r => r.auth === "Bearer FIXTURE_ONLY"));
    assert.deepEqual(seen.find(r => r.url === "/api/session/sesNative/prompt").body, { text: "Fixture work", id: "msg_fixture", delivery: "steer" });
    assert.deepEqual(seen.find(r => r.url === "/api/session/sesNative" && r.method === "PATCH").body,
        { permissions: ASK_PERMISSIONS, metadata: { "atelier-kind": "ask" } });
});
