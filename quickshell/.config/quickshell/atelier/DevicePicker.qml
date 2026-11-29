import QtQuick
import QtQuick.Controls as Controls
import QtQuick.Layouts

Controls.ScrollView {
    id: root
    required property var devices
    required property var current
    property bool available: true
    property string emptyTitle: "No devices available"
    signal picked(var device)
    implicitHeight: Math.min(150, column.implicitHeight)
    contentWidth: availableWidth
    contentHeight: column.implicitHeight
    clip: true
    Controls.ScrollBar.vertical: ScrollHandle {}
    ColumnLayout {
    id: column
    width: root.availableWidth
    spacing: 2
    Repeater {
        id: options
        model: root.devices
        ActionButton {
            required property var modelData
            required property int index
            objectName: "audio-device-" + modelData.id
            Layout.fillWidth: true
            alignLeft: true
            selected: root.current === modelData
            Accessible.name: modelData.description || modelData.nickname || modelData.name
            Accessible.selected: selected
            text: (selected ? "●  " : "○  ") + (modelData.description || modelData.nickname || modelData.name)
            onClicked: root.picked(modelData)
            Keys.onDownPressed: if (options.itemAt(index + 1)) options.itemAt(index + 1).forceActiveFocus(Qt.TabFocusReason)
            Keys.onUpPressed: if (options.itemAt(index - 1)) options.itemAt(index - 1).forceActiveFocus(Qt.TabFocusReason)
        }
    }
    EmptyState {
        Layout.fillWidth: true; visible: root.devices.length === 0
        title: root.available ? root.emptyTitle : "Audio service unavailable"
        detail: root.available ? "Connect a device or inspect routing in Advanced." : "Open Desktop health to inspect audio services."
    }
    }
}
