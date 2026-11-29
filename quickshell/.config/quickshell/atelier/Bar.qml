import QtQuick
import QtQuick.Layouts
import Quickshell
import Quickshell.Wayland

PanelWindow {
    id: bar
    required property var shell
    anchors { left: true; right: true; top: !shell.preview; bottom: shell.preview }
    implicitHeight: Theme.barHeight
    exclusiveZone: shell.preview ? 0 : Theme.barHeight
    color: Theme.background
    WlrLayershell.namespace: "atelier-bar"
    property var monitor: (shell.state.monitors || []).find(m => m.name === screen.name) || ({})
    Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.line }
    RowLayout {
        id: left
        anchors { left: parent.left; leftMargin: 12; verticalCenter: parent.verticalCenter }
        spacing: 10
        ActionButton {
            id: applicationsButton
            objectName: "applications-control"
            text: shell.preview ? "Atelier\u2003Preview" : "Applications"
            Accessible.name: "Applications"
            selected: shell.panel === "launcher"
            hint: "Applications"
            hintShortcut: "Super+Space"
            onClicked: shell.open("launcher", bar.screen)
            contentItem: Item {
                id: applicationsContent
                readonly property rect iconInk: iconMetrics.tightBoundingRect
                readonly property rect captionInk: captionMetrics.tightBoundingRect
                implicitWidth: iconInk.width + 8 + captionInk.width
                implicitHeight: Math.max(applicationsIcon.implicitHeight, applicationsCaption.implicitHeight)
                TextMetrics { id: iconMetrics; text: applicationsIcon.text; font: applicationsIcon.font }
                TextMetrics { id: captionMetrics; text: applicationsCaption.text; font: applicationsCaption.font }
                // Separate fallback-glyph and text baselines: equal line-box
                // alignment otherwise puts the grid icon below the caption.
                Label {
                    id: applicationsIcon
                    objectName: "applications-icon"
                    text: "▦"
                    x: -applicationsContent.iconInk.x
                    y: (parent.height - applicationsContent.iconInk.height) / 2 - baselineOffset - applicationsContent.iconInk.y
                    width: Math.max(implicitWidth, applicationsContent.iconInk.width)
                    height: implicitHeight
                    verticalAlignment: Text.AlignTop
                    color: applicationsButton.selected ? Theme.accent : applicationsButton.textColor
                    Accessible.ignored: true
                }
                Label {
                    id: applicationsCaption
                    objectName: "applications-caption"
                    text: applicationsButton.text
                    x: applicationsContent.iconInk.width + 8 - applicationsContent.captionInk.x
                    y: (parent.height - applicationsContent.captionInk.height) / 2 - baselineOffset - applicationsContent.captionInk.y
                    width: Math.max(implicitWidth, applicationsContent.captionInk.width)
                    height: implicitHeight
                    verticalAlignment: Text.AlignTop
                    color: applicationsButton.selected ? Theme.accent : applicationsButton.textColor
                    Accessible.ignored: true
                }
            }
        }
        ActionButton {
            id: aiButton
            objectName: "ai-control"
            text: "AI"
            Accessible.name: "AI Ask and Work"
            selected: shell.panel === "ai"
            hint: "Open AI Ask and Work. No prompt is submitted."
            onClicked: shell.open("ai", bar.screen)
            contentItem: Item {
                id: aiContent
                readonly property rect captionInk: aiCaptionMetrics.tightBoundingRect
                implicitWidth: 18 + 8 + captionInk.width
                implicitHeight: Math.max(18, aiCaption.implicitHeight)
                TextMetrics { id: aiCaptionMetrics; text: aiCaption.text; font: aiCaption.font }
                CommandIcon {
                    objectName: "ai-icon"
                    name: "applications-science"
                    width: 18; height: 18
                    y: (parent.height - height) / 2
                    color: aiButton.selected ? Theme.accent : aiButton.textColor
                }
                Label {
                    id: aiCaption
                    objectName: "ai-caption"
                    text: aiButton.text
                    x: 18 + 8 - aiContent.captionInk.x
                    y: (parent.height - aiContent.captionInk.height) / 2 - baselineOffset - aiContent.captionInk.y
                    width: Math.max(implicitWidth, aiContent.captionInk.width)
                    height: implicitHeight
                    verticalAlignment: Text.AlignTop
                    color: aiButton.selected ? Theme.accent : aiButton.textColor
                    Accessible.ignored: true
                }
            }
        }
        Rectangle { width: 1; height: 16; color: Theme.line }
        Row {
            spacing: 3
            Repeater {
                model: {
                    const occupied = (shell.state.workspaces || []).filter(w => w.id > 0 && w.monitor === bar.screen.name).map(w => w.id);
                    const current = bar.monitor.activeWorkspace ? bar.monitor.activeWorkspace.id : 1;
                    return Array.from(new Set([1, 2, 3, 4, 5].concat(occupied, [current]))).sort((a, b) => a - b);
                }
                ActionButton {
                    id: workspaceButton
                    required property var modelData
                    readonly property var workspace: (shell.state.workspaces || []).find(
                        w => w.id === modelData && w.monitor === bar.screen.name)
                    readonly property int windowCount: workspace ? (workspace.windows || 0) : 0
                    objectName: "workspace-" + modelData
                    horizontalPadding: 4
                    implicitWidth: Math.max(28, contentItem.implicitWidth + horizontalPadding * 2)
                    implicitHeight: 28
                    selected: !!bar.monitor.activeWorkspace && bar.monitor.activeWorkspace.id === modelData
                    textColor: windowCount > 0 ? Theme.accent : Theme.muted
                    text: String(modelData)
                    Accessible.name: "Workspace " + modelData
                    Accessible.selected: selected
                    hint: "Workspace\u00a0" + modelData + "\n" + (windowCount === 0 ? "Empty"
                        : windowCount + (windowCount === 1 ? "\u00a0window" : "\u00a0windows"))
                    background: Rectangle {
                        radius: 7
                        color: workspaceButton.down ? Theme.hover
                            : workspaceButton.selected || workspaceButton.hovered || workspaceButton.visualFocus ? Theme.raised : "transparent"
                        // Selected workspace is outlined even without button focus.
                        // Keyboard focus remains visible; mouse focus alone doesn't
                        // leave a stale outline on a previously selected workspace.
                        border.width: workspaceButton.selected || workspaceButton.visualFocus ? 1 : 0
                        border.color: Theme.accent
                    }
                    onClicked: shell.send("workspace", { number: modelData })
                }
            }
        }
    }
    Label {
        anchors { left: left.right; right: right.left; leftMargin: 24; rightMargin: 24; verticalCenter: parent.verticalCenter }
        horizontalAlignment: Text.AlignHCenter
        font.pixelSize: 12
        color: Theme.muted
        text: shell.state.window ? (shell.state.window.title || "Atelier") : "Connecting…"
    }
    BarControls {
        id: right
        anchors { right: parent.right; rightMargin: 12; verticalCenter: parent.verticalCenter }
        shell: bar.shell
        output: bar.screen
        compact: bar.width < 1400
        dateTime: clock.date
    }
    SystemClock { id: clock; precision: SystemClock.Minutes }
}
