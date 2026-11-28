// Protocol fixture only. Never imports a provider/client or makes network requests.
import { createInterface } from "node:readline";
const emit = (type, data) => process.stdout.write(JSON.stringify({ type, data }) + "\n");
const model = { id: "fixture", providerID: "fixture", name: "Fixture", label: "Fixture" };
let questions = 0;
for await (const line of createInterface({ input: process.stdin })) {
    const request = JSON.parse(line);
    if (request.action === "init") {
        emit("preferences", { model: null, allowWeb: true });
        emit("chat", { id: "", messages: [] });
        emit("catalog", { connected: true, models: [model], defaultModel: model,
            asks: [], sessions: [], projects: [], providers: [] });
    } else if (request.action === "ask") {
        questions++;
        emit("ask-busy", { busy: true });
        emit("chat", { id: "sesFixture" + questions, model, messages: [
            { role: "user", text: request.prompt }, { role: "assistant", text: "Fixture reply" }
        ] });
        emit("ask-busy", { busy: false });
    }
    emit("result", { action: request.action, requestId: request.requestId, ok: true });
}
