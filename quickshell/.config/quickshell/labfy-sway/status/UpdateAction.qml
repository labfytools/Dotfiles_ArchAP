import QtQuick
import "../components"
import "../theme"

Rectangle {
    id: button
    property string text: ""
    property string icon: ""
    property bool primary: false
    property bool spinning: false
    signal clicked()
    implicitWidth: text ? content.implicitWidth + 28 : implicitHeight
    implicitHeight: 36
    radius: 10
    opacity: enabled ? 1 : 0.45
    color: primary ? (mouse.containsMouse ? Qt.lighter(Theme.accent, 1.08) : Theme.accent)
        : (mouse.containsMouse ? Theme.buttonHover : Theme.buttonBackground)
    border.width: activeFocus ? 2 : 0
    border.color: primary ? Theme.foreground : Theme.focus
    activeFocusOnTab: true
    Keys.onReturnPressed: clicked()
    Keys.onSpacePressed: clicked()
    Row {
        id: content
        anchors.centerIn: parent
        spacing: 8
        NerdIcon {
            id: glyph
            visible: !!button.icon
            text: button.icon
            color: button.primary ? Theme.onAccent : Theme.foreground
            font.pixelSize: 17
            anchors.verticalCenter: parent.verticalCenter
            RotationAnimation on rotation {
                running: button.spinning && button.visible
                from: 0; to: 360; duration: 900; loops: Animation.Infinite
                onRunningChanged: if (!running) glyph.rotation = 0
            }
        }
        Text {
            visible: !!button.text
            text: button.text
            color: button.primary ? Theme.onAccent : Theme.foreground
            font.pixelSize: 13
            font.bold: button.primary
            anchors.verticalCenter: parent.verticalCenter
        }
    }
    MouseArea {
        id: mouse
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: button.clicked()
    }
}
