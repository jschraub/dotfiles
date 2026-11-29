import QtQuick
import QtQuick.Controls as Controls
import QtQuick.Layouts
import "Focus.js" as Focus

ColumnLayout {
    id: root
    required property var shell
    readonly property var service: shell.healthService
    readonly property var status: service.status
    readonly property var counts: status.counts || {}
    readonly property var destinations: ({ updates: "Desktop updates", displays: "Docking and displays",
        audio: "Sound", audioDevices: "Audio devices", sharing: "Screen sharing", ai: "AI Ask and Work" })
    readonly property var rows: (status.findings || []).filter(row => filter.currentIndex === 1 || row.state !== "OK")
    readonly property int panelHeight: 720
    spacing: 12
    function focusInitial() { refreshButton.forceActiveFocus(Qt.TabFocusReason); }
    Shortcut { sequence: "Alt+R"; enabled: !service.busy; autoRepeat: false; onActivated: service.refresh() }
    RowLayout {
        Layout.fillWidth: true
        Label { text: "Desktop health"; font.pixelSize: 22; font.weight: Font.DemiBold; Layout.fillWidth: true }
        StatusBadge { statusCode: service.busy ? "BUSY" : service.stale ? "STALE" : counts.DRIFT ? "DRIFT" : "UNKNOWN" }
    }
    Label {
        text: "Read-only checks against current packages, configuration and session state. Opening never repairs, installs, restarts services or reads credentials."
        color: Theme.muted; Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
    }
    Label {
        objectName: "health-summary"
        text: !status.checked_at ? "No completed health check yet."
            : (service.stale ? "Stale snapshot · " : "") + (counts.DRIFT || 0) + " need attention · "
              + (counts.UNKNOWN || 0) + " unverified · " + (counts.OK || 0) + " matching checks"
        color: service.stale ? Theme.accent : counts.DRIFT ? Theme.dangerText : Theme.text
        Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
    }
    Label {
        text: status.checked_at ? "Completed: " + status.checked_at + (status.machine ? " · " + status.machine : "")
            + "\nA snapshot, not continuous monitoring. Refresh after changes. Hardware checks are not inferred from service activity."
            : service.busy ? "Checking the setup and session. This can take up to two minutes." : "Select Refresh to inspect."
        color: Theme.muted; font.pixelSize: 12; Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
    }
    SelectField {
        id: filter; objectName: "health-filter"; Layout.fillWidth: true
        Accessible.name: "Health findings filter"; model: ["Needs attention and unverified", "All checks"]
    }
    ListView {
        id: list; objectName: "health-findings"
        Layout.fillWidth: true; Layout.fillHeight: true; Layout.minimumHeight: 160
        model: root.rows; spacing: 12; clip: true
        Controls.ScrollBar.vertical: ScrollHandle {}
        delegate: ColumnLayout {
            id: row
            required property var modelData
            required property int index
            Keys.onDownPressed: Focus.row(list, index + 1)
            Keys.onUpPressed: Focus.row(list, index - 1)
            width: list.width; spacing: 5
            RowLayout {
                Layout.fillWidth: true
                Label { text: row.modelData.group; color: Theme.muted; font.pixelSize: 11; Layout.fillWidth: true }
                StatusBadge { statusCode: service.stale ? "STALE" : row.modelData.state }
            }
            Label { text: row.modelData.label; font.weight: Font.Medium; Layout.fillWidth: true; wrapMode: Text.WrapAnywhere; elide: Text.ElideNone }
            Label { text: row.modelData.detail; color: Theme.muted; font.pixelSize: 12; Layout.fillWidth: true; wrapMode: Text.WrapAnywhere; elide: Text.ElideNone }
            ActionButton {
                objectName: "health-open-" + row.index
                visible: !!root.destinations[row.modelData.panel]
                text: root.destinations[row.modelData.panel] || ""
                Accessible.name: "Open " + text + " for " + row.modelData.label
                hint: "Opens the panel only. Repairs and changes need their own explicit approval."
                onClicked: shell.open(row.modelData.panel, shell.menuScreen)
            }
            Rectangle { Layout.fillWidth: true; height: 1; color: Theme.line }
        }
        EmptyState {
            anchors.centerIn: parent; width: parent.width; visible: list.count === 0
            title: service.busy ? "Checking desktop health…" : !service.available ? "Health results unavailable" : "No findings in this view"
            detail: service.busy ? "Previous results stay marked as a snapshot." : !service.available
                ? "Refresh to reconnect. No repair has been attempted." : "Use All checks to inspect matching checks."
        }
    }
    Label {
        visible: !!service.message; text: service.message
        color: service.available ? Theme.muted : Theme.dangerText
        Accessible.role: Accessible.AlertMessage
        Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
    }
    RowLayout {
        Layout.fillWidth: true
        ActionButton {
            id: refreshButton; objectName: "health-refresh"
            text: service.busy ? "Checking…" : "Refresh health"; enabled: !service.busy
            hintShortcut: "Alt+R"; showShortcut: true
            onClicked: service.refresh()
        }
        Item { Layout.fillWidth: true }
        ActionButton { objectName: "health-updates"; text: "Setup and updates"; onClicked: shell.open("updates", shell.menuScreen) }
    }
}
