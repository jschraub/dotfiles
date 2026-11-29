import QtQuick
import QtQuick.Layouts
import QtTest
import Quickshell
import Quickshell.Io
import "." as Atelier
import "Focus.js" as Focus

ShellRoot {
    property int selections: 0
    property int activations: 0
    property bool closed: false
    FloatingWindow {
        id: window
        implicitWidth: 500; implicitHeight: 550
        color: Atelier.Theme.panel
        ColumnLayout {
            id: form
            anchors { fill: parent; margins: 20 }
            spacing: 12
            Atelier.SearchField { objectName: "search"; Layout.fillWidth: true; placeholderText: "Search fixture" }
            Atelier.SelectField {
                id: selector; objectName: "select"; Layout.fillWidth: true
                Accessible.name: "Fixture options"; model: ["First option", "Second option", "Third option"]
                onActivated: selections++
            }
            Atelier.TextEditor { objectName: "editor"; Layout.fillWidth: true; Layout.preferredHeight: 100; Accessible.name: "Fixture editor" }
            Atelier.ActionButton { objectName: "action"; text: "Explicit action"; onClicked: activations++ }
            Atelier.EmptyState { id: empty; objectName: "empty"; Layout.fillWidth: true; title: "No devices listed"; detail: "Choose Scan to discover devices. Nothing connects automatically." }
            Item { Layout.fillHeight: true }
        }
        TestCase { id: keyboard; when: false }
        Shortcut { sequence: "Tab"; enabled: !Focus.popupOpen(form); onActivated: Focus.cycle(form, window.contentItem.Window.activeFocusItem, true) }
        Shortcut { sequence: "Shift+Tab"; enabled: !Focus.popupOpen(form); onActivated: Focus.cycle(form, window.contentItem.Window.activeFocusItem, false) }
        Shortcut { sequence: "Escape"; enabled: !Focus.popupOpen(form); onActivated: closed = true }
    }
    function find(item, name) {
        if (item.objectName === name) return item;
        for (const child of item.children || []) { const result = find(child, name); if (result) return result; }
        return null;
    }
    IpcHandler {
        target: "test"
        function focusControl(name: string, keyboard: bool): void {
            window.contentItem.Window.window.requestActivate();
            const item = find(form, name);
            if (item) Qt.callLater(() => item.forceActiveFocus(keyboard ? Qt.TabFocusReason : Qt.MouseFocusReason));
        }
        function key(sequence: string): void {
            window.contentItem.Window.window.requestActivate(); keyboard.keySequence(sequence);
        }
        function status(): string {
            const active = window.contentItem.Window.activeFocusItem;
            const controls = ["search", "select", "editor", "action"].map(name => {
                const item = find(form, name);
                return { name: name, color: String(item.background.border.color), border: item.background.border.width,
                    focus: item.activeFocus, reason: item.focusReason, visual: item.visualFocus, accessible: item.Accessible.name };
            });
            return JSON.stringify({ controls: controls, popup: Focus.popupOpen(form), closed: closed,
                index: selector.currentIndex, selections: selections, activations: activations,
                focused: active ? active.objectName : "", emptyName: empty.Accessible.name,
                accent: String(Atelier.Theme.accent), line: String(Atelier.Theme.line) });
        }
    }
}
