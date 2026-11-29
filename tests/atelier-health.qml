import QtQuick
import QtQuick.Layouts
import QtTest
import Quickshell
import Quickshell.Io
import "." as Atelier
import "Focus.js" as Focus

ShellRoot {
    QtObject {
        id: fake
        property var healthService: service
        property var menuScreen: null
        property string panel: "health"
        function open(name, output) { fake.panel = name; }
    }
    Atelier.HealthService { id: service }
    FloatingWindow {
        id: window
        implicitWidth: 760; implicitHeight: 760
        color: Atelier.Theme.panel
        Atelier.HealthPanel { id: panel; shell: fake; anchors { fill: parent; margins: 20 } }
        TestCase { id: keyboard; when: false }
        Shortcut { sequence: "Tab"; enabled: !Focus.popupOpen(panel); onActivated: Focus.cycle(panel, window.contentItem.Window.activeFocusItem, true) }
        Shortcut { sequence: "Shift+Tab"; enabled: !Focus.popupOpen(panel); onActivated: Focus.cycle(panel, window.contentItem.Window.activeFocusItem, false) }
        Shortcut { sequence: "Escape"; enabled: !Focus.popupOpen(panel); onActivated: fake.panel = "" }
    }
    IpcHandler {
        target: "test"
        function open(): void { service.prepare(); panel.focusInitial(); }
        function refresh(): void { service.refresh(); }
        function key(sequence: string): void {
            window.contentItem.Window.window.requestActivate(); keyboard.keySequence(sequence);
        }
        function focusControl(name: string): void {
            const item = find(panel, name); if (item) item.forceActiveFocus(Qt.TabFocusReason);
        }
        function status(): string {
            return JSON.stringify({ started: service.started, available: service.available, busy: service.busy,
                stale: service.stale, data: service.status, message: service.message, text: collectText(panel),
                panel: fake.panel, rows: panel.rows, popup: Focus.popupOpen(panel),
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
