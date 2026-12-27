// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as Basic
import ThemeBridgeQt.Theme

Basic.ScrollBar {
    id: root
    padding: 2
    minimumSize: Math.min(1, 36 / Math.max(1, horizontal ? availableWidth : availableHeight))

    // Keep the full interactive lane while the visible thumb narrows at rest.
    contentItem: Item {
        id: thumb
        implicitHeight: root.interactive ? 10 : 4
        implicitWidth: implicitHeight
        readonly property bool emphatic: root.hovered || root.visualFocus || root.pressed
        readonly property bool shown: root.policy === Basic.ScrollBar.AlwaysOn
                                      || (root.size < 1 && (root.active || emphatic))
        opacity: shown ? (root.enabled ? 1 : 0.48) : 0
        Behavior on opacity {
            SequentialAnimation {
                PauseAnimation { duration: thumb.shown || !ThemeBridge.duration ? 0 : 440 }
                NumberAnimation { duration: ThemeBridge.duration }
            }
        }

        Rectangle {
            anchors.centerIn: parent
            property real thickness: ThemeBridge.nativeControls ? 8 : root.pressed ? 10 : thumb.emphatic || ThemeBridge.highContrast ? 8 : 4
            width: root.horizontal ? thumb.width : Math.min(thumb.width, thickness)
            height: root.horizontal ? Math.min(thumb.height, thickness) : thumb.height
            radius: Math.min(width, height) / 2
            color: ThemeBridge.nativeControls || (thumb.emphatic && !ThemeBridge.highContrast) ? ThemeBridge.thumb : ThemeBridge.text
            opacity: ThemeBridge.highContrast ? 1
                     : ThemeBridge.nativeControls ? (root.pressed || root.visualFocus ? 0.60 : root.hovered ? 0.40 : 0.20)
                     : root.pressed || root.visualFocus ? 1 : root.hovered ? 0.8 : 0.42
            Behavior on thickness { NumberAnimation { duration: ThemeBridge.duration } }
        }
    }
    background: Rectangle {
        radius: Math.min(width, height) / 2
        color: ThemeBridge.track
        visible: !ThemeBridge.nativeControls && (root.hovered || root.pressed)
        opacity: 0.55
    }
}
