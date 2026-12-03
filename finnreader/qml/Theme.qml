pragma Singleton
import QtQuick

// Every colour of the interface, light and dark. Main.qml sets `mode` from the configuration.
QtObject {
    // "system" follows the operating system, "light" or "dark" force it
    property string mode: "system"
    readonly property bool dark: mode === "dark"
                                 || (mode === "system" && Qt.styleHints.colorScheme === Qt.ColorScheme.Dark)

    readonly property color accent: dark ? "#4db6ac" : "#00796b"       // FinnReader's teal
    readonly property color accentSoft: dark ? "#1d3b38" : "#e0f2f1"   // selected rows, chips, badges
    readonly property color ink: dark ? "#e4e6e8" : "#1f2328"          // text
    readonly property color muted: dark ? "#9aa0a6" : "#6b7280"        // secondary text
    readonly property color desk: dark ? "#141517" : "#e7e5e0"         // behind the pages
    readonly property color surface: dark ? "#1f2023" : "#ffffff"      // toolbar, panels, dialogs
    readonly property color line: dark ? "#35373b" : "#e3e1dc"         // separators and borders
    readonly property color field: dark ? "#2a2c30" : "#f6f5f2"        // text fields, hovered rows
    readonly property color badge: dark ? "#2f3135" : "#f0efeb"        // neutral badges
    readonly property color bubble: dark ? "#eceff1" : "#263238"       // translation bubble over the page
    readonly property color bubbleText: dark ? "#1f2328" : "#ffffff"
    readonly property color bubbleLemma: dark ? "#546e7a" : "#b0bec5"  // dictionary form in the bubble
    readonly property color hit: "#50ff7043"                          // search hits, over the (always white) page
    readonly property color hitLine: "#d84315"                         // the hit being shown
    readonly property color toast: dark ? "#e4e6e8" : "#323232"
    readonly property color toastText: dark ? "#1f2328" : "#ffffff"
    readonly property color shadow: dark ? "#40000000" : "#14000000"
}
