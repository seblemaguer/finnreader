import QtQuick
import QtQuick.Controls

// A short message at the bottom of the window that fades away by itself.
Label {
    id: toast
    function show(message) { text = message; opacity = 1; timer.restart() }

    z: 100; opacity: 0
    leftPadding: 18; rightPadding: 18; topPadding: 10; bottomPadding: 10
    color: Theme.toastText
    background: Rectangle { color: Theme.toast; radius: height / 2 }
    Behavior on opacity { NumberAnimation { duration: 250 } }
    Timer { id: timer; interval: 4000; onTriggered: toast.opacity = 0 }
}
