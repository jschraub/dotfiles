import QtQuick
import QtQuick.Layouts

ColumnLayout {
    id: root
    objectName: "power-panel"
    required property var shell
    property bool advanced: false
    property bool awaitingInitialFocus: false
    readonly property bool busy: !!shell.powerPending
    readonly property int panelHeight: 380
    readonly property var actionsModel: [
        { id: "lock", text: "󰌾  Lock", key: "L" }, { id: "logout", text: "󰍃  Log out", key: "E" },
        { id: "reboot", text: "󰜉  Restart", key: "R" }, { id: "shutdown", text: "⏻  Shut down", key: "S" }
    ]
    implicitHeight: 300
    spacing: 12
    RowLayout {
        Layout.fillWidth: true; spacing: 10
        ActionButton {
            id: backButton
            objectName: "power-back"
            visible: root.advanced
            text: "←"
            Accessible.name: "Back to session and power"
            hint: "Back to session and power"; hintShortcut: "Esc"
            onClicked: root.dismiss()
            Keys.onUpPressed: root.moveAdvanced(2, -1)
            Keys.onDownPressed: root.moveAdvanced(2, 1)
            Keys.onRightPressed: root.moveAdvanced(2, 1)
        }
        Label { text: root.advanced ? "Advanced boot options" : "Session & power"; font.pixelSize: 22; font.weight: Font.DemiBold; Layout.fillWidth: true }
    }
    Label {
        Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
        text: root.advanced ? "Reboot once without changing your default boot order." : "Take a break, or call it a day."
        color: Theme.muted
    }
    GridLayout {
        visible: !root.advanced
        Layout.fillWidth: true; columns: 2; rowSpacing: 8; columnSpacing: 8
        Repeater {
            id: actions
            model: root.actionsModel
            ActionButton {
                id: actionButton
                required property var modelData
                required property int index
                objectName: "power-" + modelData.id
                Layout.fillWidth: true; implicitHeight: 50
                enabled: !root.busy
                text: modelData.text + "  [" + modelData.key + "]"
                Accessible.name: ({ lock: "Lock session", logout: "Log out", reboot: "Restart computer", shutdown: "Shut down computer" })[modelData.id]
                Accessible.description: "Shortcut: " + modelData.key
                contentItem: RowLayout {
                    spacing: 10
                    Item { Layout.fillWidth: true }
                    Label { text: actionButton.modelData.text }
                    Label {
                        objectName: "power-shortcut-" + actionButton.modelData.id
                        text: actionButton.modelData.key
                        font.family: Theme.mono; font.pixelSize: 12; color: Theme.good
                    }
                    Item { Layout.fillWidth: true }
                }
                onClicked: root.choose(modelData.id)
                Keys.onLeftPressed: root.move(index, -1, 0)
                Keys.onRightPressed: root.move(index, 1, 0)
                Keys.onUpPressed: root.move(index, 0, -1)
                Keys.onDownPressed: root.move(index, 0, 1)
                Keys.onTabPressed: if (index === 3) advancedButton.forceActiveFocus(Qt.TabFocusReason); else root.focusAction(index + 1)
                Keys.onBacktabPressed: if (index === 0) advancedButton.forceActiveFocus(Qt.BacktabFocusReason); else root.focusAction(index - 1)
                Keys.onReturnPressed: event => { if (!event.isAutoRepeat) root.choose(modelData.id); }
                Keys.onEnterPressed: event => { if (!event.isAutoRepeat) root.choose(modelData.id); }
                Shortcut {
                    sequence: modelData.key
                    enabled: root.visible && !root.advanced && !root.busy && root.shell.panel === "power"
                    autoRepeat: false
                    onActivated: root.choose(modelData.id)
                }
            }
        }
    }
    ActionButton {
        id: advancedButton
        objectName: "power-advanced"
        Layout.fillWidth: true
        visible: !root.advanced
        enabled: !root.busy
        text: "Advanced options"
        showShortcut: true; hintShortcut: "A"
        onClicked: root.showAdvanced()
        Keys.onTabPressed: root.focusAction(0)
        Keys.onBacktabPressed: root.focusAction(3)
    }
    ColumnLayout {
        visible: root.advanced
        Layout.fillWidth: true; spacing: 8
        GridLayout {
            objectName: "power-boot-grid"
            Layout.fillWidth: true; columns: 2; uniformCellWidths: true; rowSpacing: 8; columnSpacing: 8
            Repeater {
                id: bootActions
                model: [
                    { id: "firmware", text: "󰒓  UEFI / BIOS", description: "Firmware settings", key: "B" },
                    { id: "boot-menu", text: "󰜉  Boot menu", description: "Bootloader menu once", key: "M" }
                ]
                ColumnLayout {
                    required property var modelData
                    required property int index
                    Layout.fillWidth: true; Layout.minimumWidth: 0
                    readonly property var capability: root.shell.bootOptions[modelData.id] || {}
                    property alias button: bootButton
                    ActionButton {
                        id: bootButton
                        objectName: "power-" + modelData.id
                        Layout.fillWidth: true; Layout.minimumWidth: 0; implicitHeight: 110
                        text: modelData.text
                        Accessible.name: modelData.id === "firmware" ? "Reboot to UEFI / BIOS settings" : "Show bootloader menu once"
                        Accessible.description: modelData.description + ". " + (capability.reason || "Checking support") + ". Shortcut: " + modelData.key
                        enabled: capability.available === true && !root.busy
                        contentItem: ColumnLayout {
                            spacing: 6
                            Item { Layout.fillHeight: true }
                            RowLayout {
                                Layout.fillWidth: true; spacing: 10
                                Item { Layout.fillWidth: true }
                                Label { text: modelData.text }
                                Label {
                                    objectName: "power-shortcut-" + modelData.id
                                    text: modelData.key
                                    font.family: Theme.mono; font.pixelSize: 12; color: Theme.good
                                }
                                Item { Layout.fillWidth: true }
                            }
                            Label {
                                Layout.fillWidth: true
                                text: modelData.description; horizontalAlignment: Text.AlignHCenter
                                font.pixelSize: 11; color: Theme.muted
                            }
                            Label {
                                Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
                                text: capability.reason || "Checking support…"
                                horizontalAlignment: Text.AlignHCenter
                                font.pixelSize: 10; color: Theme.muted
                            }
                            Item { Layout.fillHeight: true }
                        }
                        onClicked: root.choose(modelData.id)
                        Keys.onLeftPressed: root.moveAdvanced(index, -1)
                        Keys.onRightPressed: root.moveAdvanced(index, 1)
                        Keys.onUpPressed: root.moveAdvanced(index, -1)
                        Keys.onDownPressed: root.moveAdvanced(index, 1)
                        Shortcut {
                            sequence: modelData.key
                            enabled: root.visible && root.advanced && bootButton.enabled && root.shell.panel === "power"
                            autoRepeat: false
                            onActivated: root.choose(modelData.id)
                        }
                    }
                }
            }
        }
        Label {
            visible: root.busy
            Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
            text: "Requesting reboot… Complete any authorization prompt."
            font.pixelSize: 11; color: Theme.muted
        }
    }
    Shortcut {
        sequence: "A"; autoRepeat: false
        enabled: root.visible && !root.advanced && !root.busy && root.shell.panel === "power"
        onActivated: root.showAdvanced()
    }
    Label {
        text: "<font color='" + Theme.good + "'>Arrows / Tab</font> to move&emsp;&emsp;<font color='" + Theme.good
            + "'>Enter</font> to select&emsp;&emsp;<font color='" + Theme.good + "'>Esc</font> to " + (root.advanced ? "go back" : "close")
        textFormat: Text.RichText
        font.pixelSize: 11; color: Theme.muted
    }
    function focusAction(index) { if (actions.itemAt(index)) actions.itemAt(index).forceActiveFocus(Qt.TabFocusReason); }
    function focusInitial() { focusAction(0); }
    function dismiss() {
        if (!advanced) return false;
        advanced = false; awaitingInitialFocus = false;
        Qt.callLater(() => advancedButton.forceActiveFocus(Qt.TabFocusReason));
        return true;
    }
    function showAdvanced() {
        if (busy) return;
        advanced = true; awaitingInitialFocus = true;
        shell.bootOptions = {};
        shell.send("boot-options", {});
        Qt.callLater(root.focusAdvancedInitial);
    }
    function focusAdvancedInitial() {
        if (!advanced || !awaitingInitialFocus) return;
        if (!("firmware" in shell.bootOptions) || !("boot-menu" in shell.bootOptions)) {
            backButton.forceActiveFocus(Qt.TabFocusReason);
            return;
        }
        awaitingInitialFocus = false;
        for (let index = 0; index < 2; index++) {
            const button = bootActions.itemAt(index).button;
            if (button.enabled) { button.forceActiveFocus(Qt.TabFocusReason); return; }
        }
        backButton.forceActiveFocus(Qt.TabFocusReason);
    }
    Connections {
        target: root.shell
        function onBootOptionsChanged() { if (root.advanced && root.awaitingInitialFocus) Qt.callLater(root.focusAdvancedInitial); }
    }
    function moveAdvanced(index, delta) {
        for (let step = 1; step <= 3; step++) {
            const next = (index + delta * step + 6) % 3;
            const button = next === 2 ? backButton : bootActions.itemAt(next).button;
            if (button.enabled) { button.forceActiveFocus(Qt.TabFocusReason); return; }
        }
    }
    function move(index, dx, dy) {
        focusAction(((Math.floor(index / 2) + dy + 2) % 2) * 2 + (index % 2 + dx + 2) % 2);
    }
    function choose(id) {
        if (shell.panel !== "power" || busy) return;
        if (advanced) {
            if (!["firmware", "boot-menu"].includes(id) || !(shell.bootOptions[id] || {}).available) return;
            shell.advancedPower(id);
            return;
        }
        if (!actionsModel.some(action => action.id === id)) return;
        shell.send("power", { choice: id });
        shell.close();
    }
}
