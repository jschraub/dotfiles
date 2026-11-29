import QtQuick
import QtQuick.Controls as Controls
import QtQuick.Layouts
import Quickshell
import Quickshell.Wayland
import "Focus.js" as Focus

PanelWindow {
    id: window
    required property var shell
    screen: shell.menuScreen
    visible: shell.panel !== "" && !shell.testing && shell.menuScreen !== null
    anchors { top: true; bottom: true; left: true; right: true }
    exclusionMode: ExclusionMode.Ignore
    WlrLayershell.namespace: "atelier-menu"
    WlrLayershell.layer: WlrLayer.Overlay
    WlrLayershell.keyboardFocus: visible ? WlrKeyboardFocus.Exclusive : WlrKeyboardFocus.None
    color: "transparent"
    property bool centered: ["launcher", "ai", "updates", "health", "displays", "bindings", "power", "clipboard"].includes(shell.panel)
    property real preferredWidth: shell.panel === "bindings" ? 940 : shell.panel === "ai" ? 820 : ["updates", "health", "displays"].includes(shell.panel) ? 740 : ["launcher", "clipboard"].includes(shell.panel) ? 680 : shell.panel === "sharing" ? 620 : shell.panel === "battery" ? 560 : shell.panel === "power" ? 460 : 420
    property real preferredHeight: ({ bindings: 700, launcher: 640, ai: 760, updates: 720, audio: 270, network: 650,
                                      calendar: 430, power: 340, notifications: 570, audioDevices: 570,
                                      bluetooth: 570, media: 430, tray: 470, clipboard: 620, sharing: 760 })[shell.panel] || 300
    readonly property rect cardGeometry: Qt.rect(card.x, card.y, card.width, card.height)
    function focusNext(forward) { Focus.cycle(card, window.contentItem.Window.activeFocusItem, forward); }
    Connections {
        target: window.contentItem.Window.window
        function onActiveFocusItemChanged() {
            const item = window.contentItem.Window.activeFocusItem;
            if (item && window.visible) Qt.callLater(() => Focus.reveal(item));
        }
    }
    Rectangle { anchors.fill: parent; color: window.centered ? "#55000000" : "#10000000" }
    MouseArea { anchors.fill: parent; onClicked: shell.close() }
    Rectangle {
        id: card
        objectName: "menu-card"
        Accessible.role: Accessible.Pane
         Accessible.name: ({ launcher: "Command center", ai: "AI Ask and Work", updates: "Desktop updates", health: "Desktop health", bindings: "Keyboard shortcuts", audio: "Sound", audioDevices: "Audio devices",
            bluetooth: "Bluetooth", media: "Media", tray: "System tray", network: "Connectivity", calendar: "Calendar",
              power: "Session and power", battery: "Battery and charging", displays: "Docking and displays", notifications: "Notifications", clipboard: "Clipboard", sharing: "Screen sharing" })[shell.panel] || "Atelier"
        width: Math.min(window.preferredWidth, window.width - 32)
        height: Math.min(contents.item && contents.item.panelHeight !== undefined ? contents.item.panelHeight : window.preferredHeight,
                         window.height - Theme.barHeight - 40)
        x: window.centered ? (window.width - width) / 2 : window.width - width - 12
        y: window.centered ? Math.max(Theme.barHeight + 16, (window.height - height) * 0.32) : Theme.barHeight + 12
        color: Theme.panel
        radius: Theme.radius
        border.color: Theme.line
        // Consume the card background, without turning headers into menu entries.
        MouseArea { anchors.fill: parent; onClicked: mouse => mouse.accepted = true }
        Flickable {
            // Keep controls reachable when output/Qt scaling leaves a small
            // logical viewport; inner lists retain their own scrolling.
            id: viewport
            objectName: "menu-viewport"
            anchors { fill: parent; margins: 20 }
            contentWidth: width
            contentHeight: Math.max(height, body.implicitHeight)
            flickableDirection: Flickable.VerticalFlick
            boundsBehavior: Flickable.StopAtBounds
            clip: true
            Controls.ScrollBar.vertical: ScrollHandle {}
            ColumnLayout {
                id: body
                width: viewport.width
                height: viewport.contentHeight
                spacing: 12
                Loader {
                    id: contents
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.minimumHeight: item ? item.implicitHeight : 0
                    onLoaded: Qt.callLater(function() {
                        if (contents.item && typeof contents.item.focusInitial === "function") contents.item.focusInitial();
                        else Focus.first(contents.item);
                    })
                    sourceComponent: {
                        switch (shell.panel) {
                         case "launcher": return launcher;
                          case "ai": return ai;
                            case "updates": return updates;
                            case "health": return health;
                          case "battery": return battery;
                          case "displays": return displays;
                        case "bindings": return bindings;
                        case "audio": return audio;
                        case "audioDevices": return audioDevices;
                        case "bluetooth": return bluetooth;
                        case "media": return media;
                        case "tray": return tray;
                        case "network": return network;
                        case "calendar": return calendar;
                        case "power": return power;
                        case "notifications": return notificationCenter;
                        case "clipboard": return clipboard;
                        case "sharing": return sharing;
                        default: return null;
                        }
                    }
                }
                Label {
                    visible: shell.message.length > 0
                    text: shell.message
                    color: Theme.danger
                    wrapMode: Text.WordWrap
                    elide: Text.ElideNone
                    Layout.fillWidth: true
                }
            }
        }
    }
    Shortcut {
        sequence: "Escape"; enabled: window.visible && !Focus.popupOpen(contents.item); autoRepeat: false
        onActivated: {
            if (contents.item && typeof contents.item.dismiss === "function" && contents.item.dismiss()) return;
            shell.close();
        }
    }
    Shortcut { sequence: "Tab"; enabled: window.visible && !Focus.popupOpen(contents.item); onActivated: window.focusNext(true) }
    Shortcut { sequence: "Shift+Tab"; enabled: window.visible && !Focus.popupOpen(contents.item); onActivated: window.focusNext(false) }
    Component { id: launcher; Launcher { shell: window.shell } }
    Component { id: ai; AIPanel { shell: window.shell } }
    Component { id: updates; UpdatePanel { shell: window.shell } }
    Component { id: health; HealthPanel { shell: window.shell } }
    Component { id: battery; BatteryPanel { shell: window.shell } }
    Component { id: displays; DisplayPanel { shell: window.shell } }
    Component { id: bindings; Bindings { shell: window.shell } }
    Component { id: audio; AudioPanel { shell: window.shell } }
    Component { id: audioDevices; AudioDevicesPanel { shell: window.shell } }
    Component { id: bluetooth; BluetoothPanel { shell: window.shell } }
    Component { id: media; MediaPanel { shell: window.shell } }
    Component { id: tray; TrayPanel { shell: window.shell } }
    Component { id: network; NetworkPanel { shell: window.shell } }
    Component { id: calendar; CalendarPanel {} }
    Component { id: power; PowerPanel { shell: window.shell } }
    Component { id: notificationCenter; NotificationCenter { service: window.shell.notificationService } }
    Component { id: clipboard; ClipboardPanel { shell: window.shell } }
    Component { id: sharing; SharingPanel { shell: window.shell } }
}
