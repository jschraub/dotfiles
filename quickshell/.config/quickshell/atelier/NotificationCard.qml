import QtQuick
import QtQuick.Layouts
import Quickshell

Rectangle {
    id: root
    required property var record
    required property var service
    property bool compact: false
    implicitHeight: body.implicitHeight + 28
    radius: 10
    color: Theme.raised
    border.color: record.critical ? Theme.danger : Theme.line
    function checkedIconSource(value) {
        // Notification.image can already be an unchecked theme-provider URL.
        // That provider paints its missing-icon checkerboard with Image.Ready,
        // so testing the Image status alone cannot detect a missing theme icon.
        const prefix = "image://icon/";
        if (!value || !value.startsWith(prefix)) return value || "";
        try {
            return Quickshell.iconPath(decodeURIComponent(value.slice(prefix.length)), true);
        } catch (error) {
            return "";
        }
    }
    ColumnLayout {
        id: body
        anchors { left: parent.left; right: parent.right; top: parent.top; margins: 14 }
        spacing: 8
        RowLayout {
            Item {
                objectName: "notification-icon"
                id: appIcon
                Layout.preferredWidth: 18; Layout.preferredHeight: 18
                readonly property string resolved: !root.record.icon ? ""
                    : root.record.icon.startsWith("image://icon/") ? root.checkedIconSource(root.record.icon)
                    : root.record.icon.startsWith("/") || root.record.icon.startsWith("file:")
                        ? root.record.icon : Quickshell.iconPath(root.record.icon, true)
                readonly property bool nativeReady: !!resolved && nativeIcon.status === Image.Ready
                Accessible.ignored: true
                Image {
                    id: nativeIcon
                    objectName: "notification-native-icon"
                    anchors.fill: parent
                    source: appIcon.resolved
                    visible: appIcon.nativeReady
                    sourceSize.width: 18; sourceSize.height: 18
                    fillMode: Image.PreserveAspectFit
                    Accessible.ignored: true
                }
                Label {
                    objectName: "notification-fallback-icon"
                    anchors.fill: parent
                    visible: !appIcon.nativeReady
                    text: "󰂜"; font.pixelSize: 18; color: Theme.muted
                    elide: Text.ElideNone
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                    Accessible.ignored: true
                }
            }
            Label { text: root.record.app || "Notification"; color: Theme.accent; font.pixelSize: 11; Layout.fillWidth: true }
            ActionButton { text: "×"; implicitWidth: 28; implicitHeight: 28; hint: "Dismiss notification"; Accessible.name: "Dismiss notification from " + (root.record.app || "application"); onClicked: root.service.remove(root.record.id) }
        }
        Label { Layout.fillWidth: true; text: root.record.title; font.weight: Font.DemiBold; wrapMode: Text.WordWrap; maximumLineCount: root.compact ? 2 : 6; elide: Text.ElideRight }
        Label { Layout.fillWidth: true; visible: !!root.record.body; text: root.record.body; font.pixelSize: 12; color: Theme.muted; wrapMode: Text.WordWrap; maximumLineCount: root.compact ? 3 : 8; elide: Text.ElideRight }
        Image {
            objectName: "notification-content-image"
            source: root.checkedIconSource(root.record.image)
            visible: !!source && status === Image.Ready
            Layout.fillWidth: true
            Layout.preferredHeight: visible ? (root.compact ? 80 : 100) : 0
            fillMode: Image.PreserveAspectFit
        }
        Flow {
            Layout.fillWidth: true
            spacing: 4
            Repeater {
                model: root.record.live ? root.record.live.actions : []
                ActionButton { required property var modelData; text: modelData.text; implicitHeight: 28; onClicked: modelData.invoke() }
            }
        }
    }
}
