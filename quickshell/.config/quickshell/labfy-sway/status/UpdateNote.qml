import QtQuick
import "../theme"

Text {
    width: parent ? parent.width : 0
    color: Theme.secondaryForeground
    font.pixelSize: 11
    wrapMode: Text.Wrap
    textFormat: Text.PlainText
}
