import QtQuick
import QtQuick.Controls
import QtQuick.Controls.impl   // IconImage: an SVG icon in the theme's colour
import QtQuick.Layouts

// The pages of the book: one at a time, or scrolling through all of them (continuous mode).
ListView {
    id: view
    required property var reader

    objectName: "pages"
    clip: true
    spacing: reader.continuous ? 20 : 0
    interactive: reader.continuous   // page by page: pages only move through the page actions
    model: backend.pageCount
    cacheBuffer: height              // one screen ahead/behind: fewer full-resolution renders
    header: Item { height: view.reader.continuous ? 20 : 0 }
    footer: Item { height: view.reader.continuous ? 20 : 0 }
    ScrollBar.vertical: ScrollBar { policy: view.reader.continuous ? ScrollBar.AsNeeded : ScrollBar.AlwaysOff }
    onHeightChanged: reader.keepPage()
    Keys.onLeftPressed: reader.goToPage(reader.pageIndex - 1)
    Keys.onRightPressed: reader.goToPage(reader.pageIndex + 1)

    delegate: BookPage { reader: view.reader }

    // nothing open yet
    ColumnLayout {
        anchors.centerIn: parent
        visible: backend.pageCount === 0
        spacing: 14
        IconImage { source: "icons/book.svg"; sourceSize: Qt.size(56, 56); color: Theme.muted; Layout.alignment: Qt.AlignHCenter }
        Label { text: "Open a PDF to start reading"; font.pixelSize: 20; Layout.alignment: Qt.AlignHCenter }
        Label { text: view.reader.hint; color: Theme.muted; Layout.alignment: Qt.AlignHCenter }
        Button { text: "Open PDF"; highlighted: true; Layout.alignment: Qt.AlignHCenter; onClicked: view.reader.openFile() }
    }
}
