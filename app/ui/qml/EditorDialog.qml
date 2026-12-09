import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Dialog {
    id: panel
    signal saveRequested()
    property string actionText: "保存"
    property bool actionEnabled: true
    property bool actionDanger: false
    property string cancelText: "取消"
    property bool cancelEnabled: true
    modal: true
    padding: 34
    width: 620
    closePolicy: Popup.CloseOnEscape
    header: Label {
        text: panel.title
        leftPadding: 34; topPadding: 25; bottomPadding: 2
        color: Theme.ink; font.pixelSize: 26; font.weight: Font.DemiBold
    }
    background: Rectangle { radius: 12; color: Theme.surface; border.color: Theme.line }
    Overlay.modal: Rectangle { color: "#750f1724" }
    footer: ColumnLayout {
        spacing: 14
        Rectangle { Layout.fillWidth: true; Layout.leftMargin: 24; Layout.rightMargin: 24; height: 1; color: Theme.line }
        RowLayout {
            Layout.fillWidth: true
            Layout.rightMargin: 24
            Layout.bottomMargin: 20
            spacing: 16
            Item { Layout.fillWidth: true }
            ToolAction { Layout.preferredWidth: 100; text: panel.cancelText; enabled: panel.cancelEnabled; onClicked: panel.close() }
            ToolAction {
                objectName: "saveEditor"; Layout.preferredWidth: 112; text: panel.actionText
                enabled: panel.actionEnabled; primary: true; danger: panel.actionDanger
                onClicked: panel.saveRequested()
            }
        }
    }
}
