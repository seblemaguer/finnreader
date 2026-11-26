import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// The export template of one format, in its own large dialog: a long template needs the room and its own scrolling.
Dialog {
    id: dialog
    required property var reader
    property string format: "org"   // the format chosen in Settings, even before Save

    objectName: "templateDialog"
    title: format + " export template"
    modal: true
    anchors.centerIn: parent
    width: Math.min(1000, reader.width - 40)
    height: reader.height - 40
    standardButtons: Dialog.Save | Dialog.Cancel
    background: Rectangle { color: Theme.surface; radius: 14 }
    onAboutToShow: editor.text = reader.cfg.templates[format] || backend.defaultTemplates[format]
    onAccepted: backend.saveConfig({ templates: Object.assign({}, reader.cfg.templates, { [format]: editor.text }) })

    ColumnLayout {
        anchors.fill: parent
        spacing: 8
        RowLayout {
            Layout.fillWidth: true
            Label { text: "Insert:"; color: Theme.muted }
            Repeater {
                model: [["{ID}", "unique id of the export"], ["{TITLE}", "PDF title"],
                        ["{DATE}", "today, e.g. 14 November 2026"], ["{CONTENT}", "the translated text"]]
                Button {
                    required property var modelData
                    text: modelData[0]; flat: true
                    font.family: "monospace"
                    ToolTip.visible: hovered; ToolTip.delay: 500; ToolTip.text: modelData[1]
                    onClicked: { editor.insert(editor.cursorPosition, modelData[0]); editor.forceActiveFocus() }
                }
            }
            Item { Layout.fillWidth: true }
            Button { text: "Reset to default"; flat: true; onClicked: editor.text = backend.defaultTemplates[dialog.format] }
        }
        ScrollView {
            Layout.fillWidth: true
            Layout.fillHeight: true
            background: Rectangle { radius: 6; color: Theme.field; border.color: Theme.line }
            TextArea {
                id: editor
                objectName: "templateArea"
                font.family: "monospace"; font.pixelSize: 13
                color: Theme.ink
                wrapMode: TextEdit.NoWrap
                selectByMouse: true
                background: null
                padding: 10
            }
        }
    }
}
