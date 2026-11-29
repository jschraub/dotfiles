import test from "node:test";
import assert from "node:assert/strict";
import { pathToFileURL } from "node:url";
import path from "node:path";
import { setTimeout } from "node:timers/promises";
import { AIController } from "../quickshell/.config/quickshell/atelier/ai_core.mjs";

const { ATELIER_OPENCODE_URL: baseUrl, ATELIER_TEST_HOME: home } = process.env;
assert.ok(baseUrl?.startsWith("http://127.0.0.1:") && home, "Only run via the isolated Python harness");
const { OpenCode } = await import(pathToFileURL(process.env.ATELIER_AI_CLIENT).href);
const authorization = "Basic " + Buffer.from("opencode:" + process.env.OPENCODE_PASSWORD).toString("base64");
const client = OpenCode.make({ baseUrl, headers: {
    authorization, "x-opencode-directory": encodeURIComponent(path.join(home, "project"))
} });
const bounded = () => ({ signal: AbortSignal.timeout(10000) });

test("real server rejects the invalid message ID previously accepted by the HTTP fixture", async () => {
    assert.equal((await fetch(baseUrl + "/api/info")).status, 401, "Disposable server requires authentication");
    const info = await client.server.info(bounded());
    assert.match(info.version, /^2\.4\./);
    assert.deepEqual((await client.session.list({}, bounded())).data, [], "No real user sessions may be loaded");
    const sources = await client.config.get({ location: { directory: path.join(home, "project") } }, bounded());
    assert.ok(sources.filter(s => s.type === "document").every(s => s.path.startsWith(home + path.sep)),
        "Only temporary configuration may be loaded");
    const session = await client.session.create({ location: { directory: path.join(home, "project") } }, bounded());
    await assert.rejects(client.session.prompt({
        sessionID: session.id, id: "msgFixture", text: "Never execute", resume: false
    }, bounded()), error => error.name === "InvalidRequestError");
    assert.deepEqual((await client.message.list({ sessionID: session.id }, bounded())).data, []);
});

test("Atelier Ask and Work requests pass native validation and preserve one queued message each", async () => {
    const events = [], submitted = [];
    // The only substitution is the documented resume:false flag at the API boundary.
    // All controller-generated IDs and request fields go to the real native client
    // and server unchanged. No queued message can start inference or execute tools.
    const safeClient = {
        ...client,
        session: {
            ...client.session,
            prompt: async (request, options) => {
                submitted.push(structuredClone(request));
                return client.session.prompt({ ...request, resume: false }, options);
            }
        }
    };
    const controller = new AIController({
        connect: async () => safeClient, emit: (type, data) => events.push({ type, data }),
        spawn: () => assert.fail("Contract tests must never launch applications"),
        home, stateDir: path.join(home, "atelier")
    });
    await controller.init();
    const ready = () => controller.defaultModel && controller.models.some(m =>
        m.id === controller.defaultModel.id && m.providerID === controller.defaultModel.providerID);
    // Provider/model inventory initializes asynchronously even with a local config.
    // Only catalog reads are repeated. Prompt submission is never retried.
    for (let attempt = 0; !ready() && attempt < 50; attempt++) {
        await setTimeout(100);
        await controller.refresh();
    }
    assert.ok(events.some(e => e.type === "catalog" && e.data.connected), "Catalog must use the real server");
    assert.ok(ready(), JSON.stringify({
        models: controller.models.map(m => ({ id: m.id, providerID: m.providerID })),
        providers: events.find(e => e.type === "catalog").data.providers
    }));
    await controller.ask({ prompt: "Queued contract question. Never execute.", fresh: true });
    const askID = controller.chat.id;
    assert.ok(askID);
    assert.equal((await client.session.inbox.list({ sessionID: askID }, bounded())).length, 1);
    assert.deepEqual((await client.message.list({ sessionID: askID }, bounded())).data, []);
    await controller.work({ action: "create", directory: path.join(home, "project") });
    const workID = events.find(e => e.type === "selected-session").data.id;
    await controller.work({ action: "prompt", id: workID, prompt: "Queued contract work. Never execute." });
    assert.equal((await client.session.inbox.list({ sessionID: workID }, bounded())).length, 1);
    assert.deepEqual((await client.message.list({ sessionID: workID }, bounded())).data, []);
    assert.equal(submitted.length, 2, "No hidden resubmission");
    assert.equal(submitted[0].delivery, "queue");
    assert.equal(submitted[1].delivery, "steer");
    for (const request of submitted) assert.match(request.id, /^msg_/);
    const sessions = await client.session.list({}, bounded());
    for (const session of sessions.data) assert.equal(session.tokens.output, 0, "No model output is permitted");
});
