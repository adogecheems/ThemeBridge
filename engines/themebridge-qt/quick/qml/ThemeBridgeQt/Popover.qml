// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import ThemeBridgeQt.Theme

Rectangle {
    radius: ThemeBridge.cardRadius
    color: ThemeBridge.base
    border.color: ThemeBridge.highContrast ? ThemeBridge.text : ThemeBridge.border

    // A small contact shadow also works with Qt's software renderer.
    Rectangle {
        z: -1
        width: parent.width
        height: parent.height
        y: 2
        radius: parent.radius
        color: Qt.rgba(0, 0, 0, ThemeBridge.dark ? 0.24 : 0.08)
    }
}
