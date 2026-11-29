import QtQuick
import QtQuick.Controls as Controls
import QtQuick.Layouts

ColumnLayout {
    id: root
    required property var shell
    readonly property var service: shell.updateService
    readonly property var status: service.status || {}
    readonly property var remote: status.remote || {}
    readonly property var setup: service.setupAudit || {}
    readonly property bool idle: service.started && service.available && !service.busy
    readonly property bool updating: service.terminalOpen || !!status.update_active
    property bool waitingForFocus: true
    implicitHeight: 640
    spacing: 12
    function revision(value) { return value ? value.slice(0, 12) : "Unknown"; }
    function focusInitial() {
        if (applyButton.enabled) { applyButton.forceActiveFocus(Qt.TabFocusReason); waitingForFocus = false; }
        else if (checkButton.enabled) { checkButton.forceActiveFocus(Qt.TabFocusReason); waitingForFocus = false; }
        else if (refreshButton.enabled) { refreshButton.forceActiveFocus(Qt.TabFocusReason); waitingForFocus = false; }
    }
    Shortcut { sequence: "Alt+C"; enabled: checkButton.enabled; autoRepeat: false; onActivated: service.check() }
    Shortcut { sequence: "Alt+U"; enabled: updateButton.enabled; autoRepeat: false; onActivated: service.update() }
    Shortcut { sequence: "Alt+R"; enabled: refreshButton.enabled; autoRepeat: false; onActivated: service.refresh() }
    Shortcut { sequence: "Alt+S"; enabled: applyButton.enabled; autoRepeat: false; onActivated: service.applySetup() }
    Shortcut { sequence: "Alt+M"; enabled: profileButton.enabled; autoRepeat: false; onActivated: service.configureSetup() }
    RowLayout {
        Layout.fillWidth: true
        CommandIcon { name: "software-update-available"; color: Theme.accent; Layout.preferredWidth: 26; Layout.preferredHeight: 26 }
        Label { text: "Dotfiles setup and updates"; font.pixelSize: 20; font.weight: Font.Medium; Layout.fillWidth: true }
        Label { text: setup.machine || status.machine || ""; color: Theme.muted }
    }
    Label {
        text: "Read-only setup audit and cached repository status. Opening never fetches, installs or removes."
        color: Theme.muted; wrapMode: Text.WordWrap; elide: Text.ElideNone; Layout.fillWidth: true
    }
    GridLayout {
        Layout.fillWidth: true; columns: 2; columnSpacing: 18; rowSpacing: 8
        Label { text: "Checkout revision"; color: Theme.muted }
        Label { text: root.revision(status.checkout_revision); font.family: Theme.mono; Layout.fillWidth: true }
        Label { text: "Last updater verification"; color: Theme.muted }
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
                text: !setup.available ? (setup.error || "Inspecting the current setup…")
                    : "Current setup audit\n" + ((setup.counts || {}).OK || 0) + " matching checks   "
                      + ((setup.counts || {}).DRIFT || 0) + " drift   "
                      + ((setup.counts || {}).UNKNOWN || 0) + " unverified"
                color: !setup.available || (setup.counts || {}).DRIFT ? Theme.accent : Theme.text
                Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
            }
            Label {
                visible: !!setup.checked_at
                text: "Audited now against this checkout, not completion receipts.\n" + (setup.checked_at || "")
                color: Theme.muted; font.pixelSize: 12; Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
            }
            Repeater {
                model: setup.components || []
                RowLayout {
                    required property var modelData
                    id: componentRow
                    Layout.fillWidth: true
                    Label { text: componentRow.modelData.id; Layout.fillWidth: true }
                    Label { text: componentRow.modelData.mode === "preserve" ? "Preserve selection" : componentRow.modelData.required ? "Required" : "Not selected"; color: Theme.muted; font.pixelSize: 12 }
                    Label {
                        text: componentRow.modelData.state === "NOT_APPLICABLE" ? "Not applicable" : componentRow.modelData.state
                        color: componentRow.modelData.state === "OK" ? Theme.good : componentRow.modelData.state === "DRIFT" ? Theme.dangerText : Theme.muted
                    }
                }
            }
            Label {
                visible: !!setup.matrix_update
                text: "Matrix Studio\n" + ((setup.matrix_update || {}).detail || "")
                color: (setup.matrix_update || {}).state === "DRIFT" ? Theme.accent : Theme.muted
                Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
            }
            Label {
                visible: !!setup.apply_blocker
                text: setup.apply_blocker || ""
                color: Theme.dangerText; Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
            }
            Label {
                visible: !!setup.available
                text: (setup.retired_installed || []).length + " explicitly retired packages detected. Unrelated installed apps are kept."
                color: (setup.retired_installed || []).length ? Theme.accent : Theme.muted
                Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
            }
            Repeater {
                model: (setup.findings || []).filter(f => f.state !== "OK")
                Label {
                    required property var modelData
                    text: modelData.state + "   " + modelData.component + "\n" + modelData.label
                        + (modelData.detail ? "\n" + modelData.detail : "")
                    color: modelData.state === "DRIFT" ? Theme.dangerText : Theme.muted
                    font.pixelSize: 12; Layout.fillWidth: true; wrapMode: Text.WrapAnywhere; elide: Text.ElideNone
                }
            }
            Repeater {
                model: setup.manual || []
                Label {
                    required property var modelData
                    text: "Separate review   " + modelData.id + "\n" + modelData.reason
                    color: Theme.accent; Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
                }
            }
            Label {
                visible: (status.incoming_changes || []).length > 0
                text: "Cached incoming source changes (not setup findings)\n" + (status.incoming_changes || []).join("\n")
                color: Theme.muted; font.pixelSize: 12; Layout.fillWidth: true; wrapMode: Text.WrapAnywhere; elide: Text.ElideNone
            }
            Label {
                text: "Machine preferences\n" + (setup.profile || "Profile could not be loaded")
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
            objectName: "updates-refresh"; text: "Reaudit setup"; enabled: !service.busy
            onClicked: service.refresh()
        }
        ActionButton {
            id: profileButton
            objectName: "updates-profile"; text: "Machine settings…"; enabled: root.idle && !root.updating
            onClicked: service.configureSetup()
        }
    }
    RowLayout {
        Layout.fillWidth: true
        ActionButton {
            id: applyButton
            objectName: "updates-apply"; text: "Review and apply setup…"
            enabled: root.idle && !root.updating && !!setup.can_apply
            onClicked: service.applySetup()
            onEnabledChanged: if (enabled && root.waitingForFocus) Qt.callLater(root.focusInitial)
        }
        Label { text: "Alt+S"; color: Theme.good; font.pixelSize: 11 }
        Item { Layout.fillWidth: true }
        ActionButton {
            id: updateButton
            objectName: "updates-update"; text: "Review and update…"
            enabled: root.idle && !root.updating && !!status.can_update
            onClicked: service.update()
        }
    }
    Label {
        text: "Alt+R  Reaudit   Alt+S  Apply setup   Alt+M  Machine settings   Alt+U  Update checkout\nRepairs are reviewed in Ghostty. Retired-package removal needs separate approval. No automatic authentication migration."
        color: Theme.muted; font.pixelSize: 11
        Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
    }
}
