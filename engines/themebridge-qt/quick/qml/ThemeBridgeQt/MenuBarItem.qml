// SPDX-License-Identifier: GPL-3.0-or-later
import QtQuick.Controls.Basic as Basic
import ThemeBridgeQt.Theme

Basic.MenuBarItem {
    id: root
    padding: 4
    leftPadding: 11
    rightPadding: 11
    spacing: ThemeBridge.buttonSpacing
    icon.width: ThemeBridge.iconSize
    icon.height: ThemeBridge.iconSize
    palette.buttonText: !enabled ? ThemeBridge.disabled : highlighted ? ThemeBridge.controlSelectedText : ThemeBridge.controlText
    background: ButtonSurface {
        control: root
        implicitHeight: ThemeBridge.compactHeight - 4
        flat: true
        selected: root.highlighted
    }
}
