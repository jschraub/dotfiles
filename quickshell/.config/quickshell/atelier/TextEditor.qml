import QtQuick
import QtQuick.Controls as Controls
import "Focus.js" as Focus

Controls.TextArea {
    id: root
    readonly property bool keyboardFocus: activeFocus && [Qt.TabFocusReason, Qt.BacktabFocusReason,
        Qt.ShortcutFocusReason].includes(focusReason)
    function focusPanel() {
        for (let item = parent; item; item = item.parent) if (item.shell !== undefined) return item;
        return parent;
    }
    Keys.onTabPressed: event => Focus.cycle(focusPanel(), root, !(event.modifiers & Qt.ShiftModifier))
    Keys.onBacktabPressed: Focus.cycle(focusPanel(), root, false)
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
        border.width: 1
    }
}
