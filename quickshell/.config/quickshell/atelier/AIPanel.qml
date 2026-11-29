import QtQuick
import QtQuick.Controls as Controls
import QtQuick.Layouts
import "Focus.js" as Focus

ColumnLayout {
    id: root
    required property var shell
    readonly property var service: shell.aiService
    readonly property int panelHeight: 760
    readonly property var issue: service.actionIssue || service.connectionIssue || null
    property bool creating: false
    property var newModel: null
    property string workSearch: service.filter
    readonly property var filtered: service.sessions.filter(s =>
        (s.title + " " + s.directory).toLowerCase().includes(workSearch.toLowerCase()))
    onFilteredChanged: Qt.callLater(() => {
        const selected = service.selectedSession;
        const next = root.filtered.find(s => selected && s.id === selected.id) || root.filtered[0] || null;
        service.selectedSession = next;
        workList.currentIndex = next ? root.filtered.findIndex(s => s.id === next.id) : -1;
    })
    spacing: 10
    function focusInitial() {
        if (service.mode === "work") workFilter.forceActiveFocus(Qt.TabFocusReason);
        else if (service.mode === "ask") prompt.forceActiveFocus(Qt.TabFocusReason);
        else if (service.mode === "history") historyPanel.focusInitial();
        else settingsButton.forceActiveFocus(Qt.TabFocusReason);
    }
    Connections {
        target: root.service
        function onModeChanged() {
            if (root.service.mode === "history") root.service.openHistory();
            else root.service.cancelHistoryPlan();
            if (root.service.mode === "ask" && root.service.chat.model)
                root.service.selectedModel = root.service.chat.model;
            Qt.callLater(root.focusInitial);
        }
        function onWorkFinished(action, ok) {
            if (action === "create" && ok) {
                root.creating = false; root.workSearch = ""; Qt.callLater(root.focusInitial);
            }
        }
    }
    function dismiss() {
        if (service.mode === "history" && service.historyPlan && !service.historyBusy) {
            service.cancelHistoryPlan(); return true;
        }
        if (!creating || service.mode !== "work") return false;
        creating = false;
        focusInitial();
        return true;
    }
    Shortcut { sequence: "Alt+A"; onActivated: { service.mode = "ask"; root.focusInitial(); } }
    Shortcut { sequence: "Alt+W"; onActivated: { service.mode = "work"; root.focusInitial(); } }
    Shortcut { sequence: "Alt+H"; onActivated: { service.mode = "history"; root.focusInitial(); } }
    Shortcut { sequence: "Alt+R"; onActivated: service.refresh() }
    Shortcut { sequence: "Ctrl+L"; onActivated: root.focusInitial() }
    Shortcut { sequence: "Ctrl+Return"; onActivated: {
        if (service.mode === "ask") service.submitAsk();
        else if (service.mode === "work" && service.canWork && !root.creating && service.selectedSession && service.workDraft.trim())
            service.work("prompt", { id: service.selectedSession.id, prompt: service.workDraft });
    } autoRepeat: false }
    RowLayout {
        Layout.fillWidth: true
        Label { text: "AI Ask and Work"; font.pixelSize: 22; font.weight: Font.DemiBold; Layout.fillWidth: true }
        ActionButton { text: "Ask"; selected: service.mode === "ask"; showShortcut: true; hintShortcut: "Alt+A"; onClicked: { service.mode = "ask"; root.focusInitial(); } }
        ActionButton { text: "Work"; selected: service.mode === "work"; showShortcut: true; hintShortcut: "Alt+W"; onClicked: { service.mode = "work"; root.focusInitial(); } }
        ActionButton {
            objectName: "ai-history"; text: "History"; selected: service.mode === "history"
            showShortcut: true; hintShortcut: "Alt+H"; onClicked: service.mode = "history"
        }
        ActionButton { id: settingsButton; objectName: "ai-settings"; text: "Settings"; selected: service.mode === "settings"; onClicked: service.mode = "settings" }
    }
    RowLayout {
        Layout.fillWidth: true
        Label {
            objectName: "ai-connection-status"
            text: service.statusLabel + (service.stale ? " · cached results" : "")
            color: service.connected && service.models.length ? Theme.good : service.connected ? Theme.accent : Theme.muted
            font.pixelSize: 12; Layout.fillWidth: true
        }
        Label {
            text: service.lastSynced ? "Synced " + Qt.formatDateTime(new Date(service.lastSynced), "HH:mm") : ""
            color: Theme.muted; font.pixelSize: 11
        }
    }
    Label {
        visible: service.connected && service.liveState === "disconnected"
        text: "Live updates paused. Refresh to resync; prompts are never replayed."
        color: Theme.accent; font.pixelSize: 12; Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
    }
    Rectangle {
        visible: !!service.message || !service.connected
        Layout.fillWidth: true; implicitHeight: recovery.implicitHeight + 24
        color: Theme.raised; radius: 7; border.color: Theme.line
        ColumnLayout {
            id: recovery
            anchors { left: parent.left; right: parent.right; top: parent.top; margins: 12 }
            spacing: 8
            Label {
                objectName: "ai-recovery-message"
                text: service.message || (root.issue ? root.issue.message : "Connect to OpenCode to discover models and sessions. Your drafts stay here.")
                color: service.messageKind === "error" ? Theme.dangerText : Theme.muted
                Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
            }
            RowLayout {
                visible: !!root.issue && (["setup", "connect", "settings"].includes(root.issue.recovery) || !service.started)
                ActionButton {
                    objectName: "ai-review-setup"
                    text: "Review AI setup…"; visible: !!root.issue && (root.issue.recovery === "setup" || !service.started)
                    onClicked: shell.open("updates", shell.menuScreen)
                }
                ActionButton {
                    text: "Connect provider…"; visible: !!root.issue && root.issue.recovery === "connect"
                    enabled: service.started; onClicked: service.send("connect")
                }
                ActionButton {
                    text: "Choose model"; visible: !!root.issue && root.issue.recovery === "settings"
                    onClicked: service.mode = "settings"
                }
            }
        }
    }
    SelectField {
        id: modelPicker
        objectName: "ai-model"
        visible: ["ask", "settings"].includes(service.mode)
        Layout.fillWidth: true
        model: [{ label: "OpenCode default", id: "", providerID: "" }].concat(service.models); textRole: "label"
        currentIndex: service.selectedModel ? (
            service.models.findIndex(m => m.id === service.selectedModel.id && m.providerID === service.selectedModel.providerID) < 0 ? -1
            : service.models.findIndex(m => m.id === service.selectedModel.id && m.providerID === service.selectedModel.providerID) + 1) : 0
        enabled: service.canWork && !service.askBusy && !service.loadRequest
            && (!service.chat.messages.length || service.mode === "settings")
        Accessible.name: "Ask model"
        Accessible.description: service.chat.messages.length && service.mode !== "settings"
            ? "This conversation keeps its model. Start a new conversation to change it."
            : "Choose a model without submitting a question. Alt+Down opens the list."
        displayText: currentIndex < 0 ? "Choose an available model" : currentText
        onActivated: index => service.selectedModel = index > 0 ? service.models[index - 1] : null
    }
    ColumnLayout {
        visible: service.mode === "settings"
        Layout.fillWidth: true; Layout.fillHeight: true; spacing: 12
        Label { text: "Connections stay owned by OpenCode."; font.weight: Font.Medium }
        Label {
            Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
            text: "Connect OpenAI, Claude or other providers using OpenCode's sign-in flow. Local Ollama models appear when available. Subscription sign-in and API billing are separate choices."
            color: Theme.muted
        }
        ActionButton {
            objectName: "ai-allow-web"
            text: "Allow web search and fetch for Ask"
            accessibleToggle: true; selected: service.settingsAllowWeb
            enabled: !service.askBusy
            onClicked: service.settingsAllowWeb = !service.settingsAllowWeb
        }
        Label {
            Layout.fillWidth: true; wrapMode: Text.WordWrap; color: Theme.muted; font.pixelSize: 11
            text: "Save Ask defaults to apply. Changes affect subsequent questions, not an answer already running."
        }
        SelectField {
            objectName: "ai-retention"
            Layout.fillWidth: true
            model: [{ label: "Ask history: keep forever", days: 0 }, { label: "Review conversations older than 7 days", days: 7 },
                    { label: "Review conversations older than 30 days", days: 30 }, { label: "Review conversations older than 90 days", days: 90 }]
            textRole: "label"; currentIndex: [0, 7, 30, 90].indexOf(service.settingsRetentionDays)
            Accessible.name: "Ask history retention period"
            onActivated: index => service.settingsRetentionDays = model[index].days
        }
        Label {
            text: "Retention only marks old conversations for review in History. Saving never deletes or archives anything."
            color: Theme.muted; font.pixelSize: 11; Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
        }
        RowLayout {
            ActionButton { text: "Connect providers ↗"; enabled: service.started; onClicked: service.send("connect") }
            ActionButton { text: "Provider configuration ↗"; enabled: service.started; onClicked: service.send("edit-config") }
        }
        RowLayout {
            ActionButton { text: "Provider guide ↗"; enabled: service.started; onClicked: service.send("provider-config") }
            ActionButton {
                objectName: "ai-save-defaults"
                text: "Save Ask defaults"; enabled: service.canWork && !service.askBusy
                onClicked: service.send("preferences", { model: service.selectedModel, allowWeb: service.settingsAllowWeb,
                    retentionDays: service.settingsRetentionDays })
            }
        }
        Repeater {
            model: service.providers
            Label { required property var modelData; text: modelData.name + "  " + modelData.activation; color: Theme.muted; Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone }
        }
        Item { Layout.fillHeight: true }
        Label {
            Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone; color: Theme.muted
            text: "No provider keys are stored in Atelier. Ask and Work conversations live in OpenCode. Web access follows your Ask setting. File, shell and desktop tools stay denied. Existing ChatGPT website history is not imported."
        }
    }
    AskHistoryPanel {
        id: historyPanel
        objectName: "ai-history-panel"
        visible: service.mode === "history"
        Layout.fillWidth: true; Layout.fillHeight: true
        service: root.service
    }
    ColumnLayout {
        visible: service.mode === "ask"
        Layout.fillWidth: true; Layout.fillHeight: true; spacing: 10
        RowLayout {
            Layout.fillWidth: true
            Label { text: service.targetLabel; color: Theme.muted; Layout.fillWidth: true; font.pixelSize: 12; wrapMode: Text.WordWrap; elide: Text.ElideNone }
            ActionButton {
                objectName: "ai-new-conversation"; text: "New conversation"
                enabled: service.connected && !service.askBusy && !service.historyBusy && !service.loadRequest
                hint: "Start a separate conversation without discarding your draft"
                onClicked: service.newQuestion()
            }
        }
        ListView {
            id: conversation
            Layout.fillWidth: true; Layout.fillHeight: true; Layout.minimumHeight: 140
            clip: true; spacing: 12
            model: service.chat.messages
            property bool followTail: true
            onMovementEnded: followTail = atYEnd
            onContentHeightChanged: if (followTail) Qt.callLater(() => conversation.positionViewAtEnd())
            Controls.ScrollBar.vertical: ScrollHandle {}
            delegate: ColumnLayout {
                required property var modelData
                width: conversation.width; spacing: 4
                Label { text: modelData.role === "user" ? "YOU" : "ANSWER"; color: Theme.accent; font.pixelSize: 10 }
                Controls.TextArea {
                    Layout.fillWidth: true
                    text: modelData.text; readOnly: true; selectByMouse: true
                    wrapMode: TextEdit.Wrap; textFormat: TextEdit.PlainText
                    color: Theme.text; font.family: Theme.font; font.pixelSize: 13
                    selectionColor: Theme.accent; selectedTextColor: Theme.background
                    background: null
                    Accessible.name: modelData.role === "user" ? "Your question" : "AI answer"
                }
            }
            Label {
                anchors.centerIn: parent; visible: conversation.count === 0
                text: "Ask a question in OpenCode.\nNo project files, clipboard reads or desktop tools."
                horizontalAlignment: Text.AlignHCenter; color: Theme.muted; wrapMode: Text.WordWrap
                width: parent.width
            }
        }
        ActionButton {
            visible: conversation.count > 0 && !conversation.atYEnd
            text: "Latest message ↓"
            onClicked: { conversation.followTail = true; conversation.positionViewAtEnd(); }
        }
        Controls.ScrollView {
            Layout.fillWidth: true; Layout.preferredHeight: 94
            clip: true
            Controls.ScrollBar.horizontal.policy: Controls.ScrollBar.AlwaysOff
            Controls.ScrollBar.vertical: ScrollHandle {}
            TextEditor {
                id: prompt
                objectName: "ai-prompt"
                text: service.draft
                onTextChanged: if (activeFocus && text !== service.draft) {
                    service.pendingSubmit = false; service.pendingLaunch = null; service.draft = text;
                }
                placeholderText: "Ask a question…  Ctrl+Enter to send"
                Accessible.name: "AI question"
                Keys.onEscapePressed: event => { if (!event.isAutoRepeat && !root.dismiss()) shell.close(); }
            }
        }
        Label {
            visible: !!service.askBlocker && !service.askBusy
            text: service.askBlocker; color: Theme.muted; font.pixelSize: 12
            Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
        }
        RowLayout {
            Layout.fillWidth: true
            ActionButton {
                text: service.askBusy ? "Thinking…" : "Ask"
                objectName: "ai-send"
                enabled: service.canAsk && !service.askBusy && service.draft.trim().length > 0
                showShortcut: true; hintShortcut: "Ctrl+Enter"; onClicked: service.submitAsk()
            }
            ActionButton {
                text: service.cancelRequest ? "Interrupting…" : "Interrupt"; visible: service.askBusy
                enabled: service.connected && !service.cancelRequest; onClicked: service.interruptAsk()
            }
            Item { Layout.fillWidth: true }
            ActionButton { text: "Open in OpenCode"; enabled: service.canWork && !!service.chat.id && !service.workBusy; onClicked: service.work("open", { id: service.chat.id }) }
        }
        SelectField {
            visible: service.asks.length > 0
            Layout.fillWidth: true; model: service.asks; textRole: "title"; currentIndex: -1
            enabled: service.canWork && !service.askBusy && !service.loadRequest
            Accessible.name: "Recent Ask conversations"
            displayText: "Resume a recent Ask conversation"
            onActivated: index => service.send("load", { id: service.asks[index].id })
        }
        Label {
            Layout.fillWidth: true; color: Theme.muted; font.pixelSize: 11; wrapMode: Text.WordWrap; elide: Text.ElideNone
            text: "History stays in OpenCode. Ask has no file, shell or desktop tools."
                + (service.allowWeb ? "\nWeb search/fetch is available when needed through OpenCode." : "\nWeb search and fetch are disabled for subsequent Ask queries.")
                + (service.chat.truncated ? "\nOlder or long messages are not shown here. Open OpenCode for the full conversation." : "")
        }
    }
    ColumnLayout {
        visible: service.mode === "work"
        Layout.fillWidth: true; Layout.fillHeight: true; spacing: 10
        RowLayout {
            Layout.fillWidth: true
            SearchField {
                id: workFilter
                Layout.fillWidth: true; placeholderText: "Find an OpenCode session…"
                text: root.workSearch
                onTextChanged: if (activeFocus) root.workSearch = text
                Keys.onDownPressed: { workList.currentIndex = Math.min(workList.count - 1, workList.currentIndex + 1); }
                Keys.onUpPressed: { workList.currentIndex = Math.max(0, workList.currentIndex - 1); }
                Keys.onReturnPressed: event => {
                    if (!event.isAutoRepeat && root.filtered[workList.currentIndex])
                        service.work("open", { id: root.filtered[workList.currentIndex].id });
                }
            }
            ActionButton { text: root.creating ? "← Back" : "New work"; enabled: !service.workBusy; onClicked: root.creating = !root.creating }
        }
        ColumnLayout {
            visible: root.creating
            Layout.fillWidth: true; spacing: 8
            SelectField {
                Layout.fillWidth: true; model: service.projects; textRole: "name"
                currentIndex: -1; displayText: currentIndex < 0 ? "Choose a known project" : currentText
                Accessible.name: "Work project"
                onActivated: index => directory.text = service.projects[index].directory
            }
            SearchField { id: directory; Layout.fillWidth: true; placeholderText: "Or enter an absolute project directory"; Accessible.name: "New work directory" }
            SelectField {
                Layout.fillWidth: true
                model: [{ label: "OpenCode's project default", id: "", providerID: "" }].concat(service.models)
                textRole: "label"; Accessible.name: "New work model"
                onActivated: index => root.newModel = index > 0 ? service.models[index - 1] : null
            }
            ActionButton {
                text: service.workBusy ? "Creating…" : "Create session"; enabled: service.canWork && directory.text.trim().length > 0 && !service.workBusy
                onClicked: {
                    service.work("create", { directory: directory.text, model: root.newModel });
                }
            }
            Label { Layout.fillWidth: true; color: Theme.muted; wrapMode: Text.WordWrap; text: "Creation does not run a prompt. Project instructions and OpenCode permissions apply when work begins."; font.pixelSize: 11 }
        }
        ListView {
            id: workList
            visible: !root.creating
            Layout.fillWidth: true; Layout.fillHeight: true; Layout.minimumHeight: 140
            model: root.filtered; currentIndex: 0; clip: true; spacing: 5
            Controls.ScrollBar.vertical: ScrollHandle {}
            onCurrentIndexChanged: if (root.filtered[currentIndex]) service.selectedSession = root.filtered[currentIndex]
            delegate: ActionButton {
                required property var modelData
                required property int index
                width: workList.width; implicitHeight: 70
                text: modelData.title
                selected: service.selectedSession && service.selectedSession.id === modelData.id
                Accessible.description: modelData.status + ". " + modelData.directory
                onClicked: { workList.currentIndex = index; service.selectedSession = modelData; }
                Keys.onDownPressed: Focus.row(workList, index + 1)
                Keys.onUpPressed: Focus.row(workList, index - 1)
                contentItem: ColumnLayout {
                    Label { text: modelData.title; Layout.fillWidth: true }
                    Label { text: modelData.status + "   " + modelData.directory; color: modelData.status === "Needs attention" || modelData.status === "Failed" ? Theme.dangerText : modelData.status === "Working" ? Theme.accent : Theme.muted; font.pixelSize: 11; Layout.fillWidth: true }
                }
            }
            Label { anchors.centerIn: parent; visible: workList.count === 0; text: !service.connected ? "Reconnect to check work sessions" : root.workSearch ? "No matching sessions" : "No work sessions yet"; color: Theme.muted }
        }
        Label {
            visible: !!service.selectedSession
            Layout.fillWidth: true; color: Theme.muted; font.pixelSize: 11; wrapMode: Text.WordWrap
            text: service.selectedSession ? "Send to: " + service.selectedSession.title + "   " + service.selectedSession.status
                + (service.selectedSession.model ? "   " + service.selectedSession.model.providerID + " / " + service.selectedSession.model.id : "") : ""
        }
        Controls.ScrollView {
            Layout.fillWidth: true; Layout.preferredHeight: 80; visible: !root.creating; clip: true
            Controls.ScrollBar.horizontal.policy: Controls.ScrollBar.AlwaysOff
            Controls.ScrollBar.vertical: ScrollHandle {}
            TextEditor {
                objectName: "ai-work-prompt"
                placeholderText: "Instructions for the selected session…  Ctrl+Enter to send"
                text: service.workDraft; Accessible.name: "OpenCode session instructions"
                onTextChanged: if (activeFocus && text !== service.workDraft) service.workDraft = text
            }
        }
        RowLayout {
            visible: !root.creating
            ActionButton { text: "Open in OpenCode"; enabled: service.canWork && !!service.selectedSession && !service.workBusy; onClicked: service.work("open", { id: service.selectedSession.id }) }
            ActionButton {
                text: service.workBusy ? "Sending…" : "Send"; enabled: service.canWork && !!service.selectedSession && !!service.workDraft.trim() && !service.workBusy
                onClicked: service.work("prompt", { id: service.selectedSession.id, prompt: service.workDraft })
            }
            ActionButton {
                text: "Interrupt"; dangerous: true
                enabled: service.canWork && !!service.selectedSession && ["Working", "Needs attention"].includes(service.selectedSession.status) && !service.workBusy
                onClicked: service.work("interrupt", { id: service.selectedSession.id })
            }
        }
        Label {
            Layout.fillWidth: true; color: Theme.muted; font.pixelSize: 11; wrapMode: Text.WordWrap; elide: Text.ElideNone
            text: "Closing this panel leaves work running. Resolve approvals in OpenCode. Interrupt does not undo edits."
                + (service.moreSessions ? "\nShowing the latest 100 sessions. Older sessions remain in OpenCode." : "")
                + (!service.attentionComplete ? "\nSome attention status could not be read. Open OpenCode to check." : "")
        }
    }
    RowLayout {
        Layout.fillWidth: true
        Label { text: "Refresh reads status only. It never resends a prompt."; color: Theme.muted; font.pixelSize: 11; Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone }
        ActionButton {
            text: "Start OpenCode"; visible: !service.connected && !!root.issue && root.issue.recovery === "start"
            enabled: service.started && !service.refreshing; onClicked: service.startService()
        }
        ActionButton {
            objectName: "ai-refresh"
            text: !service.started ? "Reconnect" : service.refreshing ? "Checking…" : "Refresh"
            enabled: !service.refreshing
            showShortcut: true; hintShortcut: "Alt+R"; onClicked: service.refresh()
        }
    }
    Label { Layout.fillWidth: true; text: "Tab / Shift+Tab  Controls     Ctrl+Enter  Send     Esc  Back / close"; color: Theme.good; font.pixelSize: 11; wrapMode: Text.WordWrap }
}
