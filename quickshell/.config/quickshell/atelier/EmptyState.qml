import QtQuick
import QtQuick.Layouts

ColumnLayout {
    id: root
    property string title: "Nothing here yet"
    property string detail: ""
    spacing: 6
    Accessible.role: Accessible.StaticText
    Accessible.name: title + (detail ? ". " + detail : "")
    Label {
        text: root.title; textFormat: Text.PlainText
        color: Theme.muted; font.pixelSize: 14; font.weight: Font.Medium
        Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
        horizontalAlignment: Text.AlignHCenter
    }
    Label {
        visible: !!root.detail; text: root.detail; textFormat: Text.PlainText
        color: Theme.muted; font.pixelSize: 12
        Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone
        horizontalAlignment: Text.AlignHCenter
    }
}
