import QtQuick
import QtTest
import Quickshell
import Quickshell.Io
import "." as Atelier
import "Focus.js" as Focus

ShellRoot {
    QtObject {
        id: fake
        property string panel: "updates"
        property var updateService: service
        function close() { fake.panel = ""; service.visibility(false); }
    }
    Atelier.UpdateService { id: service }
    FloatingWindow {
        id: window
        implicitWidth: 740; implicitHeight: 740
        color: Atelier.Theme.panel
        Atelier.UpdatePanel { id: panel; shell: fake; anchors { fill: parent; margins: 20 } }
        TestCase { id: keyboard; when: false }
        Shortcut { sequence: "Tab"; onActivated: Focus.cycle(panel, window.contentItem.Window.activeFocusItem, true) }
        Shortcut { sequence: "Shift+Tab"; onActivated: Focus.cycle(panel, window.contentItem.Window.activeFocusItem, false) }
        Shortcut { sequence: "Escape"; onActivated: fake.close() }
    }
    IpcHandler {
        target: "test"
        function open(): void { fake.panel = "updates"; service.prepare(); }
        function key(sequence: string): void {
            window.contentItem.Window.window.requestActivate();
            keyboard.keySequence(sequence);
        }
        function focusControl(name: string): void {
            const item = find(panel, name);
            if (item) { item.forceActiveFocus(Qt.TabFocusReason); Focus.reveal(item); }
        }
        function status(): string {
            return JSON.stringify({
                started: service.started, available: service.available, busy: service.busy,
                terminal: service.terminalOpen, data: service.status, checked: service.checkedAt,
                setup: service.setupAudit,
                message: service.message, panel: fake.panel, text: collectText(panel),
                focused: window.contentItem.Window.activeFocusItem
                    ? window.contentItem.Window.activeFocusItem.objectName : ""
            });
        }
    }
    function collectText(item) {
        if (!item.visible) return [];
        let values = typeof item.text === "string" ? [item.text] : [];
        for (const child of item.children || []) values = values.concat(collectText(child));
        return values;
    }
    function find(item, name) {
        if (item.objectName === name) return item;
        for (const child of item.children || []) {
            const match = find(child, name);
            if (match) return match;
        }
        return null;
    }
}
