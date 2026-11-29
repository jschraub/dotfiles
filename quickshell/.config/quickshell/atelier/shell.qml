import QtQuick
import Quickshell
import Quickshell.Io

ShellRoot {
    id: root
    readonly property bool preview: Quickshell.env("ATELIER_PREVIEW") === "1"
    readonly property bool testing: Quickshell.env("ATELIER_TEST") === "1"
    property var state: ({})
    property var apps: []
    property var searchProvider: ({ available: false, name: "", reason: "" })
    property var calculation: ({ value: "", error: "" })
    property int launcherRequest: 0
    property var controlContext: ({ connections: [], proton: false })
    property var commandController: controlActions
    property var fileService: files
    property var aiService: ai
    property var updateService: updates
    property var batteryService: batteryControls
    property var displayService: displayControls
    property var pinService: commandPins
    property var healthService: healthChecks
    property var bindings: []
    property var bindingContext: ({ tabs: [], tools: [], selected: "desktop" })
    property int bindingRequest: 0
    property string bindingWindowAddress: ""
    property var lastApplication: ({})
    property var networks: ({ items: [], vpns: [], proton: false })
    property string panel: ""
    property string message: ""
    property bool networkBusy: false
    property var bootOptions: ({})
    property string powerPending: ""
    property var desktopServices: services.item
    // Clipboard payloads stay in its private service, never shell status/IPC.
    property var clipboardService: clipboard.item
    property var sharingService: sharing.item
    property var chosenScreen: null
    property var menuScreen: chosenScreen && Quickshell.screens.indexOf(chosenScreen) >= 0
                             ? chosenScreen : focusedScreen()
    property var notificationService: notifications.item
    property bool ready: false
    property var pending: []

    function focusedScreen() {
        const monitors = state.monitors || [];
        const monitor = monitors.find(m => m.focused);
        return Quickshell.screens.find(s => monitor && s.name === monitor.name) || Quickshell.screens[0] || null;
    }
    function send(action, extra) {
        const request = Object.assign({ action: action }, extra || {});
        if (backend.running) backend.write(JSON.stringify(request) + "\n");
        else pending = pending.concat([request]);
    }
    function open(name, output) {
        chosenScreen = output || focusedScreen();
        panel = panel === name ? "" : name;
        message = "";
        if (panel === "launcher") { send("apps"); commandPins.prepare(); }
        if (panel === "bindings") {
            bindingWindowAddress = lastApplication.address || "";
            refreshBindings();
        }
        if (panel === "network") send("networks");
        ai.visibility(panel === "ai");
        if (panel === "ai") ai.prepare(ai.mode, "", "", false, null);
        updates.visibility(panel === "updates");
        if (panel === "updates") updates.prepare();
        batteryControls.visibility(panel === "battery");
        if (panel === "battery") batteryControls.prepare();
        displayControls.visibility(panel === "displays");
        if (panel === "displays") displayControls.prepare();
        healthChecks.visibility(panel === "health");
        if (panel === "health") healthChecks.prepare();
        if (panel !== "launcher") files.hide();
    }
    function showAI(mode, draft, query, submit, model) {
        chosenScreen = menuScreen;
        panel = "ai"; message = "";
        files.hide();
        ai.prepare(mode || "ask", draft || "", query || "", !!submit, model);
        updates.visibility(false);
        batteryControls.visibility(false);
        displayControls.visibility(false);
        healthChecks.visibility(false);
    }
    function refreshBindings() {
        bindingContext = { tabs: [], tools: [], selected: "desktop" };
        bindingRequest++;
        send("bindings", { windowAddress: bindingWindowAddress, requestId: bindingRequest });
    }
    function advancedPower(choice) {
        if (powerPending || !["firmware", "boot-menu"].includes(choice)) return;
        if (!ready || !backend.running) {
            message = "Reboot connection unavailable. Reopen Advanced options after the connection recovers.";
            return;
        }
        powerPending = choice;
        message = "";
        send("power", { choice: choice });
    }
    function close() { panel = ""; message = ""; files.hide(); ai.visibility(false); updates.visibility(false); batteryControls.visibility(false); displayControls.visibility(false); healthChecks.visibility(false); }
    function receive(line) {
        try {
            const event = JSON.parse(line);
            switch (event.type) {
            case "state":
                state = event.data; ready = true;
                if (state.window && state.window.address && state.window.class
                        && !["qs", "quickshell"].includes(state.window.class.toLowerCase()))
                    lastApplication = { address: state.window.address };
                break;
            case "apps": apps = event.data; break;
            case "search-provider": searchProvider = event.data; break;
            case "control-context": controlContext = event.data; break;
            case "calculation":
                if (panel === "launcher" && event.data.requestId === launcherRequest) calculation = event.data;
                break;
            case "bindings": bindings = event.data; break;
            case "binding-context":
                if (event.data.requestId === bindingRequest) bindingContext = event.data;
                break;
            case "networks": networks = event.data; break;
            case "boot-options": bootOptions = event.data; break;
            case "notice": message = event.data; break;
            case "osd": if (root.panel !== "audio") osd.show(event.data.kind, event.data.percent, event.data.muted); break;
            case "result":
                if (event.data.action === "command-control") {
                    controlActions.backendResult(event.data);
                    break;
                }
                if (event.data.action === "power" && event.data.choice === powerPending) {
                    powerPending = "";
                    if (event.data.ok && panel === "power") close();
                }
                if (["connect", "rescan", "wifi", "vpn"].includes(event.data.action)) networkBusy = false;
                if (!event.data.ok) message = event.data.message;
                else {
                    if (["connect", "rescan", "wifi", "vpn"].includes(event.data.action)) message = "";
                    if (event.data.action === "wifi") send("networks");
                    if (panel === "launcher" && ["launch", "launch-action", "web-search", "copy-calculation"].includes(event.data.action)) close();
                }
                break;
            }
        } catch (error) { console.warn("Atelier received invalid backend data"); }
    }
    IpcHandler {
        target: "shell"
        function toggle(name: string): void {
            if (["launcher", "ai", "updates", "health", "battery", "displays", "bindings", "audio", "audioDevices", "bluetooth", "media", "tray", "network", "calendar", "notifications", "power", "clipboard", "sharing"].includes(name)) root.open(name);
        }
        function showOsd(kind: string, percent: int, muted: bool): void { osd.show(kind, percent, muted); }
        function wallpaperReady(): bool {
            return backgrounds.instances.length > 0 && Array.from(backgrounds.instances).every(w => w.ready);
        }
        function features(): string {
            return JSON.stringify({ services: !!root.desktopServices, outputs: root.desktopServices ? root.desktopServices.outputs.length : 0,
                inputs: root.desktopServices ? root.desktopServices.inputs.length : 0, players: root.desktopServices ? root.desktopServices.players.length : 0,
                trayItems: root.desktopServices ? root.desktopServices.trayItems.length : 0,
                clipboard: !!root.clipboardService && root.clipboardService.ready,
                sharing: !!root.sharingService && root.sharingService.started,
                wallpaper: backgrounds.instances.length > 0 && Array.from(backgrounds.instances).every(w => w.ready) });
        }
        function close(): void { root.close(); }
        function health(): string { return root.ready ? "ready" : "starting"; }
        function status(): string {
            const rect = menu.cardGeometry;
            return JSON.stringify({ panel: root.panel, ready: root.ready, preview: root.preview,
                shortcutTabs: root.bindingContext.tabs.map(t => t.label), shortcutTarget: root.bindingContext.selected,
                monitor: root.menuScreen ? root.menuScreen.name : "", geometry: { x: rect.x, y: rect.y, width: rect.width, height: rect.height } });
        }
    }
    Process {
        id: backend
        command: ["python3", "-B", Qt.resolvedUrl("backend.py").toString().replace("file://", "")]
        stdinEnabled: true
        running: true
        stdout: SplitParser { onRead: line => root.receive(line) }
        stderr: SplitParser { onRead: line => console.warn("Atelier backend: " + line) }
        onStarted: {
            root.pending.forEach(request => backend.write(JSON.stringify(request) + "\n"));
            root.pending = [];
        }
        onExited: {
            const pendingControl = controlActions.busy;
            controlActions.reset();
            root.ready = false;
            root.bootOptions = {};
            root.message = root.powerPending
                ? "Reboot connection interrupted; the result is unknown. Reopen Advanced options to check support. No reboot request will be retried."
                : pendingControl ? "System connection interrupted; the action result is unknown. No action will be retried."
                : "System connection interrupted. Retrying…";
            root.powerPending = "";
            restartBackend.restart();
        }
    }
    Timer { id: restartBackend; interval: 2000; onTriggered: backend.running = true }
    CommandControls { id: controlActions; shell: root }
    BatteryService { id: batteryControls }
    DisplayService { id: displayControls }
    PinService { id: commandPins }
    HealthService { id: healthChecks }
    FileService { id: files; onOpened: if (root.panel === "launcher") root.close() }
    AIService { id: ai; shell: root }
    UpdateService { id: updates }
    Variants {
        model: root.testing ? [] : Quickshell.screens
        Bar {
            required property var modelData
            screen: modelData
            shell: root
        }
    }
    MenuWindow { id: menu; shell: root }
    Osd { id: osd; shell: root }
    Loader { id: services; active: !root.testing && !root.preview; sourceComponent: Component { DesktopServices {} } }
    Loader {
        id: sharing
        // Idle helper only: discovery/capture begins with an explicit panel action.
        active: !root.testing && !root.preview
        sourceComponent: Component { SharingService {} }
    }
    Loader {
        id: clipboard
        active: !root.testing && !root.preview
        sourceComponent: Component {
            ClipboardService {
                opened: root.panel === "clipboard"
                onCopied: if (root.panel === "clipboard") root.close()
            }
        }
    }
    Variants {
        id: backgrounds
        model: root.preview || root.testing || !root.state.wallpaper ? [] : Quickshell.screens
        Wallpaper { required property var modelData; screen: modelData; path: root.state.wallpaper || "" }
    }
    Loader {
        id: notifications
        active: !root.preview && !root.testing
        sourceComponent: Component { NotificationService { shell: root } }
    }
}
