import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

EditorDialog {
    id: dialog
    objectName: "runNameDialog"
    width: 460
    title: "开始测试"
    actionText: "开始"

    function show() {
        runName.text = ""
        open()
    }
    onOpened: runName.forceActiveFocus()
    onSaveRequested: if (desktop.startRun(runName.text)) close()

    contentItem: ColumnLayout {
        spacing: 9
        Label { text: "测试名称（可选）"; color: Theme.ink; font.weight: Font.DemiBold }
        FormField {
            id: runName
            objectName: "runNameField"
            Layout.fillWidth: true
            placeholderText: "未命名"
            onAccepted: dialog.saveRequested()
        }
    }
}
