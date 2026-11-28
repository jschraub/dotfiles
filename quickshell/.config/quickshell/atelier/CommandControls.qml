import QtQuick
import Quickshell.Bluetooth
import "Commands.js" as Commands

// A controller over existing Atelier services, not another daemon or discovery
// loop. Rows are read-only; only run() mutates state after explicit activation.
QtObject {
    id: root
    required property var shell
    property int sequence: 0
    property int backendPending: 0
    property int pendingLauncherRequest: -1
    property bool ownsNetworkBusy: false
    property var pendingObject: null
    property string pendingProperty: ""
    property bool pendingValue: false
    readonly property bool busy: backendPending !== 0 || pendingObject !== null
    readonly property var rows: Commands.controls(shell).map(row => {
        if (!row.native && !shell.ready)
            return Object.assign({}, row, { disabled: true, description: "System connection unavailable" });
        if ((row.id.startsWith("wifi-") || row.id.startsWith("connection-")) && shell.networkBusy)
            return Object.assign({}, row, { disabled: true, description: "Network change already in progress" });
        return row;
    })
    function reset() {
        backendPending = 0;
        pendingObject = null;
        pendingLauncherRequest = -1;
        if (ownsNetworkBusy) shell.networkBusy = false;
        ownsNetworkBusy = false;
        timeout.stop();
    }
    function fail(message) { reset(); shell.message = message; }
    function finish() {
        const closeLauncher = shell.panel === "launcher" && shell.launcherRequest === pendingLauncherRequest;
        reset();
        if (closeLauncher) shell.close();
    }
    function backendResult(data) {
        if (data.action !== "command-control" || !backendPending || data.requestId !== backendPending) return;
        if (data.ok) finish();
        else fail(data.message || "Control failed. Open its panel for details.");
    }
    function checkPending() {
        if (pendingObject && pendingObject[pendingProperty] === pendingValue) finish();
    }
    function watch(target, property, value) {
        pendingProperty = property;
        pendingValue = value;
        pendingObject = target;
        timeout.restart();
    }
    property Timer timeout: Timer {
        interval: 15000
        onTriggered: {
            if (root.pendingObject && root.pendingObject[root.pendingProperty] === root.pendingValue) root.finish();
            else root.fail("Control did not finish. Open its panel to check the current state. No action was retried.");
        }
    }
    property Connections observer: Connections {
        target: root.pendingObject
        ignoreUnknownSignals: true
        function onConnectedChanged() { root.checkPending(); }
        function onEnabledChanged() { root.checkPending(); }
    }
    function run(row) {
        if (!row || row.kind !== "control" || row.disabled || busy) return;
        shell.message = "";
        pendingLauncherRequest = shell.launcherRequest;
        const service = shell.desktopServices;
        try {
            if (!row.native) {
                if (!shell.ready) { fail("System connection unavailable. No action was queued."); return; }
                if (row.id.startsWith("wifi-") || row.id.startsWith("connection-")) {
                    if (shell.networkBusy) { fail("A network change is already in progress."); return; }
                    ownsNetworkBusy = true;
                    shell.networkBusy = true;
                }
                backendPending = ++sequence;
                shell.send("command-control", { id: row.id, value: row.value,
                    uuid: row.uuid, requestId: backendPending });
            } else if (row.native === "quiet") {
                if (!shell.notificationService) { fail("Notification service unavailable."); return; }
                shell.notificationService.dnd = row.value;
                finish();
            } else if (row.native === "bluetooth-power") {
                if (!service || !service.adapters.includes(row.target)) { fail("Bluetooth adapter is no longer available."); return; }
                watch(row.target, "enabled", row.value);
                row.target.enabled = row.value;
                checkPending();
            } else if (row.native === "bluetooth-device") {
                if (!service || !service.adapters.includes(row.adapter) || !row.adapter.enabled
                        || !row.adapter.devices.values.includes(row.target) || !row.target.paired || row.target.blocked
                        || [BluetoothDeviceState.Connecting, BluetoothDeviceState.Disconnecting].includes(row.target.state)) {
                    fail("Bluetooth device is unavailable or busy. Open Bluetooth for details."); return;
                }
                watch(row.target, "connected", row.value);
                row.target.connected = row.value;
                checkPending();
            } else if (row.native === "audio-device") {
                if (!service || !(row.input ? service.inputs : service.outputs).includes(row.target)) {
                    fail("Audio device is no longer available."); return;
                }
                service.setDefault(row.target, row.input);
                finish();
            } else if (row.native.startsWith("media-")) {
                const player = row.target;
                if (!service || !service.players.includes(player) || !player.canControl) {
                    fail("Media player is no longer available."); return;
                }
                if (row.native === "media-toggle" && player.canTogglePlaying) player.togglePlaying();
                else if (row.native === "media-next" && player.canGoNext) player.next();
                else if (row.native === "media-previous" && player.canGoPrevious) player.previous();
                else { fail("The player does not support this action."); return; }
                finish();
            } else fail("Control is no longer available.");
        } catch (error) {
            fail("Control failed. Open its panel for details. No action was retried.");
        }
    }
}
