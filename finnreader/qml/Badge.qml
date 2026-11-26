import QtQuick
import QtQuick.Controls

// A small rounded label: "offline", "online", "plugin". `highlighted` uses the accent colour.
Label {
    property bool highlighted: false
    font.pixelSize: 11
    color: highlighted ? Theme.accent : Theme.muted
    leftPadding: 8; rightPadding: 8; topPadding: 2; bottomPadding: 2
    background: Rectangle { radius: 8; color: highlighted ? Theme.accentSoft : Theme.badge }
}
