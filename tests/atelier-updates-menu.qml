import QtQuick
import QtTest
import Quickshell
import Quickshell.Io
import "." as Atelier

ShellRoot {
    TestEvent { id: events }
    QtObject {
        id: fake
        property string panel: ""
        property bool testing: false
        property bool preview: false
        property string message: ""
        property var menuScreen: Quickshell.screens[0]
        property var updateService: service
        function close() { fake.panel = ""; service.visibility(false); }
    }
    Atelier.UpdateService { id: service }
    Atelier.MenuWindow { id: menu; shell: fake; anchors.bottom: false; implicitHeight: 540 }
    function find(item, name) {
        if (!item) return null;
        if (item.objectName === name) return item;
        for (const child of item.children || []) { const result = find(child, name); if (result) return result; }
        return null;
    }
    function scrollPositions(item) {
        let values = typeof item.contentY === "number" ? [item.contentY] : [];
        for (const child of item.children || []) values = values.concat(scrollPositions(child));
        return values;
    }
    function visibleInCard(item) {
        const card = find(menu.contentItem, "menu-card");
        if (!item || !item.visible) return false;
        const point = item.mapToItem(card, 0, 0);
        if (point.y < 0 || point.y + item.height > card.height) return false;
        for (let parent = item.parent; parent; parent = parent.parent) {
            if (!parent.clip) continue;
            const local = item.mapToItem(parent, 0, 0);
            if (local.y < 0 || local.y + item.height > parent.height) return false;
        }
        return true;
    }
    function geometry(item) {
        if (!item) return null;
        const point = item.mapToItem(find(menu.contentItem, "menu-card"), 0, 0);
        return { y: point.y, height: item.height };
    }
    IpcHandler {
        target: "test"
        function open(): void { fake.panel = "updates"; service.prepare(); }
        function details(): void {
            const button = find(menu.contentItem, "updates-details-toggle"); if (button) button.clicked();
        }
        function wheel(delta: int, count: int): bool {
            const card = find(menu.contentItem, "menu-card");
            let result = true;
            for (let i = 0; i < count; i++)
                result = events.mouseWheel(card, card.width / 2, card.height / 2,
                    Qt.NoButton, Qt.NoModifier, 0, delta, 0) && result;
            return result;
        }
        function status(): string {
            return JSON.stringify({ available: service.available, busy: service.busy,
                scroll: scrollPositions(menu.contentItem),
                cardHeight: find(menu.contentItem, "menu-card").height,
                endVisible: visibleInCard(find(menu.contentItem, "updates-details-end")),
                endGeometry: geometry(find(menu.contentItem, "updates-details-end")),
                checkVisible: visibleInCard(find(menu.contentItem, "updates-check")),
                refreshVisible: visibleInCard(find(menu.contentItem, "updates-refresh")) });
        }
    }
}
