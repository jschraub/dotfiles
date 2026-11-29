// Protocol fixture only. Never imports a provider/client or makes network requests.
import { createInterface } from "node:readline";
import { appendFileSync } from "node:fs";
const emit = (type, data) => process.stdout.write(JSON.stringify({ type, data }) + "\n");
const model = { id: "fixture", providerID: "fixture", name: "Fixture", label: "Fixture" };
let questions = 0;
for await (const line of createInterface({ input: process.stdin })) {
    const request = JSON.parse(line);
    if (process.env.ATELIER_FAKE_AI_RECORD)
        appendFileSync(process.env.ATELIER_FAKE_AI_RECORD, JSON.stringify(request) + "\n");
    if (request.action === "init") {
        emit("preferences", { model: null, allowWeb: true });
        emit("chat", { id: "", messages: [] });
        const offline = process.env.ATELIER_FAKE_AI_MODE === "offline";
        emit("catalog", { connected: !offline, models: offline ? [] : [model], defaultModel: offline ? null : model,
            message: offline ? "OpenCode unavailable. No question was submitted." : "",
            asks: [], sessions: [], projects: [], providers: [] });
    } else if (request.action === "ask") {
        questions++;
        if (process.env.ATELIER_FAKE_AI_MODE === "disconnect") process.exit(1);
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
