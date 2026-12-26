// SPDX-License-Identifier: GPL-3.0-or-later
pragma ComponentBehavior: Bound
import QtQuick

// Approximate Adwaita's 0 2px 4px shadow on both software and GPU renderers.
// The rings follow the same falloff as the Widgets radial gradient.
Item {
    id: shadow
    anchors.fill: parent
    z: -1

    Repeater {
        model: [10, 20, 18, 6, 1]
        Rectangle {
            required property int index
            required property int modelData
            anchors.centerIn: shadow
            anchors.verticalCenterOffset: 2
            width: shadow.width + 4 * index - 6
            height: width
            radius: width / 2
            color: Qt.rgba(0, 0, 6 / 255, modelData / 255)
        }
    }
}
