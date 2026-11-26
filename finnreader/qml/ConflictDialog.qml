import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// The PDF holds a vocabulary that differs from book.json next to it: the reader picks the one to keep.
Dialog {
    id: dialog
    required property var reader
    property int adjacent: 0    // words in book.json
    property int embedded: 0    // words inside the PDF
    property string choice: ""

    function ask(adjacentWords, embeddedWords) { adjacent = adjacentWords; embedded = embeddedWords; open() }

    objectName: "conflictDialog"
    title: "Two different vocabularies"
    modal: true
    closePolicy: Popup.NoAutoClose
    anchors.centerIn: parent
    width: Math.min(520, reader.width - 40)
    background: Rectangle { color: Theme.surface; radius: 14 }
    onAboutToShow: choice = ""
    onClosed: backend.chooseMetadata(choice)   // "" (cancelled): the book is not opened

    ColumnLayout {
        anchors.fill: parent
        spacing: 14
        Label {
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
            text: "This PDF carries its own vocabulary, and it differs from the one saved next to it. "
                  + "Which one do you want to keep? The other is replaced."
        }
        Button {
            objectName: "useAdjacent"
            Layout.fillWidth: true
            text: "The one next to the PDF  (" + dialog.adjacent + " words)"
            onClicked: { dialog.choice = "adjacent"; dialog.close() }
        }
        Button {
            objectName: "useEmbedded"
            Layout.fillWidth: true
            text: "The one inside the PDF  (" + dialog.embedded + " words)"
            onClicked: { dialog.choice = "embedded"; dialog.close() }
        }
        Button { Layout.alignment: Qt.AlignRight; flat: true; text: "Cancel"; onClicked: dialog.close() }
    }
}
