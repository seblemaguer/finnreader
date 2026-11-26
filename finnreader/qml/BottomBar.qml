import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// The bottom bar: the word being read and its translation (or a hint), background work, and the editor of
// the selected marked word (its dictionary form and translation).
Pane {
    id: bar
    required property var reader
    readonly property var word: reader.footerWord        // single words only: an area shows in the bubble alone
    readonly property var mark: reader.selectedMark

    padding: 0
    height: 60
    background: Rectangle {
        color: Theme.surface
        Rectangle { width: parent.width; height: 1; color: Theme.line }
    }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: 18; anchors.rightMargin: 10
        spacing: 12

        Label {
            text: bar.word ? bar.word.lookup : ""
            font.pixelSize: 19; font.weight: Font.DemiBold
            visible: bar.word !== null
        }
        Label {
            text: bar.word ? "→  " + (bar.reader.shownTr || (bar.reader.cfg.translate ? "…" : "not marked (translator off)"))
                           : bar.reader.hint
            font.pixelSize: bar.word ? 19 : 14
            color: bar.word ? Theme.accent : Theme.muted
            Layout.fillWidth: true
            elide: Text.ElideRight
        }

        // background work (import shows its progress here)
        RowLayout {
            visible: backend.busy !== ""
            BusyIndicator { running: parent.visible; Layout.preferredWidth: 28; Layout.preferredHeight: 28 }
            Label { text: backend.busy; color: Theme.muted }
        }

        // fix a marked word by hand (select it with a click or by marking it)
        Rectangle {
            visible: bar.mark !== null
            radius: 22; height: 44
            color: Theme.accentSoft
            Layout.preferredWidth: editor.implicitWidth + 24
            RowLayout {
                id: editor
                anchors.verticalCenter: parent.verticalCenter
                anchors.left: parent.left; anchors.leftMargin: 16
                spacing: 8
                Rectangle { width: 12; height: 12; radius: 3; color: bar.reader.cfg.highlight_color }
                Label { text: bar.mark ? bar.mark.lookup : ""; font.weight: Font.DemiBold }
                Field {
                    objectName: "lemmaField"
                    Layout.preferredWidth: 140
                    text: bar.mark ? bar.mark.lemma || "" : ""
                    hint: "dictionary form…"
                    font.italic: true
                    onEditingFinished: if (bar.mark) backend.setLemma(bar.mark.id, text)
                    Keys.onEscapePressed: { text = bar.mark.lemma || ""; focus = false }
                    ToolTip.visible: hovered; ToolTip.delay: 600; ToolTip.text: "Dictionary form"
                }
                Field {
                    Layout.preferredWidth: 240
                    text: bar.mark ? bar.mark.translation : ""
                    hint: "fix the translation…"
                    onEditingFinished: if (bar.mark) backend.setTranslation(bar.mark.id, text)
                    Keys.onEscapePressed: { text = bar.mark.translation; focus = false }
                }
                IconButton {
                    iconName: "trash"; text: "Unmark"; icon.width: 16; icon.height: 16
                    onClicked: { backend.removeMark(bar.mark.id); bar.reader.selectedId = "" }
                }
                IconButton { iconName: "close"; text: "Close (Esc)"; icon.width: 16; icon.height: 16; onClicked: bar.reader.selectedId = "" }
            }
        }
    }
}
