import QtQml
import QtQuick
import QtQuick.Controls
import QtQuick.Controls.Material.impl   // RadioIndicator: one format at a time
import QtQuick.Layouts

// The toolbar: open, save, zoom and reading mode, page number, translator, undo/redo, import/export, sharing, panel, theme, settings.
ToolBar {
    id: bar
    required property var reader       // the window (Main.qml): its state and actions
    readonly property var cfg: reader.cfg

    readonly property bool overflow: row.implicitWidth > flick.width

    height: overflow ? 52 + scroll.height : 52
    background: Rectangle {
        color: Theme.surface
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.line }
    }

    Flickable {   // scrolls when the window is too narrow for all the buttons
        id: flick
        objectName: "toolbarScroll"
        anchors.fill: parent
        anchors.leftMargin: 8; anchors.rightMargin: 8
        clip: true
        contentWidth: row.width
        boundsBehavior: Flickable.StopAtBounds
        flickableDirection: Flickable.HorizontalFlick
        ScrollBar.horizontal: ScrollBar { id: scroll; policy: bar.overflow ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff }
        WheelHandler {   // a mouse wheel only scrolls vertically: use it here too
            enabled: bar.overflow
            target: null
            onWheel: event => flick.contentX = Math.max(0, Math.min(flick.contentWidth - flick.width, flick.contentX - event.angleDelta.y / 2))
        }

        RowLayout {
            id: row
            width: Math.max(implicitWidth, flick.width)
            height: 52
            spacing: 2

            IconButton { iconName: "open"; text: "Open PDF (Ctrl+O)"; onClicked: bar.reader.openFile() }
            IconButton { iconName: "save"; objectName: "saveButton"; text: "Save (Ctrl+S)"; enabled: backend.pageCount > 0; onClicked: bar.reader.save() }
            IconButton { iconName: "save-as"; text: "Save as… (Ctrl+Shift+S)"; enabled: backend.pageCount > 0; onClicked: bar.reader.saveAs() }
            Label {
                text: backend.title || "FinnReader"
                font.pixelSize: 16; font.weight: Font.DemiBold
                elide: Text.ElideRight
                Layout.maximumWidth: 320
                leftPadding: 4
            }
            Item { Layout.fillWidth: true }

            IconButton { iconName: "search"; text: "Search (Ctrl+F)"; enabled: backend.pageCount > 0; onClicked: bar.reader.openSearch() }

            // zoom and reading mode
            IconButton { iconName: "zoom-out"; text: "Zoom out (Ctrl+-)"; enabled: backend.pageCount > 0; onClicked: bar.reader.zoomBy(-0.1) }
            Label {
                text: Math.round(bar.cfg.zoom * 100) + "%"
                color: Theme.muted
                Layout.preferredWidth: 40; horizontalAlignment: Text.AlignHCenter
            }
            IconButton { iconName: "zoom-in"; text: "Zoom in (Ctrl++)"; enabled: backend.pageCount > 0; onClicked: bar.reader.zoomBy(0.1) }
            IconButton {
                iconName: "fit"; text: bar.reader.continuous ? "Fit width" : "Fit page"
                enabled: backend.pageCount > 0
                onClicked: backend.saveConfig({ zoom: 1.0 })
            }
            IconButton {
                iconName: "scroll"; text: "Continuous scrolling"
                checkable: true; checked: bar.reader.continuous
                onToggled: backend.saveConfig({ continuous: checked })
            }
            ToolSeparator {}

            // page n / N, editable
            Field {
                id: pageField
                enabled: backend.pageCount > 0
                text: backend.pageCount ? (bar.reader.continuous ? bar.reader.currentPage : bar.reader.pageIndex) + 1 : ""
                horizontalAlignment: Text.AlignHCenter
                validator: IntValidator { bottom: 1; top: Math.max(1, backend.pageCount) }
                Layout.preferredWidth: 48
                onAccepted: { bar.reader.goToPage(parseInt(text) - 1); focus = false }
            }
            Label { text: "/ " + backend.pageCount; color: Theme.muted; visible: backend.pageCount > 0; rightPadding: 6 }
            Item { Layout.fillWidth: true }

            // translation
            IconButton {
                iconName: "translate"; objectName: "translateToggle"
                text: checked ? "Translator on: click any word" : "Translator off: only your marked words show a translation"
                checkable: true; checked: bar.cfg.translate
                onToggled: { backend.saveConfig({ translate: checked }); bar.reader.current = null }
            }
            Rectangle {   // language chip: opens the settings
                radius: 13; height: 26
                opacity: bar.cfg.translate ? 1 : 0.45
                color: Theme.accentSoft
                Layout.preferredWidth: chip.implicitWidth + 20
                Label {
                    id: chip
                    anchors.centerIn: parent
                    text: bar.cfg.source + " → " + bar.cfg.target + "  ·  " + bar.cfg.translators.join(", ")
                    color: Theme.accent; font.pixelSize: 12; font.weight: Font.Medium
                }
                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: bar.reader.openSettings() }
            }
            ToolSeparator {}

            // vocabulary
            IconButton { iconName: "undo"; text: "Undo (Ctrl+Z)"; enabled: backend.canUndo; onClicked: backend.undo() }
            IconButton { iconName: "redo"; text: "Redo (Ctrl+Shift+Z)"; enabled: backend.canRedo; onClicked: backend.redo() }
            IconButton {
                iconName: "import"; text: "Import highlights of the configured colour"
                enabled: backend.pageCount > 0 && !backend.busy
                onClicked: backend.importHighlights()
            }
            IconButton {   // choose a format: it exports, and Ctrl+E then exports to it again
                id: exportButton
                iconName: "export"; objectName: "exportButton"
                text: "Export… (Ctrl+E: " + bar.cfg.export_format + ")"
                enabled: backend.pageCount > 0
                onClicked: exportMenu.popup(exportButton, 0, exportButton.height)
                Menu {
                    id: exportMenu
                    objectName: "exportMenu"
                    width: 300   // the labels in full
                    readonly property var labels: ({ org: "Org-mode (.org)", markdown: "Markdown (.md)",
                                                     "pdf-dictionary": "PDF with a dictionary (.pdf)",
                                                     tsv: "Table for flashcards (.tsv)" })
                    onAboutToShow: { for (const item of exportGroup.buttons) item.checked = item.modelData === bar.cfg.export_format }
                    ButtonGroup { id: exportGroup }   // exclusive: the default cannot be unticked
                    Instantiator {
                        model: backend.exportFormats
                        MenuItem {
                            id: formatItem
                            required property string modelData
                            objectName: "export-" + modelData
                            text: exportMenu.labels[modelData] || modelData
                            checkable: true
                            ButtonGroup.group: exportGroup
                            indicator: RadioIndicator {
                                control: formatItem
                                x: formatItem.leftPadding
                                y: formatItem.topPadding + (formatItem.availableHeight - height) / 2
                            }
                            onTriggered: { backend.saveConfig({ export_format: modelData }); backend.exportDocument() }
                        }
                        onObjectAdded: (index, item) => exportMenu.insertItem(index, item)
                        onObjectRemoved: (index, item) => exportMenu.removeItem(item)
                    }
                }
            }
            IconButton {
                iconName: "share"; objectName: "sharingToggle"
                text: checked ? "Sharing: vocabulary saved inside the PDF" : "Vocabulary saved next to the PDF (click to share it inside the PDF)"
                checkable: true; checked: bar.cfg.save_mode === "embedded"
                onToggled: backend.saveConfig({ save_mode: checked ? "embedded" : "adjacent" })
            }
            IconButton {
                iconName: "panel"; text: "Vocabulary (" + bar.reader.marks.length + ")"
                checkable: true; checked: bar.reader.panelVisible
                onToggled: bar.reader.panelVisible = checked
            }
            IconButton {   // forces light or dark; "like the system" stays in Settings → Appearance
                iconName: Theme.dark ? "sun" : "moon"; objectName: "themeToggle"
                text: Theme.dark ? "Light theme" : "Dark theme"
                onClicked: backend.saveConfig({ theme: Theme.dark ? "light" : "dark" })
            }
            IconButton { iconName: "settings"; text: "Settings"; onClicked: bar.reader.openSettings() }
        }
    }
}
