import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// Search in the book, plain text or regular expression: Enter for the next hit, Shift+Enter for the previous one.
Pane {
    id: bar
    required property var reader
    readonly property var hits: backend.searchHits
    property int index: 0          // the hit being shown
    property bool pending: false   // a search is running: the hits are those of the previous one
    property int startPage: 0      // the search starts there, not from where a half-typed word led
    readonly property var hit: hits[index] || null

    function start() {
        if (!visible) startPage = reader.pageIndex
        visible = true
        field.forceActiveFocus(); field.selectAll()
        if (field.text) search()
    }
    function stop() { visible = false; timer.stop(); backend.search("", false); reader.focusPages() }
    function search() { timer.stop(); pending = true; backend.search(field.text, regex.checked) }
    function step(by) {
        if (timer.running) { search(); return }   // Enter right after typing: show the first hit
        if (pending || !hits.length) return
        index = (index + by + hits.length) % hits.length
        startPage = hit.page
        reader.showHit(hit)
    }
    Connections {
        target: backend
        function onSearchChanged() {
            bar.pending = false
            bar.index = Math.max(0, backend.searchHits.findIndex(h => h.page >= bar.startPage))
            if (bar.visible && bar.hit) bar.reader.showHit(bar.hit)
        }
        function onDocChanged() { bar.startPage = 0; if (bar.visible) bar.search() }
    }
    Timer { id: timer; interval: 250; onTriggered: bar.search() }

    objectName: "searchBar"
    visible: false
    padding: 4; leftPadding: 10
    background: Rectangle { color: Theme.surface; radius: 10; border.color: Theme.line }

    RowLayout {
        anchors.fill: parent
        spacing: 2
        Field {
            id: field
            objectName: "searchField"
            hint: "Search…"
            Layout.fillWidth: true
            Layout.preferredWidth: 220
            onTextEdited: timer.restart()
            Keys.onReturnPressed: event => bar.step(event.modifiers & Qt.ShiftModifier ? -1 : 1)
            Keys.onEnterPressed: event => bar.step(event.modifiers & Qt.ShiftModifier ? -1 : 1)
        }
        IconButton {
            id: regex
            objectName: "searchRegex"
            text: "Regular expression"
            checkable: true
            contentItem: Label {
                text: ".*"
                font.pixelSize: 16; font.bold: true
                color: regex.checked ? Theme.accent : Theme.muted
                horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
            }
            onToggled: bar.search()
        }
        Label {
            readonly property bool full: bar.hits.length >= backend.searchLimit
            text: backend.searchError ? "⚠" : bar.hits.length ? (bar.index + 1) + " / " + bar.hits.length + (full ? "+" : "")
                  : field.text && !timer.running && !bar.pending ? "0" : ""
            color: Theme.muted
            horizontalAlignment: Text.AlignHCenter
            Layout.preferredWidth: 80
            HoverHandler { id: over }
            ToolTip.visible: backend.searchError !== "" && over.hovered
            ToolTip.text: backend.searchError
        }
        IconButton { iconName: "up"; text: "Previous (Shift+Enter)"; enabled: bar.hits.length > 0; onClicked: bar.step(-1) }
        IconButton { iconName: "down"; text: "Next (Enter)"; enabled: bar.hits.length > 0; onClicked: bar.step(1) }
        IconButton { iconName: "close"; text: "Close (Esc)"; onClicked: bar.stop() }
    }
}
