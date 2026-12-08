import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

EditorDialog {
    id: panel
    objectName: "modelEditor"
    width: 570
    property string profileId: ""
    property bool savedKey: false
    property bool prefilledKey: false
    property bool revealKey: false
    property string previousUrl: ""
    signal saved(string identifier)
    title: profileId ? "编辑模型" : "添加模型"

    function show(profile) {
        prefilledKey = false
        revealKey = false
        profileId = profile.id || ""
        displayName.text = profile.label || ""
        modelId.text = profile.model || ""
        endpoint.text = profile.base_url || ""
        previousUrl = endpoint.text
        savedKey = !!profile.has_key
        requiresKey.checked = profile.requires_key !== false
        clearKey.checked = false
        apiKey.text = savedKey ? desktop.savedModelKey(profileId) : ""
        prefilledKey = !!apiKey.text
        open()
    }

    onClosed: {
        prefilledKey = false
        revealKey = false
        apiKey.clear()
    }
    onSaveRequested: {
        const identifier = desktop.saveModel(profileId, displayName.text, modelId.text, endpoint.text,
                                             prefilledKey ? "" : apiKey.text, requiresKey.checked, clearKey.checked)
        if (identifier) {
            saved(identifier)
            close()
        }
    }

    contentItem: ColumnLayout {
        spacing: 9
        Label { text: "显示名称"; color: Theme.ink }
        FormField { id: displayName; objectName: "modelLabel"; Layout.fillWidth: true; placeholderText: "例如 公司视觉模型" }
        Label { text: "模型 ID"; color: Theme.ink }
        FormField { id: modelId; objectName: "modelId"; Layout.fillWidth: true; placeholderText: "填写服务实际使用的模型 ID" }
        Label { text: "Base URL"; color: Theme.ink }
        FormField {
            id: endpoint; objectName: "modelUrl"; Layout.fillWidth: true
            placeholderText: "https://gateway.example/v1"
            onTextChanged: {
                if (panel.prefilledKey && text.trim().replace(/\/+$/, "") !== panel.previousUrl) {
                    panel.prefilledKey = false
                    panel.revealKey = false
                    apiKey.clear()
                }
            }
        }
        Label { text: "API Key"; color: Theme.ink }
        RowLayout {
            Layout.fillWidth: true
            FormField {
                id: apiKey; objectName: "modelKey"; Layout.fillWidth: true
                echoMode: panel.revealKey ? TextInput.Normal : TextInput.Password
                inputMethodHints: Qt.ImhSensitiveData | Qt.ImhNoPredictiveText
                enabled: !clearKey.checked
                placeholderText: panel.savedKey && endpoint.text === panel.previousUrl ? "留空保留已保存的 Key" : "输入 Key"
                onTextEdited: panel.prefilledKey = false
            }
            ToolAction {
                objectName: "toggleModelKey"
                Layout.preferredWidth: 76
                text: panel.revealKey ? "隐藏" : "显示"
                Accessible.name: panel.revealKey ? "隐藏 API Key" : "显示 API Key"
                enabled: apiKey.enabled && !!apiKey.text
                onClicked: panel.revealKey = !panel.revealKey
            }
        }
        RowLayout {
            Layout.fillWidth: true
            CheckBox { id: requiresKey; objectName: "modelRequiresKey"; text: "需要 API Key" }
            Item { Layout.fillWidth: true }
            CheckBox {
                id: clearKey
                visible: panel.savedKey
                text: "清除已保存的 Key"
                onToggled: if (checked) panel.revealKey = false
            }
        }
    }
}
