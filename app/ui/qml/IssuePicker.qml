import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

EditorDialog {
    id: dialog
    objectName: "issuePicker"
    required property var definitions
    property var selectedIds: []
    property string previewId: ""
    property string reviewScope: ""
    readonly property var preview: definitions.find(item => item.id === previewId) || ({})
    readonly property bool allSelected: definitions.length > 0 && selectedIds.length === definitions.length
    title: "选择要检查的问题"
    actionText: reviewScope ? "开始审核" : "确认"
    actionEnabled: selectedIds.length > 0

    function show(initial, scope) {
        selectedIds = initial.slice()
        previewId = selectedIds[0] || (definitions[0] || {}).id || ""
        reviewScope = scope
        open()
    }

    onSaveRequested: {
        const saved = reviewScope ? desktop.startScopeReview(selectedIds) : desktop.chooseIssues(selectedIds)
        if (saved) close()
    }

    contentItem: ColumnLayout {
        spacing: 12
        RowLayout {
            Layout.fillWidth: true
            Label { Layout.fillWidth: true; text: dialog.reviewScope; color: Theme.muted; elide: Text.ElideRight; textFormat: Text.PlainText }
            Label { text: "已选 " + dialog.selectedIds.length + " 项"; color: Theme.muted }
            ToolAction {
                objectName: "selectAllIssues"
                text: dialog.allSelected ? "取消全选" : "全选"
                quiet: true
                enabled: dialog.definitions.length > 0
                onClicked: dialog.selectedIds = dialog.allSelected ? [] : dialog.definitions.map(item => item.id)
            }
        }
        RowLayout {
            Layout.fillWidth: true
            Layout.preferredHeight: 260
            spacing: 14
            ListView {
                Layout.preferredWidth: 221
                Layout.fillHeight: true
                clip: true
                model: dialog.definitions
                spacing: 2
                ScrollBar.vertical: ScrollBar {}
                delegate: ItemDelegate {
                    id: row
                    required property var modelData
                    width: ListView.view.width
                    height: 42
                    padding: 0
                    leftPadding: 12
                    rightPadding: 8
                    onClicked: dialog.previewId = modelData.id
                    background: Rectangle {
                        radius: Theme.radius
                        color: row.modelData.id === dialog.previewId ? Theme.softBlue : row.hovered ? Theme.hover : Theme.surface
                    }
                    contentItem: RowLayout {
                        spacing: 6
                        SelectionBox {
                            objectName: "chooseIssue_" + row.modelData.id
                            checked: dialog.selectedIds.includes(row.modelData.id)
                            Accessible.name: row.modelData.name
                            onToggled: {
                                const identifier = row.modelData.id
                                dialog.previewId = identifier
                                dialog.selectedIds = checked ? [...dialog.selectedIds, identifier] :
                                                               dialog.selectedIds.filter(item => item !== identifier)
                            }
                        }
                        Label {
                            Layout.fillWidth: true
                            text: row.modelData.name; color: Theme.ink
                            elide: Text.ElideRight; textFormat: Text.PlainText
                        }
                    }
                }
                Label {
                    visible: parent.count === 0
                    width: parent.width
                    text: "请先到「问题定义」新增问题。"; wrapMode: Text.Wrap; color: Theme.muted
                }
            }
            Rectangle { Layout.preferredWidth: 1; Layout.fillHeight: true; color: Theme.line }
            ScrollView {
                id: details
                Layout.fillWidth: true
                Layout.fillHeight: true
                contentWidth: availableWidth
                clip: true
                Column {
                    width: details.availableWidth
                    spacing: 7
                    Label {
                        width: parent.width
                        text: dialog.preview.name || ""
                        color: Theme.ink; font.weight: Font.DemiBold
                        wrapMode: Text.Wrap; textFormat: Text.PlainText
                    }
                    Label {
                        width: parent.width
                        text: dialog.preview.description || ""
                        color: Theme.ink
                        wrapMode: Text.Wrap; textFormat: Text.PlainText
                    }
                }
            }
        }
    }
}
