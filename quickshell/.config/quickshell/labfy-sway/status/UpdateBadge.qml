import QtQuick
import "../theme"

Rectangle {
    property string text: ""
    property color tint: Theme.lavender
    implicitWidth: badgeText.implicitWidth + 12
    implicitHeight: 17
    radius: 8
    color: Qt.rgba(tint.r, tint.g, tint.b, 0.16)
    Text { id: badgeText; anchors.centerIn: parent; text: parent.text; color: Theme.flavor === "latte" ? Theme.foreground : parent.tint; font.pixelSize: 10; font.bold: true }
}
