// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as Basic
import ThemeBridgeQt.Theme

Basic.MenuItem {
    id: item

    padding: 6
    horizontalPadding: 10
    spacing: ThemeBridge.buttonSpacing
    icon.width: ThemeBridge.iconSize
    icon.height: ThemeBridge.iconSize
    palette.windowText: !enabled ? ThemeBridge.disabled : highlighted ? ThemeBridge.controlSelectedText : ThemeBridge.controlText

    background: Rectangle {
        implicitWidth: 180
        implicitHeight: ThemeBridge.compactHeight - 2
        radius: ThemeBridge.compactRadius
        color: item.highlighted && ThemeBridge.highContrast ? ThemeBridge.primary
             : ThemeBridge.tinted ? ThemeBridge.rows.fill(false, item.highlighted || item.hovered, item.down)
             : item.down ? ThemeBridge.pressed : item.highlighted && !ThemeBridge.nativeControls ? ThemeBridge.selectionOverlay
             : item.highlighted || item.hovered ? ThemeBridge.hover : "transparent"
        border.width: item.highlighted && ThemeBridge.highContrast ? 1 : 0
        border.color: ThemeBridge.text
    }
}
