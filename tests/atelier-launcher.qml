import QtQuick
import QtTest
import Quickshell
import Quickshell.Io
import "." as Atelier

ShellRoot {
    QtObject {
        id: fake
        property bool ready: true
        property bool networkBusy: false
        property var state: ({ audio: { percent: 40, muted: false }, microphone: { percent: 75, muted: false },
            network: { wifi: true }, awake: { class: "deactivated" } })
        property var desktopServices: services
        property var notificationService: notification
        property var commandController: controls
        property var fileService: fileFake
        property var aiService: aiFake
        property var pinService: pins
        property var controlContext: ({ connections: [], proton: false })
        property var apps: [
            { id: "zen.desktop", name: "Zen Browser", description: "Browse the web", keywords: "browser",
              icon: "web-browser", actions: [
                { id: "new-window", name: "New Window" },
                { id: "new-private-window", name: "New Private Window" }
              ] },
            { id: "thunar.desktop", name: "Thunar", description: "File manager", keywords: "files",
              icon: "system-file-manager", actions: [] },
            { id: "ghostty.desktop", name: "Ghostty", description: "Terminal", actions: [] },
            { id: "code.desktop", name: "Code", description: "Editor", actions: [] },
            { id: "vscode.desktop", name: "Visual Studio Code", description: "Editor", actions: [] }
        ]
        property var searchProvider: ({ available: true, name: "Zen Browser", reason: "" })
        property var calculation: ({ value: "", error: "" })
        property int launcherRequest: 0
        property string message: ""
        property var menuScreen: null
        property var requests: []
        property string panel: "launcher"
        function send(action, extra) {
            requests = requests.concat([Object.assign({ action: action }, extra || {})]);
        }
        function open(panel, screen) { fake.panel = panel; }
        function close() { fake.panel = ""; }
        function showAI(mode, draft, query, submit, model) {
            fake.panel = "ai";
            requests = requests.concat([{ action: "ai", mode: mode, draft: draft, query: query, submit: submit }]);
        }
    }
    QtObject {
        id: aiFake
        property var selectedModel: null
        property string targetLabel: "OpenCode default"
        function begin() {}
    }
    QtObject {
        id: fileFake
        property var rows: []
        property bool scanning: false
        property bool limited: false
        property bool busy: false
        property int count: 0
        property string message: ""
        property string queryText: ""
        property bool hidden: false
        function invalidate() { rows = []; }
        function hide() { rows = []; hidden = false; }
        function query(value, includeHidden, refresh) {
            queryText = value; hidden = includeHidden;
            rows = value ? [{ kind: "file", name: "invoice.pdf", description: "~/Documents",
                path: "/home/test/Documents/invoice.pdf", hidden: includeHidden, icon: "text-x-generic" }] : [];
        }
        function select(row, choice) {
            fake.requests = fake.requests.concat([{ action: "file", path: row.path, choice: choice, hidden: row.hidden }]);
        }
    }
    QtObject { id: notification; property bool dnd: false }
    QtObject {
        id: adapter
        property string name: "Test adapter"
        property bool enabled: true
        property var devices: ({ values: [] })
    }
    QtObject { id: output; property string name: "Speakers"; property string description: "Desk speakers" }
    QtObject { id: codeOutput; property string name: "Code speakers"; property string description: "Code speakers" }
    QtObject {
        id: player
        property string identity: "Test player"
        property bool isPlaying: true
        property bool canControl: true
        property bool canTogglePlaying: true
        property bool canGoNext: true
        property bool canGoPrevious: false
        property int nextCount: 0
        function togglePlaying() { isPlaying = !isPlaying; }
        function next() { nextCount++; }
        function previous() {}
    }
    QtObject {
        id: services
        property var adapters: [adapter]
        property var outputs: []
        property var inputs: []
        property var players: []
        property string selection: ""
        function setDefault(node, input) { selection = node.name; }
    }
    Atelier.CommandControls { id: controls; shell: fake }
    Atelier.PinService { id: pins }
    FloatingWindow {
        id: window
        implicitWidth: 680; implicitHeight: 590
        color: Atelier.Theme.panel
        Atelier.Launcher {
            id: launcher
            anchors { fill: parent; margins: 20 }
            shell: fake
        }
        Shortcut {
            sequence: "Escape"; autoRepeat: false
            onActivated: if (!launcher.dismiss()) { fake.panel = ""; fileFake.hide(); }
        }
        TestCase { id: keyboard; when: false }
    }
    IpcHandler {
        target: "test"
        function key(sequence: string): void {
            window.contentItem.Window.window.requestActivate();
            keyboard.keySequence(sequence);
        }
        function query(value: string): void { fake.panel = "launcher"; find(launcher, "command-search").text = value; }
        function result(value: string): void { fake.calculation = { value: value, error: "" }; }
        function provider(available: bool): void {
            fake.searchProvider = { available: available, name: "Zen Browser", reason: "Unsupported browser" };
        }
        function clear(): void { fake.requests = []; }
        function preparePins(): void { pins.prepare(); }
        function disconnectPins(): void { pins.worker.running = false; }
        function removeThunar(): void { fake.apps = fake.apps.filter(app => app.id !== "thunar.desktop"); }
        function reply(ok: bool): void {
            controls.backendResult({ action: "command-control", requestId: controls.backendPending,
                ok: ok, message: ok ? "" : "Test failure" });
        }
        function unavailable(): void { fake.state = {}; services.adapters = []; }
        function offline(): void { fake.ready = false; }
        function rankingDevice(visible: bool): void { services.outputs = visible ? [codeOutput] : []; }
        function sources(): void {
            services.outputs = [output]; services.players = [player];
            fake.controlContext = { connections: [{ name: "Office", uuid: "office-uuid", type: "wifi", active: false }], proton: false };
        }
        function removedOutput(): void {
            const stale = controls.rows.find(r => r.native === "audio-device");
            services.outputs = [];
            controls.run(stale);
        }
        function status(): string {
            return JSON.stringify({ rows: launcher.filtered.map(r => ({
                    id: r.id, kind: r.kind, name: r.name, action: r.action,
                    panel: r.panel, disabled: !!r.disabled, pinned: !!r.pinned, description: r.description
                })), mode: launcher.mode,
                parent: launcher.parentApp ? launcher.parentApp.id : "",
                index: find(launcher, "command-results").currentIndex,
                query: find(launcher, "command-search").text,
                focused: find(launcher, "command-search").activeFocus,
                requests: fake.requests, panel: fake.panel, busy: controls.busy,
                bluetooth: adapter.enabled, quiet: notification.dnd, message: fake.message,
                device: services.selection, playing: player.isPlaying, next: player.nextCount,
                fileHidden: fileFake.hidden, fileParent: launcher.parentFile ? launcher.parentFile.name : "",
                pins: pins.pins, pinsReady: pins.available, pinsBusy: pins.busy, pinsMessage: pins.message });
        }
    }
    function find(item, name) {
        if (item.objectName === name) return item;
        for (const child of item.children || []) {
            const found = find(child, name);
            if (found) return found;
        }
        return null;
    }
}
