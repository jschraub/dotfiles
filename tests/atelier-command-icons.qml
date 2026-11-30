import QtQuick
import QtTest
import Quickshell
import "Commands.js" as Commands

ShellRoot {
    property var rows: Commands.panels.map(p => ({ name: p.icon, native: false })).concat([
        { name: "system-search", native: false },
        { name: "accessories-calculator", native: false },
        { name: "atelier-no-such-icon", native: true },
        { name: "/atelier/no-such-icon.svg", native: true },
        { name: "", native: true },
        { name: "folder", native: false },
        { name: "text-editor", native: false },
        { name: "edit-copy", native: false },
        { name: Qt.resolvedUrl("native icon.svg").toString(), native: true, expectNative: true }
    ])
    FloatingWindow {
        id: window
        visible: true
        implicitWidth: 840; implicitHeight: 40
        color: Theme.panel
        TestCase { id: imageProbe; when: false }
        Row {
            Repeater {
                id: icons
                model: rows
                CommandIcon {
                    required property var modelData
                    name: modelData.name
                    nativeIcon: modelData.native
                    width: 28; height: 28
                }
            }
        }
    }
    Timer {
        interval: 250
        running: true
        repeat: true
        property int attempts: 0
        onTriggered: {
            let ready = true;
            for (let i = 0; i < icons.count; i++) {
                const icon = icons.itemAt(i);
                if (icon.status !== Image.Ready || icon.usingFallback === !!rows[i].expectNative) ready = false;
            }
            const ai = icons.itemAt(0);
            if (ai.glyph !== "󰧑") ready = false;
            if (ready) {
                const image = imageProbe.grabImage(window.contentItem);
                let painted = 0;
                const scale = window.screen.devicePixelRatio;
                for (let y = 0; y < 28 * scale; y++) for (let x = 0; x < 28 * scale; x++)
                    if (Math.max(image.red(x, y), image.green(x, y), image.blue(x, y)) > 96) painted++;
                if (painted < 5) ready = false;
            }
            if (ready) {
                console.log("COMMAND_ICONS_OK " + icons.count);
                Qt.quit();
            } else if (++attempts >= 20) {
                console.error("COMMAND_ICONS_FAILED");
                Qt.quit();
            }
        }
    }
}
