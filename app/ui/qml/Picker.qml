import QtQuick
import QtQuick.Controls

ComboBox {
    id: control
    implicitHeight: 38
    implicitWidth: 158
    leftPadding: 11
    rightPadding: 30
    font.pixelSize: 15
    property string placeholder: "请选择"
    contentItem: Text {
        text: control.currentIndex < 0 ? control.placeholder : control.displayText
        color: control.currentIndex < 0 ? Theme.hint : Theme.ink
        font: control.font
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }
    indicator: Text {
        anchors.right: parent.right
        anchors.rightMargin: 11
        anchors.verticalCenter: parent.verticalCenter
        text: ""
        width: 12
        height: 7
        Canvas {
            anchors.fill: parent
            onPaint: {
                const ctx = getContext("2d")
                ctx.reset()
                ctx.strokeStyle = Theme.ink
                ctx.lineWidth = 1.4
                ctx.beginPath()
                ctx.moveTo(1, 1); ctx.lineTo(6, 5); ctx.lineTo(11, 1)
                ctx.stroke()
            }
        }
    }
    background: Rectangle {
        radius: Theme.radius
        color: control.hovered ? "#f8faff" : Theme.surface
        border.color: control.activeFocus ? Theme.blue : Theme.field
    }
    delegate: ItemDelegate {
        required property var modelData
        required property int index
        width: control.width
        text: control.textRole ? modelData[control.textRole] : modelData
        highlighted: control.highlightedIndex === index
        background: Rectangle { color: parent.highlighted ? Theme.softBlue : Theme.surface }
    }
    popup: Popup {
        y: control.height + 3
        width: control.width
        padding: 4
        implicitHeight: Math.min(contentItem.contentHeight + 8, 280)
        contentItem: ListView {
            clip: true
            model: control.popup.visible ? control.delegateModel : null
            currentIndex: control.highlightedIndex
        }
        background: Rectangle { radius: Theme.radius; color: Theme.surface; border.color: Theme.line }
    }
}
