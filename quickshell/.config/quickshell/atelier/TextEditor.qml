import QtQuick
import QtQuick.Controls as Controls

Controls.TextArea {
    id: root
    readonly property bool keyboardFocus: activeFocus && [Qt.TabFocusReason, Qt.BacktabFocusReason,
        Qt.ShortcutFocusReason].includes(focusReason)
    color: Theme.text
    placeholderTextColor: Theme.muted
    selectionColor: Theme.accent
    selectedTextColor: Theme.background
    font.family: Theme.font
    font.pixelSize: 13
    padding: 12
    wrapMode: TextEdit.Wrap
    textFormat: TextEdit.PlainText
    selectByMouse: true
    background: Rectangle {
        color: Theme.background; radius: 7
        border.color: root.keyboardFocus ? Theme.accent : Theme.line
        border.width: root.keyboardFocus ? 2 : 1
    }
}
