import QtQuick
import QtQuick.Controls as Controls
import QtQuick.Layouts

Item {
    id: root
    required property var shell
    readonly property var service: shell.updateService
    readonly property var status: service.status || {}
    readonly property var remote: status.remote || {}
    readonly property var setup: service.setupAudit || {}
    readonly property var counts: setup.counts || {}
    readonly property bool idle: service.started && service.available && !service.busy
    readonly property bool updating: service.terminalOpen || !!status.update_active
    readonly property bool needsDeployment: remote.behind > 0 || status.verified_current_checkout === false
        || !!status.authentication_refresh_required || (status.missing_dependencies || []).length > 0
        || (!!setup.matrix_update && setup.matrix_update.state === "DRIFT")
    readonly property bool needsSetup: !!counts.DRIFT || (setup.retired_installed || []).length > 0
        || (setup.manual || []).length > 0 || (setup.repair_items || []).length > 0
    property bool detailsVisible: false
    property bool waitingForFocus: true
    readonly property int panelHeight: detailsVisible ? 680 : 360
    // MenuWindow supplies the height. Audit rows must never set the outer
    // panel's minimum height or push its actions outside the clipped card.
    implicitHeight: 0

    function revision(value) { return value ? value.slice(0, 12) : "Unknown"; }
    function focusInitial() {
        if (checkButton.enabled) { checkButton.forceActiveFocus(Qt.TabFocusReason); waitingForFocus = false; }
        else if (refreshButton.enabled) { refreshButton.forceActiveFocus(Qt.TabFocusReason); waitingForFocus = false; }
        else detailsButton.forceActiveFocus(Qt.TabFocusReason);
    }
    function toggleDetails() {
        waitingForFocus = false;
        detailsVisible = !detailsVisible;
        if (!detailsVisible && scroll.contentItem) scroll.contentItem.contentY = 0;
    }
    Shortcut { sequence: "Alt+I"; autoRepeat: false; onActivated: { root.toggleDetails(); detailsButton.forceActiveFocus(Qt.ShortcutFocusReason); } }
    Shortcut { sequence: "Alt+C"; enabled: checkButton.enabled; autoRepeat: false; onActivated: service.check() }
    Shortcut { sequence: "Alt+U"; enabled: updateButton.visible && updateButton.enabled; autoRepeat: false; onActivated: service.update() }
    Shortcut { sequence: "Alt+R"; enabled: refreshButton.enabled; autoRepeat: false; onActivated: service.refresh() }
    Shortcut { sequence: "Alt+S"; enabled: applyButton.visible && applyButton.enabled; autoRepeat: false; onActivated: service.applySetup() }
    Shortcut { sequence: "Alt+M"; enabled: root.detailsVisible && root.idle && !root.updating; autoRepeat: false; onActivated: service.configureSetup() }

    ColumnLayout {
        anchors.fill: parent
        spacing: 12
        RowLayout {
            Layout.fillWidth: true
            Label { text: "Desktop updates"; font.pixelSize: 22; font.weight: Font.DemiBold; Layout.fillWidth: true }
            Label { text: root.setup.machine || root.status.machine || ""; color: Theme.muted; font.pixelSize: 12 }
            ActionButton {
                id: detailsButton
                objectName: "updates-details-toggle"
                text: "󰋽"
                accessibleToggle: true; selected: root.detailsVisible
                Accessible.name: root.detailsVisible ? "Hide update details" : "Show update details"
                hint: "Revisions, component checks and diagnostic details"
                hintShortcut: "Alt+I"
                onClicked: root.toggleDetails()
            }
        }
        Controls.ScrollView {
            id: scroll
            objectName: "updates-scroll"
            Layout.fillWidth: true; Layout.fillHeight: true
            Layout.minimumHeight: 0
            contentWidth: availableWidth
            contentHeight: body.implicitHeight
            clip: true
            Controls.ScrollBar.vertical: ScrollHandle {}
            ColumnLayout {
                id: body
                width: scroll.availableWidth
                spacing: 10
                Label { text: "Updates"; color: Theme.muted; font.pixelSize: 12 }
                Label {
                    objectName: "updates-summary"
                    text: root.updating ? "Review terminal or update is active"
                        : !service.available ? (service.busy ? "Reading update status…" : "Update status unavailable")
                        : root.remote.behind > 0 ? "Update available (cached)"
                        : root.needsDeployment ? "Desktop changes need review"
                        : root.remote.revision ? "No incoming updates (cached)" : "No cached update information"
                    font.pixelSize: 16; font.weight: Font.Medium
                    color: root.updating || root.needsDeployment ? Theme.accent : Theme.text
                    Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
                }
                Label {
                    visible: service.available && !root.updating
                    text: service.checkedAt ? "Checked online this session. Check again for the latest."
                        : "Check for updates to refresh cached status."
                    color: Theme.muted; font.pixelSize: 12
                    Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
                }
                Label { text: "Setup"; color: Theme.muted; font.pixelSize: 12 }
                Label {
                    objectName: "updates-setup-summary"
                    text: !root.setup.available ? (service.busy ? "Checking installed setup…" : "Setup audit unavailable")
                        : root.counts.DRIFT ? root.counts.DRIFT + " setup issue" + (root.counts.DRIFT === 1 ? "" : "s")
                        : "No configuration drift"
                    font.pixelSize: 16; font.weight: Font.Medium
                    color: root.counts.DRIFT ? Theme.dangerText : Theme.text
                    Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
                }
                Label {
                    visible: !!root.setup.available && !!root.counts.UNKNOWN
                    text: root.counts.UNKNOWN + " checks unverified · See information for details"
                    color: Theme.muted; font.pixelSize: 12
                    Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
                }
                Label {
                    visible: !root.setup.available && !!root.setup.error
                    text: root.setup.error || ""
                    color: Theme.dangerText; font.pixelSize: 12
                    Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
                }
                Label {
                    visible: (root.status.blockers || []).length > 0
                    text: "Update blocked: " + ((root.status.blockers || [])[0] || "")
                        + ((root.status.blockers || []).length > 1 ? "\nMore blockers in information." : "")
                    color: Theme.dangerText
                    Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
                }
                Label {
                    visible: !!root.setup.apply_blocker
                    text: root.setup.apply_blocker || ""
                    color: Theme.dangerText
                    Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
                }
                Label {
                    visible: (root.status.missing_dependencies || []).length > 0 || !!root.status.authentication_refresh_required
                    text: "Packages or authentication files need separate approval."
                    color: Theme.accent
                    Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
                }
                Label {
                    visible: (root.setup.retired_installed || []).length > 0
                    text: (root.setup.retired_installed || []).length + " retired packages need review. Nothing is removed automatically."
                    color: Theme.accent
                    Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
                }
                Label {
                    visible: !!root.setup.matrix_update && root.setup.matrix_update.state === "DRIFT"
                    text: "Matrix Studio update available"
                    color: Theme.accent; Layout.fillWidth: true
                }
                Label {
                    objectName: "updates-message"
                    visible: !!service.message; text: service.message
                    Accessible.role: Accessible.AlertMessage
                    Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
                }
                Loader {
                    active: root.detailsVisible
                    Layout.fillWidth: true
                    sourceComponent: ColumnLayout {
                        spacing: 12
                        Rectangle { Layout.fillWidth: true; height: 1; color: Theme.line }
                        Label { text: "Details"; font.pixelSize: 17; font.weight: Font.Medium }
                        GridLayout {
                            Layout.fillWidth: true; columns: 2; columnSpacing: 18; rowSpacing: 8
                            Label { text: "Checkout revision"; color: Theme.muted }
                            Label { text: root.revision(root.status.checkout_revision); font.family: Theme.mono; Layout.fillWidth: true }
                            Label { text: "Last updater verification"; color: Theme.muted }
                            Label {
                                text: root.status.last_verified_revision ? root.revision(root.status.last_verified_revision)
                                    : root.status.last_verified_checked ? "Not yet recorded" : "Unavailable"
                                Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
                            }
                            Label { text: "Cached origin/main"; color: Theme.muted }
                            Label { text: root.revision(root.remote.revision); font.family: Theme.mono; Layout.fillWidth: true }
                        }
                        Label {
                            text: service.checkedAt ? "Last successful network check in this panel: " + service.checkedAt
                                : "No network check performed in this panel."
                            color: Theme.muted; font.pixelSize: 12
                            Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
                        }
                        Label {
                            text: (root.counts.OK || 0) + " matching checks · " + (root.counts.DRIFT || 0) + " drift · "
                                + (root.counts.UNKNOWN || 0) + " unverified"
                                + (root.setup.checked_at ? "\nAudit completed: " + root.setup.checked_at : "")
                                + "\nInstalled state is checked against this checkout, not completion receipts."
                            color: Theme.muted; font.pixelSize: 12
                            Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
                        }
                        Repeater {
                            model: root.setup.components || []
                            RowLayout {
                                id: componentRow
                                required property var modelData
                                Layout.fillWidth: true
                                Label { text: componentRow.modelData.id; Layout.fillWidth: true }
                                Label {
                                    text: componentRow.modelData.mode === "preserve" ? "Preserve selection" : componentRow.modelData.required ? "Required" : "Not selected"
                                    color: Theme.muted; font.pixelSize: 12
                                }
                                StatusBadge { statusCode: componentRow.modelData.state }
                            }
                        }
                        Label {
                            visible: !!root.setup.matrix_update
                            text: "Matrix Studio\n" + ((root.setup.matrix_update || {}).detail || "")
                            color: Theme.muted; font.pixelSize: 12
                            Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
                        }
                        Label {
                            visible: (root.status.blockers || []).length > 1
                            text: (root.status.blockers || []).join("\n")
                            color: Theme.dangerText
                            Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
                        }
                        Repeater {
                            model: (root.setup.findings || []).filter(f => f.state !== "OK")
                            Label {
                                required property var modelData
                                text: modelData.state + "   " + modelData.component + "\n" + modelData.label
                                    + (modelData.detail ? "\n" + modelData.detail : "")
                                color: modelData.state === "DRIFT" ? Theme.dangerText : Theme.muted
                                font.pixelSize: 12; Layout.fillWidth: true; wrapMode: Text.WrapAnywhere; elide: Text.ElideNone
                            }
                        }
                        Repeater {
                            model: root.setup.manual || []
                            Label {
                                required property var modelData
                                text: "Separate review · " + modelData.id + "\n" + modelData.reason
                                color: Theme.accent; Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
                            }
                        }
                        Label {
                            visible: (root.status.incoming_changes || []).length > 0
                            text: "Cached incoming source changes (not setup findings)\n" + (root.status.incoming_changes || []).join("\n")
                            color: Theme.muted; font.pixelSize: 12
                            Layout.fillWidth: true; wrapMode: Text.WrapAnywhere; elide: Text.ElideNone
                        }
                        Label {
                            objectName: "updates-details-end"
                            text: "Machine preferences\n" + (root.setup.profile || "Profile could not be loaded")
                            color: Theme.muted; font.pixelSize: 12
                            Layout.fillWidth: true; wrapMode: Text.WrapAnywhere; elide: Text.ElideNone
                        }
                        ActionButton {
                            objectName: "updates-profile"; text: "Machine settings…"
                            enabled: root.idle && !root.updating
                            hintShortcut: "Alt+M"
                            onClicked: service.configureSetup()
                        }
                        Label {
                            text: "Alt+R  Refresh · Alt+S  Review setup · Alt+M  Machine settings · Alt+U  Review update\nRepairs open in Ghostty. Removal and authentication changes require separate approval."
                            color: Theme.muted; font.pixelSize: 11
                            Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
                        }
                    }
                }
            }
        }
        Flow {
            Layout.fillWidth: true
            Layout.preferredHeight: implicitHeight
            spacing: 8
            ActionButton {
                id: checkButton
                objectName: "updates-check"; text: service.busy ? "Working…" : "Check for updates"
                enabled: root.idle && !root.updating && !!root.status.can_check
                hintShortcut: "Alt+C"
                onClicked: service.check()
                onEnabledChanged: if (enabled && root.waitingForFocus) Qt.callLater(root.focusInitial)
            }
            ActionButton {
                id: refreshButton
                objectName: "updates-refresh"; text: "Refresh"
                Accessible.name: "Reaudit setup and refresh cached status"
                enabled: !service.busy
                hintShortcut: "Alt+R"
                onClicked: service.refresh()
                onEnabledChanged: if (enabled && root.waitingForFocus) Qt.callLater(root.focusInitial)
            }
            ActionButton {
                id: applyButton
                objectName: "updates-apply"; text: "Review setup…"
                visible: root.needsSetup
                enabled: root.idle && !root.updating && !!root.setup.can_apply
                hintShortcut: "Alt+S"
                onClicked: service.applySetup()
            }
            ActionButton {
                id: updateButton
                objectName: "updates-update"; text: "Review update…"
                visible: root.needsDeployment
                enabled: root.idle && !root.updating && !!root.status.can_update
                hintShortcut: "Alt+U"
                onClicked: service.update()
            }
        }
        Label {
            text: root.needsSetup || root.needsDeployment ? "Changes open a review terminal. Nothing is applied on open."
                : "Checking and refreshing are read-only."
            color: Theme.muted; font.pixelSize: 11
            Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
        }
    }
}
