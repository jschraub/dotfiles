import QtQuick
import Quickshell
import Quickshell.Io

QtObject {
    id: root
    property bool started: false
    property bool available: false
    property bool busy: false
    property bool opened: false
    property bool terminalOpen: false
    property var status: ({})
    property var setupAudit: ({ available: false, can_apply: false })
    property string checkedAt: ""
    property string message: ""
    property int sequence: 0
    property int pending: 0
    function prepare() {
        opened = true;
        if (!worker.running) worker.running = true;
        else refresh();
    }
    function visibility(value) { opened = value; }
    function refresh() {
        if (!worker.running) { prepare(); return; }
        request("status");
    }
    function check() { request("check"); }
    function update() { request("update"); }
    function setup(action) { if (["setup-ai", "setup-thunar"].includes(action)) request(action); }
    function applySetup() { request("apply-setup"); }
    function configureSetup() { request("configure-setup"); }
    function request(action) {
        if (!started || busy || !["status", "check", "update", "setup-ai", "setup-thunar", "apply-setup", "configure-setup"].includes(action)) return;
        if (action !== "status" && (!available || terminalOpen || status.update_active)) return;
        if (action === "check" && !status.can_check) return;
        if (action === "update" && !status.can_update) return;
        if (action === "apply-setup" && !setupAudit.can_apply) return;
        if (action.startsWith("setup-") && (!status.can_update
                || !(status.setup_options || []).some(step => step.id === action && step.ready))) return;
        message = ""; busy = true; pending = ++sequence;
        worker.write(JSON.stringify({ action: action, requestId: pending }) + "\n");
    }
    function receive(line) {
        try {
            const reply = JSON.parse(line);
            if (reply.type === "unavailable") {
                message = reply.message; available = false; busy = false; pending = 0;
                return;
            }
            if (reply.type !== "result" || reply.requestId !== pending || !pending) return;
            busy = false; pending = 0;
            if (!reply.ok) { message = reply.message; return; }
            if (!reply.data || !reply.data.status || typeof reply.data.status !== "object"
                    || Array.isArray(reply.data.status)) throw new Error("Invalid status");
            status = reply.data.status;
            setupAudit = reply.data.setup_audit || { available: false, can_apply: false,
                error: "The running updater does not support machine-profile audits. Reload Atelier to load the updated helper." };
            terminalOpen = !!reply.data.terminal_active;
            checkedAt = reply.data.checked_at || "";
            available = true;
            message = reply.data.message || "";
        } catch (error) {
            busy = false; pending = 0; available = false;
            message = "Invalid updater response. Refresh to reconnect. No action was retried.";
        }
    }
    property Process worker: Process {
        command: ["python3", "-B", Qt.resolvedUrl("update_bridge.py").toString().replace("file://", "")]
        stdinEnabled: true
        onStarted: { root.started = true; root.request("status"); }
        stdout: SplitParser { onRead: line => root.receive(line) }
        stderr: SplitParser { onRead: root.message = "Desktop updater encountered an error. No action was retried." }
        onExited: {
            root.started = false; root.available = false; root.busy = false; root.pending = 0;
            root.message = "Update connection stopped. A launched terminal may still be running. Refresh to read status; no action will be replayed.";
        }
    }
    property Timer poll: Timer {
        interval: 8000; repeat: true
        running: root.opened && root.started && (root.terminalOpen || !!root.status.update_active)
        onTriggered: if (!root.busy) root.refresh();
    }
}
