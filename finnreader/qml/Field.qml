import QtQuick
import QtQuick.Controls

// A compact text field: Material's tall outlined field with a floating label is too heavy here.
TextField {
    id: field
    property string hint           // shown while empty
    property bool flat: false      // borderless until hovered or edited (lists)
    placeholderText: text ? "" : hint
    topPadding: 4; bottomPadding: 4; leftPadding: 8; rightPadding: 8
    selectByMouse: true
    color: Theme.ink
    background: Rectangle {
        radius: 6
        color: field.flat && !field.activeFocus ? "transparent" : Theme.field
        border.color: field.activeFocus ? Theme.accent : (!field.flat || field.hovered ? Theme.line : "transparent")
    }
}
