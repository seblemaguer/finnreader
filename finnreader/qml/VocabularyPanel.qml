import QtQuick
import QtQuick.Controls
import QtQuick.Controls.Material
import QtQuick.Layouts

// The marked words of the book, in reading order: click one to go to its page, edit its translation in place.
Pane {
    id: panel
    required property var reader

    padding: 0
    Material.background: Theme.surface

    ColumnLayout {
        anchors.fill: parent
        spacing: 0
        RowLayout {
            Layout.fillWidth: true
            Layout.margins: 12
            Label { text: "Vocabulary"; font.pixelSize: 17; font.weight: Font.DemiBold }
            Label { text: panel.reader.marks.length; color: Theme.muted }
            Item { Layout.fillWidth: true }
            IconButton { iconName: "close"; text: "Hide"; onClicked: panel.reader.panelVisible = false }
        }
        Rectangle { Layout.fillWidth: true; height: 1; color: Theme.line }

        ListView {
            id: list
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            model: panel.reader.marks
            ScrollBar.vertical: ScrollBar {}

            Label {
                anchors.centerIn: parent
                visible: panel.reader.marks.length === 0
                horizontalAlignment: Text.AlignHCenter
                color: Theme.muted
                text: "No marked words yet.\n" + panel.reader.markHint
            }

            delegate: Rectangle {
                id: row
                required property var modelData
                readonly property bool selected: modelData.id === panel.reader.selectedId
                // the dictionary form, when it says more than the word itself
                readonly property string lemma: modelData.lemma && modelData.lemma !== modelData.lookup.toLowerCase()
                                                ? modelData.lemma : ""
                width: list.width
                height: column.implicitHeight + 16
                color: selected ? Theme.accentSoft : (hover.hovered ? Theme.field : "transparent")
                HoverHandler { id: hover }
                TapHandler { onTapped: { panel.reader.selectedId = row.modelData.id; panel.reader.goToPage(row.modelData.page) } }
                Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.line }

                ColumnLayout {
                    id: column
                    anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; leftMargin: 14; rightMargin: 6 }
                    spacing: 0
                    RowLayout {
                        Label { text: row.modelData.lookup; font.pixelSize: 15; font.weight: Font.DemiBold; elide: Text.ElideRight }
                        Label { text: row.lemma; color: Theme.muted; font.pixelSize: 13; font.italic: true; elide: Text.ElideRight; Layout.fillWidth: true }
                        Label { text: "p. " + (row.modelData.page + 1); color: Theme.muted; font.pixelSize: 12 }
                        IconButton {
                            iconName: "trash"; text: "Unmark"
                            opacity: hover.hovered || row.selected ? 1 : 0
                            icon.width: 16; icon.height: 16
                            onClicked: backend.removeMark(row.modelData.id)
                        }
                    }
                    Field {
                        Layout.fillWidth: true
                        Layout.rightMargin: 8
                        flat: true
                        text: row.modelData.translation
                        hint: "translation…"
                        color: Theme.accent
                        onEditingFinished: backend.setTranslation(row.modelData.id, text)
                    }
                }
            }
        }
    }
}
