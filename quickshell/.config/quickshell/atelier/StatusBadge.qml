import QtQuick

Label {
    property string statusCode: "UNKNOWN"
    text: ({ OK: "OK", DRIFT: "Needs attention", UNKNOWN: "Unverified",
             STALE: "Stale", BUSY: "Checking", NOT_APPLICABLE: "Not applicable" })[statusCode] || "Unverified"
    color: statusCode === "OK" ? Theme.good : statusCode === "DRIFT" ? Theme.dangerText
        : ["STALE", "BUSY"].includes(statusCode) ? Theme.accent : Theme.muted
    font.pixelSize: 12
    Accessible.name: text
    textFormat: Text.PlainText
}
