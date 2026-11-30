import QtQuick
import QtQuick.Window
import Quickshell

Item {
    id: root
    property string name: ""
    property bool nativeIcon: false
    property string fallbackName: "application"
    property color color: Theme.muted
    readonly property string glyph: !nativeIcon && name === "brain" ? "󰧑" : ""
    readonly property string resolved: !nativeIcon || !name ? ""
        : name.startsWith("/") || name.startsWith("file:") ? name : Quickshell.iconPath(name, true)
    readonly property bool usingFallback: !resolved || nativeImage.status === Image.Error
    readonly property int status: glyph ? Image.Ready : usingFallback ? fallbackImage.status : nativeImage.status
    implicitWidth: 28
    implicitHeight: 28
    Accessible.ignored: true

    // Built-in commands do not depend on the machine's Qt icon theme. AI uses
    // the same Nerd Font brain glyph as the top bar.
    readonly property var paths: ({
        "software-update-available": "M20 8a8 8 0 0 0-14-3L3 8 M3 3v5h5 M4 16a8 8 0 0 0 14 3l3-3 M16 16h5v5",
        "battery": "M3 6h16v12H3Z M21 10v4 M7 9v6 M11 9v6 M15 9v6",
        "network-wireless": "M3 8Q12 1 21 8 M6 12q6-5 12 0 M9 16q3-3 6 0 M12 20h.01",
        "bluetooth": "M12 2l6 5-12 10 M12 22l6-5L6 7 M12 2v20",
        "audio-volume-high": "M4 9h4l5-5v16l-5-5H4Z M16 8q4 4 0 8 M19 5q7 7 0 14",
        "audio-headphones": "M4 14v-3a8 8 0 0 1 16 0v3 M4 12h4v8H4Z M16 12h4v8h-4Z",
        "video-display": "M3 4h18v13H3Z M8 21h8 M12 17v4",
        "input-keyboard": "M2 5h20v14H2Z M6 9h.01 M10 9h.01 M14 9h.01 M18 9h.01 M6 13h.01 M10 13h.01 M14 13h.01 M18 13h.01 M7 16h10",
        "edit-paste": "M8 5H5v16h14V5h-3 M9 3h6v4H9Z M8 12h8 M8 16h6",
        "preferences-system-notifications": "M5 17h14l-2-3V9a5 5 0 0 0-10 0v5Z M10 21h4 M12 2v2",
        "multimedia-player": "M5 3h14v18H5Z M10 8l5 4-5 4Z",
        "office-calendar": "M4 5h16v16H4Z M4 10h16 M8 3v4 M16 3v4 M8 14h2 M14 14h2 M8 17h2",
        "system-shutdown": "M12 2v10 M7 5a9 9 0 1 0 10 0",
        "preferences-system": "M4 6h16 M4 12h16 M4 18h16 M8 3v6 M16 9v6 M10 15v6",
        "system-search": "M16 16l5 5 M18 10a8 8 0 1 1-16 0 8 8 0 0 1 16 0",
        "accessories-calculator": "M5 2h14v20H5Z M8 5h8v4H8Z M8 13h1 M15 13h1 M8 17h1 M15 17h1",
        "folder": "M3 5h7l2 3h9v12H3Z",
        "text-editor": "M4 3h12l4 4v14H4Z M8 9h8 M8 13h8 M8 17h5",
        "edit-copy": "M8 8h13v13H8Z M16 8V3H3v13h5",
        "file": "M5 2h9l5 5v15H5Z M14 2v6h5 M9 12h6 M9 16h6",
        "application": "M3 3h18v18H3Z M3 8h18 M7 5.5h.01 M10 5.5h.01 M8 12l-2 2 2 2 M12 17h5"
    })
    readonly property string drawing: paths[name] || paths[fallbackName] || paths.application

    Label {
        anchors.fill: parent
        visible: !!root.glyph
        text: root.glyph
        color: root.color
        font.pixelSize: 24
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideNone
        Accessible.ignored: true
    }

    Image {
        id: nativeImage
        anchors.fill: parent
        source: root.resolved
        visible: !root.usingFallback && status === Image.Ready
        fillMode: Image.PreserveAspectFit
        sourceSize.width: width * Screen.devicePixelRatio
        sourceSize.height: height * Screen.devicePixelRatio
    }
    Image {
        id: fallbackImage
        anchors.fill: parent
        visible: !root.glyph && root.usingFallback
        source: root.glyph ? "" : "data:image/svg+xml;utf8," + encodeURIComponent(
            '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24">'
            + '<path fill="none" stroke="' + root.color + '" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" d="'
            + root.drawing + '"/></svg>')
        fillMode: Image.PreserveAspectFit
        sourceSize.width: width * Screen.devicePixelRatio
        sourceSize.height: height * Screen.devicePixelRatio
    }
}
