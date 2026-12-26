// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as Basic
import ThemeBridgeQt.Theme

Basic.MenuItem {
    id: item

    padding: 6
    horizontalPadding: 10
    icon.width: 16
    icon.height: 16
    palette.windowText: !enabled ? ThemeBridge.disabled : highlighted ? ThemeBridge.selectedText : ThemeBridge.text

    background: Rectangle {
        implicitWidth: 180
        implicitHeight: ThemeBridge.controlHeight - 2
        radius: ThemeBridge.radius
        color: item.highlighted && ThemeBridge.highContrast ? ThemeBridge.primary
             : item.down ? ThemeBridge.pressed : item.highlighted ? ThemeBridge.selectionOverlay
             : item.hovered ? ThemeBridge.hover : "transparent"
        border.width: item.highlighted && ThemeBridge.highContrast ? 1 : 0
        border.color: ThemeBridge.text
    }
}
