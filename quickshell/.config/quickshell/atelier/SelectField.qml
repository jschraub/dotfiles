import QtQuick
import QtQuick.Controls as Controls

Controls.ComboBox {
    id: root
    readonly property bool keyboardFocus: activeFocus && [Qt.TabFocusReason, Qt.BacktabFocusReason,
        Qt.ShortcutFocusReason].includes(focusReason)
    implicitHeight: 40
    font.family: Theme.font
    font.pixelSize: 13
    leftPadding: 12
    rightPadding: 34
    opacity: enabled ? 1 : 0.6
    function closeOptions(backward) {
        popup.close();
        Qt.callLater(() => root.forceActiveFocus(backward ? Qt.BacktabFocusReason : Qt.TabFocusReason));
    }
    Keys.onPressed: event => {
        if (popup.visible && [Qt.Key_Tab, Qt.Key_Backtab].includes(event.key)) {
            closeOptions(event.key === Qt.Key_Backtab || !!(event.modifiers & Qt.ShiftModifier)); event.accepted = true;
        } else if (event.key === Qt.Key_Down && (event.modifiers & Qt.AltModifier)) {
            popup.open(); event.accepted = true;
        } else event.accepted = false;
    }
    contentItem: Label {
        text: root.displayText
        font: root.font
        verticalAlignment: Text.AlignVCenter
        color: root.enabled ? Theme.text : Theme.muted
    }
    indicator: Label {
        x: root.width - width - 12
        y: (root.height - height) / 2
        text: "⌄"; color: Theme.muted
    }
    background: Rectangle {
        radius: 7; color: root.down ? Theme.hover : Theme.background
        border.color: root.keyboardFocus ? Theme.accent : Theme.line
        border.width: 1
    }
    delegate: Controls.ItemDelegate {
        required property int index
        text: root.textAt(index)
        Accessible.name: text
        Accessible.selected: index === root.currentIndex
        width: root.width - 16
        implicitHeight: 38
        highlighted: index === root.highlightedIndex
        contentItem: Label {
            text: root.textAt(index)
            color: index === root.currentIndex ? Theme.accent : Theme.text
            font: root.font
        }
        background: Rectangle {
            radius: 5
            color: parent.highlighted ? Theme.raised : "transparent"
            border.width: parent.visualFocus ? 1 : 0
            border.color: Theme.accent
        }
    }
    popup: Controls.Popup {
        closePolicy: Controls.Popup.CloseOnEscape | Controls.Popup.CloseOnPressOutside
        modal: true; dim: false
        y: root.height + 4; width: root.width; padding: 8
        implicitHeight: Math.min(contentItem.implicitHeight + 16, 300)
        background: Rectangle { color: Theme.panel; radius: 7; border.color: Theme.line }
        contentItem: ListView {
            clip: true; implicitHeight: contentHeight
            model: root.popup.visible ? root.delegateModel : null
            currentIndex: root.highlightedIndex
            Keys.onTabPressed: event => root.closeOptions(!!(event.modifiers & Qt.ShiftModifier))
            Keys.onBacktabPressed: root.closeOptions(true)
            Controls.ScrollBar.vertical: ScrollHandle {}
        }
    }
}
