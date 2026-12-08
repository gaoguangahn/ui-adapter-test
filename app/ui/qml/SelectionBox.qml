import QtQuick
import QtQuick.Controls

CheckBox {
    id: check
    implicitWidth: 24
    implicitHeight: 24
    padding: 0
    indicator: Rectangle {
        width: 22; height: 22; radius: 4
        anchors.centerIn: parent
        color: check.checked ? Theme.blue : Theme.surface
        border.color: check.checked ? Theme.blue : "#a3acb9"
        Text { anchors.centerIn: parent; text: "✓"; color: "white"; visible: check.checked; font.pixelSize: 16 }
    }
}
