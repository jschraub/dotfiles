import QtQuick
import Quickshell.Io

QtObject {
    id: root
    property bool started: false
    property bool opened: false
    property bool busy: false
    property bool available: false
    property var status: ({ batteries: [], chargers: [], profiles: {} })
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
    function profile(value) { request("set-profile", { profile: value }); }
    function limit(name, value) { request("set-limit", { battery: name, limit: value }); }
    function request(action, extra) {
        if (!started || busy || !["status", "set-profile", "set-limit"].includes(action)) return;
        if (action !== "status" && (!available || status.terminal_active)) return;
        busy = true; message = ""; pending = ++sequence;
        worker.write(JSON.stringify(Object.assign({ action: action, requestId: pending }, extra)) + "\n");
    }
    function receive(line) {
        try {
            const reply = JSON.parse(line);
            if (reply.type !== "result" || !pending || reply.requestId !== pending) return;
            pending = 0; busy = false;
            if (!reply.ok) { available = false; message = reply.message; return; }
            if (!reply.data || !Array.isArray(reply.data.batteries) || !reply.data.profiles) throw new Error("Invalid status");
            status = reply.data; available = true; message = reply.data.message || "";
        } catch (error) {
            available = false; busy = false; pending = 0;
            message = "Invalid battery response. Refresh to reconnect; no action was retried.";
        }
    }
    property Process worker: Process {
        command: ["python3", "-B", Qt.resolvedUrl("battery.py").toString().replace("file://", "")]
        stdinEnabled: true
        onStarted: { root.started = true; root.request("status", {}); }
        stdout: SplitParser { onRead: line => root.receive(line) }
        stderr: SplitParser { onRead: root.message = "Battery helper error. Refresh to inspect settings." }
        onExited: {
            root.started = false; root.busy = false; root.available = false; root.pending = 0;
            root.message = "Battery connection stopped. A review terminal may still be open. Refresh to inspect settings; no action will be replayed.";
        }
    }
    property Timer poll: Timer {
        interval: 15000; repeat: true
        running: root.opened && root.started
        onTriggered: if (!root.busy) root.refresh()
    }
}
