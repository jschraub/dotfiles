import QtQuick
import Quickshell.Io

QtObject {
    id: root
    property bool started: false
    property bool active: false
    property int requestId: 0
    property var rows: []
    property bool scanning: false
    property bool limited: false
    property int count: 0
    property bool busy: false
    property int actionRequest: 0
    property string message: ""
    signal opened()
    function invalidate() { requestId++; rows = []; message = ""; pending = null; }
    function query(text, hidden, refresh) {
        active = true;
        requestId++;
        rows = []; message = "";
        pending = { action: "query", query: text, hidden: hidden, refresh: !!refresh, requestId: requestId };
        if (worker.running) worker.write(JSON.stringify(pending) + "\n");
        else worker.running = true;
    }
    function hide() {
        active = false; requestId++; rows = []; message = ""; pending = null;
        if (worker.running) worker.write('{"action":"hide"}\n');
    }
    function select(row, choice) {
        if (!active || !worker.running || !row || busy) return;
        busy = true; actionRequest = requestId;
        worker.write(JSON.stringify({ action: "file", path: row.path, hidden: row.hidden === true,
            choice: choice, requestId: requestId }) + "\n");
    }
    property var pending: null
    property Process worker: Process {
        command: ["python3", "-B", Qt.resolvedUrl("file_search.py").toString().replace("file://", "")]
        stdinEnabled: true
        onStarted: { root.started = true; if (root.pending) write(JSON.stringify(root.pending) + "\n"); }
        stdout: SplitParser {
            onRead: line => {
                try {
                    const event = JSON.parse(line), data = event.data;
                    if (event.type === "file-result" && data.requestId === root.actionRequest) {
                        root.busy = false; root.actionRequest = 0;
                    }
                    if (!root.active || data.requestId !== root.requestId) return;
                    if (event.type === "files") {
                        root.rows = data.rows; root.scanning = data.scanning;
                        root.limited = data.limited; root.count = data.count;
                    } else if (event.type === "file-result") {
                        if (data.ok) root.opened();
                        else root.message = data.message;
                    }
                } catch (error) { root.message = "Invalid file-search response."; }
            }
        }
        stderr: SplitParser { onRead: root.message = "File search encountered an error." }
        onExited: {
            root.started = false; root.rows = []; root.scanning = false; root.pending = null;
            root.busy = false; root.actionRequest = 0;
            if (root.active) root.message = "File search stopped. Edit the query to reconnect. No action was retried.";
        }
    }
}
