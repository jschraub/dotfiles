import QtQuick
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
        visible: false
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
