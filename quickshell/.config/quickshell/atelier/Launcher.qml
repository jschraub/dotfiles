import QtQuick
import QtQuick.Controls as Controls
import QtQuick.Layouts
import Quickshell
import "Focus.js" as Focus
import "Commands.js" as Commands

ColumnLayout {
    id: root
    required property var shell
    implicitHeight: 500
    spacing: 12
    property var parentApp: null
    property var parentFile: null
    property string parentQuery: ""
    property int parentIndex: 0
    readonly property string trimmed: search.text.replace(/^\s+/, "")
    readonly property string mode: trimmed.startsWith("?") ? "web"
        : trimmed.startsWith("=") ? "calc" : trimmed.startsWith("!") ? "ai"
        : trimmed.startsWith("@") ? "files" : "local"
    readonly property bool hiddenFiles: mode === "files" && trimmed.startsWith("@.")
    readonly property bool aiWork: /^!work(?:\s|$)/i.test(trimmed)
    readonly property string payload: mode === "local" ? "" : trimmed.slice(hiddenFiles ? 2 : 1).trim()
    readonly property var filtered: {
        if (parentFile) return [
            { kind: "file-action", name: "Open file", description: "Use the default application", choice: "open", icon: parentFile.icon },
            { kind: "file-action", name: "Reveal in Thunar", description: parentFile.description, choice: "reveal", icon: "folder" },
            { kind: "file-action", name: "Open in Zed", description: "Open this file or folder in the editor", choice: "zed", icon: "text-editor" },
            { kind: "file-action", name: "Copy path", description: "Copy the absolute path", choice: "copy", icon: "edit-copy" }
        ];
        if (mode === "files") return shell.fileService.rows;
        if (mode === "ai") return [{
            kind: "ai", aiMode: aiWork ? "work" : "ask", name: aiWork ? "Open AI Work"
                : payload ? "Ask in OpenCode" : "Open AI Ask",
            description: aiWork ? "OpenCode sessions   " + trimmed.replace(/^!work\s*/i, "")
                : shell.aiService.targetLabel,
            draft: aiWork ? "" : payload, filter: aiWork ? trimmed.replace(/^!work\s*/i, "") : "",
            submit: !aiWork && !!payload,
            model: shell.aiService.selectedModel, icon: "applications-science"
        }];
        if (mode === "web") return [{
            kind: "web", name: payload ? "Search: " + payload : "Enter a web search",
            description: shell.searchProvider.available
                ? "Search in " + shell.searchProvider.name + " using its default provider"
                : shell.searchProvider.reason || "Checking default browser…",
            icon: "system-search", disabled: !payload || !shell.searchProvider.available
        }];
        if (mode === "calc") return [{
            kind: "calc", name: shell.calculation.value || (payload ? "Calculation" : "Enter an expression"),
            description: shell.calculation.error || (shell.calculation.value
                ? "Enter to copy result" : "Example: = (24 + 6) / 3"),
            icon: "accessories-calculator", disabled: !shell.calculation.value
        }];
        return Commands.results(shell.apps, search.text, parentApp, shell.commandController.rows, shell);
    }
    readonly property var selected: filtered[list.currentIndex] || null

    function focusInitial() { search.forceActiveFocus(Qt.TabFocusReason); }
    function move(delta) {
        list.currentIndex = Math.max(0, Math.min(list.count - 1, list.currentIndex + delta));
    }
    function enterMode(prefix) {
        parentApp = null;
        parentFile = null;
        search.text = prefix + " ";
        focusInitial();
        search.cursorPosition = search.text.length;
    }
    function actions(app) {
        if (app && app.kind === "file") {
            parentQuery = search.text; parentIndex = list.currentIndex;
            parentFile = app; search.text = ""; list.currentIndex = 0; focusInitial();
            return;
        }
        if (!app || app.kind !== "app" || !(app.actions || []).length) return;
        parentQuery = search.text;
        parentIndex = list.currentIndex;
        parentApp = app;
        search.text = "";
        list.currentIndex = 0;
        focusInitial();
    }
    function dismiss() {
        if (parentFile) {
            parentFile = null; search.text = parentQuery; focusInitial();
            return true;
        }
        if (!parentApp) return false;
        parentApp = null;
        search.text = parentQuery;
        list.currentIndex = Math.min(parentIndex, list.count - 1);
        focusInitial();
        return true;
    }
    function activate(row) {
        if (!row || row.disabled) return;
        switch (row.kind) {
        case "file": shell.fileService.select(row, "open"); break;
        case "file-action": shell.fileService.select(parentFile, row.choice); break;
        case "file-mode": enterMode("@"); break;
        case "ai-mode": enterMode("!"); break;
        case "ai": shell.showAI(row.aiMode, row.draft, row.filter, row.submit, row.model); break;
        case "control": shell.commandController.run(row); break;
        case "panel": shell.open(row.id, shell.menuScreen); break;
        case "app": shell.send("launch", { id: row.id }); break;
        case "action": shell.send("launch-action", { id: row.id, desktopAction: row.action }); break;
        case "web-mode": enterMode("?"); break;
        case "calc-mode": enterMode("="); break;
        case "web": shell.send("web-search", { query: payload }); break;
        case "calc": shell.send("copy-calculation", { expression: payload }); break;
        }
    }
    function openPanel() {
        secondary(selected);
    }
    function togglePin(row) {
        const pin = Commands.pinDescriptor(row);
        if (pin && shell.pinService) shell.pinService.toggle(pin);
    }
    function secondary(row) {
        if (row && row.kind === "file") shell.fileService.select(row, "reveal");
        else if (row && row.kind === "file-action") shell.fileService.select(parentFile, "reveal");
        else if (row && row.panel) shell.open(row.panel, shell.menuScreen);
    }
    function toggleHidden() {
        if (mode !== "files" || parentFile) return;
        search.text = (hiddenFiles ? "@" : "@.") + " " + payload;
        focusInitial();
        search.cursorPosition = search.text.length;
    }
    function queryChanged() {
        list.currentIndex = 0;
        shell.message = "";
        shell.launcherRequest++;
        shell.calculation = { value: "", error: "" };
        calculateTimer.stop();
        fileTimer.stop();
        // TextChanged can run before dependent mode/payload bindings update.
        if (/^\s*=\s*\S/.test(search.text)) calculateTimer.restart();
        if (/^\s*!/.test(search.text) && !parentFile) shell.aiService.begin();
        if (/^\s*@/.test(search.text) && !parentFile) {
            shell.fileService.invalidate();
            fileTimer.restart();
        } else if (!parentFile) shell.fileService.hide();
    }
    Component.onDestruction: {
        shell.launcherRequest++;
        shell.calculation = { value: "", error: "" };
        shell.fileService.hide();
    }
    Timer {
        id: fileTimer; interval: 120
        onTriggered: root.shell.fileService.query(root.payload, root.hiddenFiles, false)
    }
    Timer {
        id: calculateTimer
        interval: 120
        onTriggered: root.shell.send("calculate", {
            expression: root.payload, requestId: root.shell.launcherRequest
        })
    }
    Shortcut { sequence: "Alt+Right"; onActivated: root.actions(root.selected); autoRepeat: false }
    Shortcut { sequence: "Alt+P"; onActivated: root.openPanel(); autoRepeat: false }
    Shortcut { sequence: "Alt+S"; enabled: root.mode === "local"; onActivated: root.togglePin(root.selected); autoRepeat: false }
    Shortcut { sequence: "Alt+Left"; onActivated: root.dismiss(); autoRepeat: false }
    Shortcut { sequence: "Ctrl+L"; onActivated: { root.focusInitial(); search.selectAll(); } }
    Shortcut { sequence: "Alt+W"; onActivated: root.enterMode("?"); autoRepeat: false }
    Shortcut { sequence: "Alt+C"; onActivated: root.enterMode("="); autoRepeat: false }
    Shortcut { sequence: "Alt+I"; onActivated: root.enterMode("!"); autoRepeat: false }
    Shortcut { sequence: "Alt+F"; onActivated: root.enterMode("@"); autoRepeat: false }
    Shortcut { sequence: "Alt+H"; enabled: root.mode === "files" && !root.parentFile; onActivated: root.toggleHidden(); autoRepeat: false }
    Shortcut { sequence: "Alt+R"; enabled: root.mode === "files" && !root.parentFile; onActivated: shell.fileService.query(root.payload, root.hiddenFiles, true); autoRepeat: false }

    RowLayout {
        Layout.fillWidth: true
        ActionButton {
            visible: root.parentApp !== null || root.parentFile !== null
            text: "←"
            Accessible.name: "Back to command center"
            onClicked: root.dismiss()
        }
        Label {
            text: root.parentFile ? root.parentFile.name : root.parentApp ? root.parentApp.name : "Command center"
            font.pixelSize: 22; font.weight: Font.DemiBold; Layout.fillWidth: true
        }
        Label { text: "SUPER + SPACE"; font.pixelSize: 10; font.letterSpacing: 1.2; color: Theme.good }
    }
    SearchField {
        id: search
        objectName: "command-search"
        Layout.fillWidth: true
        Accessible.name: "Search commands. Question mark web, equals math, exclamation AI, at sign files"
        placeholderText: root.parentFile ? "File actions" : root.parentApp ? "Search application actions…" : "Apps and actions    ? web    = math    ! AI    @ files"
        focus: true
        Component.onCompleted: forceActiveFocus()
        onTextChanged: root.queryChanged()
        Keys.onDownPressed: root.move(1)
        Keys.onUpPressed: root.move(-1)
        Keys.onReturnPressed: event => { if (!event.isAutoRepeat) root.activate(root.selected); }
        Keys.onEnterPressed: event => { if (!event.isAutoRepeat) root.activate(root.selected); }
    }
    RowLayout {
        visible: !root.parentApp && !root.parentFile
        Layout.fillWidth: true
        ActionButton { text: "?  Web search"; onClicked: root.enterMode("?"); implicitHeight: 28 }
        Label { text: "Alt+W"; color: Theme.good; font.pixelSize: 11 }
        Item { Layout.fillWidth: true }
        ActionButton { text: "=  Calculator"; onClicked: root.enterMode("="); implicitHeight: 28 }
        Label { text: "Alt+C"; color: Theme.good; font.pixelSize: 11 }
        ActionButton { text: "!  AI"; onClicked: root.enterMode("!"); implicitHeight: 28 }
        Label { text: "Alt+I"; color: Theme.good; font.pixelSize: 11 }
        ActionButton { text: "@  Files"; onClicked: root.enterMode("@"); implicitHeight: 28 }
        Label { text: "Alt+F"; color: Theme.good; font.pixelSize: 11 }
    }
    RowLayout {
        visible: root.mode === "files" && !root.parentFile
        Layout.fillWidth: true
        Label { text: root.hiddenFiles ? "Home including hidden entries" : "Home excluding hidden entries"; color: Theme.muted; font.pixelSize: 11; Layout.fillWidth: true }
        ActionButton {
            text: "Include hidden"; accessibleToggle: true; selected: root.hiddenFiles
            showShortcut: true; hintShortcut: "Alt+H"; onClicked: root.toggleHidden()
        }
    }
    ListView {
        id: list
        objectName: "command-results"
        Layout.fillWidth: true; Layout.fillHeight: true
        clip: true; spacing: 4
        model: root.filtered
        currentIndex: 0
        boundsBehavior: Flickable.StopAtBounds
        Controls.ScrollBar.vertical: ScrollHandle {}
        onCurrentIndexChanged: positionViewAtIndex(currentIndex, ListView.Contain)
        delegate: Controls.AbstractButton {
            id: row
            required property var modelData
            required property int index
            objectName: "command-" + index
            focusPolicy: Qt.StrongFocus
            Accessible.name: modelData.name
            Accessible.description: modelData.description + (modelData.kind === "file" ? ". Alt+P reveals in Thunar. Alt+Right opens file actions."
                : modelData.panel ? ". Alt+P opens the associated panel." : "")
            Accessible.selected: index === list.currentIndex
            onActiveFocusChanged: if (activeFocus) list.currentIndex = index
            width: list.width; height: 66
            hoverEnabled: true
            onClicked: root.activate(modelData)
            Keys.onReturnPressed: event => { if (!event.isAutoRepeat) root.activate(modelData); }
            Keys.onEnterPressed: event => { if (!event.isAutoRepeat) root.activate(modelData); }
            onHoveredChanged: if (hovered) list.currentIndex = index
            Keys.onDownPressed: Focus.row(list, index + 1)
            Keys.onUpPressed: Focus.row(list, index - 1)
            background: Rectangle {
                radius: 9; color: row.index === list.currentIndex ? Theme.raised : "transparent"
                border.width: row.visualFocus ? 1 : 0; border.color: Theme.accent
            }
            contentItem: RowLayout {
                spacing: 12
                CommandIcon {
                    name: row.modelData.icon || ""
                    nativeIcon: row.modelData.kind === "app" || row.modelData.kind === "action"
                        || row.modelData.kind === "file"
                    fallbackName: row.modelData.kind === "file" ? "file" : "application"
                    Layout.preferredWidth: 28; Layout.preferredHeight: 28; Layout.leftMargin: 12
                }
                ColumnLayout {
                    spacing: 3; Layout.fillWidth: true
                    Label { text: row.modelData.name; color: row.modelData.immediate ? Theme.accent : Theme.text; font.weight: Font.Medium; Layout.fillWidth: true }
                    Label { text: row.modelData.description; color: Theme.muted; font.pixelSize: 12; Layout.fillWidth: true }
                }
                ActionButton {
                    objectName: "command-pin-" + row.index
                    visible: !!Commands.pinDescriptor(row.modelData)
                    text: row.modelData.pinned ? "Unpin" : "Pin"
                    selected: !!row.modelData.pinned
                    enabled: !!shell.pinService && shell.pinService.available && !shell.pinService.busy
                    Accessible.name: (row.modelData.pinned ? "Unpin " : "Pin ") + row.modelData.name
                    onClicked: root.togglePin(row.modelData)
                }
                ActionButton {
                    visible: !!row.modelData.panel || row.modelData.kind === "file"
                    text: row.modelData.kind === "file" ? "Reveal" : "Panel"
                    Accessible.name: row.modelData.kind === "file" ? "Reveal in Thunar" : "Open " + row.modelData.panel + " panel without running this action"
                    onClicked: root.secondary(row.modelData)
                }
                ActionButton {
                    visible: row.modelData.kind === "file" || (row.modelData.kind === "app" && (row.modelData.actions || []).length > 0)
                    text: "›"
                    Accessible.name: "Actions for " + row.modelData.name
                    onClicked: root.actions(row.modelData)
                }
                Label {
                    text: row.modelData.disabled ? "Unavailable"
                        : row.modelData.kind === "control" ? (row.modelData.immediate ? "Immediate" : "Control")
                        : row.modelData.kind === "panel" ? "Panel" : row.modelData.kind === "action" ? "Action"
                        : row.modelData.kind === "app" ? "App" : row.modelData.kind === "file" ? "File" : ""
                    font.pixelSize: 10; color: Theme.muted
                }
                Label {
                    text: "↵"; color: Theme.good
                    visible: row.index === list.currentIndex && !row.modelData.disabled
                        && !(row.modelData.kind === "control" && shell.commandController.busy)
                        && !(row.modelData.kind === "file" && shell.fileService.busy)
                    Layout.rightMargin: 12
                }
            }
        }
        EmptyState {
            anchors.centerIn: parent; visible: list.count === 0
            title: root.mode === "files" ? (!root.payload ? "Type a filename to search your home directory"
                : shell.fileService.scanning ? "Indexing home… Results appear as files are found." : "No matching files") : "No apps or commands found"
            detail: root.mode === "files" ? "Names and paths only. Hidden files stay excluded unless explicitly enabled." : "Try another app name, action or keyword."
            width: parent.width
        }
    }
    Label {
        visible: !!shell.pinService && !!shell.pinService.message
        text: shell.pinService ? shell.pinService.message : ""
        color: Theme.dangerText; Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
    }
    ActionButton {
        visible: !!shell.pinService && !shell.pinService.available
        text: "Refresh pins"; enabled: !!shell.pinService && !shell.pinService.busy
        onClicked: shell.pinService.prepare()
    }
    Label {
        visible: root.mode === "files" || root.parentFile !== null
        Layout.fillWidth: true; color: shell.fileService.message ? Theme.dangerText : Theme.muted
        text: shell.fileService.message || (shell.fileService.busy ? "Opening selected file…  " : "")
            + (shell.fileService.scanning ? "Indexing home…  " : "")
            + shell.fileService.count + " paths" + (shell.fileService.limited ? "   Partial index: time or size limit reached" : "")
        font.pixelSize: 11; wrapMode: Text.WordWrap; elide: Text.ElideNone
    }
    Label {
        Layout.fillWidth: true
        text: root.mode === "calc" ? "Local arithmetic   + − * / // % ^   pi e tau   sqrt, sin, cos, log, round…"
            : root.mode === "files" || root.parentFile ? "Filename/path search only. No contents read. Alt+H toggles hidden entries; Alt+R refreshes."
            : root.mode === "ai" ? "Explicit AI mode. ! asks a question; !work opens your OpenCode sessions."
            : root.mode === "web" ? "Only Enter sends this query to your browser. No online suggestions."
            : shell.commandController.busy ? "Applying action…  No automatic retries."
            : selected && selected.disabled ? "This action is unavailable. Alt+P opens its panel instead."
            : selected && selected.kind === "control" ? (selected.immediate ? "Enter runs this action immediately. Alt+P opens the panel instead."
                : "Enter applies the selected control. Alt+P opens its panel instead.")
            : "Explicit modes: ? web search    = calculate    ! AI    @ home files"
        color: Theme.muted; font.pixelSize: 11
        wrapMode: Text.WordWrap
    }
    Label {
        Layout.fillWidth: true
        text: "<font color='" + Theme.good + "'>↑ ↓</font> Navigate   <font color='" + Theme.good
            + "'>Enter</font> " + (root.mode === "calc" ? "Copy" : root.mode === "web" ? "Search" : selected && selected.kind === "control" ? "Run" : "Open")
            + (root.mode === "files" || root.parentFile ? "   <font color='" + Theme.good + "'>Alt+P</font> Reveal"
                : selected && selected.panel ? "   <font color='" + Theme.good + "'>Alt+P</font> Panel" : "")
            + (root.mode === "local" && Commands.pinDescriptor(selected) ? "   <font color='" + Theme.good + "'>Alt+S</font> Pin/unpin" : "")
            + "   <font color='" + Theme.good + "'>Alt+→</font> Actions   <font color='" + Theme.good
            + "'>Ctrl+L</font> Search   <font color='" + Theme.good + "'>Esc</font> " + (root.parentApp || root.parentFile ? "Back" : "Close")
        textFormat: Text.RichText
        font.pixelSize: 11; color: Theme.muted
        wrapMode: Text.WordWrap
    }
}
