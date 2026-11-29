import QtQuick
import QtTest
import Quickshell
import Quickshell.Io
import "." as Atelier
import "Focus.js" as Focus

ShellRoot {
    QtObject { id: fake; property var displayService: service }
    Atelier.DisplayService { id: service }
    FloatingWindow {
        id: window
        implicitWidth: 780; implicitHeight: 900
        color: Atelier.Theme.panel
        Flickable {
            anchors { fill: parent; margins: 20 }
            contentWidth: width; contentHeight: Math.max(height, panel.implicitHeight); clip: true
            Atelier.DisplayPanel { id: panel; shell: fake; width: parent.width }
        }
        TestCase { id: keyboard; when: false }
        Shortcut { sequence: "Tab"; onActivated: Focus.cycle(panel, window.contentItem.Window.activeFocusItem, true) }
        Shortcut { sequence: "Shift+Tab"; onActivated: Focus.cycle(panel, window.contentItem.Window.activeFocusItem, false) }
    }
    IpcHandler {
        target: "test"
        function open(): void { service.prepare(); panel.focusInitial(); }
        function refresh(): void { service.refresh(); }
        function key(sequence: string): void {
            window.contentItem.Window.window.requestActivate(); keyboard.keySequence(sequence);
        }
        function focusControl(name: string): void {
            const item = find(panel, name);
            if (item) { item.forceActiveFocus(Qt.TabFocusReason); Focus.reveal(item); }
        }
        function selectControl(name: string, index: int): void {
            const item = find(panel, name); if (item) item.currentIndex = index;
        }
        function status(): string {
            return JSON.stringify({ started: service.started, available: service.available, busy: service.busy,
                data: service.status, message: service.message, text: collectText(panel),
                focused: window.contentItem.Window.activeFocusItem ? window.contentItem.Window.activeFocusItem.objectName : "" });
        }
    }
    function collectText(item) {
        if (!item.visible) return [];
        let result = typeof item.text === "string" ? [item.text] : [];
        for (const child of item.children || []) result = result.concat(collectText(child));
        return result;
    }
    function find(item, name) {
        if (item.objectName === name) return item;
        for (const child of item.children || []) {
            const match = find(child, name); if (match) return match;
        }
        return null;
    }
}
