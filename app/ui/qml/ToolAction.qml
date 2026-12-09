import QtQuick
import QtQuick.Controls

Button {
    id: control
    property bool primary: false
    property bool quiet: false
    property bool danger: false
    property string glyph: ""
    implicitHeight: 38
    leftPadding: 14
    rightPadding: 14
    spacing: 8
    font.pixelSize: 15
    font.weight: primary ? Font.DemiBold : Font.Medium
    contentItem: Item {
        implicitWidth: labelRow.implicitWidth
        implicitHeight: labelRow.implicitHeight
        Row {
            id: labelRow
            anchors.centerIn: parent
            spacing: 6
            LineIcon { visible: !!control.glyph; kind: control.glyph; anchors.verticalCenter: parent.verticalCenter; ink: caption.color }
            Text {
                id: caption
                text: control.text
                font: control.font
                color: !control.enabled ? Theme.hint : control.primary ? "white" : control.quiet ? Theme.blue : Theme.ink
            }
        }
    }
    background: Rectangle {
        radius: Theme.radius
        color: !control.enabled ? (control.quiet ? "transparent" : Theme.rail)
             : control.primary ? (control.danger ? (control.hovered || control.down ? "#a21a1a" : "#c72b2b")
                                               : control.down ? "#1946b0" : control.hovered ? "#194fcf" : Theme.blue)
             : control.hovered ? Theme.hover : control.quiet ? "transparent" : Theme.surface
        border.width: control.activeFocus ? 2 : control.quiet || control.primary ? 0 : 1
        border.color: control.activeFocus ? Theme.blue : Theme.line
    }
}
