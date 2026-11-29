import QtQuick
import QtQuick.Controls as Controls
import QtQuick.Layouts

ColumnLayout {
    id: root
    required property var shell
    readonly property var service: shell.updateService
    readonly property var status: service.status || {}
    readonly property var remote: status.remote || {}
    readonly property bool idle: service.started && service.available && !service.busy
    readonly property bool updating: service.terminalOpen || !!status.update_active
    property bool waitingForFocus: true
    implicitHeight: 640
    spacing: 12
    function revision(value) { return value ? value.slice(0, 12) : "Unknown"; }
    function focusInitial() {
        if (checkButton.enabled) { checkButton.forceActiveFocus(Qt.TabFocusReason); waitingForFocus = false; }
        else if (refreshButton.enabled) { refreshButton.forceActiveFocus(Qt.TabFocusReason); waitingForFocus = false; }
    }
    Shortcut { sequence: "Alt+C"; enabled: checkButton.enabled; autoRepeat: false; onActivated: service.check() }
    Shortcut { sequence: "Alt+U"; enabled: updateButton.enabled; autoRepeat: false; onActivated: service.update() }
    Shortcut { sequence: "Alt+R"; enabled: refreshButton.enabled; autoRepeat: false; onActivated: service.refresh() }
    RowLayout {
        Layout.fillWidth: true
        CommandIcon { name: "software-update-available"; color: Theme.accent; Layout.preferredWidth: 26; Layout.preferredHeight: 26 }
        Label { text: "Desktop updates"; font.pixelSize: 20; font.weight: Font.Medium; Layout.fillWidth: true }
        Label { text: status.machine || ""; color: Theme.muted }
    }
    Label {
        text: "Cached status only. Opening this panel never fetches or installs."
        color: Theme.muted; wrapMode: Text.WordWrap; elide: Text.ElideNone; Layout.fillWidth: true
    }
    GridLayout {
        Layout.fillWidth: true; columns: 2; columnSpacing: 18; rowSpacing: 8
        Label { text: "Checkout revision"; color: Theme.muted }
        Label { text: root.revision(status.checkout_revision); font.family: Theme.mono; Layout.fillWidth: true }
        Label { text: "Last verified deployment"; color: Theme.muted }
        Label {
            text: status.last_verified_revision ? root.revision(status.last_verified_revision)
                : status.last_verified_checked ? "Not yet recorded" : "Unknown until status can be inspected"
            wrapMode: Text.WordWrap; elide: Text.ElideNone; Layout.fillWidth: true
        }
        Label { text: "Cached origin/main"; color: Theme.muted }
        Label { text: root.revision(remote.revision); font.family: Theme.mono; Layout.fillWidth: true }
    }
    Label {
        Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
        text: !service.available ? "Reading cached status…"
            : root.updating ? "An update terminal or deployment is active."
            : remote.behind > 0 ? remote.behind + " incoming commits in cached metadata."
            : remote.revision ? "No incoming commits in cached metadata. This is not a live network check."
            : "Remote metadata is unavailable."
        color: root.updating || remote.behind > 0 ? Theme.accent : Theme.text
    }
    Label {
        Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone; color: Theme.muted
        text: service.checkedAt ? "Last successful network check in this panel: " + service.checkedAt
            : "No network check performed in this panel."
        font.pixelSize: 12
    }
    Controls.ScrollView {
        Layout.fillWidth: true; Layout.fillHeight: true
        Layout.minimumHeight: 130
        contentWidth: availableWidth
        clip: true
        Controls.ScrollBar.vertical: ScrollHandle {}
        ColumnLayout {
            width: parent.width
            spacing: 12
            Label {
                visible: (status.blockers || []).length > 0
                text: "Needs attention\n" + (status.blockers || []).join("\n")
                color: Theme.dangerText; Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
            }
            Label {
                visible: (status.missing_dependencies || []).length > 0 || !!status.authentication_refresh_required
                text: "The interactive updater will request separate approval for new packages or root-owned authentication files."
                color: Theme.accent; Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
            }
            Label {
                text: "Refresh scope\n" + ((status.refresh || []).join(", ") || "No changes identified in the current checkout")
                Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
            }
            Label {
                visible: (status.incoming_changes || []).length > 0
                text: "Cached incoming changes\n" + (status.incoming_changes || []).join("\n")
                color: Theme.muted; font.pixelSize: 12; Layout.fillWidth: true; wrapMode: Text.WrapAnywhere; elide: Text.ElideNone
            }
            Repeater {
                model: status.setup_options || []
                ColumnLayout {
                    required property var modelData
                    id: setupStep
                    Layout.fillWidth: true; spacing: 6
                    Label {
                        text: setupStep.modelData.reason
                        color: Theme.accent; Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
                    }
                    ActionButton {
                        objectName: "updates-" + (setupStep.modelData.id || "unsupported-step")
                        text: setupStep.modelData.title || "Setup unavailable"
                        enabled: root.idle && !root.updating && !!status.can_update && !!setupStep.modelData.ready
                        onClicked: service.setup(setupStep.modelData.id)
                    }
                    Label {
                        text: setupStep.modelData.ready
                            ? "Opens a terminal for setup and approval. It does not remove apps."
                            : "Update the checkout first to make this setup available."
                        color: Theme.muted; font.pixelSize: 12; Layout.fillWidth: true
                        wrapMode: Text.WordWrap; elide: Text.ElideNone
                    }
                }
            }
            Label {
                visible: (status.manual_review || []).length > 0
                text: "Manual review required\n" + (status.manual_review || []).join("\n")
                color: Theme.muted; font.pixelSize: 12; Layout.fillWidth: true; wrapMode: Text.WrapAnywhere; elide: Text.ElideNone
            }
            Label {
                text: "Last recorded checks\n" + (Object.keys(status.checks || {}).map(key =>
                    key.replace(/_/g, " ") + ": " + status.checks[key]).join("\n") || "No detailed check record available")
                color: Theme.muted; font.pixelSize: 12; Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
            }
        }
    }
    Label {
        objectName: "updates-message"
        visible: !!service.message; text: service.message
        Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone; color: Theme.text
        Accessible.role: Accessible.AlertMessage
    }
    RowLayout {
        Layout.fillWidth: true; spacing: 8
        ActionButton {
            id: checkButton
            objectName: "updates-check"
            text: service.busy ? "Working…" : "Check for updates"
            enabled: root.idle && !root.updating && !!status.can_check
            onClicked: service.check()
            onEnabledChanged: if (enabled && root.waitingForFocus) Qt.callLater(root.focusInitial)
        }
        Label { text: "Alt+C"; color: Theme.good; font.pixelSize: 11 }
        Item { Layout.fillWidth: true }
        ActionButton {
            id: refreshButton
            objectName: "updates-refresh"; text: "Refresh status"; enabled: !service.busy
            onClicked: service.refresh()
        }
        ActionButton {
            id: updateButton
            objectName: "updates-update"; text: "Review and update…"
            enabled: root.idle && !root.updating && !!status.can_update
            onClicked: service.update()
        }
    }
    Label {
        text: "Alt+R  Refresh cached status     Alt+U  Review/update in Ghostty\nNo unattended sudo, login/keyring migration, app removal, logout or reboot."
        color: Theme.muted; font.pixelSize: 11
        Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
    }
}
