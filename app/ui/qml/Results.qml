import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs

Item {
    id: page
    required property var view
    signal reviewRequested(string caption)
    FolderDialog { id: folderPicker; title: "选择截图文件夹"; onAccepted: desktop.openFolder(selectedFolder) }

    StackLayout {
        anchors.fill: parent
        currentIndex: page.view.results.runId ? 1 : 0

        Item {
            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 29
                anchors.topMargin: 25
                spacing: 12
                RowLayout {
                    Layout.fillWidth: true
                    Label { Layout.fillWidth: true; text: "测试结果"; color: Theme.ink; font.pixelSize: 28; font.weight: Font.DemiBold }
                    ToolAction { text: "刷新"; onClicked: desktop.refreshResults() }
                    ToolAction { text: "审核本地图片"; onClicked: folderPicker.open() }
                }
                Rectangle { Layout.fillWidth: true; height: 1; color: Theme.line }
                RowLayout {
                    Layout.fillWidth: true
                    Layout.leftMargin: 12; Layout.rightMargin: 9
                    spacing: 12
                    Label { Layout.fillWidth: true; text: "测试名称"; font.weight: Font.DemiBold; color: Theme.ink }
                    Label { Layout.preferredWidth: 128; text: "测试场景"; font.weight: Font.DemiBold; color: Theme.ink }
                    Label { Layout.preferredWidth: 112; text: "设备"; font.weight: Font.DemiBold; color: Theme.ink }
                    Label { Layout.preferredWidth: 48; text: "应用"; font.weight: Font.DemiBold; color: Theme.ink }
                    Label { Layout.preferredWidth: 154; text: "结果"; font.weight: Font.DemiBold; color: Theme.ink }
                    Item { Layout.preferredWidth: 9 }
                }
                ListView {
                    objectName: "resultList"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    model: page.view.results.runs
                    ScrollBar.vertical: ScrollBar {}
                    delegate: ItemDelegate {
                        id: batch
                        required property var modelData
                        width: ListView.view.width
                        height: 54
                        leftPadding: 12
                        rightPadding: 9
                        onClicked: desktop.openRun(modelData.id)
                        background: Rectangle {
                            color: batch.hovered || batch.activeFocus ? Theme.softBlue : Theme.surface
                            Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.line }
                        }
                        contentItem: RowLayout {
                            spacing: 12
                            Label { Layout.fillWidth: true; text: batch.modelData.name; elide: Text.ElideRight; color: Theme.ink; textFormat: Text.PlainText }
                            Label { Layout.preferredWidth: 128; text: batch.modelData.scenes; elide: Text.ElideRight; color: Theme.ink }
                            Label { Layout.preferredWidth: 112; text: batch.modelData.device; elide: Text.ElideRight; color: Theme.ink }
                            Label { Layout.preferredWidth: 48; text: batch.modelData.appCount + " 个"; color: Theme.ink }
                            Label { Layout.preferredWidth: 154; text: batch.modelData.result; elide: Text.ElideRight; color: Theme.muted }
                            Label { Layout.preferredWidth: 9; text: "›"; font.pixelSize: 19; color: Theme.blue }
                        }
                    }
                    Label { anchors.horizontalCenter: parent.horizontalCenter; anchors.top: parent.top; anchors.topMargin: 35; text: "当前目录暂无测试结果"; visible: parent.count === 0; color: Theme.hint }
                }
            }
        }

        ResultDetail { view: page.view; onReviewRequested: caption => page.reviewRequested(caption) }
    }
}
