import QtQuick
import QtTest
import Quickshell
import Quickshell.Io
import "." as Atelier

ShellRoot {
    TestCase { id: imageProbe; when: false }
    QtObject {
        id: fakeService
        property int removals: 0
        function remove(id) { removals++; }
    }
    FloatingWindow {
        id: window
        implicitWidth: 420; implicitHeight: 360
        color: Atelier.Theme.background
        Atelier.NotificationCard {
            id: card
            anchors { left: parent.left; right: parent.right; top: parent.top; margins: 16 }
            service: fakeService
            record: ({ id: 1, app: "CachyOS Update", title: "Reboot recommended!",
                body: "Reboot is recommended due to the upgrade of core system packages.",
                icon: "atelier-missing-notification-icon", image: "", critical: true, live: null })
        }
    }
    function find(item, name) {
        if (item.objectName === name) return item;
        for (const child of item.children || []) { const result = find(child, name); if (result) return result; }
        return null;
    }
    IpcHandler {
        target: "test"
        function icon(value: string): void { card.record = Object.assign({}, card.record, { icon: value }); }
        function contentImage(value: string): void {
            card.record = Object.assign({}, card.record, { app: "thunar",
                title: "SanDisk Ultra USB 3.0 can be safely unplugged",
                body: "The device can be removed.", critical: false, image: value });
        }
        function compact(value: bool): void { card.compact = value; }
        function contentStatus(): string {
            const image = imageProbe.grabImage(window.contentItem);
            const scale = window.screen.devicePixelRatio;
            let magenta = 0, cyan = 0;
            for (let y = 0; y < Math.min(image.height, card.height * scale); y++)
                for (let x = 0; x < image.width; x++)
                    {
                        if (image.red(x, y) > 150 && image.blue(x, y) > 150 && image.green(x, y) < 80) magenta++;
                        if (image.red(x, y) < 50 && image.green(x, y) > 150 && image.blue(x, y) > 150) cyan++;
                    }
            const content = find(card, "notification-content-image");
            return JSON.stringify({ magenta: magenta, cyan: cyan, height: card.height,
                imageVisible: !!content && content.visible,
                imageHeight: content ? content.height : 0,
                imageStatus: content ? content.status : -1,
                title: card.record.title, body: card.record.body, removals: fakeService.removals });
        }
        function status(): string {
            const item = find(card, "notification-icon");
            const image = imageProbe.grabImage(window.contentItem);
            const origin = item.mapToItem(window.contentItem, 0, 0);
            const scale = window.screen.devicePixelRatio;
            let magenta = 0, painted = 0;
            for (let dy = 0; dy < item.height * scale; dy++) for (let dx = 0; dx < item.width * scale; dx++) {
                const x = Math.floor(origin.x * scale + dx), y = Math.floor(origin.y * scale + dy);
                if (image.alpha(x, y) > 128 && image.red(x, y) > 150
                        && image.blue(x, y) > 150 && image.green(x, y) < 80) magenta++;
                if (image.alpha(x, y) > 38
                        && Math.max(image.red(x, y), image.green(x, y), image.blue(x, y)) > 96) painted++;
            }
            const native = find(item, "notification-native-icon");
            const fallback = find(item, "notification-fallback-icon");
            return JSON.stringify({ magenta: magenta, painted: painted, width: item.width, height: item.height,
                originX: origin.x, originY: origin.y, imageWidth: image.width, imageHeight: image.height, scale: scale,
                source: native ? String(native.source) : String(item.source), removals: fakeService.removals,
                nativeVisible: !!native && native.visible, fallbackVisible: !!fallback && fallback.visible });
        }
    }
}
