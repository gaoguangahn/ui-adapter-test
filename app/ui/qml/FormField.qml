import QtQuick
import QtQuick.Controls

TextField {
    id: field
    property bool flat: false
    implicitHeight: 39
    leftPadding: 12
    rightPadding: 12
    font.pixelSize: 15
    color: Theme.ink
    placeholderTextColor: Theme.hint
    selectByMouse: true
    background: Rectangle {
        radius: Theme.radius
        color: Theme.surface
        border.width: field.activeFocus || !field.flat ? 1 : 0
        border.color: field.activeFocus ? Theme.blue : Theme.field
    }
}
