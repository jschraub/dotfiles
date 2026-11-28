import QtQuick
import Quickshell.Io

QtObject {
    id: root
    required property var shell
    property bool started: false
    property bool initialized: false
    property bool connected: false
    property string mode: "ask"
    property string draft: ""
    property string workDraft: ""
    property string filter: ""
    property var selectedModel: null
    property var defaultModel: null
    property var preferredModel: null
    property bool allowWeb: true
    property bool settingsAllowWeb: true
    property var selectedSession: null
    property var models: []
    property var providers: []
    property var projects: []
    property var sessions: []
    property var asks: []
    property var chat: ({ messages: [] })
    property bool askBusy: false
    property bool workBusy: false
    property string message: ""
    property bool moreSessions: false
    property bool attentionComplete: true
    property int sequence: 0
    property int askRequest: 0
    property int workRequest: 0
    property bool pendingSubmit: false
    property var pendingLaunch: null
    property string pendingWorkDraft: ""
    property string pendingAskDraft: ""
    readonly property string targetLabel: (selectedModel ? "OpenCode   " + selectedModel.providerID + " / " + (selectedModel.name || selectedModel.id)
        : defaultModel ? "OpenCode default   " + defaultModel.providerID + " / " + defaultModel.name : "OpenCode default (start or refresh to discover)")
        + (allowWeb ? "   Web access when needed" : "   Web access disabled")
    function begin() { if (!worker.running) worker.running = true; }
    function refresh() {
        send("refresh");
        if (mode === "ask" && chat.id && !askBusy) send("load", { id: chat.id });
    }
    function send(action, extra) {
        if (!started) { message = "AI bridge is starting or unavailable. No action was queued."; return 0; }
        const id = ++sequence;
        worker.write(JSON.stringify(Object.assign({ action: action, requestId: id }, extra || {})) + "\n");
        return id;
    }
    function prepare(tab, value, query, submit, model) {
        mode = tab; filter = query || "";
        if (value) draft = value;
        if (model) selectedModel = model;
        message = "";
        pendingSubmit = !!submit && !!draft.trim();
        pendingLaunch = pendingSubmit ? { draft: draft, model: model || selectedModel } : null;
        begin();
        if (initialized && pendingSubmit) submitPrepared();
        if (started) send("visible", { visible: true });
    }
    function visibility(visible) {
        if (!visible) { pendingSubmit = false; pendingLaunch = null; }
        if (started) send("visible", { visible: visible });
    }
    function submitPrepared() {
        if (!pendingSubmit || !pendingLaunch || shell.panel !== "ai") return;
        const request = pendingLaunch;
        pendingSubmit = false; pendingLaunch = null;
        selectedModel = request.model; draft = request.draft;
        submitAsk(true);
    }
    function submitAsk(fresh) {
        if (askBusy || !draft.trim()) return;
        if (!started) { message = "AI bridge unavailable. No question was queued."; return; }
        if (!initialized) { message = "AI settings are not ready. No question was queued."; return; }
        if (!connected) { message = "Start or refresh OpenCode before asking. No question was queued."; return; }
        message = ""; askBusy = true;
        pendingAskDraft = draft;
        askRequest = send("ask", { prompt: draft, model: selectedModel, fresh: fresh === true });
        if (askRequest) draft = "";
        else askBusy = false;
    }
    function work(action, extra) {
        if (workBusy) return;
        workBusy = true; message = "";
        pendingWorkDraft = action === "prompt" ? extra.prompt : "";
        workRequest = send(action, extra);
        if (!workRequest) workBusy = false;
    }
    function receive(line) {
        try {
            const event = JSON.parse(line), data = event.data;
            switch (event.type) {
            case "preferences":
                preferredModel = data.model;
                allowWeb = data.allowWeb !== false;
                settingsAllowWeb = allowWeb;
                if (!initialized) {
                    selectedModel = data.model;
                    initialized = true;
                }
                break;
            case "catalog":
                connected = data.connected; models = data.models; providers = data.providers;
                defaultModel = data.defaultModel; asks = data.asks || [];
                projects = data.projects; sessions = data.sessions;
                moreSessions = !!data.more; attentionComplete = data.attentionComplete !== false;
                if (selectedSession) selectedSession = sessions.find(s => s.id === selectedSession.id) || selectedSession;
                if (data.message) message = data.message;
                if (connected && pendingSubmit && shell.panel === "ai") Qt.callLater(root.submitPrepared);
                break;
            case "chat":
                chat = data;
                selectedModel = data.model || preferredModel;
                break;
            case "selected-session": selectedSession = data; break;
            case "notice": message = data.message; break;
            case "ask-busy": if (data.busy || !askRequest) askBusy = data.busy; break;
            case "work-busy": if (data.busy || !workRequest) workBusy = data.busy; break;
            case "result":
                if (data.requestId === askRequest) {
                    askBusy = false; askRequest = 0;
                    if (!data.ok && !draft) draft = pendingAskDraft;
                    pendingAskDraft = "";
                }
                if (data.requestId === workRequest) {
                    workBusy = false; workRequest = 0;
                    if (data.ok && data.action === "prompt" && workDraft === pendingWorkDraft) workDraft = "";
                }
                if (!data.ok) message = data.message;
                break;
            }
        } catch (error) { message = "Invalid AI response. No prompt was retried."; }
    }
    property Process worker: Process {
        command: ["node", Qt.resolvedUrl("ai_bridge.mjs").toString().replace("file://", "")]
        stdinEnabled: true
        onStarted: { root.started = true; root.send("init"); root.send("visible", { visible: root.shell.panel === "ai" }); }
        stdout: SplitParser { onRead: line => root.receive(line) }
        stderr: SplitParser { onRead: root.message = "AI bridge encountered an error. No request was retried." }
        onExited: {
            root.started = false; root.initialized = false; root.connected = false;
            root.askBusy = false; root.workBusy = false; root.pendingSubmit = false;
            if (!root.draft && root.pendingAskDraft) root.draft = root.pendingAskDraft;
            root.pendingAskDraft = "";
            root.message = "AI bridge stopped. OpenCode work continues. Reopen AI to reconnect; no request will be replayed.";
        }
    }
    property Timer refreshTimer: Timer {
        interval: 15000; repeat: true
        running: root.started && root.shell.panel === "ai" && root.mode === "work"
        onTriggered: root.send("refresh")
    }
}
