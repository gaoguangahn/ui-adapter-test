import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    id: page
    required property var view
    readonly property var result: view.results
    readonly property var image: desktop.selectedImage
    readonly property bool external: result.runId === "external"
    signal reviewRequested(string caption)

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 21
        anchors.topMargin: 12
        spacing: 8
        RowLayout {
            Layout.fillWidth: true
            ToolAction { text: "测试结果"; quiet: true; onClicked: desktop.closeResult() }
            Item { Layout.fillWidth: true }
            ToolAction { text: "打开结果文件夹"; glyph: "folder"; onClicked: desktop.openResultsDirectory() }
        }
        Label {
            Layout.fillWidth: true
            text: page.external ? "本地图片" : page.result.runName
            color: Theme.ink; font.pixelSize: 26; font.weight: Font.DemiBold
            elide: Text.ElideRight; textFormat: Text.PlainText
        }
        Label {
            visible: !page.external
            text: page.result.device + "  ·  " + page.result.scenes + " 个场景  ·  " + page.result.appCount + " 个 App"
            color: Theme.muted; font.pixelSize: 14
        }
        Label {
            visible: page.external
            text: page.result.externalStatus
            color: Theme.muted; font.pixelSize: 14
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            Label { text: "审核记录"; font.weight: Font.DemiBold; color: Theme.ink }
            Picker {
                objectName: "auditPicker"
                Layout.preferredWidth: 196
                model: page.result.audits; textRole: "label"; valueRole: "id"
                currentIndex: page.result.audits.findIndex(item => item.id === page.result.auditId)
                onActivated: desktop.selectAudit(currentValue)
            }
            Rectangle { width: 1; height: 26; color: Theme.line }
            Repeater {
                model: [{id: "all", label: "全部截图"}, {id: "issue", label: "问题截图"}, {id: "clear", label: "非问题截图"}]
                ToolAction {
                    required property var modelData
                    objectName: "imageFilter_" + modelData.id
                    text: modelData.label + " " + page.result.imageCounts[modelData.id]
                    primary: page.result.imageFilter === modelData.id
                    leftPadding: 10; rightPadding: 10
                    onClicked: desktop.filterImages(modelData.id)
                }
            }
            Item { Layout.fillWidth: true }
            ToolAction {
                objectName: "reviewScope"
                primary: true
                danger: page.view.reviewingRun
                text: page.view.reviewStopping ? "正在停止…" : page.view.reviewingRun ? "停止审核" : "审核"
                enabled: !page.view.closing && (page.view.reviewingRun ? !page.view.reviewStopping : page.result.reviewable > 0)
                onClicked: {
                    if (page.view.reviewingRun) desktop.stopReview()
                    else page.reviewRequested(page.external ? "审核本地图片" : "审核已选 " + page.result.reviewable + " 个 App")
                }
            }
        }
        Rectangle { Layout.fillWidth: true; height: 1; color: Theme.line }
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 10
            ListView {
                objectName: "resultScopes"
                visible: !page.external
                Layout.preferredWidth: 163; Layout.minimumWidth: 163; Layout.maximumWidth: 163
                Layout.fillHeight: true
                model: page.result.scopes; clip: true
                spacing: 3
                ScrollBar.vertical: ScrollBar {}
                delegate: ItemDelegate {
                    id: entry
                    required property var modelData
                    width: ListView.view.width
                    height: modelData.depth ? 52 : 37
                    padding: 0
                    leftPadding: modelData.depth ? 16 : 5
                    rightPadding: 5
                    onClicked: desktop.selectScope(modelData.id)
                    background: Rectangle { radius: 6; color: entry.modelData.id === page.result.scopeId ? Theme.softBlue : entry.hovered ? Theme.hover : Theme.surface }
                    contentItem: RowLayout {
                        spacing: 5
                        SelectionBox {
                            objectName: "reviewScopeCheck"
                            enabled: entry.modelData.selectable && !page.view.reviewingRun && !page.view.closing
                            checked: entry.modelData.checked
                            Accessible.name: "选择审核 " + entry.modelData.label
                            onToggled: desktop.checkReviewScope(entry.modelData.id, checked)
                        }
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 2
                            Label {
                                Layout.fillWidth: true; text: entry.modelData.label; elide: Text.ElideRight
                                color: Theme.ink; font.weight: entry.modelData.depth ? Font.Normal : Font.DemiBold; font.pixelSize: 14
                            }
                            RowLayout {
                                visible: !!entry.modelData.status
                                Layout.fillWidth: true
                                spacing: 5
                                Label {
                                    visible: entry.modelData.state === "completed"
                                    text: "✓"; color: "#217244"; font.bold: true
                                }
                                Canvas {
                                    id: spinner
                                    visible: entry.modelData.state === "running"
                                    Layout.preferredWidth: 12; Layout.preferredHeight: 12
                                    onPaint: {
                                        const ctx = getContext("2d")
                                        ctx.clearRect(0, 0, width, height)
                                        ctx.strokeStyle = "#c72b2b"; ctx.lineWidth = 2
                                        ctx.beginPath(); ctx.arc(6, 6, 4.5, 0, Math.PI * 1.55); ctx.stroke()
                                    }
                                    RotationAnimator on rotation { from: 0; to: 360; duration: 900; loops: Animation.Infinite; running: spinner.visible }
                                }
                                Label {
                                    Layout.fillWidth: true; text: entry.modelData.status; elide: Text.ElideRight
                                    color: Theme.muted; font.pixelSize: 12
                                }
                            }
                        }
                    }
                }
            }
            Rectangle { visible: !page.external; Layout.preferredWidth: 1; Layout.fillHeight: true; color: Theme.line }
            ListView {
                id: thumbnails
                objectName: "resultThumbnails"
                Layout.preferredWidth: 132; Layout.minimumWidth: 132; Layout.maximumWidth: 132
                Layout.fillHeight: true
                model: desktop.thumbnails
                currentIndex: model.findIndex(item => item.key === page.image.key)
                function showCurrent() {
                    if (currentIndex >= 0)
                        positionViewAtIndex(currentIndex, ListView.Contain)
                }
                onModelChanged: Qt.callLater(showCurrent)
                onCurrentIndexChanged: Qt.callLater(showCurrent)
                clip: true; spacing: 4
                ScrollBar.vertical: ScrollBar {}
                delegate: Column {
                    required property var modelData
                    id: thumb
                    width: ListView.view.width
                    Label {
                        visible: thumb.modelData.groupStart; width: parent.width
                        height: 34; leftPadding: 6; verticalAlignment: Text.AlignVCenter
                        text: thumb.modelData.group; color: Theme.ink; elide: Text.ElideRight; font.weight: Font.DemiBold
                    }
                    ItemDelegate {
                        id: tile
                        width: parent.width; height: 78; padding: 5
                        onClicked: desktop.selectImage(thumb.modelData.key)
                        background: Rectangle { radius: 6; color: thumb.modelData.key === page.image.key ? Theme.softBlue : tile.hovered ? Theme.hover : Theme.surface }
                        contentItem: RowLayout {
                            Image {
                                Layout.preferredWidth: 49; Layout.fillHeight: true
                                source: thumb.modelData.url
                                sourceSize: Qt.size(Theme.thumbnailSize, Theme.thumbnailSize)
                                fillMode: Image.PreserveAspectFit; asynchronous: true
                            }
                            Label { Layout.fillWidth: true; text: thumb.modelData.original; elide: Text.ElideMiddle; color: Theme.ink; font.pixelSize: 12 }
                        }
                    }
                }
                Label {
                    visible: parent.count === 0
                    width: parent.width; wrapMode: Text.Wrap
                    text: ({issue: "此范围暂无问题截图", clear: "此范围暂无非问题截图"})[page.result.imageFilter] || "此范围暂无截图"
                    color: Theme.muted
                }
            }
            Rectangle { Layout.preferredWidth: 1; Layout.fillHeight: true; color: Theme.line }
            ResultImage {
                Layout.fillWidth: true; Layout.fillHeight: true
                entry: page.image
                onStepRequested: offset => {
                    const index = thumbnails.currentIndex + offset
                    if (thumbnails.currentIndex >= 0 && index >= 0 && index < thumbnails.count)
                        desktop.selectImage(thumbnails.model[index].key)
                }
            }
            Rectangle { Layout.preferredWidth: 1; Layout.fillHeight: true; color: Theme.line }
            ColumnLayout {
                Layout.preferredWidth: Math.min(269, page.width * 0.237)
                Layout.minimumWidth: 190; Layout.maximumWidth: 269
                Layout.fillHeight: true
                spacing: 8
                Label { text: "审核结论"; color: Theme.ink; font.pixelSize: 20; font.weight: Font.DemiBold }
                RowLayout {
                    Layout.fillWidth: true
                    Rectangle { visible: !!page.image.hasIssue; width: 11; height: 11; radius: 6; color: "#ffa629" }
                    Label {
                        text: page.image.hasIssue ? "有问题" : page.image.decision === "false_positive" ? "已标记误报" :
                              (({clear:"未发现问题", error:"审核失败", pending:"待审核", unreviewed:"未审核"})[page.image.status] || "—")
                        font.pixelSize: 16; font.weight: Font.DemiBold; color: Theme.ink
                    }
                }
                Rectangle { Layout.fillWidth: true; height: 1; color: Theme.line }
                ScrollView {
                    id: notes
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    contentWidth: availableWidth
                    clip: true
                    ColumnLayout {
                        width: notes.availableWidth
                        spacing: 12
                        ColumnLayout {
                            id: pathInfo
                            readonly property var nav: page.image.navigation || ({})
                            readonly property bool pathAvailable: !!page.image.pagePathEdited || nav.path_status === "confirmed"
                            visible: !!page.image.key
                            Layout.fillWidth: true
                            spacing: 3

                            Label { text: "应用内路径"; color: Theme.ink; font.weight: Font.DemiBold }
                            ResultTextField {
                                id: pathField
                                objectName: "imagePathField"
                                Accessible.name: "应用内路径"
                                Layout.fillWidth: true
                                imageKey: page.image.key || ""
                                field: "pagePath"
                                savedText: pathInfo.pathAvailable ? page.image.pagePath : ""
                                placeholderText: "点击填写路径"
                            }
                            Label {
                                Layout.fillWidth: true
                                visible: !pathInfo.pathAvailable && !pathField.text && !!pathInfo.nav.path_status
                                wrapMode: Text.Wrap
                                textFormat: Text.PlainText
                                color: Theme.muted
                                text: "当前页面 " + (pathInfo.nav.page_name || "待确认")
                                      + (page.image.pagePath ? "\n最近确认路径 " + page.image.pagePath : "")
                            }
                        }
                        ColumnLayout {
                            visible: !!page.image.key
                            Layout.fillWidth: true
                            spacing: 3
                            Label { text: "测试目标"; color: Theme.ink; font.weight: Font.DemiBold }
                            ResultTextField {
                                objectName: "imageGoalField"
                                Accessible.name: "测试目标"
                                Layout.fillWidth: true
                                imageKey: page.image.key || ""
                                field: "goal"
                                savedText: page.image.goal || ""
                                placeholderText: "点击填写测试目标"
                            }
                        }
                        ColumnLayout {
                            visible: (page.image.issues || []).length > 0
                            Layout.fillWidth: true
                            spacing: 6
                            Label { text: "问题描述"; color: Theme.ink; font.weight: Font.DemiBold }
                            Repeater {
                                model: page.image.issues || []
                                ColumnLayout {
                                    required property var modelData
                                    Layout.fillWidth: true
                                    spacing: 2
                                    Label { visible: !!text; Layout.fillWidth: true; text: modelData.name; wrapMode: Text.Wrap; textFormat: Text.PlainText; color: Theme.ink }
                                    Label { Layout.fillWidth: true; text: modelData.reason; wrapMode: Text.Wrap; textFormat: Text.PlainText; color: Theme.ink }
                                }
                            }
                        }
                        Label { Layout.fillWidth: true; visible: !!text; text: page.image.error || ""; wrapMode: Text.Wrap; textFormat: Text.PlainText; color: Theme.muted }
                        ToolAction {
                            visible: (page.image.issueSnapshot || []).length > 0
                            text: "查看当时的检查项（" + (page.image.issueSnapshot || []).length + "）"
                            quiet: true
                            onClicked: snapshot.open()
                        }
                    }
                }
                ToolAction {
                    objectName: "markImageIssue"
                    visible: !!page.image.key
                    text: page.image.hasIssue ? "标记误报" : "标为问题"
                    enabled: !page.view.reviewBusy && !page.view.closing
                    onClicked: desktop.markImageIssue(!page.image.hasIssue)
                }
                ToolAction { visible: page.image.status === "error"; text: "重试当前图片"; enabled: !page.view.reviewBusy; onClicked: desktop.retryImage() }
            }
        }
        Label { visible: !!text; Layout.fillWidth: true; text: page.view.reviewMessage; elide: Text.ElideRight; color: Theme.muted; font.pixelSize: 13 }
    }

    Dialog {
        id: snapshot
        anchors.centerIn: parent
        title: "本次审核使用的问题定义"
        width: 520
        height: 365
        modal: true
        standardButtons: Dialog.Close
        contentItem: ListView {
            clip: true; spacing: 12
            model: page.image.issueSnapshot || []
            ScrollBar.vertical: ScrollBar {}
            delegate: Column {
                required property var modelData
                width: ListView.view.width
                spacing: 3
                Label { width: parent.width; text: modelData.name; wrapMode: Text.Wrap; textFormat: Text.PlainText; color: Theme.ink; font.weight: Font.DemiBold }
                Label { width: parent.width; text: modelData.description; wrapMode: Text.Wrap; textFormat: Text.PlainText; color: Theme.ink }
            }
        }
    }
}
