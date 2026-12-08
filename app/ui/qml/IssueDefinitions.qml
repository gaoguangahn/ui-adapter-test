import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    id: page
    required property var definitions
    property string selectedId: ""
    readonly property var selected: definitions.find(item => item.id === selectedId) || definitions[0] || ({})

    ColumnLayout {
        anchors.fill: parent
        anchors.leftMargin: 33
        anchors.rightMargin: 28
        anchors.topMargin: 27
        anchors.bottomMargin: 20
        spacing: 20

        RowLayout {
            Layout.fillWidth: true
            Label { Layout.fillWidth: true; text: "问题定义"; color: Theme.ink; font.pixelSize: 28; font.weight: Font.DemiBold }
            ToolAction { objectName: "newIssue"; text: "新增问题"; glyph: "plus"; primary: true; onClicked: editor.show({}) }
        }
        Rectangle { Layout.fillWidth: true; height: 1; color: Theme.line }
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 24
            ListView {
                Layout.preferredWidth: Math.min(300, page.width * 0.32)
                Layout.fillHeight: true
                model: page.definitions
                clip: true
                spacing: 4
                ScrollBar.vertical: ScrollBar {}
                delegate: ItemDelegate {
                    id: row
                    required property var modelData
                    width: ListView.view.width
                    height: 49
                    onClicked: page.selectedId = modelData.id
                    background: Rectangle {
                        radius: Theme.radius
                        color: row.modelData.id === page.selected.id ? Theme.softBlue : row.hovered ? Theme.hover : Theme.surface
                    }
                    contentItem: Label {
                        text: row.modelData.name
                        color: Theme.ink; font.pixelSize: 17
                        verticalAlignment: Text.AlignVCenter
                        elide: Text.ElideRight; textFormat: Text.PlainText
                    }
                }
                Label {
                    visible: parent.count === 0
                    text: "暂无问题定义"; color: Theme.muted
                }
            }
            Rectangle { Layout.preferredWidth: 1; Layout.fillHeight: true; color: Theme.line }
            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                spacing: 14
                RowLayout {
                    Layout.fillWidth: true
                    Label {
                        Layout.fillWidth: true
                        text: page.selected.name || ""
                        font.pixelSize: 23; font.weight: Font.DemiBold; color: Theme.ink
                        elide: Text.ElideRight; textFormat: Text.PlainText
                    }
                    ToolAction {
                        objectName: "editIssue"; visible: !!page.selected.id
                        text: "编辑问题"; glyph: "edit"; quiet: true; onClicked: editor.show(page.selected)
                    }
                    ToolAction {
                        objectName: "removeIssue"; visible: !!page.selected.id
                        text: "删除"; glyph: "remove"; quiet: true
                        onClicked: {
                            removal.entry = page.selected
                            removal.open()
                        }
                    }
                }
                Label {
                    visible: !!page.selected.id
                    text: "什么情况算这个问题"; font.weight: Font.DemiBold; color: Theme.muted
                }
                ScrollView {
                    id: details
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    contentWidth: availableWidth
                    clip: true
                    Label {
                        width: details.availableWidth
                        text: page.selected.description || ""
                        font.pixelSize: 17; color: Theme.ink
                        wrapMode: Text.Wrap; textFormat: Text.PlainText
                    }
                }
            }
        }
    }

    IssueEditor { id: editor; anchors.centerIn: Overlay.overlay; onSaved: identifier => page.selectedId = identifier }
    EditorDialog {
        id: removal
        objectName: "removeIssueDialog"
        anchors.centerIn: Overlay.overlay
        property var entry: ({})
        width: 450
        title: "删除问题"
        actionText: "删除"
        onSaveRequested: if (desktop.deleteIssue(entry.id)) close()

        contentItem: Label {
            text: "确定删除「" + (removal.entry.name || "") + "」？已有审核记录会保留当时的问题定义。"
            wrapMode: Text.Wrap
            textFormat: Text.PlainText
            color: Theme.ink
        }
    }
}
