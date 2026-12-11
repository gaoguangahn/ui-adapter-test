import QtQuick
import QtQuick.Controls

TextArea {
    id: control
    required property string imageKey
    required property string field
    required property string savedText
    property bool syncing: false

    wrapMode: TextEdit.Wrap
    textFormat: TextEdit.PlainText
    selectByMouse: true
    color: Theme.ink
    placeholderTextColor: Theme.muted
    leftPadding: 4; rightPadding: 4
    topPadding: 5; bottomPadding: 5

    function syncText() {
        if (text === savedText)
            return
        syncing = true
        text = savedText
        syncing = false
    }
    onImageKeyChanged: {
        focus = false
        deselect()
        syncText()
    }
    onSavedTextChanged: syncText()
    onTextChanged: {
        if (!syncing && imageKey)
            desktop.queueImageText(imageKey, field, text)
    }
    Connections {
        target: desktop
        function onImageTextSaved(key, field) {
            if (key === control.imageKey && field === control.field)
                control.syncText()
        }
    }

    background: Rectangle {
        radius: 5
        color: control.hovered || control.activeFocus ? Theme.hover : "transparent"
        border.width: control.activeFocus ? 1 : 0
        border.color: Theme.blue
    }
}
