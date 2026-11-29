import QtQuick
import Quickshell.Io

QtObject {
    id: root
    property bool started: false
    property bool opened: false
    property bool available: false
    property bool busy: false
    property var status: ({ findings: [], counts: {}, checked_at: "" })
    property string message: ""
    property int sequence: 0
    property int pending: 0
    property double now: Date.now()
    readonly property bool stale: !available || !status.checked_at || !isFinite(Date.parse(status.checked_at))
        || now - Date.parse(status.checked_at) > 60000 || Date.parse(status.checked_at) - now > 5000
    function prepare() {
        opened = true;
        if (!worker.running) worker.running = true;
        else refresh();
    }
    function visibility(value) { opened = value; }
    function refresh() {
        if (!worker.running) { prepare(); return; }
        if (!started || busy) return;
        busy = true; message = ""; pending = ++sequence;
        worker.write(JSON.stringify({ action: "status", requestId: pending }) + "\n");
    }
    function receive(line) {
        try {
            const reply = JSON.parse(line);
            if (reply.type !== "result" || !pending || reply.requestId !== pending) return;
            busy = false; pending = 0; now = Date.now();
            if (!reply.ok) { available = false; message = reply.message; return; }
            const data = reply.data;
            if (!data || !Array.isArray(data.findings) || !data.findings.length || !isFinite(Date.parse(data.checked_at))
                    || !data.findings.every(row => ["OK", "DRIFT", "UNKNOWN"].includes(row.state)
                        && ["group", "label", "detail", "panel"].every(key => typeof row[key] === "string")))
                throw new Error("Invalid health data");
            // Counts describe the actual returned findings, not a success flag.
            const counts = { OK: 0, DRIFT: 0, UNKNOWN: 0 };
            data.findings.forEach(row => counts[row.state]++);
            status = Object.assign({}, data, { counts: counts }); available = true;
        } catch (error) {
            available = false; busy = false; pending = 0;
            message = "Invalid health response. Previous results are stale. Refresh to reconnect.";
        }
    }
    property Process worker: Process {
        command: ["python3", "-B", Qt.resolvedUrl("health.py").toString().replace("file://", "")]
        stdinEnabled: true
        onStarted: { root.started = true; root.refresh(); }
        stdout: SplitParser { onRead: line => root.receive(line) }
        stderr: SplitParser { onRead: root.message = "Health helper error. No repair was attempted." }
        onExited: {
            root.started = false; root.busy = false; root.available = false; root.pending = 0;
            root.message = "Health connection stopped. Previous results are stale. Refresh to reconnect; no repair was attempted.";
        }
    }
    property Timer clock: Timer {
        interval: 1000; repeat: true; running: root.opened
        onTriggered: root.now = Date.now()
    }
}
