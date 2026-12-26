// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as Basic
import QtAdwaita.Theme

Basic.ProgressBar {
    id: root

    background: Rectangle {
        implicitWidth: 200
        implicitHeight: 8
        height: Math.min(root.height, implicitHeight)
        y: (root.height - height) / 2
        radius: height / 2
        color: Adw.track
        opacity: root.enabled ? 1 : 0.5
    }

    contentItem: Item {
        id: meter
        property real travel: 0
        implicitHeight: 8

        SequentialAnimation on travel {
            running: Adw.duration > 0 && root.indeterminate && root.visible && root.enabled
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
            color: Adw.highContrast && Qt.colorEqual(root.palette.accent, Adw.accent)
                   ? Adw.primary : root.palette.accent
            opacity: root.enabled ? 1 : 0.5
        }
    }
}
