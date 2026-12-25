pragma ComponentBehavior: Bound
import QtQuick
import "../components"
import "../theme"

Item {
    id: indicator
    required property var service
    property bool authenticationActive: false
    readonly property bool canActivate: !authenticationActive && service.canRecord
    width: 26; height: 26
    Rectangle {
        anchors.fill: parent
        radius: 4
        color: indicator.canActivate && pointer.containsMouse ? Theme.buttonHover : "transparent"
    }
    NerdIcon {
        anchors.centerIn: parent
        visible: indicator.service.state !== "recording" && indicator.service.state !== "processing"
        font.pixelSize: 18
        text: indicator.service.state === "error" ? "󰀪" : indicator.service.unitState === "on" ? "󰍬" : "󰍭"
        color: indicator.service.state === "error" ? Theme.red : Theme.overlay2
    }
    Row {
        anchors.centerIn: parent
        height: 16
        spacing: 2
        visible: indicator.service.state === "recording"

        Repeater {
            model: [0.55, 0.78, 1, 0.85, 0.58]

            Rectangle {
                required property real modelData
                anchors.verticalCenter: parent.verticalCenter
                width: 2
                height: 2 + 14 * Math.sqrt(indicator.service.audioLevel) * modelData
                radius: 1
                color: Theme.red
                Behavior on height { NumberAnimation { duration: 90 } }
            }
        }
    }
    Item {
        anchors.centerIn: parent
        width: 14
        height: width
        visible: indicator.service.state === "processing"

        Rectangle {
            anchors.fill: parent
            radius: 4
            color: "transparent"
            border.width: 1
            border.color: Theme.yellow
            opacity: 0.40
        }
        Rectangle {
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.top: parent.top
            width: 4
            height: width
            radius: width / 2
            color: Theme.yellow
        }
        RotationAnimation on rotation {
            from: 0
            to: 360
            duration: 850
            loops: Animation.Infinite
            running: indicator.service.state === "processing"
        }
    }
    MouseArea {
        id: pointer
        anchors.fill: parent
        hoverEnabled: true
        acceptedButtons: Qt.LeftButton
        onClicked: {
            if (indicator.canActivate)
                indicator.service.toggle();
        }
    }
    StatusTooltip {
        target: indicator
        hovered: pointer.containsMouse && !indicator.authenticationActive
        message: indicator.service.tooltip
    }
}
