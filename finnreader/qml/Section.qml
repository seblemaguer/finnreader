import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// A section title in the two-column settings grid.
Label {
    font.pixelSize: 12; font.weight: Font.DemiBold; font.letterSpacing: 1
    color: Theme.accent
    topPadding: 14
    Layout.columnSpan: 2
}
