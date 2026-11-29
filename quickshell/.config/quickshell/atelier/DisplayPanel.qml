import QtQuick
import QtQuick.Layouts

ColumnLayout {
    id: root
    required property var shell
    readonly property var service: shell.displayService
    readonly property var status: service.status
    readonly property var outputs: status.outputs || []
    readonly property var output: outputs.find(row => row.name === outputField.currentText) || null
    readonly property var references: outputs.filter(row => row.enabled && row.dpms && (!output || row.name !== output.name))
    readonly property bool idle: service.available && !service.busy && status.supported && !status.review
    readonly property int panelHeight: 740
    spacing: 10
    function focusInitial() { refreshButton.forceActiveFocus(Qt.TabFocusReason); }
    function review(operation, value, reference) {
        if (output) service.review(output.name, operation, value, reference || "");
    }
    Label { text: "Docking and displays"; font.pixelSize: 22; font.weight: Font.DemiBold }
    Label {
        text: "Session-only changes. Review, then Apply. No configuration is saved and no dock/lid policy is replaced."
        color: Theme.muted; Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
    }
    Label {
        text: (service.available ? "" : "Stale / unavailable · ")
            + "Lid: " + (status.lid || "unknown") + " · External displays: " + outputs.filter(row => !row.internal).length
            + "\nPower: " + ((status.power || []).map(row => row.name + " " + (row.online === null ? "unknown" : row.online ? "connected" : "disconnected")).join(", ") || "not reported")
        color: Theme.muted; Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
    }
    Label {
        visible: !status.supported
        text: status.reason || "Reading display capabilities…"
        color: Theme.muted; Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
    }
    Repeater {
        model: root.outputs
        Label {
            required property var modelData
            text: modelData.name + (modelData.internal ? " · Internal" : " · External")
                + " · " + (modelData.enabled ? (modelData.dpms ? "On" : "Asleep") : "Disabled")
                + "\n" + modelData.description
                + (modelData.enabled ? "\n" + modelData.width + "×" + modelData.height + " @ " + Number(modelData.refresh).toFixed(2)
                    + " Hz · " + modelData.scale + "× · " + modelData.x + ", " + modelData.y : "")
                + "\nColor: " + modelData.color + " · " + modelData.format
                + (modelData.mirror && modelData.mirror !== "none" ? " · Mirror of " + modelData.mirror : "")
            Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone; font.pixelSize: 12
        }
    }
    Label { visible: service.available && !outputs.length; text: "No connected displays were reported."; color: Theme.muted }
    SelectField {
        id: outputField; objectName: "display-output"; Layout.fillWidth: true
        Accessible.name: "Display to configure"; model: root.outputs.map(row => row.name)
        enabled: root.idle
    }
    ActionButton {
        objectName: "display-enabled"
        text: root.output && root.output.enabled ? "Review disable display" : "Review enable display"
        enabled: root.idle && !!root.output
        onClicked: root.review("enabled", !root.output.enabled)
    }
    RowLayout {
        Layout.fillWidth: true
        SelectField {
            id: modeField; objectName: "display-mode"; Layout.fillWidth: true
            Accessible.name: "Advertised display mode"; model: root.output ? root.output.modes : []
            enabled: root.idle && !!root.output && root.output.enabled
        }
        ActionButton {
            objectName: "display-review-mode"; text: "Review mode"
            enabled: modeField.enabled && modeField.currentIndex >= 0
            onClicked: root.review("mode", modeField.currentText)
        }
    }
    RowLayout {
        Layout.fillWidth: true
        SelectField {
            id: scaleField; objectName: "display-scale"; Layout.fillWidth: true
            Accessible.name: "Display scale"; model: ["1", "1.25", "1.5", "1.75", "2", "2.5", "3"]
            enabled: root.idle && !!root.output && root.output.enabled
        }
        ActionButton {
            objectName: "display-review-scale"; text: "Review scale"
            enabled: scaleField.enabled
            onClicked: root.review("scale", Number(scaleField.currentText))
        }
    }
    RowLayout {
        Layout.fillWidth: true
        SelectField {
            id: relationField; objectName: "display-relation"; Layout.fillWidth: true
            Accessible.name: "Relative display position"; model: ["right", "left", "above", "below"]
            enabled: root.idle && root.references.length > 0 && !!root.output && root.output.enabled
        }
        SelectField {
            id: referenceField; objectName: "display-reference"; Layout.fillWidth: true
            Accessible.name: "Reference display"; model: root.references.map(row => row.name)
            enabled: relationField.enabled
        }
        ActionButton {
            objectName: "display-review-position"; text: "Review position"
            enabled: referenceField.enabled && referenceField.currentIndex >= 0
            onClicked: root.review("position", relationField.currentText, referenceField.currentText)
        }
    }
    Label {
        visible: !!status.review
        text: status.review ? "Review: " + status.review.summary + "\nThis can briefly blank the display or move windows. Apply only when ready." : ""
        color: Theme.accent; Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
    }
    RowLayout {
        visible: !!status.review
        ActionButton {
            objectName: "display-apply"; text: "Apply reviewed change"
            enabled: service.available && !service.busy && !!status.review
            onClicked: service.apply()
        }
        ActionButton {
            objectName: "display-cancel"; text: "Cancel"
            enabled: !service.busy
            onClicked: service.cancel()
        }
    }
    Label {
        visible: !!service.message; text: service.message
        color: service.available ? Theme.accent : Theme.dangerText
        Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
    }
    Label {
        text: "Existing lid, suspend and hotplug rules can supersede session changes. Mirrored layouts are read-only here. Refresh never reapplies a change."
        color: Theme.muted; font.pixelSize: 11
        Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
    }
    Item { Layout.fillHeight: true }
    ActionButton {
        id: refreshButton; objectName: "display-refresh"
        text: service.busy ? "Reading…" : "Refresh displays"; enabled: !service.busy
        onClicked: service.refresh()
    }
}
