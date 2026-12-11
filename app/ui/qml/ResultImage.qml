import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Rectangle {
    id: panel
    property var entry: ({})
    signal stepRequested(int offset)
    readonly property url imageSource: entry.url || ""
    property real zoom: 0
    onImageSourceChanged: {
        zoom = 0
        viewport.contentX = 0
        viewport.contentY = 0
    }
    radius: 5
    color: Theme.preview
    clip: true

    ColumnLayout {
        anchors.fill: parent
        spacing: 0
        Rectangle {
            Layout.fillWidth: true; height: 38; color: "#f4f5f7"
            RowLayout {
                anchors.fill: parent
                Item { Layout.fillWidth: true }
                ToolAction { text: "适应窗口"; quiet: true; onClicked: panel.zoom = 0 }
                ToolAction { text: "－"; quiet: true; onClicked: panel.zoom = Math.max(0.1, (panel.zoom || image.fitScale) / 1.25) }
                ToolAction { text: Math.round((panel.zoom || image.fitScale) * 100) + "%"; quiet: true; onClicked: panel.zoom = 1 }
                ToolAction { text: "＋"; quiet: true; onClicked: panel.zoom = Math.min(5, (panel.zoom || image.fitScale) * 1.25) }
            }
        }
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Image {
                anchors.fill: parent; anchors.margins: 14
                source: image.status === Image.Loading ? panel.imageSource : ""
                sourceSize: Qt.size(Theme.thumbnailSize, Theme.thumbnailSize)
                fillMode: Image.PreserveAspectFit
                asynchronous: true
                visible: image.status === Image.Loading
            }
            Flickable {
                id: viewport
                anchors.fill: parent; anchors.margins: 14; clip: true
                contentWidth: Math.max(width, image.width)
                contentHeight: Math.max(height, image.height)
                Image {
                    id: image
                    objectName: "resultFullImage"
                    readonly property real fitScale: Math.min(viewport.width / Math.max(1, sourceSize.width),
                                                               viewport.height / Math.max(1, sourceSize.height), 1)
                    x: (viewport.contentWidth - width) / 2; y: (viewport.contentHeight - height) / 2
                    width: sourceSize.width * (panel.zoom || fitScale)
                    height: sourceSize.height * (panel.zoom || fitScale)
                    source: panel.imageSource
                    fillMode: Image.PreserveAspectFit; asynchronous: true
                    MouseArea {
                        anchors.fill: parent
                        acceptedButtons: Qt.NoButton
                        enabled: image.status === Image.Ready
                        onWheel: event => {
                            if (event.angleDelta.y !== 0) {
                                event.accepted = true
                                panel.stepRequested(event.angleDelta.y < 0 ? 1 : -1)
                            } else {
                                event.accepted = false
                            }
                        }
                    }
                }
                ScrollBar.vertical: ScrollBar {}
                ScrollBar.horizontal: ScrollBar {}
            }
            Label { anchors.centerIn: parent; visible: !panel.entry.url || image.status === Image.Error; text: panel.entry.key ? "原图无法读取" : "没有可预览的截图"; color: Theme.muted }
        }
    }
}
