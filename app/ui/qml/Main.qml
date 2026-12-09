import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ApplicationWindow {
    id: root
    objectName: "adaptationWindow"
    property var view: desktop.state
    property int page: 0
    onPageChanged: if (page === 1) desktop.refreshResults()
    width: 1200
    height: 738
    minimumWidth: 990
    minimumHeight: 660
    visible: true
    title: "适配测试"
    color: Theme.surface
    onClosing: close => {
        close.accepted = desktop.canClose()
        if (!close.accepted && !exitPrompt.visible) exitPrompt.open()
    }
    Component.onCompleted: desktop.refreshDevices()

    Connections {
        target: desktop
        function onNotification(message) { notice.text = message; notice.open() }
        function onReadyToClose() { root.close() }
    }

    header: Rectangle {
        height: 58
        color: Theme.toolbar
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.line }
        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: 34
            anchors.rightMargin: 20
            spacing: 12
            Image {
                Layout.preferredWidth: 28; Layout.preferredHeight: 28
                source: "assets/app.png"; mipmap: true
                fillMode: Image.PreserveAspectFit
            }
            Label { text: "适配测试"; font.pixelSize: 19; font.weight: Font.DemiBold; color: Theme.ink }
            Item { Layout.fillWidth: true }
            Label { text: "模型"; color: Theme.ink; font.pixelSize: 15 }
            Picker {
                objectName: "modelPicker"
                model: root.view.models
                textRole: "label"
                valueRole: "id"
                currentIndex: root.view.models.findIndex(item => item.id === root.view.model)
                onActivated: desktop.chooseModel(currentValue)
            }
            Rectangle { width: 1; height: 22; color: Theme.line }
            ToolAction { objectName: "openSettings"; text: "设置"; glyph: "settings"; quiet: true; onClicked: settings.show(root.view) }
        }
    }

    RowLayout {
        anchors.fill: parent
        spacing: 0
        Rectangle {
            Layout.preferredWidth: 179
            Layout.minimumWidth: 179
            Layout.maximumWidth: 179
            Layout.fillHeight: true
            color: Theme.rail
            Rectangle { anchors.right: parent.right; height: parent.height; width: 1; color: Theme.line }
            ColumnLayout {
                anchors.top: parent.top
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.leftMargin: 10; anchors.rightMargin: 9; anchors.topMargin: 29
                spacing: 6
                Repeater {
                    model: [
                        { label: "执行测试", name: "executionNav", icon: "play" },
                        { label: "测试结果", name: "reviewNav", icon: "image" },
                        { label: "问题定义", name: "issueNav", icon: "list" }
                    ]
                    delegate: ItemDelegate {
                        required property int index
                        required property var modelData
                        objectName: modelData.name
                        Layout.fillWidth: true
                        implicitHeight: 46
                        onClicked: root.page = index
                        contentItem: RowLayout {
                            spacing: 11
                            LineIcon { kind: modelData.icon }
                            Text { Layout.fillWidth: true; text: modelData.label; color: Theme.ink; font.pixelSize: 17; font.weight: root.page === index ? Font.DemiBold : Font.Normal }
                        }
                        background: Rectangle {
                            radius: Theme.radius
                            color: root.page === index ? "#e2e5ea" : parent.hovered ? "#edf0f5" : "transparent"
                        }
                    }
                }
            }
        }
        StackLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            currentIndex: root.page
            Execution {
                view: root.view
                onEditScene: item => editor.show(item)
                onChooseIssues: issuePicker.show(root.view.issueIds, "")
                onNameRun: runName.show()
            }
            Results {
                view: root.view
                onReviewRequested: caption => issuePicker.show(root.view.issueIds, caption)
            }
            IssueDefinitions { definitions: root.view.issueDefinitions }
        }
    }

    SceneEditor { id: editor; anchors.centerIn: parent }
    RunNameDialog { id: runName; anchors.centerIn: parent }
    IssuePicker { id: issuePicker; anchors.centerIn: parent; definitions: root.view.issueDefinitions }
    SettingsDialog { id: settings; anchors.centerIn: parent }
    EditorDialog {
        id: exitPrompt
        objectName: "exitPrompt"
        anchors.centerIn: parent
        width: 480
        title: "退出适配测试"
        cancelText: "继续运行"
        actionText: root.view.closing ? "正在收尾…" : "停止并退出"
        actionDanger: true
        actionEnabled: !root.view.closing
        cancelEnabled: !root.view.closing
        closePolicy: root.view.closing ? Popup.NoAutoClose : Popup.CloseOnEscape
        onSaveRequested: desktop.stopAndClose()
        contentItem: Label {
            text: root.view.closing ? "正在保存本地结果，完成后将自动关闭。" :
                                      "退出会停止当前测试和审核，已保存的结果会保留。"
            wrapMode: Text.Wrap
            color: Theme.ink
        }
    }
    Dialog {
        id: notice
        anchors.centerIn: parent
        property alias text: message.text
        width: Math.min(440, root.width - 60)
        title: "适配测试"
        modal: true
        standardButtons: Dialog.Ok
        contentItem: Label { id: message; wrapMode: Text.Wrap; color: Theme.ink; textFormat: Text.PlainText }
    }
}
