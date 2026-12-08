import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

EditorDialog {
    id: dialog
    objectName: "issueEditor"
    property string entryId: ""
    signal saved(string identifier)
    title: entryId ? "编辑问题" : "新增问题"
    actionEnabled: !!issueName.text.trim() && !!description.text.trim()

    function show(item) {
        entryId = item.id || ""
        issueName.text = item.name || ""
        description.text = item.description || ""
        open()
    }
    onOpened: issueName.forceActiveFocus()
    onSaveRequested: {
        const identifier = desktop.saveIssue(entryId, issueName.text, description.text)
        if (identifier) {
            close()
            saved(identifier)
        }
    }

    contentItem: ColumnLayout {
        spacing: 10
        Label { text: "问题名称"; color: Theme.ink; font.weight: Font.DemiBold }
        FormField {
            id: issueName
            objectName: "issueNameField"
            Layout.fillWidth: true
            placeholderText: "例如 底部按钮被遮挡"
        }
        Label { Layout.topMargin: 6; text: "什么情况算这个问题"; color: Theme.ink; font.weight: Font.DemiBold }
        ScrollView {
            Layout.fillWidth: true
            Layout.preferredHeight: 210
            clip: true
            TextArea {
                id: description
                objectName: "issueDescriptionField"
                wrapMode: TextEdit.Wrap
                textFormat: TextEdit.PlainText
                color: Theme.ink
                selectByMouse: true
                placeholderText: "例如 底栏盖住了按钮，使按钮文字或图标明显缺失。正常弹窗对背景的遮罩不计。"
            }
        }
    }
}
