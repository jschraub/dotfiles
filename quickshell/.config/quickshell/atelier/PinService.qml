import QtQuick
import Quickshell.Io

QtObject {
    id: root
    property bool started: false
    property bool available: false
    property bool busy: false
    property var pins: []
    property string revision: ""
    property string message: ""
    property int sequence: 0
    property int pending: 0
    function prepare() {
        if (!worker.running) worker.running = true;
        else request("status", {});
    }
    function toggle(pin) {
        if (!available) return;
        request("toggle", { pin: pin, revision: revision });
    }
    function request(action, extra) {
        if (!started || busy) return;
        busy = true; message = ""; pending = ++sequence;
        worker.write(JSON.stringify(Object.assign({ action: action, requestId: pending }, extra)) + "\n");
    }
    function receive(line) {
        try {
            const reply = JSON.parse(line);
            if (reply.type !== "result" || !pending || reply.requestId !== pending) return;
            busy = false; pending = 0;
            if (!reply.ok) { available = false; message = reply.message; return; }
            if (!reply.data || !Array.isArray(reply.data.pins) || typeof reply.data.revision !== "string") throw new Error("Invalid pins");
            pins = reply.data.pins; revision = reply.data.revision; available = true;
        } catch (error) {
            available = false; busy = false; pending = 0;
            message = "Invalid pin response. Refresh pins; no change was retried.";
        }
    }
    property Process worker: Process {
        command: ["python3", "-B", Qt.resolvedUrl("command_pins.py").toString().replace("file://", "")]
        stdinEnabled: true
        onStarted: { root.started = true; root.request("status", {}); }
        stdout: SplitParser { onRead: line => root.receive(line) }
        stderr: SplitParser { onRead: root.message = "Cannot read pins. Refresh to reconnect." }
        onExited: {
            root.started = false; root.busy = false; root.available = false; root.pending = 0;
            root.message = "Pin connection stopped. Refresh to inspect saved pins. No change was replayed.";
        }
    }
}
