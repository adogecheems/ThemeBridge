// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as Basic
import QtAdwaita.Theme

Basic.MenuItem {
    id: item

    padding: 6
    horizontalPadding: 10
    icon.width: 16
    icon.height: 16
    palette.windowText: !enabled ? Adw.disabled : highlighted ? Adw.selectedText : Adw.text

    background: Rectangle {
        implicitWidth: 180
        implicitHeight: Adw.controlHeight
        radius: Adw.radius
        color: item.down ? Adw.pressed : item.highlighted ? Adw.selected
             : item.hovered ? Adw.hover : "transparent"
        border.width: item.highlighted && Adw.highContrast ? 1 : 0
        border.color: Adw.text
    }
}
