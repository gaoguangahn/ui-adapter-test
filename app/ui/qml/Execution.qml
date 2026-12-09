import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    id: page
    required property var view
    signal editScene(var item)
    signal chooseIssues()
    signal nameRun()
    readonly property int inset: 33
    readonly property int fieldLabelWidth: 100


    ColumnLayout {
        anchors.fill: parent
        anchors.topMargin: 27
        spacing: 0
        Label {
            Layout.leftMargin: page.inset
            text: "执行测试"; color: Theme.ink; font.pixelSize: 28; font.weight: Font.DemiBold
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.topMargin: 34
            Layout.leftMargin: 23
            Layout.rightMargin: 28
            Layout.bottomMargin: 16
            spacing: 24
            ColumnLayout {
                Layout.preferredWidth: Math.max(234, Math.min(322, page.width * 0.32))
                Layout.minimumWidth: Layout.preferredWidth
                Layout.maximumWidth: Layout.preferredWidth
                Layout.fillHeight: true
                spacing: 14
                RowLayout {
                    Layout.fillWidth: true
                    Layout.leftMargin: 10
                    Label { Layout.fillWidth: true; text: "测试场景"; font.pixelSize: 20; font.weight: Font.DemiBold; color: Theme.ink }
                    ToolAction { objectName: "newScene"; text: "新建"; glyph: "plus"; quiet: true; onClicked: page.editScene({}) }
                }
                ListView {
                    objectName: "sceneList"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    model: page.view.scenes
                    clip: true
                    delegate: ItemDelegate {
                        id: sceneRow
                        required property var modelData
                        width: ListView.view.width
                        height: 60
                        leftPadding: 16
                        rightPadding: 12
                        onClicked: desktop.selectScene(modelData.id)
                        background: Rectangle {
                            radius: 7
                            color: sceneRow.modelData.id === page.view.sceneId ? Theme.softBlue : sceneRow.hovered ? Theme.hover : Theme.surface
                            Rectangle {
                                visible: sceneRow.modelData.id !== page.view.sceneId
                                height: 1; anchors.bottom: parent.bottom; anchors.left: parent.left; anchors.leftMargin: 10
                                anchors.right: parent.right; color: Theme.line
                            }
                        }
                        contentItem: RowLayout {
                            spacing: 15
                            SelectionBox {
                                checked: sceneRow.modelData.checked
                                Accessible.name: "勾选 " + sceneRow.modelData.name
                                onToggled: desktop.checkScene(sceneRow.modelData.id, checked)
                            }
                            Label { Layout.fillWidth: true; text: sceneRow.modelData.name; elide: Text.ElideRight; font.pixelSize: 18; color: Theme.ink }
                        }
                    }
                }
            }

            Rectangle { Layout.preferredWidth: 1; Layout.fillHeight: true; color: Theme.line }

            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.leftMargin: 10
                spacing: 0
                RowLayout {
                    Layout.fillWidth: true
                    Label { Layout.fillWidth: true; text: page.view.scene.name || "选择场景"; color: Theme.ink; font.pixelSize: 23; font.weight: Font.DemiBold; elide: Text.ElideRight }
                    ToolAction { objectName: "editScene"; text: "编辑场景"; glyph: "edit"; quiet: true; enabled: !!page.view.scene.id; onClicked: page.editScene(page.view.scene) }
                }
                Rectangle { Layout.fillWidth: true; Layout.topMargin: 12; height: 1; color: Theme.line }
                RowLayout {
                    Layout.fillWidth: true
                    Layout.topMargin: 24; Layout.bottomMargin: 24
                    spacing: 18
                    Label { Layout.preferredWidth: page.fieldLabelWidth; text: "应用"; color: Theme.ink; font.pixelSize: 19; font.weight: Font.DemiBold }
                    Flickable {
                        Layout.fillWidth: true
                        Layout.preferredHeight: Math.min(appFlow.implicitHeight, 96)
                        clip: true
                        contentHeight: appFlow.implicitHeight
                        contentWidth: width
                        ScrollBar.vertical: ScrollBar {}
                        Flow {
                            id: appFlow
                            width: parent.width
                            spacing: 13
                            Repeater {
                            model: page.view.scene.apps || []
                            Row {
                                required property var modelData
                                spacing: 10
                                height: 36
                                Rectangle {
                                    width: 35; height: 35; radius: 8
                                    color: modelData.package === "com.ss.android.ugc.aweme" ? "#171922" :
                                           modelData.package === "com.smile.gifmaker" ? "#fa612a" : "#edf1f8"
                                    Label {
                                        anchors.centerIn: parent; text: modelData.name.slice(0, 1).toUpperCase()
                                        color: modelData.package === "com.ss.android.ugc.aweme" || modelData.package === "com.smile.gifmaker" ? "white" : Theme.muted
                                        font.pixelSize: 16; font.weight: Font.DemiBold
                                    }
                                }
                                Label { anchors.verticalCenter: parent.verticalCenter; text: modelData.name; color: Theme.ink; font.pixelSize: 17; elide: Text.ElideRight; width: Math.min(implicitWidth, 160) }
                                HoverHandler { id: appHover }
                                ToolTip.visible: appHover.hovered
                                ToolTip.text: modelData.package
                            }
                            }
                        }
                    }
                }
                Rectangle { Layout.fillWidth: true; height: 1; color: Theme.line }
                RowLayout {
                    Layout.fillWidth: true; Layout.fillHeight: true
                    Layout.topMargin: 10
                    spacing: 18
                    Label { Layout.preferredWidth: page.fieldLabelWidth; Layout.alignment: Qt.AlignTop; Layout.topMargin: 10; text: "执行目标"; color: Theme.ink; font.pixelSize: 19; font.weight: Font.DemiBold }
                    ListView {
                        Layout.fillWidth: true; Layout.fillHeight: true
                        model: page.view.scene.goals || []
                        clip: true
                        ScrollBar.vertical: ScrollBar {}
                        delegate: Item {
                            required property int index
                            required property string modelData
                            width: ListView.view.width
                            height: Math.max(49, goalLabel.implicitHeight + 18)
                            RowLayout {
                                anchors.fill: parent; anchors.leftMargin: 10; anchors.rightMargin: 8
                                Label { Layout.preferredWidth: 30; text: (index + 1) + "."; color: Theme.muted; font.pixelSize: 17 }
                                Label { id: goalLabel; Layout.fillWidth: true; text: modelData; color: Theme.ink; font.pixelSize: 17; wrapMode: Text.Wrap; textFormat: Text.PlainText }
                            }
                            Rectangle { anchors.bottom: parent.bottom; height: 1; width: parent.width; color: Theme.line }
                        }
                    }
                }
                Rectangle { Layout.fillWidth: true; height: 1; color: Theme.line }
                RowLayout {
                    Layout.fillWidth: true
                    Layout.topMargin: 13; Layout.bottomMargin: 12
                    ReviewSwitch { objectName: "autoReview"; text: "每个 App 完成后自动审核"; checked: page.view.automatic; onToggled: desktop.autoReview(checked) }
                    ToolAction {
                        objectName: "autoIssues"
                        visible: page.view.automatic
                        text: page.view.issueIds.length ? "已选 " + page.view.issueIds.length + " 项" : "选择要检查的问题"
                        onClicked: page.chooseIssues()
                    }
                    Item { Layout.fillWidth: true }
                }
            }
        }
        RowLayout {
            visible: !!page.view.executionMessage
            Layout.fillWidth: true
            Layout.leftMargin: page.inset; Layout.rightMargin: 28; Layout.bottomMargin: 8
            Label { Layout.fillWidth: true; elide: Text.ElideRight; text: page.view.executionMessage; color: Theme.muted; font.pixelSize: 13; textFormat: Text.PlainText }
        }
        Rectangle {
            Layout.fillWidth: true
            implicitHeight: 85
            color: Theme.toolbar
            Rectangle { width: parent.width; height: 1; color: Theme.line }
            RowLayout {
                anchors.fill: parent; anchors.leftMargin: page.inset; anchors.rightMargin: 20
                spacing: 12
                Label { Layout.fillWidth: true; text: "已选 " + page.view.selectedCount + " 个场景"; color: Theme.ink; font.pixelSize: 18; font.weight: Font.DemiBold }
                Label { text: "设备"; color: Theme.ink; font.pixelSize: 16 }
                Picker {
                    objectName: "devicePicker"; Layout.preferredWidth: 194
                    model: page.view.devices; textRole: "label"; valueRole: "serial"
                    currentIndex: page.view.devices.findIndex(item => item.serial === page.view.serial)
                    placeholder: page.view.scanning ? "正在发现设备…" : "未发现可用设备"
                    onActivated: desktop.chooseDevice(currentValue)
                }
                ToolAction { text: "↻"; quiet: true; Accessible.name: "刷新设备"; enabled: !page.view.scanning; onClicked: desktop.refreshDevices() }
                ToolAction {
                    objectName: "startRun"; Layout.preferredWidth: 158; Layout.preferredHeight: 44
                    text: page.view.executionStopping ? "正在停止…" : page.view.executionBusy ? "停止测试" : "开始测试"
                    glyph: page.view.executionBusy ? "" : "play"
                    primary: true; danger: page.view.executionBusy
                    enabled: !page.view.closing && (page.view.executionBusy ? !page.view.executionStopping :
                                                     !!page.view.serial && page.view.selectedCount > 0)
                    onClicked: page.view.executionBusy ? desktop.stopRun() : page.nameRun()
                }
            }
        }
    }
}
