import QtQuick
import Quickshell.Io

QtObject {
    id: root
    required property var shell
    property bool started: false
    property bool initialized: false
    property bool connected: false
    property bool refreshing: false
    property bool stale: false
    property string connectionState: "idle"
    property string liveState: "idle"
    property string lastSynced: ""
    property var connectionIssue: null
    property var actionIssue: null
    property string messageKind: "info"
    property string mode: "ask"
    property string draft: ""
    property string workDraft: ""
    property string filter: ""
    property var selectedModel: null
    property var defaultModel: null
    property var preferredModel: null
    property bool allowWeb: true
    property bool settingsAllowWeb: true
    property int retentionDays: 0
    property int settingsRetentionDays: 0
    property var history: ({ items: [], more: false, limited: false, filter: "active", checkedAt: "" })
    property var historyPlan: null
    property bool historyBusy: false
    property int historyRequest: 0
    property bool refreshHistory: false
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
    property int refreshRequest: 0
    property int loadRequest: 0
    property int cancelRequest: 0
    property var pendingRequests: ({})
    property string restoreChatID: ""
    property string disconnectReason: ""
    signal workFinished(string action, bool ok)
    property bool pendingSubmit: false
    property var pendingLaunch: null
    property string pendingWorkDraft: ""
    property string pendingAskDraft: ""
    readonly property var activeModel: selectedModel || defaultModel
    readonly property bool modelAvailable: !!activeModel && models.some(m =>
        m.id === activeModel.id && m.providerID === activeModel.providerID)
    readonly property bool canAsk: started && initialized && connected && !refreshing
        && !loadRequest && !restoreChatID && !historyBusy && modelAvailable
    readonly property bool canWork: started && initialized && connected && !refreshing && !historyBusy
    readonly property string statusLabel: !started ? "AI bridge offline" : refreshing ? "Checking OpenCode…"
        : !initialized ? "AI settings unavailable" : !connected ? "OpenCode unavailable"
        : !models.length ? "No models available" : "OpenCode connected"
    readonly property string askBlocker: !started ? "Reconnect the AI bridge before sending."
        : !initialized ? "Refresh to load AI settings before sending."
        : refreshing ? "Checking the service. Your draft is kept."
        : historyBusy ? "Wait for the history action. Your draft is kept."
        : !connected ? "Start or refresh OpenCode before asking. No question was queued."
        : restoreChatID || loadRequest ? "Loading the conversation. Start a new conversation if it cannot be restored."
        : !modelAvailable ? (chat.id ? "This conversation's model is unavailable. Start a new conversation to choose another."
            : "Choose an available model, or connect a provider in Settings.") : ""
    readonly property string targetLabel: (selectedModel ? "OpenCode   " + selectedModel.providerID + " / " + (selectedModel.name || selectedModel.id)
        : defaultModel ? "OpenCode default   " + defaultModel.providerID + " / " + (defaultModel.name || defaultModel.id) : "OpenCode default (start or refresh to discover)")
        + (allowWeb ? "   Web access when needed" : "   Web access disabled")
    function begin() { if (!worker.running) { disconnectReason = ""; worker.running = true; } }
    function refresh(reloadHistory) {
        if (reloadHistory !== false && mode === "history") refreshHistory = true;
        if (!started) { begin(); return; }
        if (refreshing) return;
        refreshing = true; connectionState = "checking";
        refreshRequest = send(initialized ? "refresh" : "init");
    }
    function startService() {
        if (!started || refreshing) return;
        refreshing = true; connectionState = "checking";
        refreshHistory = mode === "history";
        refreshRequest = send("start");
    }
    function newQuestion() {
        if (askBusy || historyBusy || loadRequest || !connected) return;
        pendingSubmit = false; pendingLaunch = null; restoreChatID = "";
        send("new"); // Keep an unsent draft. This only changes the conversation.
    }
    function openHistory() {
        if (!canWork) { refreshHistory = true; refresh(); return; }
        historyAction("history-list", { reset: true, filter: history.filter });
    }
    function historyAction(action, extra) {
        if (historyBusy || !canWork) return;
        if (action !== "history-list" && (askBusy || workBusy || loadRequest || restoreChatID)) {
            message = "Finish the current AI action before changing history."; messageKind = "error"; return;
        }
        actionIssue = null; message = ""; messageKind = "info";
        historyBusy = true; historyRequest = send(action, extra);
        if (!historyRequest) historyBusy = false;
    }
    function cancelHistoryPlan() {
        if (historyBusy || !historyPlan) return;
        historyPlan = null;
        if (started) send("history-cancel");
    }
    function interruptAsk() {
        if (askBusy && connected && !cancelRequest) send("cancel");
    }
    function failConnection(reason) {
        if (!draft && pendingAskDraft) draft = pendingAskDraft;
        pendingAskDraft = ""; pendingWorkDraft = "";
        pendingSubmit = false; pendingLaunch = null;
        started = false; initialized = false; connected = false;
        refreshing = false; stale = !!lastSynced; connectionState = "offline"; liveState = "idle";
        askBusy = false; workBusy = false;
        askRequest = 0; workRequest = 0; refreshRequest = 0; loadRequest = 0; cancelRequest = 0;
        historyBusy = false; historyRequest = 0; historyPlan = null; refreshHistory = false;
        pendingRequests = {};
        message = reason; messageKind = "error";
        actionIssue = { code: "bridge-offline", recovery: "refresh", message: reason };
    }
    function send(action, extra) {
        if (!started) { message = "AI bridge is starting or unavailable. No action was queued."; return 0; }
        if (action === "load" && (askBusy || loadRequest)) return 0;
        if (action === "cancel" && cancelRequest) return 0;
        const id = ++sequence;
        if (action !== "visible") pendingRequests[id] = { action: action };
        if (action === "load") loadRequest = id;
        if (action === "cancel") cancelRequest = id;
        worker.write(JSON.stringify(Object.assign({ action: action, requestId: id }, extra || {})) + "\n");
        return id;
    }
    function prepare(tab, value, query, submit, model) {
        mode = tab; filter = query || "";
        if (value) draft = value;
        if (model) selectedModel = model;
        if (!actionIssue) message = "";
        pendingSubmit = !!submit && !!draft.trim();
        pendingLaunch = pendingSubmit ? { draft: draft, model: model || selectedModel,
            usePreferences: !initialized && !model } : null;
        begin();
        if (initialized && pendingSubmit) submitPrepared();
        if (started) send("visible", { visible: true });
    }
    function visibility(visible) {
        if (!visible) {
            pendingSubmit = false; pendingLaunch = null;
            cancelHistoryPlan();
        }
        if (started) send("visible", { visible: visible });
    }
    function submitPrepared() {
        if (!pendingSubmit || !pendingLaunch || shell.panel !== "ai" || refreshing || !initialized) return;
        const request = pendingLaunch;
        pendingSubmit = false; pendingLaunch = null;
        restoreChatID = ""; selectedModel = request.usePreferences ? preferredModel : request.model; draft = request.draft;
        submitAsk(true);
    }
    function submitAsk(fresh) {
        if (askBusy || !draft.trim()) return;
        if (!canAsk) { message = askBlocker; messageKind = "error"; return; }
        message = ""; actionIssue = null; messageKind = "info"; askBusy = true;
        pendingAskDraft = draft;
        askRequest = send("ask", { prompt: draft, model: selectedModel, fresh: fresh === true });
        if (askRequest) draft = "";
        else askBusy = false;
    }
    function work(action, extra) {
        if (workBusy) return;
        if (!canWork) { message = "Refresh the OpenCode connection first. No work action was queued."; messageKind = "error"; return; }
        workBusy = true; message = ""; actionIssue = null; messageKind = "info";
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
                retentionDays = data.retentionDays || 0;
                settingsRetentionDays = retentionDays;
                if (!initialized) {
                    selectedModel = data.model;
                    initialized = true;
                }
                break;
            case "catalog":
                if (!data || !["models", "providers", "projects", "sessions"].every(key => Array.isArray(data[key])))
                    throw new Error("Invalid catalog");
                connected = data.connected === true; models = data.models; providers = data.providers;
                defaultModel = data.defaultModel; asks = data.asks || [];
                projects = data.projects; sessions = data.sessions;
                moreSessions = !!data.more; attentionComplete = data.attentionComplete !== false;
                stale = !!data.stale; lastSynced = data.checkedAt || lastSynced;
                connectionState = connected ? "ready" : "offline";
                connectionIssue = data.issue || (!connected ? { code: "unavailable", recovery: "start", message: data.message } : null);
                if (selectedSession) selectedSession = sessions.find(s => s.id === selectedSession.id) || selectedSession;
                if (!connected) { pendingSubmit = false; pendingLaunch = null; }
                if (data.message && !actionIssue) { message = data.message; messageKind = "error"; }
                else if (connected && !actionIssue) { message = ""; messageKind = "info"; }
                break;
            case "chat":
                if (!data || !Array.isArray(data.messages)) throw new Error("Invalid conversation");
                if (!data.id && restoreChatID) break;
                chat = data;
                selectedModel = data.model || preferredModel;
                break;
            case "selected-session": selectedSession = data; break;
            case "ask-history":
                if (!data || !Array.isArray(data.items)) throw new Error("Invalid history");
                history = data;
                break;
            case "ask-history-plan":
                if (data && (shell.panel !== "ai" || mode !== "history")) {
                    historyPlan = null; send("history-cancel");
                } else historyPlan = data;
                break;
            case "connection": connectionState = data.state; break;
            case "live-status": liveState = data.state; break;
            case "notice": message = data.message; messageKind = data.level || "info"; break;
            case "ask-busy": if (data.busy || !askRequest) askBusy = data.busy; break;
            case "work-busy": if (data.busy || !workRequest) workBusy = data.busy; break;
            case "result":
                const pending = pendingRequests[data.requestId];
                if (!pending || pending.action !== data.action) break;
                delete pendingRequests[data.requestId];
                if (data.requestId === askRequest) {
                    askBusy = false; askRequest = 0;
                    if (!data.ok && !draft) draft = pendingAskDraft;
                    pendingAskDraft = "";
                }
                if (data.requestId === workRequest) {
                    workBusy = false; workRequest = 0;
                    if (data.ok && data.action === "prompt" && workDraft === pendingWorkDraft) workDraft = "";
                    pendingWorkDraft = "";
                    workFinished(data.action, !!data.ok);
                }
                if (data.requestId === loadRequest) {
                    loadRequest = 0;
                    if (data.ok) restoreChatID = "";
                }
                if (data.requestId === cancelRequest) cancelRequest = 0;
                if (data.requestId === historyRequest) {
                    historyBusy = false; historyRequest = 0;
                    if (!data.ok) historyPlan = null;
                }
                if (data.ok && data.action === "new") {
                    actionIssue = null; message = "New conversation ready. Your draft was kept."; messageKind = "info";
                }
                if (data.requestId === refreshRequest) {
                    refreshing = false; refreshRequest = 0;
                    if (data.ok && connected) {
                        if (actionIssue && actionIssue.code === "bridge-offline") {
                            actionIssue = null; message = "Reconnected. No question or work action was resubmitted."; messageKind = "info";
                        }
                        if (pendingSubmit) Qt.callLater(root.submitPrepared);
                        else if (!askBusy && (restoreChatID || mode === "ask" && chat.id))
                            send("load", { id: restoreChatID || chat.id });
                        if (mode === "history" && (refreshHistory || !history.checkedAt) && !historyBusy) {
                            refreshHistory = false;
                            historyAction("history-list", { reset: true, filter: history.filter });
                        }
                    } else { pendingSubmit = false; pendingLaunch = null; }
                }
                if (!data.ok) {
                    pendingSubmit = false; pendingLaunch = null;
                    message = data.message; messageKind = "error";
                    actionIssue = data.issue || { code: "action-failed", recovery: "refresh", message: data.message };
                }
                break;
            }
        } catch (error) {
            disconnectReason = "Invalid AI response. Drafts were kept. Reconnect to inspect the session; no prompt was retried.";
            failConnection(disconnectReason); worker.running = false;
        }
    }
    property Process worker: Process {
        command: ["node", Qt.resolvedUrl("ai_bridge.mjs").toString().replace("file://", "")]
        stdinEnabled: true
        onStarted: {
            root.started = true; root.refreshing = true; root.connectionState = "checking";
            root.restoreChatID = root.chat.id || "";
            root.refreshHistory = root.mode === "history";
            root.refreshRequest = root.send("init");
            root.send("visible", { visible: root.shell.panel === "ai" });
        }
        stdout: SplitParser { onRead: line => root.receive(line) }
        stderr: SplitParser { onRead: root.message = "AI bridge encountered an error. No request was retried." }
        onExited: {
            root.failConnection(root.disconnectReason || "AI bridge stopped. Drafts were kept. Refresh to reconnect; no request will be replayed. OpenCode work may still be running.");
        }
    }
    property Timer refreshTimer: Timer {
        interval: 15000; repeat: true
        running: root.started && root.shell.panel === "ai"
        onTriggered: if (!root.refreshing) root.refresh(false)
    }
    property Timer readWatchdog: Timer {
        interval: 45000
        running: root.refreshing || !!root.loadRequest
        onTriggered: {
            root.disconnectReason = "AI status timed out. Drafts were kept. Reconnect to inspect OpenCode; no action was replayed.";
            root.failConnection(root.disconnectReason); worker.running = false;
        }
    }
}
