import QtQuick
import QtQuick.Layouts

ColumnLayout {
    id: root
    required property var shell
    readonly property var service: shell.batteryService
    readonly property var status: service.status || {}
    readonly property var profiles: status.profiles || {}
    readonly property bool idle: service.available && !service.busy && !status.terminal_active
    readonly property int panelHeight: 650
    spacing: 12
    function focusInitial() { refreshButton.forceActiveFocus(Qt.TabFocusReason); }
    function duration(seconds) {
        if (!seconds) return "Estimate unavailable";
        const minutes = Math.round(seconds / 60);
        return Math.floor(minutes / 60) + "h " + (minutes % 60) + "m";
    }
    Label { text: "Battery and charging"; font.pixelSize: 22; font.weight: Font.DemiBold }
    Label {
        text: "Current hardware settings. Nothing changes until you activate a control."
        color: Theme.muted; wrapMode: Text.WordWrap; elide: Text.ElideNone; Layout.fillWidth: true
    }
    Label {
        visible: service.available && !(status.batteries || []).length
        text: "No system battery detected. Peripheral batteries are not laptop batteries."
        color: Theme.muted; wrapMode: Text.WordWrap; elide: Text.ElideNone; Layout.fillWidth: true
    }
    Label {
        visible: (status.chargers || []).length > 0
        text: "External power: " + (status.chargers || []).map(c => c.name + " "
            + (c.online === null ? "unknown" : c.online ? "connected" : "disconnected")).join(", ")
        color: Theme.muted; wrapMode: Text.WordWrap; elide: Text.ElideNone; Layout.fillWidth: true
    }
    Repeater {
        model: status.batteries || []
        ColumnLayout {
            id: batteryRow
            required property var modelData
            Layout.fillWidth: true; spacing: 8
            Label {
                text: batteryRow.modelData.name + (batteryRow.modelData.model ? " · " + batteryRow.modelData.model : "")
                    + "   " + (batteryRow.modelData.percent === null ? "—" : batteryRow.modelData.percent + "%")
                font.pixelSize: 17; font.weight: Font.Medium
                Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
            }
            Label {
                text: batteryRow.modelData.status + (batteryRow.modelData.watts !== null ? " · " + batteryRow.modelData.watts + " W" : "")
                    + "\n" + root.duration(batteryRow.modelData.seconds)
                    + (batteryRow.modelData.seconds ? batteryRow.modelData.status === "Charging" ? " until charge target" : " remaining" : "")
                    + "\nHealth: " + (batteryRow.modelData.health === null ? "unavailable" : batteryRow.modelData.health + "% of design capacity")
                    + " · Cycles: " + (batteryRow.modelData.cycles === null ? "unavailable" : batteryRow.modelData.cycles)
                color: Theme.muted; Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
            }
            Label {
                text: batteryRow.modelData.limit_supported ? "Charge limit: " + batteryRow.modelData.limit + "%"
                    : "Charge limits are not exposed by this battery driver."
                color: Theme.muted; Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
            }
            RowLayout {
                visible: !!batteryRow.modelData.limit_supported
                Layout.fillWidth: true
                Repeater {
                    model: batteryRow.modelData.limit_choices || []
                    ActionButton {
                        required property int modelData
                        objectName: "battery-limit-" + batteryRow.modelData.name + "-" + modelData
                        text: modelData + "%"
                        selected: batteryRow.modelData.limit === modelData
                        enabled: root.idle && !selected
                        Accessible.name: "Review " + batteryRow.modelData.name + " charge limit " + modelData + " percent"
                        onClicked: root.service.limit(batteryRow.modelData.name, modelData)
                    }
                }
            }
            Label {
                visible: !!batteryRow.modelData.limit_supported
                text: "Opens a terminal for review and sudo approval. Reboot persistence depends on the hardware; no startup policy is installed."
                font.pixelSize: 12; color: Theme.muted
                Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
            }
        }
    }
    Label { text: "Power profile"; font.pixelSize: 17; font.weight: Font.Medium }
    RowLayout {
        Layout.fillWidth: true
        Repeater {
            model: root.profiles.options || []
            ActionButton {
                required property string modelData
                objectName: "battery-profile-" + modelData
                text: ({ "power-saver": "Power saver", balanced: "Balanced", performance: "Performance" })[modelData]
                selected: root.profiles.active === modelData
                enabled: root.idle && !selected
                Accessible.name: "Select " + text + " power profile"
                onClicked: root.service.profile(modelData)
            }
        }
    }
    Label {
        text: profiles.available ? profiles.details : profiles.error || "Reading power profile capabilities…"
        color: Theme.muted; font.pixelSize: 12
        Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
    }
    Label {
        visible: !!service.message
        text: service.message
        color: service.available ? Theme.accent : Theme.dangerText
        Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
    }
    Item { Layout.fillHeight: true }
    ActionButton {
        id: refreshButton
        objectName: "battery-refresh"
        text: service.busy ? "Reading…" : "Refresh battery status"
        enabled: !service.busy
        onClicked: service.refresh()
    }
}
