import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

EditorDialog {
    id: panel
    objectName: "sceneEditor"
    width: Math.min(696, parent.width - 54)
    property string entryId: ""
    property int labelWidth: 112
    title: entryId ? "编辑场景" : "新建场景"

    function show(item) {
        entryId = item.id || ""
        nameInput.text = item.name || ""
        applications.clear()
        for (const app of item.apps || []) applications.append({appName: app.name, packageName: app.package})
        targets.clear()
        for (const value of item.goals || []) targets.append({goalText: value})
        if (targets.count === 0) targets.append({goalText: ""})
        appNameInput.clear()
        packageInput.clear()
        warning.text = ""
        open()
    }

    function addApp() {
        if (!appNameInput.text.trim() || !packageInput.text.trim()) {
            warning.text = "请同时填写应用名称和包名。"
            return false
        }
        applications.append({appName: appNameInput.text.trim(), packageName: packageInput.text.trim()})
        appNameInput.clear()
        packageInput.clear()
        warning.text = ""
        return true
    }

    onSaveRequested: {
        if ((appNameInput.text.trim() || packageInput.text.trim()) && !addApp()) return
        let apps = []
        let goals = []
        for (let i = 0; i < applications.count; i++) {
            const row = applications.get(i)
            apps.push({name: row.appName, package: row.packageName})
        }
        for (let i = 0; i < targets.count; i++) goals.push(targets.get(i).goalText)
        if (desktop.saveScene(entryId, nameInput.text, JSON.stringify(apps), JSON.stringify(goals))) close()
    }

    ListModel { id: applications }
    ListModel { id: targets }

    contentItem: ColumnLayout {
        spacing: 18

        RowLayout {
            Layout.fillWidth: true
            spacing: 13
            Label { Layout.preferredWidth: panel.labelWidth; text: "场景名称"; font.pixelSize: 17; font.weight: Font.DemiBold; color: Theme.ink }
            FormField { id: nameInput; objectName: "sceneName"; Layout.fillWidth: true; placeholderText: "例如 短视频" }
        }

        Rectangle { Layout.fillWidth: true; height: 1; color: Theme.line }

        RowLayout {
            Layout.fillWidth: true
            spacing: 13
            Label { Layout.preferredWidth: panel.labelWidth; Layout.alignment: Qt.AlignTop; Layout.topMargin: 8; text: "测试应用"; font.pixelSize: 17; font.weight: Font.DemiBold; color: Theme.ink }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 9
                ListView {
                    Layout.fillWidth: true
                    Layout.preferredHeight: Math.min(applications.count * 43, 129)
                    clip: true
                    model: applications
                    ScrollBar.vertical: ScrollBar {}
                    delegate: Item {
                        required property int index
                        required property string appName
                        required property string packageName
                        width: ListView.view.width
                        height: 43
                        RowLayout {
                            anchors.fill: parent
                            anchors.bottomMargin: 2
                            spacing: 10
                            FormField {
                                Layout.preferredWidth: 105
                                text: appName
                                flat: true
                                placeholderText: "应用名称"
                                onTextEdited: applications.setProperty(index, "appName", text)
                            }
                            FormField {
                                Layout.fillWidth: true
                                text: packageName
                                flat: true
                                color: Theme.muted
                                placeholderText: "应用包名"
                                onTextEdited: applications.setProperty(index, "packageName", text)
                            }
                            ToolAction { text: ""; glyph: "remove"; quiet: true; Accessible.name: "移除应用"; onClicked: applications.remove(index) }
                        }
                        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.line }
                    }
                }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 9
                    FormField { id: appNameInput; objectName: "appNameInput"; Layout.preferredWidth: 109; placeholderText: "应用名称"; onAccepted: packageInput.forceActiveFocus() }
                    FormField { id: packageInput; objectName: "appPackageInput"; Layout.fillWidth: true; placeholderText: "应用包名"; onAccepted: panel.addApp() }
                    ToolAction { objectName: "addApp"; text: "添加"; enabled: !!appNameInput.text.trim() && !!packageInput.text.trim(); onClicked: panel.addApp() }
                }
                Label { id: warning; visible: !!text; color: "#a84435"; font.pixelSize: 13 }
            }
        }

        Rectangle { Layout.fillWidth: true; height: 1; color: Theme.line }

        RowLayout {
            Layout.fillWidth: true
            spacing: 13
            Label { Layout.preferredWidth: panel.labelWidth; Layout.alignment: Qt.AlignTop; Layout.topMargin: 8; text: "执行目标"; font.pixelSize: 17; font.weight: Font.DemiBold; color: Theme.ink }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 8
                RowLayout {
                    Layout.fillWidth: true
                    Label { Layout.fillWidth: true; text: "按编号顺序执行"; color: Theme.muted; font.pixelSize: 14 }
                    ToolAction { objectName: "addGoal"; text: "添加目标"; glyph: "plus"; quiet: true; onClicked: targets.append({goalText: ""}) }
                }
                Rectangle {
                    Layout.fillWidth: true
                    Layout.preferredHeight: Math.min(Math.max(targets.count, 1) * 42 + 8, 170)
                    color: Theme.surface
                    radius: Theme.radius
                    border.color: Theme.field
                    ListView {
                        anchors.fill: parent
                        anchors.margins: 4
                        clip: true
                        model: targets
                        ScrollBar.vertical: ScrollBar {}
                        delegate: Item {
                            required property int index
                            required property string goalText
                            width: ListView.view.width
                            height: 42
                            RowLayout {
                                anchors.fill: parent
                                anchors.leftMargin: 8
                                anchors.rightMargin: 5
                                spacing: 4
                                Label { Layout.preferredWidth: 28; text: (index + 1) + "."; font.pixelSize: 15; color: Theme.muted }
                                FormField {
                                    objectName: "goalField" + index
                                    Layout.fillWidth: true
                                    text: goalText
                                    flat: true
                                    placeholderText: "输入这条执行目标"
                                    onTextEdited: targets.setProperty(index, "goalText", text)
                                }
                                ToolAction { text: ""; glyph: "remove"; quiet: true; Accessible.name: "移除目标"; onClicked: targets.remove(index) }
                            }
                            Rectangle {
                                visible: index + 1 < targets.count
                                anchors.bottom: parent.bottom; anchors.left: parent.left; anchors.right: parent.right
                                anchors.leftMargin: 8; anchors.rightMargin: 8
                                height: 1; color: Theme.line
                            }
                        }
                    }
                }
            }
        }
    }
}
