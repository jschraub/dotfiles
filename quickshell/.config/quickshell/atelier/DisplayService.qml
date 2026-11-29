import QtQuick
import Quickshell.Io

QtObject {
    id: root
    property bool started: false
    property bool opened: false
    property bool available: false
    property bool busy: false
    property var status: ({ outputs: [], power: [], review: null, supported: false })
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
        request("status", {});
    }
    function review(output, operation, value, reference) {
        request("review", { output: output, operation: operation, value: value, reference: reference || "" });
    }
    function apply() {
        if (!status.review) return;
        request("apply", { reviewId: status.review.id });
    }
    function cancel() { request("cancel", {}); }
    function request(action, extra) {
        if (!started || busy) return;
        if (["review", "apply"].includes(action) && (!available || !status.supported)) return;
        busy = true; message = ""; pending = ++sequence;
        worker.write(JSON.stringify(Object.assign({ action: action, requestId: pending }, extra)) + "\n");
    }
    function receive(line) {
        try {
            const reply = JSON.parse(line);
            if (reply.type !== "result" || !pending || reply.requestId !== pending) return;
            pending = 0; busy = false;
            if (!reply.ok) {
                available = false; status = Object.assign({}, status, { review: null });
                message = reply.message; return;
            }
            if (!reply.data || !Array.isArray(reply.data.outputs) || !Array.isArray(reply.data.power)) throw new Error("Invalid displays");
            status = reply.data; available = true; message = status.message || "";
        } catch (error) {
            available = false; busy = false; pending = 0; status = Object.assign({}, status, { review: null });
            message = "Invalid display response. Refresh to reconnect; no change was retried.";
        }
    }
    property Process worker: Process {
        command: ["python3", "-B", Qt.resolvedUrl("displays.py").toString().replace("file://", "")]
        stdinEnabled: true
        onStarted: { root.started = true; root.request("status", {}); }
        stdout: SplitParser { onRead: line => root.receive(line) }
        stderr: SplitParser { onRead: root.message = "Display helper error. Refresh to inspect actual outputs." }
        onExited: {
            root.started = false; root.busy = false; root.available = false; root.pending = 0;
            root.status = Object.assign({}, root.status, { review: null });
            root.message = "Display connection stopped. The last result is unknown. Refresh to inspect outputs; no change will be replayed.";
        }
    }
    property Timer poll: Timer {
        interval: 3000; repeat: true
        running: root.opened && root.started
        onTriggered: if (!root.busy) root.refresh()
    }
}
