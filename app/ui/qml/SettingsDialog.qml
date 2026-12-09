import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs

EditorDialog {
    id: panel
    objectName: "settingsDialog"
    width: Math.min(682, parent.width - 56)
    title: "设置"
    property string selectedId: ""
    readonly property var selectedProfile: desktop.state.models.find(item => item.id === selectedId)

    function show(state) {
        selectedId = state.model
        output.text = state.defaultOutput
        reviewConcurrency.value = state.reviewConcurrency
        open()
    }

    onSaveRequested: if (desktop.saveSettings(output.text, reviewConcurrency.value)) close()
    FolderDialog {
        id: directoryPicker
        title: "选择默认保存位置"
        onAccepted: output.text = desktop.localPath(selectedFolder)
    }
    ModelEditor {
        id: modelEditor
        anchors.centerIn: Overlay.overlay
        onSaved: identifier => panel.selectedId = identifier
    }
    EditorDialog {
        id: removeModel
        objectName: "removeModelDialog"
        anchors.centerIn: Overlay.overlay
        property var profile: ({})
        width: 450
        title: "删除模型"
        actionText: "删除"
        onSaveRequested: {
            if (desktop.deleteModel(profile.id)) {
                panel.selectedId = desktop.state.model
                close()
            }
        }
        contentItem: Label {
            text: "确定删除「" + (removeModel.profile.label || "") + "」？该模型在本机保存的 API Key 也会删除。"
            color: Theme.ink
            wrapMode: Text.Wrap
            textFormat: Text.PlainText
        }
    }

    contentItem: ColumnLayout {
        spacing: 12
        RowLayout {
            Layout.fillWidth: true
            Label { Layout.fillWidth: true; text: "模型配置"; font.pixelSize: 17; font.weight: Font.DemiBold; color: Theme.ink }
            ToolAction { objectName: "addModel"; text: "添加模型"; glyph: "plus"; quiet: true; onClicked: modelEditor.show({}) }
        }
        ListView {
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(count * 53, 175)
            model: desktop.state.models
            clip: true
            ScrollBar.vertical: ScrollBar {}
            delegate: ItemDelegate {
                id: row
                required property var modelData
                width: ListView.view.width
                height: 53
                onClicked: panel.selectedId = modelData.id
                onDoubleClicked: modelEditor.show(modelData)
                background: Rectangle {
                    radius: 6
                    color: row.modelData.id === panel.selectedId ? Theme.softBlue : row.hovered ? Theme.hover : Theme.surface
                }
                contentItem: RowLayout {
                    ColumnLayout {
                        Layout.fillWidth: true; spacing: 3
                        Label { text: row.modelData.label; color: Theme.ink; font.weight: Font.DemiBold }
                        Label { Layout.fillWidth: true; text: row.modelData.model + "  ·  " + row.modelData.base_url; color: Theme.muted; elide: Text.ElideMiddle; font.pixelSize: 12 }
                    }
                    Label { visible: row.modelData.id === desktop.state.model; text: "当前使用"; color: Theme.blue; font.pixelSize: 12 }
                }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            ToolAction {
                objectName: "removeModel"
                text: "删除模型"
                glyph: "remove"
                quiet: true
                enabled: !!panel.selectedProfile && panel.selectedProfile.removable
                onClicked: {
                    removeModel.profile = panel.selectedProfile
                    removeModel.open()
                }
            }
            Item { Layout.fillWidth: true }
            ToolAction { objectName: "editModel"; text: "编辑模型"; enabled: !!panel.selectedProfile; onClicked: modelEditor.show(panel.selectedProfile) }
            ToolAction {
                text: desktop.state.modelBusy ? "正在连接…" : "测试连接"
                enabled: !!panel.selectedProfile && !desktop.state.modelBusy
                onClicked: desktop.testModel(panel.selectedId)
            }
        }
        Rectangle { Layout.fillWidth: true; height: 1; color: Theme.line }
        RowLayout {
            Layout.fillWidth: true
            Label { text: "审核并发数"; font.pixelSize: 17; font.weight: Font.DemiBold; color: Theme.ink }
            Item { Layout.fillWidth: true }
            SpinBox {
                id: reviewConcurrency
                objectName: "reviewConcurrency"
                from: 1; to: 8; value: 3
                Accessible.name: "审核并发数"
            }
        }
        Label { text: "结果保存位置"; font.pixelSize: 17; font.weight: Font.DemiBold; color: Theme.ink }
        RowLayout {
            Layout.fillWidth: true
            FormField { id: output; objectName: "outputSetting"; Layout.fillWidth: true }
            ToolAction { text: "选择"; onClicked: directoryPicker.open() }
        }
    }
}
