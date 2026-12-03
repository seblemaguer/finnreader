import QtQuick
import QtQuick.Controls
import QtQuick.Controls.Material
import QtQuick.Dialogs
import QtQuick.Layouts
import "."

// The reader window: its state and actions. The parts (toolbar, pages, panel, bottom bar, dialogs) live in
// their own files and receive this window as `reader`. `backend` is the Python Backend (finnreader/main.py).
ApplicationWindow {
    id: root
    width: 1280; height: 900
    visible: true
    title: backend.title ? backend.title + " — FinnReader" : "FinnReader"

    // ---- configuration (~/.config/finnreader/config.yaml, read and written by the backend)
    readonly property var cfg: backend.config
    readonly property var ia: cfg.interactions   // gesture -> action
    readonly property bool continuous: cfg.continuous
    readonly property bool areaEnabled: ia.hold_drag === "translate_area" && cfg.translate   // an area is never marked

    Binding { target: Theme; property: "mode"; value: root.cfg.theme }
    Material.theme: Theme.dark ? Material.Dark : Material.Light
    Material.accent: Theme.accent
    Material.primary: Theme.accent
    Material.foreground: Theme.ink
    color: Theme.desk

    // ---- reading state
    property int pageIndex: 0            // the page being read: kept explicitly so rotations and mode switches keep it
    property bool panelVisible: false    // reading first: the vocabulary panel starts hidden
    property var current: null           // the word (or area) being translated: a word from backend.pageWords, + page
    property string currentTr: ""        // its translation, once it arrives
    property string selectedId: ""       // the marked word in the bottom bar's editor
    readonly property var marks: backend.marks
    readonly property var markByKey: {   // word key -> its mark (a mark may span several words)
        const byKey = {}
        for (const m of marks) for (const k of m.keys) byKey[k] = m
        return byKey
    }
    readonly property var currentMark: current ? markByKey[current.key] || null : null
    readonly property var selectedMark: marks.find(m => m.id === selectedId) || null
    readonly property var footerWord: current && !current.key.startsWith("area:") ? current : null   // single words only
    // a marked word always shows its own (possibly hand-fixed) translation and its dictionary form
    readonly property string shownTr: (currentMark && currentMark.translation) || currentTr
    readonly property string shownLemma: (currentMark && currentMark.lemma) || ""

    readonly property string hint: {
        const names = { hover: "hover", click: "click", double_click: "double-click", long_press: "hold" }
        const parts = Object.keys(names).filter(g => ia[g] && ia[g] !== "none").map(g => names[g] + " a word to " + ia[g])
        return parts.join(" · ") + (areaEnabled ? " · hold and drag to translate an area" : "")
            + " · swipe or tap the margins to turn pages"
    }
    readonly property string markHint: {   // how to mark a word, with the gestures configured
        const names = { long_press: "Hold a word for 2 s", double_click: "Double-click a word", click: "Click a word" }
        const gesture = Object.keys(names).find(g => ia[g] === "mark")
        return gesture ? names[gesture] + " to mark it." : "Give the mark action to a gesture in Settings."
    }

    // ---- zoom: pages are rendered at renderZoom, which follows zoom only once it stops changing (a rotation or a
    // window resize changes the width many times, and each change would render every page again)
    readonly property real maxPageWidth: Math.max(1, ...backend.pageSizes.map(s => s[0]))
    readonly property real maxPageHeight: Math.max(1, ...backend.pageSizes.map(s => s[1]))
    readonly property real fitZoom: continuous ? (pages.width - 48) / maxPageWidth   // continuous: fit the width
                                               : Math.min((pages.width - 48) / maxPageWidth, (pages.height - 24) / maxPageHeight)
    readonly property real zoom: Math.max(0.1, fitZoom * cfg.zoom)
    property real renderZoom: 0
    onZoomChanged: { renderTimer.restart(); keepPage() }
    Timer { id: renderTimer; interval: 300; onTriggered: root.renderZoom = root.zoom }

    readonly property int currentPage: Math.max(0, pages.indexAt(pages.width / 2, pages.contentY + pages.height / 3))
    onCurrentPageChanged: if (continuous && !renderTimer.running) pageIndex = currentPage
    onContinuousChanged: Qt.callLater(() => goToPage(pageIndex))

    // ---- actions
    function openFile() { openDialog.open() }
    readonly property var searchHits: searchBar.hits
    readonly property var searchHit: searchBar.hit
    function openSearch() { if (backend.pageCount) searchBar.start() }
    function focusPages() { pages.forceActiveFocus() }
    function showHit(hit) {   // bring a search hit into view, a third down the window
        goToPage(hit.page)
        if (!continuous) return
        const y = pages.contentY + hit.rects[0][1] * zoom - pages.height / 3
        pages.contentY = Math.max(pages.originY, Math.min(y, pages.originY + pages.contentHeight - pages.height))
    }
    function commitEdit() { pages.forceActiveFocus() }   // a text field saves what was typed when it loses the focus
    function save() { commitEdit(); backend.save() }
    function saveAs() {
        if (!backend.pageCount) return
        commitEdit()
        saveDialog.selectedFile = backend.fileUrl
        saveDialog.open()
    }
    function openSettings() { settingsDialog.open() }
    function zoomBy(step) { backend.saveConfig({ zoom: Math.min(1.0, Math.max(0.3, Math.round((cfg.zoom + step) * 10) / 10)) }) }
    function goToPage(p) {
        if (p < 0 || p >= backend.pageCount) return
        pageIndex = p
        pages.positionViewAtIndex(p, ListView.Beginning)
    }
    function keepPage() { if (!continuous) Qt.callLater(() => pages.positionViewAtIndex(pageIndex, ListView.Beginning)) }
    function topPage() { return pages.indexAt(pages.width / 2, pages.contentY + 1) }

    // what a gesture does: w is the word under the pointer (or null), page the page it happened on
    function act(action, w, page) {
        switch (action) {
        case "translate":
            if (w) setCurrent(w, true)
            break
        case "mark":
            if (!w) break
            backend.toggleMark(w)
            selectedId = markByKey[w.key] ? markByKey[w.key].id : ""
            current = null; setCurrent(w, true)
            break
        case "previous_page": goToPage(page - 1); break
        case "next_page": goToPage(page + 1); break
        }
    }
    // show a word's translation: at once (a click), or after the hover delay (hovering)
    function setCurrent(w, immediate) {
        if (current && w && current.key === w.key) return
        current = w
        if (!w) { currentTr = ""; return }
        currentTr = backend.cached(w.lookup)
        if (currentTr || (currentMark && currentMark.translation)) return
        if (immediate) backend.translate(w.lookup)
        else hoverTimer.restart()
    }
    function retranslate() {   // after the settings changed: translate the word on screen again
        if (current) { const w = current; current = null; setCurrent(w, true) }
    }
    Timer {
        id: hoverTimer
        interval: root.cfg.hover_delay
        onTriggered: if (root.current) backend.translate(root.current.lookup)
    }

    Connections {
        target: backend
        function onTranslated(word, tr) { if (root.current && root.current.lookup === word) root.currentTr = tr }
        function onMarksChanged() {   // a fixed translation applies to the word on screen at once
            if (!root.current) return
            root.currentTr = backend.cached(root.current.lookup)
            if (!root.currentTr) backend.translate(root.current.lookup)
        }
        function onMessage(message) { toast.show(message) }
        function onDocChanged() { root.current = null; root.selectedId = ""; root.pageIndex = 0; pages.positionViewAtBeginning() }
        function onMetadataConflict(adjacent, embedded) { conflictDialog.ask(adjacent, embedded) }
    }
    Component.onCompleted: if (backend.pageCount === 0 && cfg.last_file) backend.open(cfg.last_file)

    Shortcut { sequences: [StandardKey.Open]; onActivated: root.openFile() }
    Shortcut { sequences: [StandardKey.Save]; onActivated: root.save() }
    Shortcut { sequence: "Ctrl+Shift+S"; onActivated: root.saveAs() }   // StandardKey.SaveAs is empty on Windows
    Shortcut { sequences: [StandardKey.ZoomIn]; onActivated: root.zoomBy(0.1) }
    Shortcut { sequences: [StandardKey.ZoomOut]; onActivated: root.zoomBy(-0.1) }
    Shortcut { sequence: "Ctrl+E"; onActivated: backend.exportDocument() }
    Shortcut { sequences: [StandardKey.Undo]; onActivated: backend.undo() }  // a text field being edited keeps its own
    Shortcut { sequences: [StandardKey.Redo]; onActivated: backend.redo() }
    Shortcut { sequence: "Escape"; onActivated: if (searchBar.visible) searchBar.stop(); else root.selectedId = "" }
    Shortcut { sequences: [StandardKey.Find]; onActivated: root.openSearch() }

    // ---- layout
    header: Toolbar { reader: root }
    footer: BottomBar { reader: root }

    SplitView {
        anchors.fill: parent
        handle: Rectangle { implicitWidth: 1; color: Theme.line }
        PageView { id: pages; reader: root; SplitView.fillWidth: true }
        VocabularyPanel {
            reader: root
            visible: root.panelVisible
            SplitView.preferredWidth: 340
            SplitView.minimumWidth: 240
        }
    }

    SearchBar {
        id: searchBar
        reader: root
        anchors { top: parent.top; right: parent.right; topMargin: 10; rightMargin: 18 }
        width: Math.min(implicitWidth, parent.width - 36)
        z: 50
    }

    Toast {
        id: toast
        anchors { bottom: parent.bottom; horizontalCenter: parent.horizontalCenter; bottomMargin: 20 }
    }

    FileDialog {
        id: openDialog
        nameFilters: ["PDF, subtitles or video (*.pdf *.srt *.vtt *.ass *.ssa *.mkv *.mp4 *.webm *.avi *.mov)", "PDF files (*.pdf)"]
        onAccepted: backend.open(selectedFile)   // the backend remembers it as last_file
    }
    FileDialog {
        id: saveDialog
        fileMode: FileDialog.SaveFile   // asks before replacing a file
        defaultSuffix: "pdf"
        nameFilters: ["PDF files (*.pdf)"]
        onAccepted: backend.saveAs(selectedFile)
    }
    SettingsDialog { id: settingsDialog; reader: root; templateDialog: templateDialog }
    TemplateDialog { id: templateDialog; reader: root; format: settingsDialog.exportFormat }
    ConflictDialog { id: conflictDialog; reader: root }
}
