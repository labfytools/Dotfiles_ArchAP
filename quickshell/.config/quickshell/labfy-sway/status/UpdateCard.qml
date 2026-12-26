import QtQuick
import "../theme"

Rectangle {
    id: card
    default property alias content: cardBody.data
    property string title: ""
    property int total: -1
    property color tint: Theme.lavender
    width: parent ? parent.width : 0
    implicitHeight: cardBody.implicitHeight + 24
    radius: 12
    color: Theme.surface0
    Column {
        id: cardBody
        x: 12; y: 12; width: card.width - 24; spacing: 6
        Row {
            visible: !!card.title
            spacing: 8
            Text { text: card.title; color: Theme.accentForeground; font.pixelSize: 13; font.bold: true }
            UpdateBadge { visible: card.total >= 0; text: card.total; tint: card.total > 0 ? card.tint : Theme.green }
        }
    }
}
