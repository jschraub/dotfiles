import QtQuick
import QtQuick.Layouts
import QtQuick.Controls as Controls
import "Focus.js" as Focus

ColumnLayout {
    id: root
    required property var service
    property string query: ""
    property string selectedID: ""
    readonly property var history: service.history
    readonly property var filtered: (history.items || []).filter(item =>
        (item.title + " " + item.id).toLowerCase().includes(query.toLowerCase()))
    readonly property var selected: filtered.find(item => item.id === selectedID) || null
    readonly property bool idle: service.canWork && !service.historyBusy && !service.askBusy
        && !service.workBusy && !service.loadRequest && !service.restoreChatID
    readonly property bool reviewing: !!service.historyPlan
    onFilteredChanged: {
        if (!filtered.some(item => item.id === selectedID)) selectedID = selectedID ? "" : filtered.length ? filtered[0].id : "";
        Qt.callLater(() => list.currentIndex = root.filtered.findIndex(item => item.id === root.selectedID));
    }
    onSelectedIDChanged: Qt.callLater(() => list.currentIndex = root.filtered.findIndex(item => item.id === root.selectedID))
    spacing: 10
    function focusInitial() { search.forceActiveFocus(Qt.TabFocusReason); }
    function resume() {
        if (!idle || !selected || !selected.managed) return;
        service.send("load", { id: selected.id });
        service.mode = "ask";
    }
    function date(value) { return value ? Qt.formatDateTime(new Date(value), "d MMM yyyy HH:mm") : "Date unavailable"; }
    RowLayout {
        Layout.fillWidth: true
        SearchField {
            id: search
            objectName: "ask-history-search"
            Layout.fillWidth: true
            placeholderText: "Find a loaded Ask conversation…"
            text: root.query
            enabled: !root.reviewing
            onTextChanged: if (activeFocus) root.query = text
            Keys.onReturnPressed: event => { if (!event.isAutoRepeat) root.resume(); }
            Keys.onDownPressed: Focus.row(list, Math.max(0, list.currentIndex + 1))
            Keys.onUpPressed: Focus.row(list, list.currentIndex - 1)
        }
        SelectField {
            objectName: "ask-history-filter"
            Layout.preferredWidth: 145
            model: [{ label: "Recent", value: "active" }, { label: "Archived", value: "archived" },
                    { label: "All", value: "all" }]
            textRole: "label"
            currentIndex: ["active", "archived", "all"].indexOf(history.filter)
            enabled: service.canWork && !service.historyBusy && !root.reviewing
            Accessible.name: "Ask archive filter"
            onActivated: index => service.historyAction("history-list", { reset: true, filter: model[index].value })
        }
    }
    Label {
        text: (history.items || []).length + " loaded · Titles only; conversations stay in OpenCode."
            + (history.checkedAt ? "\nHistory read " + Qt.formatDateTime(new Date(history.checkedAt), "HH:mm") : "")
        color: Theme.muted; font.pixelSize: 12; Layout.fillWidth: true
        wrapMode: Text.WordWrap; elide: Text.ElideNone
    }
    ListView {
        id: list
        objectName: "ask-history-list"
        Layout.fillWidth: true; Layout.fillHeight: true; Layout.minimumHeight: 140
        model: root.filtered; clip: true; spacing: 5
        currentIndex: root.filtered.findIndex(item => item.id === root.selectedID)
        Controls.ScrollBar.vertical: ScrollHandle {}
        delegate: ActionButton {
            required property var modelData
            required property int index
            objectName: "ask-history-row-" + index
            width: list.width; implicitHeight: 64
            selected: root.selectedID === modelData.id
            enabled: !root.reviewing && !service.historyBusy
            text: modelData.title
            Accessible.description: root.date(modelData.updated) + (modelData.archived ? ". Archived" : "")
            onClicked: root.selectedID = modelData.id
            onActiveFocusChanged: if (activeFocus) root.selectedID = modelData.id
            Keys.onDownPressed: Focus.row(list, index + 1)
            Keys.onUpPressed: Focus.row(list, index - 1)
            contentItem: ColumnLayout {
                Label { text: modelData.title; color: root.selectedID === modelData.id ? Theme.accent : Theme.text; Layout.fillWidth: true }
                Label {
                    text: root.date(modelData.updated) + (modelData.archived ? " · Archived" : "")
                        + (modelData.active ? " · Running" : "") + (!modelData.managed ? " · Custom policy; use OpenCode" : "")
                        + (service.retentionDays > 0 && modelData.updated > 0
                           && Date.now() - modelData.updated > service.retentionDays * 86400000 ? " · Older than retention" : "")
                    color: Theme.muted; font.pixelSize: 11; Layout.fillWidth: true
                }
            }
        }
        Label {
            anchors.centerIn: parent; width: parent.width
            visible: list.count === 0
            text: service.historyBusy ? "Loading Ask history…" : !service.connected ? "Reconnect to read history"
                : root.query ? "No matching loaded conversations" : "No conversations in this view"
            color: Theme.muted; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap
        }
    }
    RowLayout {
        Layout.fillWidth: true
        ActionButton {
            objectName: "ask-history-open"; text: "Open conversation"
            enabled: root.idle && !!root.selected && root.selected.managed && !root.reviewing
            onClicked: root.resume()
        }
        ActionButton {
            objectName: "ask-history-archive"
            text: root.selected && root.selected.archived ? "Restore" : "Archive"
            enabled: root.idle && !!root.selected && root.selected.managed && !root.selected.active && !root.reviewing
            onClicked: service.historyAction("history-archive", { id: root.selected.id, archived: !root.selected.archived })
        }
        ActionButton {
            objectName: "ask-history-review-delete"; text: "Review deletion…"; dangerous: true
            enabled: root.idle && !!root.selected && root.selected.managed && !root.selected.active && !root.reviewing
            onClicked: service.historyAction("history-plan", { id: root.selected.id })
        }
    }
    RowLayout {
        Layout.fillWidth: true
        ActionButton {
            objectName: "ask-history-more"; text: "Load older"
            visible: !!history.more
            enabled: service.canWork && !service.historyBusy && !root.reviewing
            onClicked: service.historyAction("history-list", {})
        }
        Item { Layout.fillWidth: true }
        ActionButton {
            objectName: "ask-history-cleanup"
            text: "Review old conversations…"
            enabled: root.idle && service.retentionDays > 0 && !root.reviewing
            onClicked: service.historyAction("history-plan", {})
        }
    }
    Label {
        text: service.retentionDays ? "Retention: " + service.retentionDays + " days. Cleanup reviews up to 10 old, idle conversations from the loaded view. It never runs automatically."
            : "Retention: keep forever. Choose a review period in Settings. You can still delete individual conversations explicitly."
        color: Theme.muted; font.pixelSize: 11
        Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
    }
    Label {
        visible: !!history.limited
        text: "Showing up to 500 conversations. Use OpenCode for older history."
        color: Theme.muted; font.pixelSize: 11; Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
    }
    ColumnLayout {
        visible: root.reviewing
        Layout.fillWidth: true; spacing: 8
        Label { text: "Review permanent deletion"; color: Theme.dangerText; font.weight: Font.Medium }
        Label {
            text: "This removes the listed conversations from OpenCode, not just this panel. There is no undo. Active, changed, custom-policy or child-bearing sessions are refused."
            color: Theme.muted; Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
        }
        Repeater {
            model: (service.historyPlan || {}).items || []
            Label {
                required property var modelData
                text: modelData.title + "\n" + modelData.id + " · " + root.date(modelData.updated)
                Layout.fillWidth: true; wrapMode: Text.WrapAnywhere; elide: Text.ElideNone; font.pixelSize: 12
            }
        }
        Repeater {
            model: (service.historyPlan || {}).skipped || []
            Label {
                required property var modelData
                text: "Kept " + modelData.id + ": " + modelData.reason
                color: Theme.muted; Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone; font.pixelSize: 11
            }
        }
        Label {
            visible: !((service.historyPlan || {}).items || []).length
            text: "No eligible conversations in the loaded history."
            color: Theme.muted; Layout.fillWidth: true
        }
        RowLayout {
            ActionButton {
                objectName: "ask-history-confirm-delete"
                text: "Delete " + (((service.historyPlan || {}).items || []).length) + " permanently"
                dangerous: true
                enabled: root.idle && !!(service.historyPlan || {}).token
                onClicked: service.historyAction("history-delete", { token: service.historyPlan.token })
            }
            ActionButton {
                objectName: "ask-history-cancel"
                text: "Cancel review"; enabled: !service.historyBusy
                onClicked: service.cancelHistoryPlan()
            }
        }
    }
}
