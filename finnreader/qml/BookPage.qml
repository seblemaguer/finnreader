import QtQuick
import QtQuick.Controls
import QtQuick.Window

// One page: its image, the word under the pointer, the translation bubble, and every gesture on it.
Item {
    id: page
    required property int index
    required property var reader

    readonly property var size: backend.pageSizes[index]           // in PDF points
    readonly property var words: backend.pageWords(index)
    readonly property real zoom: reader.zoom                        // screen pixels per PDF point
    // left and right edge of the text column (or 15% in on an empty page): clicks outside are margin clicks
    readonly property real textLeft: words.length ? Math.min(...words.map(w => w.x0)) - 2 : size[0] * 0.15
    readonly property real textRight: words.length ? Math.max(...words.map(w => w.x1)) + 2 : size[0] * 0.85
    property int revision: 0   // bumped when the page's highlights change: the image is rendered again

    width: ListView.view.width
    height: reader.continuous ? size[1] * zoom : ListView.view.height

    Connections {
        target: backend
        function onPageModified(p) { if (p === page.index) page.revision++ }
    }

    // soft shadow
    Rectangle { x: paper.x - 1; y: paper.y + 1; width: paper.width + 2; height: paper.height + 2; radius: 3; color: Theme.shadow }
    Rectangle { x: paper.x - 3; y: paper.y + 3; width: paper.width + 6; height: paper.height + 4; radius: 6; color: Theme.shadow; opacity: 0.6 }

    Item {
        id: paper
        width: page.size[0] * page.zoom
        height: page.size[1] * page.zoom
        anchors.horizontalCenter: parent.horizontalCenter
        y: (page.height - height) / 2

        Rectangle { anchors.fill: parent; color: "white" }
        Image {
            anchors.fill: parent
            asynchronous: true
            retainWhileLoading: true   // keep showing the old bitmap until the new one is ready
            cache: false               // the PageProvider caches; Qt's cache would show a reopened book's old pages
            source: page.reader.renderZoom > 0
                    ? "image://page/" + page.index + "/" + (page.reader.renderZoom * Screen.devicePixelRatio).toFixed(2) + "/" + page.revision
                    : ""
        }

        // the search hits; the one being shown has a border
        Repeater {
            model: page.reader.searchHits.filter(h => h.page === page.index)
            Item {
                id: found
                required property var modelData
                readonly property bool shown: page.reader.searchHit !== null && modelData.n === page.reader.searchHit.n
                Repeater {
                    model: found.modelData.rects
                    Rectangle {
                        required property var modelData
                        x: modelData[0] * page.zoom - 1; y: modelData[1] * page.zoom - 1
                        width: (modelData[2] - modelData[0]) * page.zoom + 2; height: (modelData[3] - modelData[1]) * page.zoom + 2
                        radius: 3; color: Theme.hit
                        border.color: Theme.hitLine; border.width: found.shown ? 2 : 0
                    }
                }
            }
        }

        // the word (or area) being translated
        Rectangle {
            id: wordBox
            readonly property var w: page.reader.current && page.reader.current.page === page.index ? page.reader.current : null
            visible: w !== null
            x: w ? w.x0 * page.zoom - 3 : 0; y: w ? w.y0 * page.zoom - 2 : 0
            width: w ? (w.x1 - w.x0) * page.zoom + 6 : 0
            height: w ? (w.y1 - w.y0) * page.zoom + 4 : 0
            color: Qt.rgba(0, 0.47, 0.42, 0.08); border.color: Theme.accent; border.width: 1.5; radius: 4
        }

        // the translation bubble: never takes input, disappears when the pointer moves on
        Item {
            id: bubbleBox
            readonly property bool below: wordBox.y - height - 8 < 0
            visible: wordBox.visible && page.reader.shownTr !== ""
            z: 10
            width: bubble.width + 20; height: bubble.height + 10
            x: Math.max(0, Math.min(paper.width - width, wordBox.x + wordBox.width / 2 - width / 2))
            y: below ? wordBox.y + wordBox.height + 8 : wordBox.y - height - 8
            Rectangle {   // the tip, pointing at the word
                width: 10; height: 10; rotation: 45; color: Theme.bubble
                x: Math.max(6, Math.min(parent.width - 16, wordBox.x + wordBox.width / 2 - bubbleBox.x - 5))
                y: bubbleBox.below ? -4 : parent.height - 6
            }
            Rectangle { anchors.fill: parent; color: Theme.bubble; radius: 6 }
            Column {
                id: bubble
                anchors.centerIn: parent
                Label {   // a marked word: its dictionary form above the translation
                    visible: text !== ""
                    text: page.reader.shownLemma
                    color: Theme.bubbleLemma; font.pixelSize: 12; font.italic: true
                }
                Label {
                    text: page.reader.shownTr; color: Theme.bubbleText; font.pixelSize: 15
                    width: Math.min(implicitWidth, paper.width - 40); wrapMode: Text.Wrap   // an area's translation can be long
                }
            }
        }

        // the area being selected (hold and drag)
        Rectangle {
            id: selectionBox
            visible: false
            color: Qt.rgba(0, 0.47, 0.42, 0.12); border.color: Theme.accent; border.width: 1
        }
    }

    // Every pointer gesture on the page, turned into the action the configuration gives it.
    MouseArea {
        id: area
        readonly property var reader: page.reader
        readonly property var ia: reader.ia
        property real pressX; property real pressY; property double pressTime
        property bool consumed: false     // the press already did something (swipe, area, hold): no click after it
        property bool selecting: false    // dragging out an area
        property var holdWord: null       // the word pressed, marked if held still for 2 s
        property real wheelSum: 0

        anchors.fill: parent
        hoverEnabled: true
        acceptedButtons: Qt.LeftButton
        pressAndHoldInterval: 400
        preventStealing: selecting        // while selecting, a drag must not scroll the list

        Timer {
            id: holdTimer
            interval: 2000
            onTriggered: {
                area.stopSelecting()          // held still: not an area
                area.consumed = true
                area.reader.act(area.ia.long_press, area.holdWord, page.index)
            }
        }

        // pointer position -> PDF points on this page
        function pdfX(mx) { return (mx - paper.x) / page.zoom }
        function pdfY(my) { return (my - paper.y) / page.zoom }
        function wordAt(mx, my) {
            const x = pdfX(mx), y = pdfY(my)
            for (const w of page.words)
                if (x >= w.x0 - 1 && x <= w.x1 + 1 && y >= w.y0 && y <= w.y1)
                    return Object.assign({ page: page.index }, w)
            return null
        }
        // the action of a click in a margin, or "" when the pointer is over the text column
        function marginAction(mx) {
            const x = pdfX(mx)
            return x < page.textLeft ? ia.left_margin_click : x > page.textRight ? ia.right_margin_click : ""
        }
        function select(mx, my) {   // the selection rectangle, from the press point to (mx, my)
            selectionBox.x = Math.min(pressX, mx) - paper.x; selectionBox.y = Math.min(pressY, my) - paper.y
            selectionBox.width = Math.abs(mx - pressX); selectionBox.height = Math.abs(my - pressY)
        }
        function startSelecting() { selecting = true; select(pressX, pressY); selectionBox.visible = true }
        function stopSelecting() { selecting = false; selectionBox.visible = false }

        onPressed: mouse => {
            page.ListView.view.forceActiveFocus()   // arrow keys turn pages; text fields keep their own arrows
            pressX = mouse.x; pressY = mouse.y; pressTime = Date.now(); consumed = false
            holdWord = ia.long_press && ia.long_press !== "none" ? wordAt(mouse.x, mouse.y) : null
            if (holdWord) holdTimer.restart()
            if ((mouse.modifiers & Qt.ShiftModifier) && reader.areaEnabled) startSelecting()
        }
        onPressAndHold: if (reader.areaEnabled && !selecting) startSelecting()
        onCanceled: { holdTimer.stop(); stopSelecting() }
        onPositionChanged: mouse => {
            if (holdTimer.running && Math.hypot(mouse.x - pressX, mouse.y - pressY) > 8) holdTimer.stop()  // dragging
            if (selecting) { select(mouse.x, mouse.y); return }
            if (pressed || ia.hover !== "translate") return
            const w = wordAt(mouse.x, mouse.y)
            if (w) reader.setCurrent(w, false)
        }
        onReleased: mouse => {
            holdTimer.stop()
            if (selecting) {   // an area: translate all of it
                stopSelecting(); consumed = true
                const a = backend.area(page.index, pdfX(pressX), pdfY(pressY), pdfX(mouse.x), pdfY(mouse.y))
                if (a.lookup) { reader.current = null; reader.setCurrent(a, true) }
                return
            }
            // a swipe: quick and mostly horizontal; the finger moving left is swipe_left
            const dx = mouse.x - pressX, dy = mouse.y - pressY
            if (Math.abs(dx) > 50 && Math.abs(dx) > 1.5 * Math.abs(dy) && Date.now() - pressTime < 800) {
                consumed = true
                reader.act(dx < 0 ? ia.swipe_left : ia.swipe_right, null, page.index)
            }
        }
        onClicked: mouse => {
            if (consumed) return
            const w = wordAt(mouse.x, mouse.y)
            if (w) {
                if (reader.markByKey[w.key]) reader.selectedId = reader.markByKey[w.key].id
                reader.act(ia.click, w, page.index)
            } else if (marginAction(mouse.x)) {
                reader.act(marginAction(mouse.x), null, page.index)
            } else {
                reader.setCurrent(null)   // a tap on blank paper dismisses the translation
            }
        }
        onDoubleClicked: mouse => {
            if (selecting) return
            const w = wordAt(mouse.x, mouse.y)
            if (w) reader.act(ia.double_click, w, page.index)
            // the 2nd tap of a fast double tap in a margin: turn again, from the page the 1st tap showed
            else if (marginAction(mouse.x))
                reader.act(marginAction(mouse.x), null, reader.continuous ? reader.topPage() : reader.pageIndex)
        }
        onExited: if (ia.hover === "translate") reader.setCurrent(null)
        // page by page: the wheel turns pages (touchpads send many small steps: sum them)
        onWheel: wheel => {
            if (reader.continuous) { wheel.accepted = false; return }
            wheelSum += wheel.angleDelta.y
            if (Math.abs(wheelSum) >= 120) { reader.goToPage(reader.pageIndex + (wheelSum < 0 ? 1 : -1)); wheelSum = 0 }
        }
    }
}
