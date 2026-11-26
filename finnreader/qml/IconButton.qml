import QtQuick
import QtQuick.Controls

// A toolbar-style button showing one of icons/*.svg, its text as a tooltip.
ToolButton {
    property string iconName
    icon.source: "icons/" + iconName + ".svg"
    icon.width: 20; icon.height: 20
    icon.color: checked ? Theme.accent : Theme.ink
    display: AbstractButton.IconOnly
    ToolTip.visible: hovered && text !== ""
    ToolTip.delay: 600
    ToolTip.text: text
}
