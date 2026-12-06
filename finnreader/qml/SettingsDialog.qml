import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts

// Settings: languages and their tools, highlight, reading, interactions, saving and export.
// Nothing changes until Save.
Dialog {
    id: dialog
    required property var reader
    required property var templateDialog   // opened by "Edit…" for the format chosen here
    readonly property var cfg: reader.cfg
    readonly property string exportFormat: formatCombo.currentText

    objectName: "settingsDialog"
    title: "Settings"
    modal: true
    anchors.centerIn: parent
    width: Math.min(680, reader.width - 40)
    height: Math.min(720, reader.height - 40)
    standardButtons: Dialog.Save | Dialog.Cancel
    background: Rectangle { color: Theme.surface; radius: 14 }

    onAboutToShow: {   // not onOpened: that fires after the open animation, too late if Save is quick
        sourceCombo.currentIndex = sourceCombo.indexOfValue(cfg.source)
        pickSource(cfg.source, cfg.target)
        colorSwatch.color = cfg.highlight_color; opacitySlider.value = cfg.highlight_opacity
        delayBox.value = cfg.hover_delay; continuousSwitch.checked = cfg.continuous
        themeCombo.currentIndex = Math.max(0, themeCombo.indexOfValue(cfg.theme))
        for (let i = 0; i < gestureRows.count; i++) gestureRows.itemAt(i).reset()
        formatCombo.currentIndex = Math.max(0, backend.exportFormats.indexOf(cfg.export_format))
        keepCaseSwitch.checked = cfg.tsv_keep_case
        sharingSwitch.checked = cfg.save_mode === "embedded"
    }

    onAccepted: {
        const source = sourceCombo.currentValue, target = targetCombo.currentValue
        const choice = { translators: chosenTranslators(), opus_model: hasModels ? chosenModel() : "" }
        backend.saveConfig({
            source: source, target: target,
            translators: choice.translators, opus_model: choice.opus_model,
            pairs: Object.assign({}, cfg.pairs, { [source + "-" + target]: choice }),   // remembered per pair
            highlight_color: colorSwatch.color.toString(), highlight_opacity: opacitySlider.value,
            hover_delay: delayBox.value, continuous: continuousSwitch.checked, theme: themeCombo.currentValue,
            interactions: interactions(),
            export_format: formatCombo.currentText, tsv_keep_case: keepCaseSwitch.checked,
            save_mode: sharingSwitch.checked ? "embedded" : "adjacent"
        })
        reader.retranslate()
    }

    // ---- languages: the target list follows the source language, the tools follow the pair
    property var targets: []         // see backend.targetLanguages
    property var info: ({})          // the tools of the pair, see backend.pairInfo
    readonly property bool hasModels: (info.models || []).length > 0

    function pickSource(code, target) {
        const want = target || targetCombo.currentValue
        targets = backend.targetLanguages(code)
        let i = targets.findIndex(t => t.code === want)
        if (i < 0) i = targets.findIndex(t => t.code === "en")
        targetCombo.currentIndex = Math.max(0, i)
        loadPair()
    }
    function loadPair() {
        info = backend.pairInfo(sourceCombo.currentValue, targetCombo.currentValue)
        toolModel.clear()
        for (const t of info.tools) toolModel.append(t)
        const i = (info.models || []).findIndex(m => m.name === info.opus_model)
        modelCombo.currentIndex = Math.max(0, i)
        if (i < 0 && info.opus_model) modelCombo.editText = info.opus_model   // a model of the reader's own
    }
    function chosenModel() {
        const i = modelCombo.find(modelCombo.editText)
        return i >= 0 ? modelCombo.valueAt(i) : modelCombo.editText.trim()
    }
    function chosenTranslators() {
        const out = []
        for (let i = 0; i < toolModel.count; i++) if (toolModel.get(i).use) out.push(toolModel.get(i).name)
        return out
    }
    function interactions() {
        const out = {}
        for (let i = 0; i < gestureRows.count; i++) out[gestureRows.itemAt(i).gesture] = gestureRows.itemAt(i).value
        return out
    }

    property ColorDialog colorDialog: ColorDialog { onAccepted: colorSwatch.color = selectedColor }

    ScrollView {
        objectName: "settingsScroll"
        anchors.fill: parent
        contentWidth: availableWidth

        GridLayout {
            width: parent.width
            columns: 2
            columnSpacing: 16
            rowSpacing: 6

            Section { text: "TRANSLATION"; topPadding: 0 }
            Label { text: "Languages" }
            RowLayout {   // compact: [Finnish] → [English]; the lists show the codes and the offline pairs
                Layout.fillWidth: true
                ComboBox {
                    id: sourceCombo
                    objectName: "srcCombo"
                    Layout.preferredWidth: 190
                    implicitHeight: 40; topInset: 0; bottomInset: 0
                    model: backend.sourceLanguages
                    textRole: "label"; valueRole: "code"
                    displayText: currentIndex >= 0 ? model[currentIndex].name : ""
                    onActivated: dialog.pickSource(currentValue, "")
                }
                Label { text: "→"; color: Theme.muted; font.pixelSize: 18 }
                ComboBox {
                    id: targetCombo
                    objectName: "dstCombo"
                    Layout.preferredWidth: 190
                    implicitHeight: 40; topInset: 0; bottomInset: 0
                    model: dialog.targets
                    textRole: "label"; valueRole: "code"
                    displayText: currentIndex >= 0 && model[currentIndex] ? model[currentIndex].name : ""
                    onActivated: dialog.loadPair()
                }
                Badge {
                    text: "offline"; highlighted: true
                    visible: dialog.hasModels
                    ToolTip.visible: offlineHover.hovered; ToolTip.delay: 400
                    ToolTip.text: "A model runs on this computer: nothing is sent online"
                    HoverHandler { id: offlineHover }
                }
            }

            Label { text: "Translators"; Layout.alignment: Qt.AlignTop; topPadding: 8 }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 0
                Label { visible: toolModel.count === 0; text: "No translator for this pair"; color: Theme.muted; topPadding: 8 }
                Repeater {
                    model: ListModel { id: toolModel }   // name, kind (offline/online/plugin), use; in the order tried
                    RowLayout {
                        id: tool
                        required property int index
                        required property string name
                        required property string kind
                        required property bool use
                        Layout.fillWidth: true
                        CheckBox { text: tool.name; checked: tool.use; onToggled: toolModel.setProperty(tool.index, "use", checked) }
                        Badge { text: tool.kind; highlighted: tool.kind === "offline" }
                        Item { Layout.fillWidth: true }
                        ToolButton {
                            text: "▲"; enabled: tool.index > 0
                            onClicked: toolModel.move(tool.index, tool.index - 1, 1)
                            ToolTip.visible: hovered; ToolTip.delay: 600; ToolTip.text: "Try earlier"
                        }
                        ToolButton {
                            text: "▼"; enabled: tool.index < toolModel.count - 1
                            onClicked: toolModel.move(tool.index, tool.index + 1, 1)
                            ToolTip.visible: hovered; ToolTip.delay: 600; ToolTip.text: "Try later"
                        }
                    }
                }
                Label { visible: toolModel.count > 1; text: "Tried from the top until one succeeds."; color: Theme.muted; font.pixelSize: 12 }
            }

            Label { text: "Offline model"; visible: dialog.hasModels }
            ColumnLayout {
                visible: dialog.hasModels
                Layout.fillWidth: true
                spacing: 2
                ComboBox {
                    id: modelCombo
                    objectName: "modelCombo"
                    Layout.fillWidth: true
                    implicitHeight: 40; topInset: 0; bottomInset: 0
                    editable: true   // or the name of another Hugging Face model, or a local folder
                    model: dialog.info.models || []
                    textRole: "label"; valueRole: "name"
                }
                Label {
                    readonly property var model: (dialog.info.models || [])[modelCombo.currentIndex]
                    text: model && modelCombo.editText === modelCombo.currentText
                          ? (model.downloaded ? "✓ on this computer" : "downloaded the first time it is used (300 MB to 1 GB)")
                          : "a Hugging Face model name or a folder"
                    color: Theme.muted; font.pixelSize: 12
                }
            }

            Label { text: "Dictionary form" }
            Label {
                text: (dialog.info.dictionary ? "✓ available for " : "not available for ") + sourceCombo.displayText
                color: Theme.muted
            }

            Section { text: "HIGHLIGHT" }
            Label { text: "Colour" }
            RowLayout {
                Layout.fillWidth: true
                Rectangle {
                    id: colorSwatch
                    width: 36; height: 36; radius: 8
                    border.color: Theme.line; border.width: 1
                    MouseArea {
                        anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                        onClicked: { dialog.colorDialog.selectedColor = colorSwatch.color; dialog.colorDialog.open() }
                    }
                }
                Label { text: "also the colour picked up by Import"; color: Theme.muted; font.pixelSize: 12 }
            }
            Label { text: "Opacity" }
            RowLayout {
                Layout.fillWidth: true
                Slider { id: opacitySlider; from: 0.1; to: 1.0; Layout.fillWidth: true }
                Label { text: Math.round(opacitySlider.value * 100) + "%"; color: Theme.muted; Layout.preferredWidth: 40 }
            }

            Section { text: "READING" }
            Label { text: "Appearance" }
            ComboBox {
                id: themeCombo
                objectName: "themeCombo"
                Layout.preferredWidth: 220
                implicitHeight: 40; topInset: 0; bottomInset: 0
                textRole: "text"; valueRole: "value"
                model: [{ value: "system", text: "Like the system" }, { value: "light", text: "Light" }, { value: "dark", text: "Dark" }]
            }
            Label { text: "Continuous" }
            RowLayout {
                Layout.fillWidth: true
                Switch { id: continuousSwitch }
                Label { text: "scroll through all pages (off: one page at a time)"; color: Theme.muted; font.pixelSize: 12 }
            }
            Label { text: "Hover delay" }
            RowLayout {
                Layout.fillWidth: true
                SpinBox { id: delayBox; from: 0; to: 2000; stepSize: 50; editable: true }
                Label { text: "ms"; color: Theme.muted }
            }

            Section { text: "INTERACTIONS" }
            Repeater {
                id: gestureRows
                // in reading order (the map from Python comes back sorted alphabetically)
                model: ["hover", "click", "double_click", "long_press", "hold_drag",
                        "left_margin_click", "right_margin_click", "swipe_left", "swipe_right"].filter(g => g in backend.gestures)
                RowLayout {
                    id: gestureRow
                    required property string modelData
                    readonly property string gesture: modelData
                    readonly property string value: actionCombo.currentValue
                    function reset() { actionCombo.currentIndex = actionCombo.indexOfValue(dialog.cfg.interactions[gesture]) }
                    Layout.columnSpan: 2
                    Layout.fillWidth: true
                    Label {
                        text: ({ hover: "Hover a word", click: "Click a word", double_click: "Double-click a word",
                                 long_press: "Hold a word (2 s)", hold_drag: "Hold and drag",
                                 swipe_left: "Swipe left", swipe_right: "Swipe right",
                                 left_margin_click: "Click left margin", right_margin_click: "Click right margin" })[gestureRow.gesture]
                              || gestureRow.gesture
                        Layout.preferredWidth: 150
                    }
                    ComboBox {
                        id: actionCombo
                        Layout.preferredWidth: 220
                        implicitHeight: 40; topInset: 0; bottomInset: 0
                        textRole: "text"; valueRole: "value"
                        model: backend.gestures[gestureRow.gesture].map(a => ({ value: a, text: a.replace(/_/g, " ") }))
                        Component.onCompleted: gestureRow.reset()
                    }
                }
            }

            Section { text: "SAVING" }
            Label { text: "Sharing" }
            RowLayout {
                Layout.fillWidth: true
                Switch { id: sharingSwitch; objectName: "sharingSwitch" }
                Label {
                    text: sharingSwitch.checked ? "vocabulary saved inside the PDF: share the PDF alone"
                                                : "vocabulary saved next to the PDF, in book.json"
                    color: Theme.muted; font.pixelSize: 12
                    Layout.fillWidth: true; wrapMode: Text.WordWrap
                }
            }

            Section { text: "EXPORT" }
            Label { text: "Format" }
            ComboBox {
                id: formatCombo
                objectName: "formatCombo"
                Layout.preferredWidth: 220
                implicitHeight: 40; topInset: 0; bottomInset: 0
                model: backend.exportFormats
            }
            Label { text: "Capitals"; visible: keepCaseRow.visible }
            RowLayout {
                id: keepCaseRow
                visible: formatCombo.currentText === "tsv"
                Layout.fillWidth: true
                Switch { id: keepCaseSwitch; objectName: "keepCaseSwitch" }
                Label {
                    text: "keep the capitals of the word and its translation (off: all lower case)"
                    color: Theme.muted; font.pixelSize: 12; Layout.fillWidth: true; wrapMode: Text.WordWrap
                }
            }
            Label { text: "Template"; visible: templateRow.visible }
            RowLayout {
                id: templateRow
                visible: !!backend.defaultTemplates[formatCombo.currentText]   // the PDF has none
                Layout.fillWidth: true
                Label {
                    text: (dialog.cfg.templates[formatCombo.currentText] || "").split("\n").length + " lines"
                    color: Theme.muted; Layout.fillWidth: true
                }
                Button { text: "Edit…"; objectName: "editTemplate"; onClicked: dialog.templateDialog.open() }
            }
        }
    }
}
