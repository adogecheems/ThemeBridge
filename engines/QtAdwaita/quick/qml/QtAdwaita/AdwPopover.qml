// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtAdwaita.Theme

Rectangle {
    radius: Adw.cardRadius
    color: Adw.base
    border.color: Adw.highContrast ? Adw.text : Adw.border

    // A small contact shadow also works with Qt's software renderer.
    Rectangle {
        z: -1
        width: parent.width
        height: parent.height
        y: 2
        radius: parent.radius
        color: Qt.rgba(0, 0, 0, Adw.dark ? 0.24 : 0.08)
    }
}
