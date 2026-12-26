// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as Basic
import ThemeBridgeQt.Theme

Basic.ProgressBar {
    id: root

    background: Rectangle {
        implicitWidth: 200
        implicitHeight: 8
        height: Math.min(root.height, implicitHeight)
        y: (root.height - height) / 2
        radius: height / 2
        color: ThemeBridge.track
        opacity: root.enabled ? 1 : 0.5
    }

    contentItem: Item {
        id: meter
        property real travel: 0
        implicitHeight: 8

        SequentialAnimation on travel {
            running: ThemeBridge.duration > 0 && root.indeterminate && root.visible && root.enabled
            loops: Animation.Infinite
            NumberAnimation { from: 0; to: 1; duration: 850; easing.type: Easing.InOutSine }
            NumberAnimation { from: 1; to: 0; duration: 850; easing.type: Easing.InOutSine }
        }

        Rectangle {
            readonly property real offset: root.indeterminate ? meter.travel : 0
            width: meter.width * (root.indeterminate ? 0.32 : root.position)
            height: Math.min(meter.height, meter.implicitHeight)
            x: (root.mirrored ? 1 - offset : offset) * (meter.width - width)
            y: (meter.height - height) / 2
            radius: height / 2
            color: ThemeBridge.highContrast && Qt.colorEqual(root.palette.accent, ThemeBridge.accent)
                   ? ThemeBridge.primary : root.palette.accent
            opacity: root.enabled ? 1 : 0.5
        }
    }
}
