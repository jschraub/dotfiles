import QtQuick
import QtTest
import Quickshell
import Quickshell.Io
import "." as Atelier

ShellRoot {
    QtObject {
        id: fakeShell
        property string panel: "power"
        property bool testing: false
        property var menuScreen: Quickshell.screens[0]
        property string message: ""
        property var requests: []
        property string powerPending: ""
        property var bootOptions: ({})
        property bool supported: true
        property bool deferSupport: false
        function send(action, extra) {
            if (action === "boot-options") {
                if (deferSupport) return;
                bootOptions = { firmware: { available: supported, reason: supported ? "Next reboot only" : "Not supported" },
                    "boot-menu": { available: supported, reason: supported ? "Next reboot only" : "Not supported" } };
                return;
            }
            requests = requests.concat([{ action: action, choice: extra.choice }]);
        }
        function advancedPower(choice) {
            if (powerPending) return;
            powerPending = choice;
            send("power", { choice: choice });
        }
        function close() { panel = ""; }
    }
    Atelier.MenuWindow { id: menu; shell: fakeShell }
    Item {
        parent: menu.contentItem
        TestEvent { id: events }
    }
    function find(item, name) {
        if (item.objectName === name) return item;
        for (const child of item.children || []) {
            const found = find(child, name);
            if (found) return found;
        }
        return null;
    }
    IpcHandler {
        target: "test"
        function open(): void { fakeShell.requests = []; fakeShell.panel = "power"; }
        function support(value: bool): void { fakeShell.supported = value; }
        function delaySupport(value: bool): void { fakeShell.deferSupport = value; }
        function resolveSupport(): void {
            fakeShell.deferSupport = false;
            fakeShell.send("boot-options", {});
        }
        function result(ok: bool): void {
            fakeShell.powerPending = "";
            if (ok) fakeShell.close();
            else fakeShell.message = "Authorization cancelled";
        }
        function key(name: string): bool { return events.keyClick(Qt["Key_" + name], Qt.NoModifier, 0); }
        function mouseFocus(): void {
            find(menu.contentItem, "power-logout").forceActiveFocus(Qt.MouseFocusReason);
            find(menu.contentItem, "power-lock").forceActiveFocus(Qt.MouseFocusReason);
        }
        function status(): string {
            const nativeWindow = menu.contentItem.Window.window;
            const active = nativeWindow ? nativeWindow.activeFocusItem : null;
            const panel = find(menu.contentItem, "power-panel");
            const back = panel && panel.advanced ? find(panel, "power-back") : null;
            const backPosition = back ? back.mapToItem(panel, 0, 0) : null;
            const cards = panel && panel.advanced ? ["firmware", "boot-menu"].map(id => {
                const button = find(panel, "power-" + id);
                const position = button.mapToItem(panel, 0, 0);
                const shortcut = find(button, "power-shortcut-" + id);
                return { id: id, x: position.x, y: position.y, width: button.width, height: button.height,
                    shortcut: shortcut.text, color: shortcut.color.toString() };
            }) : [];
            return JSON.stringify({ width: menu.width, panel: fakeShell.panel,
                focus: active ? active.objectName : "",
                focusBorder: active && active.background ? active.background.border.width : -1,
                advanced: panel ? panel.advanced : false, pending: fakeShell.powerPending,
                message: fakeShell.message,
                cards: cards, green: Atelier.Theme.good.toString(),
                back: back ? { x: backPosition.x, y: backPosition.y, width: back.width, height: back.height, text: back.text } : null,
                firmwareEnabled: panel && panel.advanced ? find(panel, "power-firmware").enabled : false,
                bootMenuEnabled: panel && panel.advanced ? find(panel, "power-boot-menu").enabled : false,
                requests: fakeShell.requests });
        }
    }
}
