import QtQuick
import QtQuick.Controls

Switch {
    id: control
    font.pixelSize: 12
    spacing: 9
    indicator: Rectangle {
        implicitWidth: 34
        implicitHeight: 19
        x: control.leftPadding
        y: (control.height - height) / 2
        radius: height / 2
        color: control.checked ? Theme.blue : "#cbd2df"
        Rectangle {
            width: 15; height: 15; radius: 8; color: "white"
            y: 2; x: control.checked ? parent.width - width - 2 : 2
        }
    }
    contentItem: Text {
        leftPadding: control.indicator.width + control.spacing
        text: control.text
        font: control.font
        color: Theme.ink
        verticalAlignment: Text.AlignVCenter
    }
}
