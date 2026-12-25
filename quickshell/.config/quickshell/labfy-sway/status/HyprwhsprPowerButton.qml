import QtQuick
import "../components"
import "../theme"

Item {
    id: button
    required property var service
    required property bool authenticationActive
    width: 26; height: 26

    readonly property string stateName: service.powerState
    readonly property bool canActivate: !authenticationActive && service.canTogglePower
    Accessible.role: Accessible.Button
    Accessible.name: service.powerTooltip
    Accessible.onPressAction: {
        if (button.canActivate)
            button.service.togglePower();
    }

    Rectangle {
        anchors.fill: parent
        radius: 4
        color: button.canActivate && pointer.containsMouse ? Theme.buttonHover : "transparent"
    }
    NerdIcon {
        anchors.centerIn: parent
        font.pixelSize: 18
        text: {
            switch (button.stateName) {
            case "on": return "󰤃";
            case "off": return "󰤂";
            case "checking":
            case "starting":
            case "stopping": return "󰔟";
            default: return "󰀪";
            }
        }
        color: {
            switch (button.stateName) {
            case "on": return Theme.green;
            case "off": return Theme.overlay2;
            case "checking":
            case "starting":
            case "stopping": return Theme.yellow;
            default: return Theme.red;
            }
        }
    }
    MouseArea {
        id: pointer
        anchors.fill: parent
        hoverEnabled: true
        acceptedButtons: Qt.LeftButton
        cursorShape: button.canActivate ? Qt.PointingHandCursor : Qt.ArrowCursor
        onClicked: {
            if (button.canActivate)
                button.service.togglePower();
        }
    }
    StatusTooltip {
        target: button
        hovered: pointer.containsMouse && !button.authenticationActive
        message: button.service.powerTooltip
    }
}
